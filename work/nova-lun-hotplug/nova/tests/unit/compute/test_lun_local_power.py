# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Actual local-power admission and receiver boundaries, with fake peers."""
import contextlib
from unittest import mock

from sqlalchemy import event
from sqlalchemy.dialects import mysql
from sqlalchemy.dialects import postgresql

from nova import exception
from nova import objects
from nova import test
from nova.tests.unit.compute import test_lun_hotplug as hotplug
from nova.db.main import api as db
from nova.tests.unit.compute import test_lun_startup
from oslo_utils.fixture import uuidsentinel as uuids


@contextlib.contextmanager
def _statement_trace(context):
    """Observe real executed statements; compilation is not backend locking."""
    from nova.db.main import models
    engine = db.get_context_manager(context).writer.get_engine()
    trace = []
    tables = (models.Service.__table__, models.Instance.__table__,
              models.InstanceLunTopology.__table__)

    def before_execute(connection, statement, multiparams, params, options):
        selected = getattr(statement, 'is_select', False)
        updated = getattr(statement, 'is_update', False)
        if not (selected or updated):
            return
        sources = (statement.get_final_froms() if selected else
                   [statement.table])
        for table in tables:
            if not any(source.is_derived_from(table) for source in sources):
                continue
            trace.append(dict(
                table=table.name, operation='select' if selected else 'update',
                locked=getattr(statement, '_for_update_arg', None) is not None,
                mysql=str(statement.compile(dialect=mysql.dialect())),
                postgresql=str(statement.compile(
                    dialect=postgresql.dialect())),
                in_transaction=connection.in_transaction()))

    event.listen(engine, 'before_execute', before_execute)
    try:
        yield trace
    finally:
        event.remove(engine, 'before_execute', before_execute)


