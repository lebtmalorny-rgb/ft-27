# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import concurrent.futures
import threading
import sqlite3

import fixtures
from oslo_db import exception as db_exception
from oslo_utils.fixture import uuidsentinel as uuids
from sqlalchemy import event
from sqlalchemy import text

from nova import context
from nova.db.main import api as db
from nova.db.main import device_mutation as repo
from nova.db.main import lun_hotplug
from nova import exception
from nova import test
from nova.tests import fixtures as nova_fixtures
from nova.tests.unit.db.main import test_device_mutation as local


class DeviceMutationConcurrencyTest(test.NoDBTestCase):
    USES_DB_SELF = True

    def setUp(self):
        super().setUp()
        self.useFixture(nova_fixtures.Database())
        path = self.useFixture(fixtures.TempDir()).path + '/cell.sqlite'
        connection = 'sqlite:///' + path
        self.useFixture(nova_fixtures.Database(connection=connection))
        self.manager = db.create_context_manager(connection=connection)
        self.engine = self.manager.writer.get_engine()
        self.addCleanup(self.engine.dispose)
        with sqlite3.connect(path, isolation_level=None) as conn:
            self.assertEqual('wal', conn.execute(
                'PRAGMA journal_mode=WAL').fetchone()[0])
        # oslo.db's sqlite engine already emits explicit BEGIN, so separate
        # sessions below hold genuine snapshots rather than legacy SELECTs.
        db.service_create(self.ctxt(), dict(host='compute1',
            binary='nova-compute', topic='compute'))
        db.instance_create(self.ctxt(), dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None))

    def ctxt(self):
        ctxt = context.get_admin_context()
        ctxt.db_connection = self.manager
        return ctxt

    def ordinary(self, token=uuids.token):
        return repo.begin(self.ctxt(), token, instance_uuid=uuids.instance,
                          project_id='project', kind='volume_attach',
                          request=dict(local.REQUEST, volume_id=(uuids.volume
                              if token == uuids.token else uuids.volume3)),
                          admitted_host='compute1',
                          initial_owner=local.API_OWNER)

    def lun(self):
        return lun_hotplug.admit(self.ctxt(), uuids.instance, 'project',
                                 uuids.volume2, 'attach', {}, uuids.key,
                                 'compute1', 'volume_hotplug')

    def overlap(self, winning_call, losing_call, generation=1):
        ready = threading.Barrier(2)
        committed = threading.Event()
        connections = set()
        generations = []
        seen = set()

        def before(conn, cursor, statement, parameters, ctx, many):
            name = threading.current_thread().name
            if (statement.startswith(('UPDATE instances SET ',
                'UPDATE services SET ')) and
                    name not in seen):
                seen.add(name)
                connections.add(id(conn.connection.driver_connection))
                # Pause before the first actual write, including the earlier
                # Service publication barrier introduced by source cleanup.
                # Both real DB transactions must hold the same VM snapshot.
                generations.append(conn.execute(text(
                    'SELECT device_admission_generation FROM instances '
                    'WHERE uuid = :uuid'),
                        {'uuid': uuids.instance}).scalar() + 1)
                ready.wait(timeout=10)
                if name.endswith('_1'):
                    self.assertTrue(committed.wait(timeout=10))

        event.listen(self.engine, 'before_cursor_execute', before)
        try:
            def win():
                try:
                    return winning_call()
                finally:
                    committed.set()

            def lose():
                try:
                    losing_call()
                    return 'incorrect success'
                except (db_exception.DBError,
                        exception.DeviceMutationConflict,
                        exception.LunHotplugConflict) as error:
                    return error

            with concurrent.futures.ThreadPoolExecutor(
                    max_workers=2, thread_name_prefix='admission') as pool:
                winner = pool.submit(win)
                loser = pool.submit(lose)
                result = winner.result(timeout=15)
                failure = loser.result(timeout=15)
        finally:
            event.remove(self.engine, 'before_cursor_execute', before)
        self.assertEqual(2, len(connections))
        self.assertEqual([generation, generation], generations)
        self.assertIsInstance(failure, (exception.DeviceMutationConflict,
                                        exception.LunHotplugConflict))
        cause = failure
        while cause.__cause__ is not None or cause.__context__ is not None:
            cause = cause.__cause__ or cause.__context__
        self.assertIn('locked', str(cause).lower())
        return result

    def test_ordinary_wins_true_overlap_and_lun_leaves_no_topology(self):
        row, unused = self.overlap(self.ordinary, self.lun)
        self.assertEqual([row], repo.list_open(
            self.ctxt(), instance_uuid=uuids.instance, project_id='project'))
        self.assertRaises(exception.LunHotplugNotFound,
                          lun_hotplug.get_topology, self.ctxt(),
                              uuids.instance)
        self.assertRaises(exception.LunHotplugConflict, self.lun)
        self.assertIsNone(db.instance_get_by_uuid(
            self.ctxt(), uuids.instance).task_state)

    def test_lun_wins_true_overlap_and_ordinary_leaves_no_token(self):
        row, unused = self.overlap(self.lun, self.ordinary)
        self.assertEqual([], repo.list_open(
            self.ctxt(), instance_uuid=uuids.instance, project_id='project'))
        self.assertRaises(exception.DeviceMutationConflict, self.ordinary)
        self.assertEqual(row['id'], lun_hotplug.get_topology(
            self.ctxt(), uuids.instance)['active_operation_id'])

    def test_loser_fresh_session_admits_second_unmanaged_token(self):
        first, unused = self.overlap(
            self.ordinary, lambda: self.ordinary(uuids.token2))
        second, replay = self.ordinary(uuids.token2)
        self.assertFalse(replay)
        self.assertEqual(2, db.instance_get_by_uuid(
            self.ctxt(), uuids.instance).device_admission_generation)
        self.assertEqual(first['owner_generation'], second['owner_generation'])
        self.assertEqual(2, len(repo.list_open(
            self.ctxt(), instance_uuid=uuids.instance, project_id='project')))

    def event(self, token=uuids.event):
        from nova.db.main import pvs_events
        request = dict(version=1, name='network-vif-deleted', tag=uuids.port,
            port_id=uuids.port, status='completed', target_size=None,
            source=dict(cell_uuid=uuids.cell, host='compute1', node=None,
                        compute_id=None),
            binding=pvs_events.binding(self.ctxt(), uuids.instance,
                'project', 'network_vif_deleted', uuids.port))
        return pvs_events.enqueue(self.ctxt(), token, uuids.instance,
            'project', 'network_vif_deleted', request)

    def test_duplicate_events_overlap_and_fresh_retry_coalesces(self):
        first = self.overlap(self.event, lambda: self.event(uuids.other_event))
        retry = self.event(uuids.other_event)
        self.assertEqual(first['id'], retry['id'])
        self.assertEqual(1, len(repo.list_open(self.ctxt(),
            instance_uuid=uuids.instance, project_id='project')))
        self.assertIsNone(retry['owner_id'])

    def test_waiting_cancellation_wins_overlapping_admission(self):
        from nova.db.main import pvs_events
        record = self.event()

        def admit():
            return pvs_events.admit(
                self.ctxt(), record['id'], record['revision'], dict(
                    id=uuids.receiver, host='compute1'), uuids.cell)

        def cancel():
            return repo.revoke_no_inflight(self.ctxt(), record['id'],
                expected_revision=record['revision'],
                expected_owner=dict(role=None, id=None,
                                    generation=0, host=None),
                action_key=uuids.cancel)
        cancelled = self.overlap(cancel, admit, generation=2)
        self.assertEqual('cancelled', cancelled['status'])
        observed, won = admit()
        self.assertFalse(won)
        self.assertEqual('cancelled', observed['status'])

    def test_event_admits_after_independent_ordinary_wins_overlap(self):
        from nova.db.main import pvs_events
        record = self.event()

        def admit():
            return pvs_events.admit(
                self.ctxt(), record['id'], record['revision'], dict(
                    id=uuids.receiver, host='compute1'), uuids.cell)
        self.overlap(self.ordinary, admit, generation=2)
        self.assertTrue(admit()[1])
        self.assertEqual(
            2,
            len(
                repo.list_open(
                    self.ctxt(),
                    instance_uuid=uuids.instance,
                    project_id='project',
                )
            ),
        )

    def test_ordinary_admits_after_independent_event_wins_overlap(self):
        from nova.db.main import pvs_events
        record = self.event()

        def admit():
            return pvs_events.admit(
                self.ctxt(), record['id'], record['revision'], dict(
                    id=uuids.receiver, host='compute1'), uuids.cell)
        self.assertTrue(self.overlap(admit, self.ordinary, generation=2)[1])
        self.assertFalse(self.ordinary()[1])
        self.assertEqual(
            2,
            len(
                repo.list_open(
                    self.ctxt(),
                    instance_uuid=uuids.instance,
                    project_id='project',
                )
            ),
        )


