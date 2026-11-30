# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Protected source fixtures; real migration producers remain Task5e/f/g/h."""

import concurrent.futures
import copy
import os
import tempfile
import threading
import importlib
from unittest import mock

from oslo_serialization import jsonutils
from oslo_utils import uuidutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import device_mutation_contract as contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import models
from nova import context as nova_context
from nova import exception
from nova import objects
from nova import test
from nova.tests.unit.compute import test_lun_hotplug as core


class SourceCleanupTest(core.LunExecutorFixture, test.TestCase):
    admit = core.LunExecutorTest.admit
    executor = core.LunExecutorTest.executor
    execute = core.LunExecutorTest.execute
    operation = core.LunExecutorTest.operation
    bdm = core.LunExecutorTest.bdm

    def _remove_host_anchor(self):
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(
                host='compute1', binary='nova-compute', deleted=0).update(
                    {'deleted': models.Service.id})

    def test_missing_host_anchor_refuses_lun_without_task_or_token(self):
        self._remove_host_anchor()
        self.assertRaises(exception.LunHotplugConflict, self.admit)
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, core.UUID).task_state)
        with db.get_context_manager(self.context).reader.using(self.context):
            self.assertEqual(0, self.context.session.query(
                models.VolumeHotplugOperation).count())
        self.assertEqual([], self.events)

    def test_missing_host_anchor_refuses_ordinary_without_token(self):
        self._remove_host_anchor()
        from nova.tests.unit.db.main import test_device_mutation as fixture

        self.assertRaises(
            exception.DeviceMutationConflict, journal.begin,
            self.context, uuids.new_token, instance_uuid=core.UUID,
            project_id='project', kind='volume_attach',
            request=fixture.REQUEST, admitted_host='compute1',
            initial_owner=fixture.API_OWNER)
        self.assertEqual([], journal.list_open(
            self.context, instance_uuid=core.UUID, project_id='project'))
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, core.UUID).task_state)
        self.assertEqual([], self.events)

    def test_missing_anchor_blocks_source_cleanup_without_authority(self):
        captured = self.protected_source()
        self._remove_host_anchor()
        source = importlib.import_module('nova.compute.lun_source_cleanup')
        self.assertRaises(
            exception.DeviceMutationConflict, source.consume, self.manager,
            self.context, captured['id'],
            dict(host='compute1', node=None, generation=1))
        self.assertEqual([], self.events)
        saved = objects.InstanceDeviceMutation.source_get(
            self.context, captured['id'])
        self.assertEqual('captured', saved['status'])
        self.assertIsNone(saved['owner_id'])

    def test_service_replacement_retains_running_cleanup_exclusion(self):
        captured = self.protected_source()
        source = importlib.import_module('nova.db.main.lun_source_cleanup')
        source.claim(self.context, captured['id'], captured['revision'],
                     dict(host='compute1', node=None, generation=1),
                     'cleanup-executor')
        self._remove_host_anchor()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        self._other_local()
        from nova.db.main import lun_hotplug
        from nova.tests.unit.db.main import test_device_mutation as fixture

        self.assertRaises(
            exception.LunHotplugConflict, lun_hotplug.admit,
            self.context.elevated(), uuids.other_instance, 'project',
            uuids.other_volume, 'attach', core.REQUEST, uuids.new_key,
            'compute1', 'volume_hotplug')
        self.assertRaises(
            exception.DeviceMutationConflict, journal.begin,
            self.context.elevated(), uuids.new_token,
            instance_uuid=uuids.other_instance, project_id='project',
            kind='volume_attach', request=fixture.REQUEST,
            admitted_host='compute1', initial_owner=fixture.API_OWNER)
        self.assertEqual([], self.events)
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.other_instance).task_state)
        self.assertEqual([], journal.list_open(
            self.context, instance_uuid=uuids.other_instance,
            project_id='project'))

    def test_host_move_after_anchor_selection_refuses_capture(self):
        source = importlib.import_module('nova.db.main.lun_source_cleanup')
        original = source.capture

        def moved(context, snapshot_id, parent_id, revision, owner, grant):
            self.events.clear()
            barrier = source.publication_barrier

            def drift(context, host):
                barrier(context, host)
                # Model authoritative host drift after choosing the anchor,
                # before taking the fresh parent/instance barrier.
                context.session.query(models.Instance).filter_by(
                    uuid=core.UUID).update({'host': 'compute2'})

            with mock.patch.object(source, 'publication_barrier',
                                   side_effect=drift):
                self.assertRaises(exception.DeviceMutationConflict, original,
                                  context, snapshot_id, parent_id, revision,
                                  owner, grant)
            with db.get_context_manager(context).reader.using(context):
                self.assertEqual(0, context.session.query(
                    models.InstanceDeviceMutation).filter_by(
                        kind='source_cleanup').count())
            self.assertEqual([], self.events)
            raise StopIteration('capture refused')

        with mock.patch.object(source, 'capture', side_effect=moved):
            self.assertRaises(StopIteration, self.protected_source)

    def test_publication_preserves_service_heartbeat_and_admin_fields(self):
        from oslo_utils import timeutils

        def service_values():
            with db.get_context_manager(self.context).reader.using(
                    self.context):
                row = self.context.session.query(models.Service).one()
                return {c.name: getattr(row, c.name)
                        for c in row.__table__.columns}

        then = timeutils.utcnow()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).update(dict(
                updated_at=then, last_seen_up=then, report_count=47,
                disabled=True, forced_down=True, disabled_reason='operator'))
        before = service_values()
        captured = self.protected_source()
        consumer = importlib.import_module('nova.compute.lun_source_cleanup')
        result = consumer.consume(
            self.manager, self.context, captured['id'],
            dict(host='compute1', node=None, generation=1))
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['disconnect'], self.events)
        self.assertEqual(before, service_values())

    def test_missing_source_snapshot_never_uses_current_target_bdi(self):
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        self.events.clear()
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        self.assertRaises(
            exception.DeviceMutationConflict,
            module.consume,
            self.manager,
            self.context,
            uuids.snapshot,
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual([], self.events)

    def _prepare_source(self, domain=None, directory=None):
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        from nova.db.main import startup

        source = importlib.import_module('nova.db.main.lun_source_cleanup')
        parent = startup.admit(
            self.context,
            uuids.parent,
            core.UUID,
            'project',
            'compute1',
            'source-executor',
            'migration_cleanup',
            True,
        )
        owner = journal._owner(parent)
        intent = dict(
            domain=domain,
            directory=directory,
            connector={'host': 'compute1'},
            migration_uuid=uuids.migration,
        )
        envelope = dict(arguments=intent)
        grant = dict(
            id=uuids.capture,
            token_id=parent['id'],
            phase='source_capture',
            seal_hash=contract.digest(envelope),
            revision=1,
            owner_generation=1,
        )
        # Protected fixture for the later migration producer's fixed phase.
        with db.get_context_manager(self.context).writer.using(self.context):
            row = journal._row(self.context, parent['id'])
            parent = journal._cas(
                self.context,
                row,
                {
                    'phases': {
                        'source_capture': dict(
                            state='DISPATCHED',
                            intent=envelope,
                            hash=grant['seal_hash'],
                            grant=grant,
                        )
                    }
                },
            )
        return source, parent, owner, grant

    def protected_source(self, domain=None, directory=None):
        source, parent, owner, grant = self._prepare_source(domain, directory)
        captured = source.capture(
            self.context, uuids.snapshot, parent['id'], parent['revision'],
            owner, grant)
        return self._handoff_source(self.context, captured, parent, grant)

    def _handoff_source(self, context, captured, parent, grant):
        capture_parent = journal.get(
            context,
            parent['id'],
            instance_uuid=core.UUID,
            project_id='project',
        )
        self.assertEqual(
            'CONFIRMED', capture_parent['phases']['source_capture']['state']
        )
        value = captured['request']
        proof = dict(
            snapshot_id=captured['id'],
            snapshot_hash=captured['request_hash'],
            source_generation=1,
        )
        target = dict(
            proof,
            host='compute2',
            node='target-node',
            topology_revision=value['topology']['revision'],
        )
        from oslo_utils import timeutils

        with db.get_context_manager(context).writer.using(context):
            row = journal._row(context, parent['id'])
            phases = copy.deepcopy(capture_parent['phases'])
            results = copy.deepcopy(capture_parent['phase_results'])
            for name, output in [
                ('source_retire', proof),
                ('target_handoff', target),
            ]:
                intent = dict(
                    snapshot_hash=captured['request_hash'], phase=name
                )
                g = dict(
                    grant,
                    id=uuidutils.generate_uuid(),
                    phase=name,
                    seal_hash=contract.digest(intent),
                )
                phases[name] = dict(
                    state='CONFIRMED',
                    grant=g,
                    intent=intent,
                    hash=contract.digest(intent),
                )
                results[name] = dict(
                    phase=name,
                    seal_hash=g['seal_hash'],
                    grant=g,
                    output=output,
                    output_hash=contract.digest(output),
                )
            journal._cas(
                context,
                row,
                dict(
                    phases=phases,
                    phase_results=results,
                    status='succeeded',
                    closed_at=timeutils.utcnow(),
                ),
            )
            context.session.query(models.Instance).filter_by(
                uuid=core.UUID
            ).update({'host': 'compute2', 'node': 'target-node'})
            target_ci = copy.deepcopy(value['bindings'][0]['connection_info'])
            target_ci['data']['device_path'] = '/dev/mapper/target-lun'
            context.session.query(models.BlockDeviceMapping).filter_by(
                instance_uuid=core.UUID
            ).update({'attachment_id': uuids.target_attachment,
                      'connection_info': jsonutils.dumps(target_ci)})
        self.events.clear()
        return captured

    def test_source_cleanup_uses_original_references(self):
        captured = self.protected_source()
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        before = objects.Instance.get_by_uuid(self.context, core.UUID)
        result = module.consume(
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['disconnect'], self.events)
        after = objects.Instance.get_by_uuid(self.context, core.UUID)
        self.assertEqual(
            (before.host, before.node, before.task_state),
            (after.host, after.node, after.task_state),
        )
        self.assertEqual(uuids.target_attachment, self.bdm().attachment_id)
        self.assertEqual('/dev/mapper/target-lun',
            jsonutils.loads(self.bdm().connection_info)['data']['device_path'])
        module.consume(
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual(['disconnect'], self.events)

    def test_stale_source_generation_has_no_effect(self):
        captured = self.protected_source()
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        self.assertRaises(
            exception.DeviceMutationConflict,
            module.consume,
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=2),
        )
        self.assertEqual([], self.events)

    def test_unknown_disconnect_never_repeats_or_releases(self):
        captured = self.protected_source()
        module = importlib.import_module('nova.compute.lun_source_cleanup')

        def lost(*args, **kwargs):
            self.events.append('disconnect-lost')
            raise TimeoutError()

        self.driver._get_volume_driver.return_value.disconnect_volume = lost
        identity = dict(host='compute1', node=None, generation=1)
        self.assertRaises(
            TimeoutError,
            module.consume,
            self.manager,
            self.context,
            captured['id'],
            identity,
        )
        saved = objects.InstanceDeviceMutation.source_get(
            self.context, captured['id']
        )
        self.assertEqual('needs_reconciliation', saved['status'])
        self.assertRaises(
            exception.DeviceMutationConflict,
            module.consume,
            self.manager,
            self.context,
            captured['id'],
            identity,
        )
        self.assertEqual(['disconnect-lost'], self.events)

    def test_other_local_user_blocks_same_wwid_but_remote_target_does_not(
        self,
    ):
        captured = self.protected_source()
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        original = captured['request']['bindings'][0]
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.other_instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )
        binding = dict(
            original, uuid=uuids.other_bdm, instance_uuid=uuids.other_instance
        )
        binding['connection_info'] = jsonutils.dumps(
            binding['connection_info']
        )
        objects.BlockDeviceMapping(self.context, **binding).create()
        self.assertRaises(
            exception.DeviceMutationConflict,
            module.consume,
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual([], self.events)

    def test_deleted_instance_preserves_protected_source_references(self):
        captured = self.protected_source()
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        from oslo_utils import timeutils

        with db.get_context_manager(self.context).writer.using(self.context):
            row = journal._row(self.context, uuids.parent)
            results = jsonutils.loads(row.phase_results)
            results['target_handoff']['output'].update(host=None, node=None)
            results['target_handoff']['output_hash'] = contract.digest(
                results['target_handoff']['output']
            )
            journal._cas(self.context, row, {'phase_results': results})
            self.context.session.query(models.Instance).filter_by(
                uuid=core.UUID
            ).update({'deleted': 1, 'deleted_at': timeutils.utcnow()})
            self.context.session.query(models.BlockDeviceMapping).filter_by(
                instance_uuid=core.UUID
            ).delete()
        result = module.consume(
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['disconnect'], self.events)

    def test_cleanup_claim_excludes_new_local_first_lun(self):
        captured = self.protected_source()
        source = importlib.import_module('nova.db.main.lun_source_cleanup')
        source.claim(
            self.context,
            captured['id'],
            captured['revision'],
            dict(host='compute1', node=None, generation=1),
            'executor',
        )
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.other_instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )
        from nova.db.main import lun_hotplug

        self.assertRaises(
            exception.LunHotplugConflict,
            lun_hotplug.admit,
            self.context.elevated(),
            uuids.other_instance,
            'project',
            core.VOLUME,
            'attach',
            core.REQUEST,
            uuids.new_key,
            'compute1',
            'volume_hotplug',
        )
        self.assertIsNone(
            objects.Instance.get_by_uuid(
                self.context, uuids.other_instance
            ).task_state
        )

    def test_local_first_lun_admission_excludes_source_cleanup(self):
        captured = self.protected_source()
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.other_instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )
        from nova.db.main import lun_hotplug

        lun_hotplug.admit(
            self.context.elevated(),
            uuids.other_instance,
            'project',
            core.VOLUME,
            'attach',
            core.REQUEST,
            uuids.new_key,
            'compute1',
            'volume_hotplug',
        )
        source = importlib.import_module('nova.db.main.lun_source_cleanup')
        self.assertRaises(
            exception.DeviceMutationConflict,
            source.claim,
            self.context,
            captured['id'],
            captured['revision'],
            dict(host='compute1', node=None, generation=1),
            'executor',
        )

    def test_inactive_original_domain_is_undefined_once(self):
        import hashlib

        # Capture the canonical XML after the successful LUN producer.
        original_capture = importlib.import_module(
            'nova.db.main.lun_source_cleanup'
        ).capture

        def capture(*args, **kwargs):
            # Producer has already attached; freeze that exact inactive XML.
            with db.get_context_manager(self.context).writer.using(
                self.context
            ):
                row = journal._row(self.context, uuids.parent)
                phases = jsonutils.loads(row.phases)
                state = phases['source_capture']
                state['intent']['arguments']['domain'] = dict(
                    uuid=core.UUID,
                    xml_sha256=hashlib.sha256(
                        self.domain.xml[2].encode()
                    ).hexdigest(),
                )
                state['hash'] = contract.digest(state['intent'])
                state['grant']['seal_hash'] = state['hash']
                # This fixture simulates producer seal construction before
                # dispatch.
                row.phases = jsonutils.dumps(phases)
                args = list(args)
                args[-1] = copy.deepcopy(state['grant'])
            return original_capture(*args, **kwargs)

        with mock.patch(
            'nova.db.main.lun_source_cleanup.capture', side_effect=capture
        ):
            captured = self.protected_source()
        self.domain.info = lambda: (5, 0, 0, 0, 0)
        self.domain.ID = lambda: -1

        def undefine():
            self.events.append('undefine')
            self.driver._host.get_guest.side_effect = (
                exception.InstanceNotFound(instance_id=core.UUID)
            )

        self.domain.undefine = undefine
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        result = module.consume(
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['undefine', 'disconnect'], self.events)
        module.consume(
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual(['undefine', 'disconnect'], self.events)

    def test_directory_without_locality_proof_is_held_before_effects(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            self.flags(instances_path=folder)
            path = os.path.join(folder, core.UUID)
            os.mkdir(path)
            captured = self.protected_source(
                directory=dict(path=path, device=os.stat(path).st_dev)
            )
            module = importlib.import_module('nova.compute.lun_source_cleanup')
            self.assertRaises(
                exception.DeviceMutationConflict,
                module.consume,
                self.manager,
                self.context,
                captured['id'],
                dict(host='compute1', node=None, generation=1),
            )
            self.assertTrue(os.path.isdir(path))
            self.assertEqual([], self.events)
            saved = objects.InstanceDeviceMutation.source_get(
                self.context, captured['id']
            )
            self.assertEqual(
                'source_files_locality_unproven', saved['reason_code']
            )
            self.assertEqual({}, saved['phases'])

    def test_unknown_cleanup_excludes_new_unknown_identity_volume(self):
        captured = self.protected_source()
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        self.driver._get_volume_driver.return_value.disconnect_volume = (
            mock.Mock(side_effect=TimeoutError())
        )
        self.assertRaises(
            TimeoutError,
            module.consume,
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self._other_local()
        from nova.tests.unit.db.main import test_device_mutation as fixture

        self.assertRaises(
            exception.DeviceMutationConflict,
            journal.begin,
            self.context.elevated(),
            uuids.new_token,
            instance_uuid=uuids.other_instance,
            project_id='project',
            kind='volume_attach',
            request=fixture.REQUEST,
            admitted_host='compute1',
            initial_owner=fixture.API_OWNER,
        )
        self.assertEqual(
            [],
            objects.InstanceDeviceMutation.list_open(
                self.context,
                instance_uuid=uuids.other_instance,
                project_id='project',
            ),
        )

    def _other_local(self):
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.other_instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )

    def test_local_ordinary_admission_excludes_cleanup(self):
        captured = self.protected_source()
        self._other_local()
        from nova.tests.unit.db.main import test_device_mutation as fixture

        journal.begin(
            self.context.elevated(),
            uuids.new_token,
            instance_uuid=uuids.other_instance,
            project_id='project',
            kind='volume_attach',
            request=fixture.REQUEST,
            admitted_host='compute1',
            initial_owner=fixture.API_OWNER,
        )
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        self.assertRaises(
            exception.DeviceMutationConflict,
            module.consume,
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual([], self.events)

    def test_proven_disjoint_local_binding_does_not_block_cleanup(self):
        captured = self.protected_source()
        self._other_local()
        binding = copy.deepcopy(captured['request']['bindings'][0])
        binding.update(
            uuid=uuids.other_bdm,
            volume_id=uuids.other_volume,
            instance_uuid=uuids.other_instance,
        )
        binding['connection_info']['data'].update(
            device_path='/dev/mapper/disjoint', multipath_id='3' + '2' * 32
        )
        binding['connection_info'] = jsonutils.dumps(
            binding['connection_info']
        )
        objects.BlockDeviceMapping(self.context, **binding).create()
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        result = module.consume(
            self.manager,
            self.context,
            captured['id'],
            dict(host='compute1', node=None, generation=1),
        )
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['disconnect'], self.events)

    def test_disjoint_admission_progresses_during_native_cleanup(self):
        from oslo_db import exception as db_exception
        from nova.compute import storage_contract
        from nova.tests.unit.db.main import test_device_mutation as fixture

        captured = self.protected_source()
        self._other_local()
        binding = copy.deepcopy(captured['request']['bindings'][0])
        binding.update(uuid=uuids.other_bdm, volume_id=uuids.other_volume,
                       instance_uuid=uuids.other_instance, device_type='disk')
        binding['connection_info']['data'].update(
            device_path='/dev/mapper/disjoint', multipath_id='3' + '2' * 32)
        binding['connection_info'] = jsonutils.dumps(
            binding['connection_info'])
        bdm = objects.BlockDeviceMapping(self.context, **binding)
        bdm.create()
        request = dict(version=1, volume_id=uuids.other_volume,
                       binding=storage_contract.bdm_binding(bdm),
                       detach_attachment_id=binding['attachment_id'],
                       attachment_mode='attachment')
        backend = self.driver._get_volume_driver.return_value
        original = backend.disconnect_volume
        admitted = []

        def disconnect(*args, **kwargs):
            self.assertRaises(db_exception.NoEngineContextEstablished,
                              lambda: self.context.session)
            admitted.append(journal.begin(
                self.context.elevated(), uuids.new_token,
                instance_uuid=uuids.other_instance, project_id='project',
                kind='volume_detach', request=request,
                admitted_host='compute1', initial_owner=fixture.API_OWNER))
            return original(*args, **kwargs)

        self.driver._get_volume_driver.return_value.disconnect_volume = (
            disconnect)
        consumer = importlib.import_module('nova.compute.lun_source_cleanup')
        result = consumer.consume(
            self.manager, self.context, captured['id'],
            dict(host='compute1', node=None, generation=1))
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(1, len(admitted))
        self.assertEqual('open', admitted[0][0]['status'])
        self.assertEqual(['disconnect'], self.events)

    def test_other_host_admission_progresses_during_native_cleanup(self):
        from nova.db.main import lun_hotplug

        captured = self.protected_source()
        self._other_local()
        db.instance_update(self.context, uuids.other_instance,
                           {'host': 'compute2'})
        db.service_create(self.context, dict(
            host='compute2', binary='nova-compute', topic='compute'))
        backend = self.driver._get_volume_driver.return_value
        original = backend.disconnect_volume
        admitted = []

        def disconnect(*args, **kwargs):
            admitted.append(lun_hotplug.admit(
                self.context.elevated(), uuids.other_instance, 'project',
                core.VOLUME, 'attach', core.REQUEST, uuids.new_key,
                'compute2', 'volume_hotplug'))
            return original(*args, **kwargs)

        self.driver._get_volume_driver.return_value.disconnect_volume = (
            disconnect)
        consumer = importlib.import_module('nova.compute.lun_source_cleanup')
        result = consumer.consume(
            self.manager, self.context, captured['id'],
            dict(host='compute1', node=None, generation=1))
        self.assertEqual('succeeded', result['status'])
        self.assertEqual('pending', admitted[0][0]['status'])
        self.assertEqual(['disconnect'], self.events)

    def test_source_consumer_uses_sql_disabled_conductor_wire(self):
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import (
            ConductorWire)
        captured = self.protected_source()
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        module = importlib.import_module('nova.compute.lun_source_cleanup')
        result = module.consume(self.manager, self.context, captured['id'],
            dict(host='compute1', node=None, generation=1))
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['disconnect'], self.events)
        methods = {call[1] for call in wire.calls}
        self.assertTrue({'source_get', 'source_claim', 'source_dispatch',
                         'source_confirm', 'source_finish'}.issubset(methods))

    def test_deleted_row_direct_cleanup_keeps_retained_source_protection(self):
        self.protected_source()
        self.flags(device_mutation_enabled=False, group='compute')
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Instance).filter_by(
                uuid=core.UUID).update({'deleted': 1})
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=core.UUID).delete()
        from nova.virt.libvirt import driver as libvirt_driver
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        with mock.patch('nova.virt.libvirt.driver.os.rename') as effect:
            self.assertRaises(exception.DeviceMutationConflict,
                              driver.delete_instance_files, self.instance)
        effect.assert_not_called()