class LocalPowerAdmissionTest(test_lun_startup._StartupFixture):
    def setUp(self):
        super().setUp()
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()

    def revoke_power(self, row, **overrides):
        values = dict(expected_revision=row['revision'],
                      expected_owner=self.owner(row), action_key=uuids.revoke)
        values.update(overrides)
        return self.repo.revoke_no_inflight(self.context, row['id'], **values)

    def admit(self, action, **kwargs):
        self.assertTrue(hasattr(objects.InstanceDeviceMutation,
                                'local_power_admit'))
        return objects.InstanceDeviceMutation.local_power_admit(
            self.context, uuids.power, uuids.instance, 'project', 'compute1',
            dict(role='api', id='api-owner', host='api1', generation=0),
            action, kwargs)

    def test_stop_snapshots_state_and_retains_exclusion(self):
        record = self.admit('stop', clean_shutdown=True)
        saved = db.instance_get_by_uuid(self.context, uuids.instance)
        self.assertEqual('powering-off', saved.task_state)
        source = record['action_receipts']['local_power']['source']
        self.assertIsNone(source['task_state'])
        self.assertEqual('active', source['vm_state'])
        self.assertEqual('compute1', source['host'])
        self.assertRaises(exception.LunHotplugConflict, self.lun)
        self.assertRaises(exception.DeviceMutationConflict, self.begin)
        self.assertRaises(exception.DeviceMutationConflict,
                          db.instance_update, self.context, uuids.instance,
                          {'task_state': None})

    def test_start_requires_stopped_and_replay_is_readonly(self):
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'start')
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        first = self.admit('start')
        self.assertEqual(first, self.admit('start'))
        self.assertEqual('powering-on', db.instance_get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_soft_and_hard_have_distinct_immutable_requests(self):
        record = self.admit('reboot', reboot_type='SOFT')
        self.assertEqual('rebooting', db.instance_get_by_uuid(
            self.context, uuids.instance).task_state)
        self.assertEqual('SOFT', record['request']['reboot_type'])
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'reboot', reboot_type='HARD')

    def test_first_lun_owner_prevents_local_power(self):
        self.lun()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'stop', clean_shutdown=False)

    def test_generic_admission_keeps_cas_before_topology_lock(self):
        from nova.db.main import models
        with _statement_trace(self.context) as trace:
            row, unused = self.begin()
        instances = [entry for entry in trace
                     if entry['table'] == models.Instance.__tablename__]
        self.assertFalse(instances[0]['locked'])
        counter_write = next(i for i, entry in enumerate(trace)
            if entry['table'] == models.Instance.__tablename__ and
            entry['operation'] == 'update')
        topology_lock = next(i for i, entry in enumerate(trace)
            if entry['table'] == models.InstanceLunTopology.__tablename__ and
            entry['locked'])
        self.assertLess(counter_write, topology_lock)
        self.assertEqual('volume_attach', row['kind'])
        self.assertNotIn('local_power', row['action_receipts'])

    def test_shared_startup_accessors_preserve_existing_request_contract(self):
        from nova.compute import lun_startup
        session = object.__new__(lun_startup.Session)
        session.record = {'request': {'topology': {'revision': 9},
                                     'bindings': [{'uuid': uuids.bdm}],
                                     'binding': {'host': 'compute1'}}}
        self.assertTrue(hasattr(session, 'topology'))
        self.assertEqual({'revision': 9}, session.topology)
        self.assertEqual([{'uuid': uuids.bdm}], session.bindings)
        self.assertEqual({'host': 'compute1'}, session.source_binding)

    def test_source_is_captured_before_barrier_generation_changes(self):
        from nova.db.main import local_power
        original = local_power.capture
        before = db.instance_get_by_uuid(self.context, uuids.instance)
        observed = []

        def capture(context, instance, topology):
            observed.append((instance.device_admission_generation,
                             instance.task_state))
            return original(context, instance, topology)

        with mock.patch.object(local_power, 'capture', side_effect=capture):
            row = self.admit('stop', clean_shutdown=True)
        self.assertEqual([(before.device_admission_generation, None)],
                         observed)
        self.assertEqual(before.device_admission_generation,
            row['action_receipts']['local_power']['source']['generation'])
        self.assertEqual(before.device_admission_generation + 1,
                         row['admission_generation'])

    def test_start_no_effect_revoke_restores_only_its_task(self):
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        row = self.admit('start')
        self.assertRaises(exception.DeviceMutationConflict, self.revoke_power,
                          row, expected_owner=dict(
                              self.owner(row), id='stale'))
        result = self.revoke_power(row)
        self.assertEqual('cancelled', result['status'])
        saved = db.instance_get_by_uuid(self.context, uuids.instance)
        self.assertIsNone(saved.task_state)
        self.assertEqual('stopped', saved.vm_state)
        self.assertEqual(result, self.revoke_power(row))

    def test_claim_keeps_fixed_owner_and_stale_revoke_refuses(self):
        row = self.admit('stop', clean_shutdown=False)
        claimed = self.handoff(row, step='lifecycle_stop')
        self.assertRaises(exception.DeviceMutationConflict,
                          self.revoke_power, row)
        self.assertEqual('cancelled', self.revoke_power(claimed)['status'])

    def test_generic_completion_and_effects_explicitly_refuse(self):
        row = self.admit('stop', clean_shutdown=False)
        row = self.handoff(row, step='lifecycle_stop')
        before = row
        for method, kwargs in (
                ('finish', dict(outcome='cancelled', completion={})),
                ('finish', dict(outcome='succeeded', completion={
                    'vm_state': 'stopped', 'powered_off': True})),
                ('seal', dict(phase='power_off',
                              intent={'clean_shutdown': False})),
                ('dispatch', dict(phase='power_off', intent_hash='invalid'))):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.action, row, method, **kwargs)
        self.assertEqual(before, self.repo.get(self.context, row['id'],
            instance_uuid=uuids.instance, project_id='project'))

    def test_generic_reconcile_empty_new_kind_is_refused(self):
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        row = self.admit('start')
        self.assertRaises(exception.DeviceMutationConflict,
            self.repo.reconcile_confirmed, self.context, row['id'],
            expected_revision=row['revision'], expected_owner=self.owner(row),
            action_key=uuids.reconcile)

    def test_hard_reboot_preserves_actual_paused_state_admission(self):
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'paused'})
        row = self.admit('reboot', reboot_type='HARD')
        self.assertEqual('paused', row['action_receipts']['local_power'][
            'source']['vm_state'])
        self.assertEqual('rebooting_hard', db.instance_get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_old_compute_service_refuses_before_task_or_generation(self):
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        db.service_update(self.context, service.id, {'version': 80})
        before = db.instance_get_by_uuid(self.context, uuids.instance)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'stop', clean_shutdown=False)
        after = db.instance_get_by_uuid(self.context, uuids.instance)
        self.assertEqual(before.device_admission_generation,
                         after.device_admission_generation)
        self.assertIsNone(after.task_state)

    def test_admission_rejects_caller_version_or_snapshot_evidence(self):
        for extra in ({'version': 99}, {'source': {}}, {'topology': None}):
            self.assertRaises(exception.DeviceMutationConflict,
                self.admit, 'stop', clean_shutdown=False, **extra)
        self.assertIsNone(db.instance_get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_scheduling_disabled_service_still_allows_local_admission(self):
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        db.service_update(self.context, service.id, {'disabled': True})
        self.assertEqual('open', self.admit('stop', clean_shutdown=True)[
            'status'])

    def test_forced_down_flag_is_not_native_authority_or_admission_version(
            self):
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        db.service_update(self.context, service.id, {'forced_down': True})
        row = self.admit('stop', clean_shutdown=True)
        self.assertEqual('open', row['status'])
        self.assertEqual({}, row['phases'])

    def test_new_kinds_reject_legacy_request_versions(self):
        for kind in ('lifecycle_start', 'lifecycle_reboot_soft',
                     'lifecycle_reboot_hard'):
            self.assertRaises(exception.DeviceMutationConflict, self.begin,
                kind=kind, request={'version': 1, 'clean_shutdown': False})

    def test_replay_does_not_accept_owner_or_host_substitution(self):
        row = self.admit('stop', clean_shutdown=False)
        initial = row['action_receipts']['local_power']['initial_owner']
        for kwargs in (
                dict(admitted_host='other-host'),
                dict(initial_owner=dict(initial, id='other-invocation')),
                dict(initial_owner=dict(initial, generation=False)),
                dict(project_id='other-project')):
            values = dict(token_id=row['id'], kind=row['kind'],
                          request=row['request'], initial_owner=initial)
            values.update(kwargs)
            self.assertRaises(exception.DeviceMutationConflict,
                              self.begin, **values)
        self.assertEqual(row, self.admit('stop', clean_shutdown=False))

    def test_claim_host_generation_and_task_aba_refuse(self):
        row = self.admit('stop', clean_shutdown=False)
        handed = self.action(row, 'handoff', next_role='compute',
                             next_host='compute1', next_step='lifecycle_stop')
        for changes in (dict(host='elsewhere'), dict(task_state=None)):
            self.assertRaises(exception.DeviceMutationConflict,
                              db.instance_update, self.context,
                              uuids.instance, changes)
        for host, generation in (('elsewhere', 1), ('compute1', 2)):
            self.assertRaises(exception.DeviceMutationConflict,
                self.repo.claim, self.context, row['id'],
                expected_revision=handed['revision'],
                handoff_generation=generation, step='lifecycle_stop',
                receiver=dict(role='compute', host=host, id='worker'))
        self.assertEqual(handed, self.repo.get(self.context, row['id'],
            instance_uuid=uuids.instance, project_id='project'))

    def test_unmanaged_boot_policy_remains_ordinary(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        unused, pending = pvs_mutation.replace_boot(
            api, self.context, instance, [])
        self.assertTrue(pending)
        row = self.admit('stop', clean_shutdown=False)
        snapshot = row['action_receipts']['local_power']
        self.assertIsNone(snapshot['topology'])
        self.assertIsNone(snapshot['policy'])
        self.assertEqual([], snapshot['policy_rows'])
        self.assertEqual({}, row['phases'])

    def test_old_local_stop_response_refuses_before_admission(self):
        from nova.compute import lun_local_power
        api = mock.Mock()
        api.compute_rpcapi.require_local_stop.return_value = 1
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        with mock.patch.object(objects.InstanceDeviceMutation,
                'local_power_admit') as admit:
            self.assertRaises(exception.DeviceMutationUnsupported,
                lun_local_power.produce_stop, api, self.context, instance,
                True, True)
        admit.assert_not_called()
        api._record_action_start.assert_not_called()
        api.compute_rpcapi.stop_instance.assert_not_called()

    def test_actual_local_stop_advertises_current_code_contract(self):
        from nova.compute import manager
        from nova.virt.libvirt import driver
        compute = object.__new__(manager.ComputeManager)
        compute.driver = object.__new__(driver.LibvirtDriver)
        self.assertEqual(2, compute.require_local_stop(self.context))

    def test_actual_versions_refuse_old_object(self):
        from nova.compute import local_power_contract
        from nova.compute import manager
        self.assertEqual('1.21', objects.InstanceDeviceMutation.VERSION)
        self.assertEqual('1.21', objects.InstanceDeviceMutation.MIN_VERSION)
        self.assertEqual(83, objects.service.SERVICE_VERSION)
        self.assertEqual(82, local_power_contract.SERVICE_VERSION)
        self.assertEqual('6.14', manager.ComputeManager.target.version)
        row = self.admit('stop', clean_shutdown=True)
        obj = objects.InstanceDeviceMutation.get(self.context, row['id'],
            instance_uuid=uuids.instance, project_id='project')
        for version in ('1.18', '1.19', '1.20'):
            self.assertRaises(exception.ObjectActionError,
                              obj.obj_to_primitive, target_version=version)

    def test_unknown_or_dispatched_history_cannot_be_revoked(self):
        from nova.db.main import models
        from oslo_serialization import jsonutils
        row = self.admit('stop', clean_shutdown=False)
        for state in ('DISPATCHED', 'UNKNOWN', 'CONFIRMED'):
            # Defensive persisted-history fixture, never an executable scope.
            phases = {'power_off': {'state': state}}
            manager = db.get_context_manager(self.context)
            with manager.writer.using(self.context):
                self.context.session.query(
                    models.InstanceDeviceMutation).filter_by(id=row['id']
                    ).update({'phases': jsonutils.dumps(phases)})
            self.assertRaises(exception.DeviceMutationConflict,
                              self.revoke_power, row)
            current = self.repo.get(self.context, row['id'],
                instance_uuid=uuids.instance, project_id='project')
            self.assertEqual(phases, current['phases'])
            self.assertEqual('open', current['status'])
            self.assertEqual('powering-off', db.instance_get_by_uuid(
                self.context, uuids.instance).task_state)

    def test_explicit_api_owner_host_is_preserved(self):
        row = self.admit('stop', clean_shutdown=False)
        self.assertEqual('api1', row['owner_host'])
        self.assertEqual('compute1', row['admitted_host'])
        self.assertEqual(self.owner(row), row['action_receipts'][
            'local_power']['initial_owner'])


class ManagedBootPolicyAdmissionTest(hotplug.LunExecutorFixture, test.TestCase):
    """Pending policy for a topology published by the real LUN attach path."""
    repo = test_lun_startup._StartupFixture.repo
    owner = test_lun_startup._StartupFixture.owner
    begin = test_lun_startup._StartupFixture.begin
    executor = hotplug.LunExecutorTest.executor
    execute = hotplug.LunExecutorTest.execute
    revoke_power = LocalPowerAdmissionTest.revoke_power

    def setUp(self):
        super().setUp()
        result = self.execute(hotplug.LunExecutorTest.admit(self))
        self.assertEqual('succeeded', result['status'])
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, hotplug.UUID)
        self.assertIn(hotplug.VOLUME, topology.allocations)
        self.assertIsNone(topology.active_operation_id)
        self.events.clear()

    def admit(self, action, **kwargs):
        return objects.InstanceDeviceMutation.local_power_admit(
            self.context, uuids.power, hotplug.UUID, 'project', 'compute1',
            dict(role='api', id='api-owner', host='api1', generation=0),
            action, kwargs)

    def test_policy_clear_is_distinct_from_absent_policy(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        instance = objects.Instance.get_by_uuid(self.context, hotplug.UUID)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        first = self.admit('stop', clean_shutdown=False)
        self.assertIsNone(first['action_receipts']['local_power']['policy'])
        self.revoke_power(first)
        pvs_mutation.replace_boot(api, self.context, instance, [])
        row, unused = self.begin(token_id=uuids.clear_power,
            instance_uuid=hotplug.UUID, kind='lifecycle_stop',
            request={'version': 2, 'clean_shutdown': False})
        snapshot = row['action_receipts']['local_power']
        self.assertEqual([], snapshot['policy']['order'])
        self.assertEqual([], snapshot['policy_rows'])
        self.assertTrue(snapshot['policy']['token_id'])
        self.assertGreater(snapshot['policy']['generation'], 0)
        self.assertEqual({}, row['phases'])
        self.assertEqual([], self.events)

    def test_changed_boot_device_identity_refuses_before_admission(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        bdm = db.block_device_mapping_create(self.context, dict(
            uuid=uuids.bdm, instance_uuid=hotplug.UUID,
            source_type='volume', destination_type='volume',
            volume_id=uuids.volume, attachment_id=uuids.policy_attachment,
            device_name='/dev/vdb', device_type='disk', disk_bus='scsi',
            delete_on_termination=False), legacy=False)
        instance = objects.Instance.get_by_uuid(self.context, hotplug.UUID)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance,
            [dict(device_type='disk', device_id=uuids.bdm)])
        original = {key: bdm[key] for key in (
            'volume_id', 'device_name', 'uuid')}
        for key, value in (('volume_id', uuids.replacement),
                           ('device_name', '/dev/vdc'),
                           ('uuid', uuids.replacement)):
            db.block_device_mapping_update(self.context, bdm.id, {key: value})
            before = db.instance_get_by_uuid(self.context, hotplug.UUID)
            self.assertRaises(exception.DeviceMutationConflict,
                              self.admit, 'stop', clean_shutdown=False)
            after = db.instance_get_by_uuid(self.context, hotplug.UUID)
            self.assertIsNone(after.task_state)
            self.assertEqual(before.device_admission_generation,
                             after.device_admission_generation)
            db.block_device_mapping_update(self.context, bdm.id,
                                            {key: original[key]})
        self.assertEqual([], self.events)

    def test_boot_policy_tracks_current_replacement_attachment(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        bdm = db.block_device_mapping_create(self.context, dict(
            uuid=uuids.bdm, instance_uuid=hotplug.UUID,
            source_type='volume', destination_type='volume',
            volume_id=uuids.volume, attachment_id=uuids.policy_attachment,
            device_name='/dev/vdb', device_type='disk', disk_bus='scsi',
            delete_on_termination=False), legacy=False)
        instance = objects.Instance.get_by_uuid(self.context, hotplug.UUID)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance,
            [dict(device_type='disk', device_id=uuids.bdm)])
        db.block_device_mapping_update(self.context, bdm.id,
                                        {'attachment_id': uuids.replacement})
        row = self.admit('stop', clean_shutdown=False)
        policy = row['action_receipts']['local_power']['policy']
        self.assertIn('current_binding', policy)
        self.assertEqual(uuids.policy_attachment,
                         policy['binding'][0]['identity']['attachment_id'])
        self.assertEqual(uuids.replacement, policy['current_binding'][0][
            'identity']['attachment_id'])
        self.assertEqual([], self.events)


class LocalPowerConductorTest(test_lun_startup._StartupFixture):
    def setUp(self):
        super().setUp()
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import (
            ConductorWire)
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        self.wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)

    def admit(self):
        return objects.InstanceDeviceMutation.local_power_admit(
            self.context, uuids.power, uuids.instance, 'project', 'compute1',
            dict(role='api', id='api-owner', host='api1', generation=0),
            'stop', {'clean_shutdown': True})

    def test_actual_conductor_roundtrip_has_no_compute_sql_or_reply_tx(self):
        from nova.compute import device_mutation_repository as repository
        from oslo_db import exception as db_exception
        observed = []

        def returned(*args):
            self.assertTrue(db.DISABLE_DB_ACCESS)
            self.assertFalse(self.wire.active)
            self.assertRaises(db_exception.NoEngineContextEstablished,
                              lambda: self.context.session)
            observed.append(True)
        self.wire.after = returned
        row = self.admit()
        obj = objects.InstanceDeviceMutation.get(self.context, row['id'],
            instance_uuid=uuids.instance, project_id='project')
        for key in set(obj.fields) - {'created_at', 'updated_at', 'closed_at'}:
            self.assertEqual(row[key], getattr(obj, key))
        self.assertEqual('compute1', obj.action_receipts['local_power'][
            'source']['host'])
        result = repository.revoke_no_inflight(self.context, row['id'],
            expected_revision=row['revision'], expected_owner=self.owner(row),
            action_key=uuids.revoke)
        self.assertEqual('cancelled', result['status'])
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.instance).task_state)
        self.assertGreaterEqual(len(observed), 4)

    def test_old_conductor_refuses_admission_without_task_write(self):
        from nova.objects import base
        from oslo_versionedobjects import exception as ovo_exception

        class OldJournal(objects.InstanceDeviceMutation):
            VERSION = '1.18'

        registry = dict(base.NovaObjectRegistry.obj_classes())
        registry['InstanceDeviceMutation'] = [OldJournal]
        self.wire.server_registry = registry
        self.assertRaises(ovo_exception.IncompatibleObjectVersion, self.admit)
        self.wire.server_registry = None
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_lost_admission_reply_is_readonly_replay_not_new_owner(self):
        import oslo_messaging as messaging
        from oslo_serialization import jsonutils
        admitted = []

        def lose(context, method, request, response):
            if (jsonutils.loads(request).get('objmethod') ==
                    'local_power_admit'):
                admitted.append(jsonutils.loads(response))
                self.wire.after = None
                raise messaging.MessagingTimeout('admission reply lost')
        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.admit)
        row = self.admit()
        self.assertEqual(admitted[0], jsonutils.loads(jsonutils.dumps(row)))
        self.assertEqual(0, row['owner_generation'])
        self.assertEqual({}, row['phases'])