class LunAdoptionConcurrencyTest(DeviceMutationConcurrencyTest):
    def adoption(self, token=uuids.adopt):
        return repo.begin(self.ctxt(), token, instance_uuid=uuids.instance,
            project_id='project', kind='lun_adopt',
            request=dict(version=1, inventory_digest='sha256:' + 'a' * 64,
                         expected_revision=None),
            admitted_host='compute1', initial_owner=local.API_OWNER)

    def nic(self):
        return repo.begin(self.ctxt(), uuids.nic, instance_uuid=uuids.instance,
            project_id='project', kind='interface_detach',
            request=dict(version=1, port_id=uuids.port),
            admitted_host='compute1', initial_owner=local.API_OWNER)

    def lifecycle(self):
        return repo.begin(self.ctxt(), uuids.stop,
            instance_uuid=uuids.instance,
            project_id='project', kind='lifecycle_stop',
            request=dict(version=1, clean_shutdown=True),
            admitted_host='compute1', initial_owner=local.API_OWNER)

    def test_adoption_wins_true_overlap_against_ordinary(self):
        row, unused = self.overlap(self.adoption, self.ordinary)
        self.assertRaises(exception.DeviceMutationConflict, self.ordinary)
        self.assertEqual([row], repo.list_open(self.ctxt(),
            instance_uuid=uuids.instance, project_id='project'))

    def test_ordinary_wins_true_overlap_against_adoption(self):
        self.overlap(self.ordinary, self.adoption)
        self.assertRaises(exception.DeviceMutationConflict, self.adoption)
        self.assertRaises(exception.LunHotplugNotFound,
            lun_hotplug.get_topology,
                          self.ctxt(), uuids.instance)

    def test_adoption_wins_true_overlap_against_nic(self):
        self.overlap(self.adoption, self.nic)
        self.assertRaises(exception.DeviceMutationConflict, self.nic)

    def test_nic_wins_true_overlap_against_adoption(self):
        self.overlap(self.nic, self.adoption)
        self.assertRaises(exception.DeviceMutationConflict, self.adoption)

    def test_adoption_wins_true_overlap_against_lifecycle(self):
        self.overlap(self.adoption, self.lifecycle)
        self.assertRaises(exception.DeviceMutationConflict, self.lifecycle)

    def test_lifecycle_wins_true_overlap_against_adoption(self):
        self.overlap(self.lifecycle, self.adoption)
        self.assertRaises(exception.DeviceMutationConflict, self.adoption)

    def test_duplicate_adoption_overlap_then_exact_replay(self):
        first, unused = self.overlap(self.adoption, self.adoption)
        self.assertEqual((first, True), self.adoption())
        self.assertEqual(1, db.instance_get_by_uuid(self.ctxt(),
            uuids.instance).device_admission_generation)

    def test_waiting_event_blocks_adoption_before_topology(self):
        self.event()
        self.assertRaises(exception.DeviceMutationConflict, self.adoption)

    def prepare_publication(self):
        from nova.compute import lun_adoption_contract
        from nova.db.main import lun_adoption
        from nova.tests.unit.db.main import test_lun_adoption
        self.context = self.ctxt()
        candidate = test_lun_adoption.LunAdoptionTest.candidate(self,
            lun_adoption)
        record, unused = repo.begin(self.ctxt(), uuids.adopt,
            instance_uuid=uuids.instance, project_id='project',
                kind='lun_adopt',
            request=dict(version=1, expected_revision=None,
                         inventory_digest=lun_adoption_contract.digest(
                             candidate)),
            admitted_host='compute1', initial_owner=local.API_OWNER)
        record = lun_adoption.claim(self.ctxt(), record['id'],
            record['revision'],
                                    'compute1', 'executor')
        owner = repo._owner(record)

        def publish():
            return lun_adoption.commit(self.ctxt(), record['id'],
                record['revision'], owner, candidate)

        def dispose():
            return lun_adoption.dispose(self.ctxt(), record['id'],
                record['revision'], owner, uuids.disposal)
        return publish, dispose

    def test_concurrent_finalize_publishes_once(self):
        publish, unused = self.prepare_publication()
        result = self.overlap(publish, publish, generation=3)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(1, lun_hotplug.get_topology(self.ctxt(),
                                                   uuids.instance)['revision'])

    def test_disposal_wins_over_late_publication(self):
        publish, dispose = self.prepare_publication()
        result = self.overlap(dispose, publish, generation=3)
        self.assertEqual('cancelled', result['status'])
        self.assertRaises(exception.LunHotplugNotFound,
            lun_hotplug.get_topology,
                          self.ctxt(), uuids.instance)

    def test_publication_wins_over_late_disposal(self):
        publish, dispose = self.prepare_publication()
        result = self.overlap(publish, dispose, generation=3)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(1, lun_hotplug.get_topology(self.ctxt(),
                                                   uuids.instance)['revision'])