class SourcePublicationTest(core.LunExecutorFixture, test.TestCase):
    """File SQLite protocol coverage, not concurrent row-writer proof."""

    admit = SourceCleanupTest.admit
    execute = SourceCleanupTest.execute
    executor = SourceCleanupTest.executor
    operation = SourceCleanupTest.operation
    bdm = SourceCleanupTest.bdm
    protected_source = SourceCleanupTest.protected_source
    _prepare_source = SourceCleanupTest._prepare_source
    _handoff_source = SourceCleanupTest._handoff_source
    _other_local = SourceCleanupTest._other_local
    backend = False

    def setUp(self):
        if self.backend and not os.environ.get('NOVA_SOURCE_PUBLICATION_DB'):
            self.skipTest('requires disposable MySQL/PostgreSQL cell DB')
        super().setUp()
        if self.backend:
            connection = os.environ['NOVA_SOURCE_PUBLICATION_DB']
        else:
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            connection = 'sqlite:///' + directory.name + '/cell.sqlite'
        from oslo_db.sqlalchemy import enginefacade
        self.cell = enginefacade.transaction_context()
        self.cell.configure(**db._get_db_conf(
            db.CONF.database, connection=connection))
        engine = self.cell.writer.get_engine()
        self.addCleanup(engine.dispose)
        if self.backend:
            self.assertIn(engine.dialect.name, ('mysql', 'postgresql'))
            engine.update_execution_options(isolation_level=(
                'REPEATABLE READ' if engine.dialect.name == 'mysql' else
                'READ COMMITTED'))
            from sqlalchemy import inspect
            self.assertEqual([], inspect(engine).get_table_names(),
                             'qualification database must be empty')
        models.BASE.metadata.create_all(engine)
        self.addCleanup(models.BASE.metadata.drop_all, engine)
        self.context = self.independent()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(self.context, dict(
            uuid=core.UUID, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None,
            root_device_name='/dev/sda',
            system_metadata={'image_hw_machine_type': 'pc'}))
        self.instance = objects.Instance.get_by_uuid(
            self.context, core.UUID, expected_attrs=['system_metadata'])

    def independent(self):
        context = nova_context.get_admin_context()
        context.db_connection = self.cell
        return context

    def publication_overlap(self, ordinary):
        from nova.db.main import lun_hotplug
        from nova.db.main import lun_source_cleanup as source
        from nova.tests.unit.db.main import test_device_mutation as fixture

        self._other_local()
        unused, parent, owner, grant = self._prepare_source()
        self.events.clear()
        scanned = threading.Event()
        release = threading.Event()
        capture_started = threading.Event()
        original_scan = source.admission_barrier
        admission_context = self.independent()

        def scan(context, host, volumes, bindings=()):
            original_scan(context, host, volumes, bindings)
            if context is admission_context:
                scanned.set()
                if not release.wait(10):
                    raise AssertionError('admission was not released')

        def admit():
            if ordinary:
                return journal.begin(
                    admission_context, uuids.new_token,
                    instance_uuid=uuids.other_instance, project_id='project',
                    kind='volume_attach', request=fixture.REQUEST,
                    admitted_host='compute1', initial_owner=fixture.API_OWNER)
            return lun_hotplug.admit(
                admission_context, uuids.other_instance, 'project',
                fixture.REQUEST['volume_id'], 'attach', core.REQUEST,
                uuids.new_key, 'compute1', 'volume_hotplug')

        def publish_and_consume():
            from sqlalchemy import event

            thread = threading.get_ident()

            def writing(conn, cursor, statement, *unused):
                if (threading.get_ident() == thread and
                        statement.lstrip().upper().startswith('UPDATE')):
                    capture_started.set()

            context = self.independent()
            engine = self.cell.writer.get_engine()
            event.listen(engine, 'before_cursor_execute', writing)
            try:
                captured = source.capture(
                    context, uuids.snapshot, parent['id'],
                    parent['revision'], owner, grant)
            finally:
                event.remove(engine, 'before_cursor_execute', writing)
            self._handoff_source(context, captured, parent, grant)
            consumer = importlib.import_module(
                'nova.compute.lun_source_cleanup')
            try:
                return consumer.consume(
                    self.manager, context, captured['id'],
                    dict(host='compute1', node=None, generation=1))
            except exception.DeviceMutationConflict:
                return source.get(context, captured['id'])

        # A pauses at the exact I1 boundary: source scan is complete, but its
        # durable intention is not yet published. B attempts the FULL capture,
        # protected handoff, claim and dispatch path on an independent session.
        with mock.patch.object(source, 'admission_barrier', side_effect=scan):
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                admission = pool.submit(admit)
                self.assertTrue(scanned.wait(10))
                cleanup = pool.submit(publish_and_consume)
                try:
                    self.assertTrue(capture_started.wait(10))
                    try:
                        cleanup.result(timeout=0.2)
                    except concurrent.futures.TimeoutError:
                        pass
                    except exception.DeviceMutationConflict:
                        if self.backend:
                            raise
                finally:
                    release.set()
                admitted, replay = admission.result(timeout=10)
                try:
                    cleaned = cleanup.result(timeout=10)
                except exception.DeviceMutationConflict:
                    if self.backend:
                        raise
                    # SQLite may reject the read-view upgrade outright. This
                    # is NOT a reproduction of concurrent InnoDB row writers.
                    # Retry after rollback to test durable exclusion.
                    cleaned = publish_and_consume()

        self.assertFalse(replay)
        self.assertEqual('open' if ordinary else 'pending', admitted['status'])
        authorities = 1 + int(cleaned['owner_id'] is not None)
        self.assertEqual(1, authorities)
        self.assertEqual([], self.events)  # zero losing cleanup native effects
        self.assertEqual('captured', cleaned['status'])
        self.assertEqual({}, cleaned['phases'])
        self.assertIsNone(cleaned['owner_id'])
        with self.cell.reader.using(self.context):
            count = self.context.session.query(
                models.InstanceDeviceMutation if ordinary else
                models.VolumeHotplugOperation).filter_by(
                    instance_uuid=uuids.other_instance).count()
        self.assertEqual(1, count)
        self.assertEqual(None if ordinary else 'volume_hotplug',
                         objects.Instance.get_by_uuid(
                             self.context, uuids.other_instance).task_state)

    def test_snapshot_publication_waits_for_lun_admission(self):
        self.publication_overlap(False)

    def test_snapshot_publication_waits_for_ordinary_admission(self):
        self.publication_overlap(True)