class ManagedLocalPowerConductorTest(
        hotplug.LunExecutorFixture, test.TestCase):
    admit = hotplug.LunExecutorTest.admit
    executor = hotplug.LunExecutorTest.executor
    execute = hotplug.LunExecutorTest.execute
    operation = hotplug.LunExecutorTest.operation
    bdm = hotplug.LunExecutorTest.bdm

    def test_capture_locks_instance_before_topology_and_counter_change(self):
        from nova.db.main import models
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        self.events.clear()
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        before = db.instance_get_by_uuid(self.context, hotplug.UUID)
        with _statement_trace(self.context) as trace:
            row = objects.InstanceDeviceMutation.local_power_admit(
                self.context, uuids.power, hotplug.UUID, 'project', 'compute1',
                dict(role='api', id='power', host='api1', generation=0),
                'stop', {'clean_shutdown': True})
        instances = [entry for entry in trace
                     if entry['table'] == models.Instance.__tablename__]
        # SQLite executes the same statement but ignores its row lock. The
        # compilation assertions demonstrate the selected backend lock intent.
        self.assertTrue(instances[0]['locked'], trace)
        for dialect in ('mysql', 'postgresql'):
            self.assertIn('FOR UPDATE', instances[0][dialect])
        positions = {}
        for index, entry in enumerate(trace):
            if entry['operation'] == 'update':
                positions.setdefault(entry['table'] + '_write', index)
            elif entry['locked']:
                positions.setdefault(entry['table'] + '_lock', index)
        self.assertLess(positions[models.Service.__tablename__ + '_write'],
                        positions[models.Instance.__tablename__ + '_lock'])
        self.assertLess(positions[models.Instance.__tablename__ + '_lock'],
                        positions[models.InstanceLunTopology.__tablename__ +
                                  '_lock'])
        self.assertLess(positions[models.InstanceLunTopology.__tablename__ +
                                  '_lock'],
                        positions[models.Instance.__tablename__ + '_write'])
        self.assertTrue(all(entry['in_transaction'] for entry in trace))
        snapshot = row['action_receipts']['local_power']['source']
        self.assertEqual(before.device_admission_generation,
                         snapshot['generation'])
        self.assertEqual(before.task_state, snapshot['task_state'])
        self.assertEqual(before.device_admission_generation + 1,
                         row['admission_generation'])
        current = db.instance_get_by_uuid(self.context, hotplug.UUID)
        self.assertEqual('powering-off', current.task_state)
        self.assertEqual([], self.events)

    def test_completed_topology_flag_off_capture_has_no_native_effect(self):
        from nova.compute import device_mutation_repository as repository
        from nova.compute import storage_contract
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import (
            ConductorWire)
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        self.events.clear()
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        before = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, hotplug.UUID)
        binding = storage_contract.bdm_binding(self.bdm())
        self.flags(enable_lun_hotplug=False, device_mutation_enabled=False,
                   group='compute')
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        owner = dict(role='api', id='power-owner', host='api1', generation=0)
        row = objects.InstanceDeviceMutation.local_power_admit(
            self.context, uuids.power, hotplug.UUID, 'project', 'compute1',
            owner, 'stop', {'clean_shutdown': True})
        snapshot = row['action_receipts']['local_power']
        for field in ('schema_version', 'revision', 'machine', 'controllers',
                      'allocations', 'preserved_devices'):
            self.assertEqual(before[field], snapshot['topology'][field])
        self.assertEqual([binding], snapshot['bindings'])
        self.assertEqual([], self.events)
        current = objects.InstanceDeviceMutation.get(self.context, row['id'],
            instance_uuid=hotplug.UUID, project_id='project')
        self.assertEqual(snapshot, current.action_receipts['local_power'])
        result = repository.revoke_no_inflight(self.context, row['id'],
            expected_revision=row['revision'], expected_owner=owner,
            action_key=uuids.revoke)
        self.assertEqual('cancelled', result['status'])
        self.assertEqual([], self.events)