class SourcePublicationBackendTest(SourcePublicationTest):
    """Set NOVA_SOURCE_PUBLICATION_DB to a dedicated empty disposable DB.

    Run both methods on MySQL/MariaDB REPEATABLE READ and PostgreSQL READ
    COMMITTED. The fixture creates/drops only its own isolated schema tables.
    Never use an existing deployment. No backend means SKIP, not pass.
    """

    backend = True

    def prior_read_view(self, ordinary):
        from nova.db.main import lun_hotplug
        from nova.db.main import lun_source_cleanup as source
        from nova.tests.unit.db.main import test_device_mutation as fixture

        self._other_local()
        stale = self.independent()

        def attempt():
            # InnoDB RR plain SELECT would retain this empty source view
            # even after B commits capture and claims cleanup authority.
            with self.cell.writer.using(stale):
                self.assertEqual(0, stale.session.query(
                    models.InstanceDeviceMutation).count())
                captured = self.protected_source()
                source.claim(self.independent(), captured['id'],
                             captured['revision'],
                             dict(host='compute1', node=None, generation=1),
                             'cleanup-executor')
                if ordinary:
                    journal.begin(
                        stale, uuids.new_token,
                        instance_uuid=uuids.other_instance,
                        project_id='project', kind='volume_attach',
                        request=fixture.REQUEST, admitted_host='compute1',
                        initial_owner=fixture.API_OWNER)
                else:
                    lun_hotplug.admit(
                        stale, uuids.other_instance, 'project',
                        uuids.other_volume, 'attach', core.REQUEST,
                        uuids.new_key, 'compute1', 'volume_hotplug')

        self.assertRaises(exception.DeviceMutationConflict if ordinary else
                          exception.LunHotplugConflict, attempt)
        self.assertEqual([], self.events)
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.other_instance).task_state)
        with self.cell.reader.using(self.context):
            for model in (models.InstanceDeviceMutation,
                          models.VolumeHotplugOperation):
                count = self.context.session.query(model).filter_by(
                    instance_uuid=uuids.other_instance).count()
                self.assertEqual(0, count)

    def test_prior_read_view_cannot_hide_source_from_lun(self):
        self.prior_read_view(False)

    def test_prior_read_view_cannot_hide_source_from_ordinary(self):
        self.prior_read_view(True)
