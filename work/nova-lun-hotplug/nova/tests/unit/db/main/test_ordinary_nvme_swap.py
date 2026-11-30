# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Actual conductor swap exclusion; fake DB is not RR/native qualification."""
import copy
import fixtures
from unittest import mock
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import context, exception, objects, test
from nova.compute import device_mutation
from nova.compute import ordinary_md_runtime
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.db.main import models
from nova.tests.unit.db.main.test_ordinary_nvme_legacy import LegacyDBTest
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
from nova.tests.unit.virt.libvirt.test_ordinary_nvme_swap import SwapContractTest


class SwapDBTest(test.TestCase):
    NUMBER_OF_CELLS = 2
    wire = LegacyDBTest.wire
    make_guard = LegacyDBTest.make_guard

    def setUp(self):
        super().setUp()
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1', binary='nova-compute', topic='compute',
                                            version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None))
        self.cell = bind_test_cell(self, uuids.instance)
        self.request = SwapContractTest.record(self)['request']
        self.request['source_cell_uuid'] = self.cell.uuid
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm,
            instance_uuid=uuids.instance, volume_id=uuids.old_volume,
            attachment_id=uuids.old_attachment, device_name='/dev/vdb',
            source_type='volume', destination_type='volume', device_type='disk',
            connection_info=jsonutils.dumps(dict(driver_volume_type='fibre_channel',
                data=dict(auth_password='SWAP-PRIVATE-CANARY')))))
        self.before = storage_contract.bdm_binding(objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.old_volume, uuids.instance))

    def publish(self, token=uuids.operation):
        return objects.InstanceDeviceMutation.ordinary_nvme_swap_publish(self.context,
            token, 'compute1', self.cell.uuid, uuids.executor, self.request, self.before)

    def output(self):
        return dict(version=1, completed=True, disposition='not_nvme',
                    old_protocol='fibre_channel', new_protocol='rbd', save_volume_id=None)

    def transition(self, record, output):
        return objects.InstanceDeviceMutation.ordinary_nvme_swap_transition(self.context,
            record['id'], 'compute1', self.cell.uuid, record['request']['consumer'],
            record['revision'], device_mutation.owner(record),
            record['phases']['legacy_nvme_swap']['grant'], self.before, output)

    def test_actual_conductor_publication_precedes_discovery_and_reader_keeps_unknown(self):
        self.wire()
        record = self.publish()
        self.assertNotIn('SWAP-PRIVATE-CANARY', jsonutils.dumps(record))
        self.assertNotIn('connection_info', jsonutils.dumps(record))
        self.assertEqual(uuids.old_attachment,
                         record['action_receipts']['ordinary_nvme_swap']['old_attachment_id'])
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([(4, 'swap')], [(v['version'], v['slot']) for v in reader.values])
        self.flags(device_mutation_enabled=False, group='compute')
        saved = self.transition(record, None)
        self.assertEqual('UNKNOWN', saved['phases']['legacy_nvme_swap']['state'])
        reader.refresh()
        self.assertEqual([record['id']], [v['operation_id'] for v in reader.values])
        self.assertRaises(exception.DeviceMutationConflict, self.publish, uuids.second_operation)
        self.assertRaises(exception.DeviceMutationConflict, self.transition, saved, self.output())

    def test_actual_not_nvme_confirmation_releases_without_changing_old_bdm(self):
        self.wire()
        record = self.publish()
        saved = self.transition(record, self.output())
        self.assertEqual('succeeded', saved['status'])
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([], reader.values)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.old_volume, uuids.instance)
        self.assertEqual(uuids.old_attachment, bdm.attachment_id)
        self.assertIn('SWAP-PRIVATE-CANARY', bdm.connection_info)

    def peer_share(self):
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededContractTest
        plan = CephNeededContractTest.plan(self)
        plan['instance_uuid'] = uuids.other_instance
        plan['mapping_before']['instance_uuid'] = uuids.other_instance
        db.instance_create(self.context, dict(uuid=uuids.other_instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        objects.InstanceMapping(self.context, instance_uuid=uuids.other_instance,
            project_id='project', cell_mapping=self.cell).create()
        objects.ShareMapping(self.context, **plan['mapping_before']).create()
        record = objects.InstanceDeviceMutation.startup_admit(self.context, uuids.other_startup,
            uuids.other_instance, 'project', 'compute1', uuids.other_executor, 'startup', True)
        return plan, record

    def test_swap_first_excludes_peer_share_preparation_from_current_reader(self):
        from nova.compute import share_reservations
        plan, peer = self.peer_share()
        self.wire()
        record = self.publish()
        reader = share_reservations.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [value['operation_id'] for value in reader.values])
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_prepare_shares, self.context,
            peer['id'], peer['revision'], device_mutation.owner(peer), [plan])
        self.flags(device_mutation_enabled=False, group='compute')
        self.transition(record, None)
        fresh = share_reservations.Reader(self.context, 'compute1'); fresh.refresh()
        self.assertRaises(exception.DeviceMutationConflict, fresh.require_unreserved, plan['mountpoint'])

    def test_peer_share_first_excludes_swap_publication_before_discovery(self):
        plan, peer = self.peer_share()
        self.wire()
        objects.InstanceDeviceMutation.startup_prepare_shares(self.context,
            peer['id'], peer['revision'], device_mutation.owner(peer), [plan])
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    admit_lun = LegacyDBTest.admit_lun

    def test_swap_first_excludes_first_lun_at_actual_admission(self):
        self.publish()
        self.assertRaises(exception.LunHotplugConflict, self.admit_lun)

    def test_first_lun_first_excludes_swap_publication(self):
        self.admit_lun()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_publication_locks_all_peer_journals_before_old_bdm(self):
        from sqlalchemy import event
        engine, sql = db.get_engine(context=self.context), []
        def capture(conn, cursor, statement, parameters, context_, executemany):
            sql.append(statement.lower())
        event.listen(engine, 'before_cursor_execute', capture)
        try:
            self.publish()
        finally:
            event.remove(engine, 'before_cursor_execute', capture)
        barrier = next(i for i, text in enumerate(sql) if text.startswith('update services'))
        own = next(i for i, text in enumerate(sql) if 'from instances' in text)
        peers = [i for i, text in enumerate(sql) if 'from instance_device_mutations' in text]
        bdm = next(i for i, text in enumerate(sql) if 'from block_device_mapping' in text)
        self.assertLess(barrier, own)
        self.assertLess(own, min(peers))
        self.assertLess(max(peers), bdm)

    def test_not_nvme_cannot_confirm_changed_old_attachment(self):
        record = self.publish()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.BlockDeviceMapping).filter_by(
                uuid=uuids.bdm).update(dict(attachment_id=uuids.replaced_attachment))
        self.assertRaises(exception.DeviceMutationConflict, self.transition, record, self.output())
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [v['operation_id'] for v in reader.values])

    def generic_secret_peer(self):
        from nova.tests.unit.db.main import test_device_mutation_v2
        db.instance_create(self.context, dict(uuid=uuids.swap_instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(
                dict(uuid=uuids.swap_bdm, instance_uuid=uuids.swap_instance))
        selected = self.request['consumer']
        selected.update(instance_uuid=uuids.swap_instance, bdm_uuid=uuids.swap_bdm,
                        new_volume_id=uuids.volume)
        self.before.update(instance_uuid=uuids.swap_instance, uuid=uuids.swap_bdm)
        self.request['footprint']['keys'] = sorted([
            ['all_host', '*'], ['md_parent', '/dev/md'],
            ['volume', uuids.old_volume], ['volume', uuids.volume]])
        peer = test_device_mutation_v2.DeviceMutationV2Test('runTest')
        peer.context = self.context
        return peer

    def test_generic_secret_first_blocks_swap_new_volume_before_discovery(self):
        peer = self.generic_secret_peer()
        peer.dispatched()
        self.wire()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_swap_first_blocks_generic_secret_until_exact_not_nvme_release(self):
        peer = self.generic_secret_peer()
        self.wire()
        record = self.publish()
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False), \
                mock.patch('nova.objects.base.NovaObject.indirection_api', None):
            self.assertRaises(exception.DeviceMutationConflict, peer.dispatched)
            pending = peer.get()
            self.assertEqual('NOT_SENT', pending['phases']['compute_volume_attach']['state'])
        self.transition(record, self.output())
        from nova.compute import device_mutation_repository as repository
        saved, grant = repository.dispatch(self.context, pending['id'],
            expected_revision=pending['revision'], owner=device_mutation.owner(pending),
            phase='compute_volume_attach', intent_hash=pending['phases']['compute_volume_attach']['hash'])
        self.assertEqual('DISPATCHED', saved['phases']['compute_volume_attach']['state'])

    def discovery(self, *, attachment=True, failure=None, protocol='rbd', request_project=False):
        from nova.compute import ordinary_md_runtime as runtime
        from nova.volume import cinder
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.old_volume, uuids.instance)
        guard = self.make_guard()
        request_context = (context.RequestContext(user_id='user', project_id='project',
            auth_token='REQUEST-PRIVATE-CANARY', is_admin=False).elevated()
            if request_project else guard.reader.context)
        api = cinder.API()
        self.wire()
        call = guard.swap(request_context, guard._driver, instance, bdm,
            dict(id=uuids.new_volume, size=1, multiattach=False),
            uuids.new_attachment if attachment else None, 0, False, api)
        effects = []
        ci = dict(driver_volume_type=protocol, data=dict(auth_password='DISCOVERY-PRIVATE'))
        connector = dict(host='compute1')
        def discover(*args):
            self.assertGreater(call.scope._workers, 1)
            self.assertEqual('DISPATCHED', call.record['phases']['legacy_nvme_swap']['state'])
            self.assertTrue(runtime.STATE.pending)
            self.assertNotIn('DISCOVERY-PRIVATE', jsonutils.dumps(call.record))
            self.assertTrue(args[0] is request_context)
            if attachment:
                self.assertEqual((uuids.new_attachment, connector, '/dev/vdb'), args[1:])
            else:
                self.assertEqual((uuids.new_volume, connector), args[1:])
            effects.append('discover')
            if failure == 'discover':
                raise TimeoutError('DISCOVERY-PRIVATE')
            return dict(connection_info=ci) if attachment else ci
        original = objects.InstanceDeviceMutation.ordinary_nvme_swap_transition
        def transition(*args):
            result = original(*args)
            if not db.DISABLE_DB_ACCESS:
                return result
            if args[-1] is not None:
                self.assertEqual(0, call.scope._workers)
                effects.append('confirm')
                if failure == 'confirm':
                    raise TimeoutError('DISCOVERY-PRIVATE')
            return result
        leaf = 'attachment_update_once' if attachment else 'initialize_connection_once'
        with mock.patch.object(api, leaf, side_effect=discover), \
                mock.patch.object(api, 'initialize_connection', side_effect=AssertionError('retrying API')), \
                mock.patch.object(api, 'attachment_update', side_effect=AssertionError('retrying API')), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_swap_transition', side_effect=transition):
            def run():
                with call:
                    old, new = call.discover(connector)
                    self.assertIs(ci, new)
                    self.assertEqual('fibre_channel', old['driver_volume_type'])
                    self.assertTrue(call.finished)
                    self.assertFalse(runtime.STATE.pending)
            if failure or protocol not in ('rbd', 'nfs'):
                error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
                self.assertNotIn('DISCOVERY-PRIVATE', str(error))
                self.assertTrue(runtime.STATE.pending)
                reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
                self.assertEqual(int(failure != 'confirm'), len(reader.values))
            else:
                run()
                self.assertEqual('succeeded', call.record['status'])
        return effects

    def test_owned_attachment_discovery_confirms_before_non_nvme_continuation(self):
        self.assertEqual(['discover', 'confirm'], self.discovery())

    def test_owned_legacy_discovery_never_repeats_initialization(self):
        self.assertEqual(['discover', 'confirm'], self.discovery(attachment=False))

    def test_cinder_discovery_retains_authorized_request_context_not_guard_admin(self):
        self.assertEqual(['discover', 'confirm'], self.discovery(request_project=True))

    def test_owned_discovery_loss_retains_potential_exclusion(self):
        self.assertEqual(['discover'], self.discovery(failure='discover'))

    def test_owned_not_nvme_confirmation_loss_retains_local_exclusion(self):
        self.assertEqual(['discover', 'confirm'], self.discovery(failure='confirm'))

    def test_unrecognized_discovery_protocol_is_not_positive_non_nvme(self):
        self.assertEqual(['discover'], self.discovery(protocol='foreign-sdk'))

    def swapped_output(self):
        selected = self.request['consumer']
        return dict(version=1, completed=True, disposition='swapped', old_protocol='fibre_channel',
            new_protocol='nvmeof', save_volume_id=selected['old_volume_id'] if
            self.request['arguments']['is_cinder_migration'] else selected['new_volume_id'])

    def save_swap(self, record, output=None):
        output = output or self.swapped_output()
        ci = dict(driver_volume_type='nvmeof', serial=output['save_volume_id'],
                  volume_id=output['save_volume_id'], data=dict(volume_id=output['save_volume_id'],
                  target_nqn='nqn.test:new', device_path='/dev/md/new-volume',
                  auth_password='BDM-PRIVATE-CANARY'))
        return objects.InstanceDeviceMutation.ordinary_nvme_swap_save(self.context,
            record['id'], 'compute1', self.cell.uuid, record['request']['consumer'],
            record['revision'], device_mutation.owner(record),
            record['phases']['legacy_nvme_swap']['grant'], self.before, output, ci)

    def test_frontend_reader_uses_current_bdm_and_confirmed_grant_over_serial_guess(self):
        self.wire()
        record = self.publish()
        output = dict(self.swapped_output(), version=3, nfs=None,
            frontend=dict(version=1, instance_uuid=uuids.instance, bdm_uuid=uuids.bdm,
                volume_id=uuids.new_volume, attachment_id=uuids.new_attachment,
                target='/dev/vdb', serial=uuids.old_volume))
        saved = self.save_swap(record, output)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
        binding = storage_contract.bdm_binding(bdm)
        reply = objects.InstanceDeviceMutation.ordinary_swap_frontend(self.context,
            'compute1', self.cell.uuid, 'project', binding)
        self.assertEqual(dict(version=1, host='compute1', cell_uuid=self.cell.uuid,
            instance_uuid=uuids.instance, reference=dict(operation_id=record['id'],
                grant=saved['phases']['legacy_nvme_swap']['grant'], frontend=output['frontend'])), reply)
        self.assertNotIn('BDM-PRIVATE-CANARY', jsonutils.dumps(reply))
        for key, value in (('uuid', uuids.foreign), ('attachment_id', uuids.foreign), ('device_name', '/dev/vdc')):
            wrong = dict(binding, **{key: value})
            self.assertRaises(exception.DeviceMutationConflict,
                objects.InstanceDeviceMutation.ordinary_swap_frontend, self.context,
                'compute1', self.cell.uuid, 'project', wrong)

    def _frontend_fixture(self):
        record = self.publish()
        output = dict(self.swapped_output(), version=3, nfs=None,
            frontend=dict(version=1, instance_uuid=uuids.instance, bdm_uuid=uuids.bdm,
                volume_id=uuids.new_volume, attachment_id=uuids.new_attachment,
                target='/dev/vdb', serial=uuids.old_volume))
        saved = self.save_swap(record, output)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
        binding = storage_contract.bdm_binding(bdm)
        return saved, binding

    def _insert_frontend_record(self, value):
        from nova.db.main import device_mutation as journal
        values = copy.deepcopy(value)
        for key in journal.JSON_FIELDS:
            if values[key] is not None:
                values[key] = jsonutils.dumps(values[key])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceDeviceMutation(**values))

    def test_frontend_history_paging_rejects_conflicting_serial_not_newest(self):
        from nova.compute import ordinary_nvme_swap as contract
        from nova.compute import device_mutation_contract as common
        from nova.db.main import ordinary_nvme_swap as store
        saved, binding = self._frontend_fixture()
        duplicate = copy.deepcopy(saved); duplicate['id'] = uuids.other_operation
        duplicate['phases'][contract.PHASE]['grant']['token_id'] = duplicate['id']
        receipt = duplicate['phase_results'][contract.PHASE]
        receipt['grant']['token_id'] = duplicate['id']
        receipt['output']['frontend']['serial'] = uuids.foreign_serial
        receipt['output_hash'] = common.digest(receipt['output'])
        contract.state(duplicate); self._insert_frontend_record(duplicate)
        self.wire()
        from nova.compute import ordinary_nvme_legacy as legacy
        captured = dict(operation_id=saved['id'], grant=saved['phases'][contract.PHASE]['grant'],
                        frontend=saved['phase_results'][contract.PHASE]['output']['frontend'])
        request = legacy.request('extend', uuids.instance, 'project', self.cell.uuid,
            binding['connection_info'], dict(requested_bytes=2**30, frontend=captured))
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_nvme_publish, self.context,
            uuids.extend_operation, 'compute1', self.cell.uuid, uuids.extend_executor,
            request, expected_binding=binding)
        with mock.patch.object(store, '_FRONTEND_PAGE', 1):
            self.assertRaises(exception.DeviceMutationConflict,
                objects.InstanceDeviceMutation.ordinary_swap_frontend, self.context,
                'compute1', self.cell.uuid, 'project', binding)

    def test_frontend_history_never_overrides_closed_unknown(self):
        from nova.compute import ordinary_nvme_swap as contract
        saved, binding = self._frontend_fixture()
        duplicate = copy.deepcopy(saved); duplicate['id'] = uuids.other_operation
        duplicate['phases'][contract.PHASE]['grant']['token_id'] = duplicate['id']
        duplicate['phases'][contract.PHASE]['state'] = 'UNKNOWN'
        duplicate['phase_results'] = {}
        contract.state(duplicate); self._insert_frontend_record(duplicate)
        self.wire()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            objects.InstanceDeviceMutation.ordinary_swap_frontend, self.context,
            'compute1', self.cell.uuid, 'project', binding)

    def test_frontend_history_does_not_guess_serial_from_v1_or_changed_attachment(self):
        self.save_swap(self.publish())
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
        binding = storage_contract.bdm_binding(bdm)
        self.wire()
        reply = objects.InstanceDeviceMutation.ordinary_swap_frontend(self.context,
            'compute1', self.cell.uuid, 'project', binding)
        self.assertIsNone(reply['reference'])
        bdm.attachment_id = uuids.foreign_attachment; bdm.save()
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_swap_frontend, self.context,
            'compute1', self.cell.uuid, 'project', binding)

    def test_extend_frontend_publication_rechecks_captured_private_bdm(self):
        from nova.compute import ordinary_nvme_legacy as legacy
        saved, binding = self._frontend_fixture()
        self.wire()
        ref = objects.InstanceDeviceMutation.ordinary_swap_frontend(self.context,
            'compute1', self.cell.uuid, 'project', binding)['reference']
        request = legacy.request('extend', uuids.instance, 'project', self.cell.uuid,
            binding['connection_info'], dict(requested_bytes=2**30))
        request['arguments']['frontend'] = ref
        def publish(expected):
            return objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context,
                uuids.extend_operation, 'compute1', self.cell.uuid, uuids.extend_executor,
                request, expected_binding=expected)
        wrong = copy.deepcopy(binding); wrong['connection_info']['data']['device_path'] = '/dev/md/foreign'
        self.assertRaises(exception.DeviceMutationConflict, publish, wrong)
        wrong = dict(binding, attachment_id=uuids.foreign_attachment)
        self.assertRaises(exception.DeviceMutationConflict, publish, wrong)
        original_keys = copy.deepcopy(request['footprint']['keys'])
        request['footprint']['keys'] = sorted([['all_host', '*'], ['md_parent', '/dev/md'], ['volume', uuids.new_volume]])
        if request['footprint']['keys'] == original_keys:
            request['footprint']['keys'].append(['nqn', 'nqn.test:foreign'])
            request['footprint']['keys'].sort()
        self.assertRaises(exception.DeviceMutationConflict, publish, binding)
        request['footprint']['keys'] = original_keys
        record = publish(binding)
        self.assertEqual(ref, record['phases']['legacy_nvme_extend']['intent']['request']['arguments']['frontend'])
        self.assertNotIn('BDM-PRIVATE-CANARY', jsonutils.dumps(record))
        self.assertEqual('DISPATCHED', record['phases']['legacy_nvme_extend']['state'])

    def test_actual_same_grant_bdm_write_and_confirmation_are_atomic(self):
        self.request['arguments']['resize_to'] = 3
        self.wire()
        record = self.publish()
        saved = self.save_swap(record)
        self.assertEqual('CONFIRMED', saved['phases']['legacy_nvme_swap']['state'])
        self.assertEqual('succeeded', saved['status'])
        self.assertNotIn('BDM-PRIVATE-CANARY', jsonutils.dumps(saved))
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.new_volume, uuids.instance)
        self.assertEqual(uuids.new_attachment, bdm.attachment_id)
        self.assertEqual(3, bdm.volume_size)
        self.assertIn('BDM-PRIVATE-CANARY', bdm.connection_info)
        self.assertRaises(exception.DeviceMutationConflict, self.save_swap, saved)

    def test_same_grant_bdm_write_cannot_swap_cinder_migration_save_identity(self):
        self.request['arguments']['is_cinder_migration'] = True
        record = self.publish()
        wrong = dict(self.swapped_output(), save_volume_id=uuids.new_volume)
        self.assertRaises(exception.DeviceMutationConflict, self.save_swap, record, wrong)
        saved = self.save_swap(record)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.old_volume, uuids.instance)
        self.assertEqual(uuids.new_attachment, bdm.attachment_id)
        self.assertEqual('succeeded', saved['status'])

    def nfs_save_fixture(self):
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='nvmeof',
            data=dict(device_path='/dev/nvme3n1', auth_password='NFS-SOURCE-PRIVATE')))
        bdm.save(); self.before = storage_contract.bdm_binding(bdm)
        record = self.publish()
        unused, output = SwapContractTest().nfs_output()
        ci = dict(driver_volume_type='nfs', serial=uuids.new_volume, volume_id=uuids.new_volume,
            data=dict(volume_id=uuids.new_volume, name='volume-new', export='server.example:/export',
                device_path='/mnt/nfs/volume-new', format='raw', auth_password='NFS-PRIVATE-CANARY'))
        return record, output, ci

    def nfs_save(self, record, output, ci):
        return objects.InstanceDeviceMutation.ordinary_nvme_swap_save(self.context,
            record['id'], 'compute1', self.cell.uuid, record['request']['consumer'],
            record['revision'], device_mutation.owner(record),
            record['phases']['legacy_nvme_swap']['grant'], self.before, output, ci)

    def test_nfs_atomic_save_refuses_truthful_reference_for_different_private_ci(self):
        record, output, ci = self.nfs_save_fixture()
        ci['data']['export'] = 'other.example:/export'
        self.wire()
        self.assertRaises(exception.DeviceMutationConflict, self.nfs_save, record, output, ci)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        self.assertEqual(self.before, storage_contract.bdm_binding(bdm))

    def test_nfs_atomic_save_keeps_public_reference_and_private_ci_separate(self):
        record, output, ci = self.nfs_save_fixture()
        self.wire()
        saved = self.nfs_save(record, output, ci)
        self.assertNotIn('NFS-PRIVATE-CANARY', jsonutils.dumps(saved))
        self.assertNotIn('NFS-SOURCE-PRIVATE', jsonutils.dumps(saved))
        self.assertEqual(output, saved['phase_results']['legacy_nvme_swap']['output'])
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
        self.assertEqual(ci, jsonutils.loads(bdm.connection_info))

    def test_nfs_restoration_reads_only_confirmed_current_new_reference(self):
        record, output, ci = self.nfs_save_fixture()
        self.wire()
        read = lambda: objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertNotIn('nfs_swaps', read())
        saved = self.nfs_save(record, output, ci)
        actual = read()
        self.assertEqual([output['nfs']['new']], actual.get('nfs_swaps'))
        self.assertNotIn('NFS-PRIVATE-CANARY', jsonutils.dumps(actual))
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
        bdm.attachment_id = uuids.replaced_attachment; bdm.save()
        self.assertNotIn('nfs_swaps', read())
        bdm.attachment_id = uuids.new_attachment; bdm.save()
        self.assertEqual([output['nfs']['new']], read().get('nfs_swaps'))
        bdm.destroy()
        self.assertNotIn('nfs_swaps', read())
        self.assertEqual('CONFIRMED', saved['phases']['legacy_nvme_swap']['state'])

    def test_nfs_restoration_rejects_two_eligible_receipts_not_latest_choice(self):
        from nova.compute import ordinary_nvme_swap as contract
        from nova.db.main import device_mutation as journal
        record, output, ci = self.nfs_save_fixture()
        saved = self.nfs_save(record, output, ci)
        duplicate = copy.deepcopy(saved)
        duplicate['id'] = uuids.duplicate_operation
        duplicate['phases'][contract.PHASE]['grant']['token_id'] = duplicate['id']
        duplicate['phase_results'][contract.PHASE]['grant']['token_id'] = duplicate['id']
        contract.state(duplicate)
        values = copy.deepcopy(duplicate)
        for key in journal.JSON_FIELDS:
            if values[key] is not None:
                values[key] = jsonutils.dumps(values[key])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceDeviceMutation(**values))
        self.wire()
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_mount_references, self.context, 'compute1')

    def test_bdm_update_rolls_back_if_final_receipt_cas_fails(self):
        from nova.db.main import device_mutation as journal
        record = self.publish()
        with mock.patch.object(journal, '_cas', side_effect=exception.DeviceMutationConflict):
            self.assertRaises(exception.DeviceMutationConflict, self.save_swap, record)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.old_volume, uuids.instance)
        self.assertEqual(uuids.old_attachment, bdm.attachment_id)
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [v['operation_id'] for v in reader.values])

    def test_same_ids_protocol_but_changed_ci_cannot_admit_stale_source(self):
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(
                dict(connection_info=jsonutils.dumps(dict(driver_volume_type='fibre_channel',
                    data=dict(target_wwn=['replacement-private-source'])))))
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_swap_reconciliation_baseexception_preserves_fixed_enter_consequence(self):
        self._reconciliation_abort(enter=True)

    def test_swap_reconciliation_baseexception_preserves_fixed_exit_consequence(self):
        self._reconciliation_abort(enter=False)

    def _reconciliation_abort(self, enter):
        from nova.compute import ordinary_md_runtime as runtime
        from nova.volume import cinder
        class Abort(BaseException):
            pass
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        guard = self.make_guard(); self.wire()
        call = guard.swap(self.context, guard._driver, instance, bdm,
            dict(id=uuids.new_volume, size=1), uuids.new_attachment, 0, False, cinder.API())
        original_register = runtime.STATE.register
        def register(*args):
            original_register(*args)
            if enter:
                raise RuntimeError('registration-return-loss')
        consequence = []
        with mock.patch.object(runtime.STATE, 'register', side_effect=register), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_swap_transition', side_effect=Abort):
            try:
                with call:
                    pass
            except BaseException as error:
                consequence.append(type(error))
        self.assertEqual([exception.OrdinaryNVMeConsumerIncomplete], consequence)
        self.assertTrue(runtime.STATE.pending)
        self.assertFalse(call._gate._exit_callbacks)

    def test_selected_nvme_discovery_installs_only_new_connect_role_until_owner_exit(self):
        from nova.compute import ordinary_md_runtime as runtime
        from nova.virt.libvirt import ordinary_nvme_guard
        from nova.volume import cinder
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.old_volume, uuids.instance)
        guard = self.make_guard(); api = cinder.API()
        self.wire()
        call = guard.swap(self.context, guard._driver, instance, bdm,
            dict(id=uuids.new_volume, size=1, multiattach=False), uuids.new_attachment, 0, False, api)
        ci = dict(driver_volume_type='nvmeof', data=dict(target_nqn='nqn.test:new'))
        observed = []
        def run():
            with call:
                old, new = call.discover(dict(host='compute1'))
                permit = ordinary_nvme_guard.owned(guard.native_host, instance, new, 'connect')
                observed.append(permit)
                if permit is not None:
                    refused = []
                    for selected, action in ((old, 'connect'), (new, 'disconnect'), (new, 'extend')):
                        try:
                            permit.check(guard.native_host, instance, selected, action)
                        except exception.DeviceMutationConflict:
                            refused.append(action)
                    observed.append(refused)
                # No guest switch/Cinder/save was performed: exit must retain.
        with mock.patch.object(api, 'attachment_update_once', return_value=dict(connection_info=ci)):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        self.assertEqual(2, len(observed))
        self.assertIsNotNone(observed[0])
        self.assertEqual(['connect', 'disconnect', 'extend'], observed[1])
        self.assertTrue(runtime.STATE.pending)
        self.assertFalse(hasattr(instance, '_ordinary_nvme_invocation'))

    def test_fixed_new_connect_step_calls_actual_driver_once_and_keeps_swap_pending(self):
        self._fixed_connect_step()

    def test_fixed_guest_switch_uses_actual_guest_and_retains_parent(self):
        self._fixed_connect_step(guest_mode='success')

    def test_fixed_guest_copy_loss_never_pivots_redefines_or_disconnects(self):
        self._fixed_connect_step(guest_mode='copy_loss')

    def test_guest_switch_compares_live_and_inactive_in_their_own_scopes(self):
        self._fixed_connect_step(guest_mode='distinct_scopes')

    def test_native_luks_swap_refuses_before_new_connection(self):
        self._fixed_connect_step(guest_mode='native_luks')

    def test_existing_guest_job_is_not_aborted_or_replaced(self):
        self._fixed_connect_step(guest_mode='existing_job')

    def test_pivot_loss_stops_before_define_and_keeps_exclusion(self):
        self._fixed_connect_step(guest_mode='pivot_loss')

    def test_define_loss_keeps_exclusion_without_retry_or_disconnect(self):
        self._fixed_connect_step(guest_mode='define_loss')

    def test_wrong_post_pivot_source_never_redefines(self):
        self._fixed_connect_step(guest_mode='wrong_source')

    def test_both_nvme_swap_retains_one_grant_through_cinder_and_atomic_bdm(self):
        self._fixed_connect_step(guest_mode='complete')

    def test_swap_cinder_complete_loss_has_no_delete_or_bdm_write(self):
        self._fixed_connect_step(guest_mode='complete', failure='cinder_complete')

    def test_swap_cinder_delete_loss_has_no_bdm_write_or_retry(self):
        self._fixed_connect_step(guest_mode='complete', failure='cinder_delete')

    def test_swap_committed_bdm_lost_reply_retains_local_exclusion_and_old_caller(self):
        self._fixed_connect_step(guest_mode='complete', failure='save_reply')

    def test_consumed_swap_roles_refuse_direct_lower_reentry(self):
        self._fixed_connect_step(guest_mode='complete', failure='role_reentry')

    def test_rbd_source_auth_is_replaced_by_indexed_block_mirror(self):
        self._fixed_connect_step(guest_mode='old_rbd')

    def test_complete_rbd_to_nvme_uses_owned_non_nvme_old_half(self):
        self._fixed_connect_step(guest_mode='complete', old_protocol='rbd')

    def test_complete_nvme_to_rbd_uses_owned_non_nvme_new_half(self):
        self._fixed_connect_step(guest_mode='complete', new_protocol='rbd')

    def test_swap_keeps_existing_nvram_without_undefine(self):
        self._fixed_connect_step(guest_mode='nvram')

    def test_swap_managed_save_presence_refuses_before_undefine(self):
        self._fixed_connect_step(guest_mode='managed_save')

    def test_swap_managed_save_observation_loss_refuses_before_undefine(self):
        self._fixed_connect_step(guest_mode='managed_save_loss')

    def test_swap_managed_save_malformed_false_is_not_zero_evidence(self):
        self._fixed_connect_step(guest_mode='managed_save_malformed')

    def test_swap_copy_keeps_persistent_autostart_without_undefine(self):
        self._fixed_connect_step(guest_mode='autostart')

    def test_actual_manager_swap_refreshes_current_scsi_metadata_keeps_guest_serial(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', frontend_serial=True,
            indexed_source=True, metadata_refresh=True)

    def test_actual_swap_refreshed_metadata_then_fresh_serialized_fc_detach(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', frontend_serial=True,
            metadata_refresh=True, next_metadata_detach=True)

    def test_actual_swap_nullable_serial_then_fresh_serialized_iscsi_detach(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='iscsi', metadata_refresh=True, next_metadata_detach=True)

    def test_actual_swap_captured_metadata_drift_prevents_guest_copy(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh=True,
            failure='metadata_before_copy')

    def test_actual_swap_captured_duplicate_metadata_prevents_guest_copy(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh=True,
            failure='metadata_duplicate')

    def test_actual_swap_refreshed_metadata_committed_reply_loss_retains_owner(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh=True, failure='save_reply')

    def test_actual_swap_refreshed_metadata_forged_ack_cannot_retire_owner(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh=True, failure='metadata_ack')

    def test_actual_migration_swap_current_metadata_same_id_is_noop(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh=True, migration=True)

    def test_actual_swap_metadata_duplicate_drive_occupancy_prevents_copy(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh=True,
            failure='metadata_occupancy')

    def test_actual_nfs_swap_metadata_v4_composes_owned_mount_receipt(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='nfs', metadata_refresh=True, frontend_serial=True,
            indexed_source=True)

    def test_actual_swap_metadata_drift_after_cinder_rejects_atomic_save(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh=True,
            failure='metadata_after_cinder')

    def test_actual_swap_metadata_distinct_peer_drive_address_is_preserved(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', metadata_refresh='peer')

    def test_actual_nfs_metadata_v4_restores_then_detaches_current_metadata(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='nfs', metadata_refresh=True, frontend_serial=True,
            indexed_source=True, next_nfs_detach='complete')

    def test_actual_manager_swap_owns_guest_cinder_and_atomic_bdm(self):
        self._fixed_connect_step(guest_mode='complete', manager=True)

    def test_actual_manager_swap_cinder_loss_never_enters_legacy_compensation(self):
        self._fixed_connect_step(guest_mode='complete', failure='cinder_delete', manager=True)

    def test_actual_manager_swap_atomic_save_lost_reply_retains_quarantine(self):
        self._fixed_connect_step(guest_mode='complete', failure='save_reply', manager=True)

    def test_actual_manager_rbd_to_nvme_retains_full_parent(self):
        self._fixed_connect_step(guest_mode='complete', old_protocol='rbd', manager=True)

    def test_actual_manager_nvme_to_rbd_retains_full_parent(self):
        self._fixed_connect_step(guest_mode='complete', new_protocol='rbd', manager=True)

    def test_actual_manager_non_nvme_uses_single_discovery_after_ack_and_gate_exit(self):
        self._manager_non_nvme()

    def test_actual_manager_non_nvme_normal_error_keeps_ordinary_compensation(self):
        self._manager_non_nvme(failure=True)

    def test_swap_holds_secret_md_mount_order_through_discovery_then_releases(self):
        import contextlib
        from nova.compute import lun_startup, ordinary_md_runtime, volume_secret_contract
        active, observations = [], []
        @contextlib.contextmanager
        def observed(name, original, *args, **kwargs):
            with original(*args, **kwargs):
                active.append(name)
                try:
                    yield
                finally:
                    self.assertEqual(name, active.pop())
        with contextlib.ExitStack() as patches:
            for module, name, label in ((volume_secret_contract, 'gate', 'secret'),
                                       (ordinary_md_runtime, 'gate', 'md'),
                                       (lun_startup, 'mount_gate', 'mount')):
                original = getattr(module, name)
                patches.enter_context(mock.patch.object(module, name,
                    side_effect=lambda *a, _name=label, _original=original, **kw: observed(_name, _original, *a, **kw)))
            self._manager_non_nvme(gate_stack=active, gate_observations=observations)
        self.assertEqual([], active)
        self.assertEqual([['secret', 'md', 'mount'], []], observations)

    def _manager_non_nvme(self, failure=False, gate_stack=None, gate_observations=None):
        from nova.compute import manager as compute_manager, ordinary_md_runtime as runtime
        from nova.volume import cinder
        self.flags(device_mutation_enabled=False, group='compute')
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        guard = self.make_guard(); native = guard._driver
        api = cinder.API()
        compute = object.__new__(compute_manager.ComputeManager)
        compute.driver, compute.volume_api, compute.host = native, api, 'compute1'
        calls, effects = [], []
        original = guard.swap
        def capture(*args, **kwargs):
            result = original(*args, **kwargs); calls.append(result); return result
        ci = dict(driver_volume_type='rbd', data=dict(name='pool/new'))
        def discovery(*args):
            if gate_stack is not None:
                gate_observations.append(list(gate_stack))
            effects.append('discovery')
            self.assertTrue(runtime.STATE.pending)
            return dict(connection_info=ci)
        def native_swap(context, old, new, selected, mountpoint, resize):
            if gate_stack is not None:
                gate_observations.append(list(gate_stack))
            effects.append('native')
            self.assertEqual(1, len(calls))
            self.assertTrue(calls[0].finished)
            self.assertFalse(calls[0]._gate._exit_callbacks)
            self.assertFalse(runtime.STATE.pending)
            self.assertIs(ci, new)
            self.assertEqual('fibre_channel', old['driver_volume_type'])
            self.assertIs(instance, selected)
            self.assertEqual('/dev/vdb', mountpoint)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                calls[0].legacy_connections, context, native, instance, calls[0].bdm,
                calls[0].connector, uuids.old_volume, calls[0].new_volume, 0, uuids.new_attachment, False)
            if failure:
                raise RuntimeError('ordinary-driver-failure')
        with mock.patch.object(guard, 'swap', side_effect=capture), \
                mock.patch.object(native, 'get_volume_connector', return_value=dict(host='compute1')), \
                mock.patch.object(api, 'get', side_effect=lambda context, volume: dict(id=volume, size=1)), \
                mock.patch.object(api, 'attachment_update_once', side_effect=discovery), \
                mock.patch.object(api, 'attachment_update', side_effect=AssertionError('second discovery')), \
                mock.patch.object(api, 'attachment_complete', side_effect=lambda *a: effects.append('complete')), \
                mock.patch.object(api, 'attachment_delete', side_effect=lambda *a: effects.append('delete')), \
                mock.patch.object(api, 'roll_detaching', side_effect=lambda *a: effects.append('roll')), \
                mock.patch.object(native, 'swap_volume', side_effect=native_swap), \
                mock.patch('nova.compute.manager.compute_utils.notify_about_volume_swap'):
            if failure:
                self.assertRaises(RuntimeError, compute._do_swap_volume, self.context,
                    uuids.old_volume, uuids.new_volume, instance, uuids.new_attachment)
            else:
                compute._do_swap_volume(self.context, uuids.old_volume, uuids.new_volume, instance, uuids.new_attachment)
        if failure:
            self.assertEqual(['discovery', 'native', 'roll', 'delete'], effects)
            bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, instance.uuid)
            self.assertEqual(uuids.old_attachment, bdm.attachment_id)
            return
        self.assertEqual(['discovery', 'native', 'complete', 'delete'], effects)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, instance.uuid)
        self.assertEqual(uuids.new_attachment, bdm.attachment_id)
        self.assertEqual('rbd', jsonutils.loads(bdm.connection_info)['driver_volume_type'])

    def test_actual_manager_old_style_swap_completes_once_and_saves_new_id(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, attachments=False)

    def test_actual_manager_cinder_migration_keeps_original_volume_identity(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, migration=True)

    def test_actual_manager_migration_completion_loss_never_saves_or_compensates(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, migration=True, failure='migration_loss')

    def test_actual_manager_migration_wrong_save_identity_keeps_old_bdm(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, migration=True, failure='migration_identity')

    def test_actual_manager_nvme_to_needed_nfs_mount_precedes_guest_and_ack(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True)

    def test_actual_needed_nfs_missing_prefix_is_derived_before_mount(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed='missing')

    def test_actual_needed_nfs_lost_mount_result_blocks_guest_cinder_and_reentry(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True, failure='nfs_needed_loss')

    def test_actual_needed_nfs_namespace_mismatch_refuses_before_mount(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True, failure='nfs_needed_namespace')

    def test_actual_needed_nfs_wrong_result_refuses_after_mount(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True, failure='nfs_needed_result')

    def test_actual_needed_nfs_directory_loss_stops_prefix_and_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed='missing', failure='nfs_needed_mkdir_loss')

    def test_actual_needed_nfs_unsupported_profile_stops_before_guest(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True, failure='nfs_needed_profile')

    def test_actual_needed_nfs_wrong_returned_plan_cannot_authorize_mount(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True, failure='nfs_needed_plan')

    def test_actual_needed_nfs_bad_ack_preserves_mount_exclusion(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True, failure='nfs_ack')

    def test_actual_needed_nfs_local_advance_loss_preserves_mount_exclusion(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_needed=True, failure='nfs_advance')

    def test_actual_saved_nfs_swap_restore_then_detach_consumes_original_reference(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach=True)

    def test_actual_restored_indexed_nfs_detach_completes_fixed_removal(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='complete', indexed_source=True)

    def test_restored_nfs_umount_lost_result_blocks_cinder_and_reentry(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='umount_loss', indexed_source=True)

    def test_restored_nfs_postremove_drift_blocks_cinder_and_reentry(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='post_drift', indexed_source=True)

    def test_restored_nfs_confirmed_lost_reply_keeps_original_reference(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='confirm_loss', indexed_source=True)

    def test_restored_nfs_local_advance_failure_keeps_pending_after_host_down(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='advance_loss', indexed_source=True)

    def test_restored_nfs_unknown_logical_peer_precedes_guest_and_unmount(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='stale_peer', indexed_source=True)

    def test_restored_nfs_guest_filesystem_precedes_guest_and_unmount(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='filesystem_peer', indexed_source=True)

    def test_restored_nfs_shared_user_retained_after_old_file_cleanup(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='shared', indexed_source=True)

    def test_restored_nfs_cinder_loss_keeps_pending_and_no_reentry(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='cinder_loss', indexed_source=True)

    def test_restored_nfs_wrong_confirmed_ack_cannot_retire_reference(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='bad_ack', indexed_source=True)

    def test_restored_nfs_attachment_drift_before_seal_prevents_guest(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='bdm_drift', indexed_source=True)

    def test_restored_nfs_graph_drift_after_seal_prevents_guest(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='graph_drift', indexed_source=True)

    def test_restored_nfs_duplicate_receipt_before_publication_refuses(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_nfs_detach='duplicate')

    def test_actual_indexed_file_swap_then_fresh_pvs_extend(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_pvs=True, indexed_source=True)

    def test_actual_indexed_block_swap_then_fresh_pvs_extend(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel', frontend_serial=True, next_pvs=True, indexed_source=True)

    def test_actual_indexed_iscsi_swap_then_fresh_pvs_extend(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='iscsi', frontend_serial=True, next_pvs=True, indexed_source=True)

    def test_actual_indexed_file_extension_drift_keeps_unknown(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_pvs='index_drift', indexed_source=True)

    def test_actual_indexed_block_extension_duplicate_target_precedes_effect(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel', frontend_serial=True, next_pvs='duplicate_target', indexed_source=True)

    def test_actual_swap_to_nfs_then_fresh_pvs_extend_preserves_serial(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', frontend_serial=True, next_pvs=True)

    def test_actual_swap_to_fc_then_fresh_pvs_extend_preserves_serial(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel', frontend_serial=True, next_pvs=True)

    def test_actual_swap_to_iscsi_then_fresh_pvs_extend_preserves_serial(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='iscsi', frontend_serial=True, next_pvs=True)

    def test_actual_rbd_next_extend_duplicate_target_refuses_before_effect(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='rbd', frontend_serial=True, next_pvs='duplicate_target')

    def test_actual_rbd_next_extend_post_effect_index_drift_keeps_unknown(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='rbd', frontend_serial=True, next_pvs='index_drift')

    def test_actual_rbd_next_extend_wrong_auth_refuses_before_effect(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='rbd', frontend_serial=True, next_pvs='bad_auth')

    def test_actual_rbd_next_extend_post_effect_auth_drift_keeps_unknown(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='rbd', frontend_serial=True, next_pvs='auth_drift')

    def test_actual_swap_to_rbd_then_fresh_pvs_extend_preserves_serial(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='rbd', frontend_serial=True, next_pvs=True)

    def test_actual_manager_nvme_to_mounted_nfs_advances_original_serial_reference(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs')

    def test_actual_manager_preserves_old_frontend_serial_after_new_bdm_save(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, frontend_serial=True)

    def test_actual_swap_present_old_serial_then_fresh_owned_extend(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, frontend_serial=True, next_extend=True)

    def test_next_extend_rejects_attachment_drift_after_frontend_capture(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, frontend_serial=True,
                                 next_extend='attachment_drift')

    def test_next_extend_rejects_changed_returned_frontend_intent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, frontend_serial=True,
                                 next_extend='returned_frontend')

    def test_actual_manager_last_nfs_user_removes_before_cinder_and_ack(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_last=True)

    def test_last_nfs_unsupported_profile_precedes_new_connect(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_last=True, failure='nfs_last_profile')

    def test_last_nfs_lost_remove_keeps_parent_and_forbids_cinder(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_last=True, failure='nfs_last_loss')

    def test_last_nfs_new_user_before_remove_keeps_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_last=True, failure='nfs_last_peer')

    def test_last_nfs_epoch_drift_before_remove_keeps_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_last=True, failure='nfs_last_epoch')

    def test_last_nfs_confirmed_local_advance_loss_keeps_exclusion(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_last=True, failure='nfs_last_advance')

    def test_last_nfs_post_remove_profile_drift_prevents_cinder(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_last=True, failure='nfs_last_post')

    def test_actual_manager_mounted_nfs_resize_binds_new_capacity(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True)

    def test_actual_mounted_nfs_lost_resize_reply_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, failure='nfs_resize_loss')

    def test_actual_mounted_nfs_inexact_resize_capacity_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, failure='nfs_resize_short')

    def test_actual_mounted_nfs_resize_identity_drift_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, failure='nfs_resize_identity')

    def test_actual_mounted_nfs_resize_policy_drift_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, failure='nfs_resize_policy')

    def test_actual_mounted_nfs_resize_shrink_refusal_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, failure='nfs_resize_shrink')

    def test_actual_mounted_nfs_wrong_live_pivot_before_resize_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, failure='nfs_resize_pivot')

    def test_actual_mounted_nfs_resize_markers_cannot_repeat(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, failure='nfs_resize_reentry')

    def test_actual_manager_new_qcow_nfs_resize_uses_real_qualified_graph(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, nfs_qcow=True)

    def test_actual_old_nfs_size_drift_has_no_new_role_resize_exemption(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_resize=True, failure='nfs_resize_old')

    def test_actual_new_qcow_nfs_inexact_resize_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', nfs_resize=True, nfs_qcow=True, failure='nfs_resize_short')

    def test_actual_mounted_nfs_local_advancement_loss_keeps_confirmed_quarantine(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', failure='nfs_advance')

    def test_actual_mounted_nfs_bad_saved_ack_cannot_publish_local_reference(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', failure='nfs_ack')

    def test_actual_nfs_policy_drift_after_define_prevents_old_disconnect(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', failure='nfs_after_define')

    def test_actual_nfs_private_registry_witness_drift_prevents_old_disconnect(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', failure='nfs_witness')

    def test_actual_nfs_policy_drift_during_cinder_prevents_bdm_confirmation(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='nfs', failure='nfs_after_cinder')

    def test_actual_manager_shared_mounted_nfs_to_nvme_releases_only_old_user(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs')

    def test_old_nfs_cinder_removal_does_not_reopen_historical_file(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', failure='nfs_old_removed')

    def test_old_nfs_other_guest_same_file_is_not_mountpoint_only_success(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', failure='nfs_peer_uses_old')

    def test_old_nfs_peer_disappearance_after_pivot_prevents_cinder(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', failure='nfs_peer_gone')

    def test_old_nfs_cannot_release_foreign_bdm_reference_for_same_guest_file(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', failure='nfs_foreign_ref')

    def test_actual_manager_old_nfs_qcow_backing_uses_real_qualified_graph(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='nfs', nfs_qcow=True)

    def test_actual_manager_fc_to_nvme_uses_owned_fixed_scsi_half(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='fibre_channel')

    def test_actual_manager_nvme_to_fc_uses_owned_fixed_scsi_half(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel')

    def test_actual_manager_encrypted_fc_raw_link_avoids_permissive_decorator(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', scsi_encrypted=True)

    def test_actual_manager_fc_external_crypto_reaches_fixed_open_and_bdm(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', scsi_encrypted=True, scsi_external=True)

    def test_actual_manager_fc_raw_link_loss_keeps_parent_before_guest(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel',
            scsi_encrypted=True, scsi_external=True, failure='raw_link')

    def test_actual_manager_fc_crypto_open_loss_keeps_parent_without_cleanup(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel',
            scsi_encrypted=True, scsi_external=True, failure='crypto_open')

    def test_actual_manager_fc_crypto_link_loss_keeps_parent_without_guest(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel',
            scsi_encrypted=True, scsi_external=True, failure='crypto_link')

    def test_actual_manager_iscsi_external_crypto_reaches_fixed_open_and_bdm(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='iscsi',
            scsi_encrypted=True, scsi_external=True)

    def test_actual_manager_scsi_plain_new_preserves_compiled_hash_path(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel',
            scsi_encrypted=True, scsi_external='plain')

    def test_actual_manager_scsi_graph_drift_after_publication_stops_before_crypto(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='fibre_channel',
            scsi_encrypted=True, scsi_external=True, failure='scsi_graph')

    def test_actual_manager_fc_identity_loss_stops_before_guest_or_cleanup(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            new_protocol='fibre_channel', failure='fc_identity')

    def test_actual_manager_fc_remove_loss_stops_before_cinder_or_bdm(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', failure='fc_remove')

    def test_actual_manager_iscsi_to_nvme_uses_owned_fixed_scsi_half(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, old_protocol='iscsi')

    def test_actual_manager_nvme_to_iscsi_uses_owned_fixed_scsi_half(self):
        self._fixed_connect_step(guest_mode='complete', manager=True, new_protocol='iscsi')

    def test_old_scsi_external_crypto_cannot_close_without_scsi_lineage(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', failure='scsi_crypto_unbound')

    def test_actual_manager_old_fc_crypto_closes_then_removes_exact_publication(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', old_scsi_crypto=True)

    def test_actual_manager_old_iscsi_crypto_closes_and_removes_publication(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='iscsi', old_scsi_crypto=True)

    def test_actual_manager_old_scsi_noop_raw_link_needs_no_fake_close(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', old_scsi_crypto='noop')

    def test_actual_manager_scsi_plain_old_closes_exact_mapping_without_header(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', old_scsi_crypto='plain')

    def test_actual_manager_old_scsi_close_loss_forbids_raw_and_cinder_cleanup(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', old_scsi_crypto=True, failure='old_crypto_close')

    def test_actual_manager_old_scsi_final_link_replacement_refuses_unlink(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', old_scsi_crypto=True, failure='old_link_replaced')

    def test_actual_manager_old_scsi_final_unlink_loss_retains_parent(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', old_scsi_crypto=True, failure='old_unlink')

    def test_actual_manager_old_scsi_consumed_publication_refuses_reentry(self):
        self._fixed_connect_step(guest_mode='complete', manager=True,
            old_protocol='fibre_channel', old_scsi_crypto=True, failure='role_reentry')

    def _swap_old_scsi_crypto_io(self, current, effects, ci, raw, noop=False, failure=None, plain=False):
        import os, stat, copy, json
        import nova.privsep
        from os_brick import utils as brick_utils
        from nova.privsep import ordinary_nvme_header as header, ordinary_nvme_crypto as crypto
        from nova.virt.libvirt import ordinary_secret, storage_adapters
        from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
        from nova.tests.unit.privsep.test_ordinary_nvme_crypto import TypedLegacyCryptoTest
        from nova.tests.unit.privsep.test_ordinary_crypt import OrdinaryCryptTest
        path = ci['data']['device_path']
        self.assertEqual(path, brick_utils._symlink_name_from_device_path(raw))
        ready = SelectedHeaderTest().scsi_ready()
        ready['mapping'] = storage_contract.connection_mapping(ci)
        ready['evidence']['protocol'] = ci['driver_volume_type']
        ready['evidence']['graph']['transport'] = ready['mapping']['paths'][0]
        ready['source']['path'], ready['source']['resolved'] = raw, '/dev/sdb'
        ready['source']['device']['number'] = [8, 16]
        ready['evidence']['graph']['number'] = [8, 16]
        ready['node']['path'] = '/sys/devices/host3/target3:0:2/3:0:2:1/block/sdb'
        name = 'crypt-' + os.path.basename(path)
        identifier = ('CRYPT-LUKS2-' + uuids.header.replace('-', '') + '-' + name)[:128]
        binding = dict(version=1, format='luks2', mapping=dict(name=name, uuid=identifier, number=[253, 0]),
            raw=dict(number=[8, 16], sysfs=ready['node']['path'], sectors=40 * 1024 * 1024 // 512),
            table=dict(version=1, uuid=identifier, number=[253, 0], event=1, readonly=False,
                segments=[dict(kind='crypt', start=0, sectors=49152, number=[8, 16], offset=32768,
                    cipher='aes-xts-plain64', key_size=512, iv_offset=0, options=['sector_size:4096'])]))
        if plain:
            binding['format'] = 'plain'
            binding['mapping']['uuid'] = binding['table']['uuid'] = ('CRYPT-PLAIN-' + name)[:128]
            binding['table']['segments'][0].update(offset=0, sectors=81920, options=[])
        device = dict(dev=1, ino=102, mode=stat.S_IFBLK | 0o600, number=[253, 0])
        link = dict(path=path, resolved='/dev/dm-0', source=dict(dev=1, ino=101,
            mode=stat.S_IFLNK | 0o777, target='/dev/mapper/' + name), device=device)
        if noop:
            link = dict(path=path, resolved='/dev/sdb', source=dict(dev=1, ino=101,
                mode=stat.S_IFLNK | 0o777, target='/dev/sdb'), device=ready['source']['device'])
        state = {'binding': None if noop else binding, 'link': link}
        profile = TypedLegacyCryptoTest().candidate()
        proof = dict(version=2, ready=ready, capacity=40 * 1024 * 1024,
            kind='recognized_header', signature='luks2', header=None, uuid=None, offsets=[0])
        def observed(pathname, **kw):
            if pathname == path:
                selected = copy.deepcopy(state['link'])
                if 'fc-remove' in effects:
                    if noop: selected['device'] = None
                    if failure == 'old_link_replaced': selected['source']['ino'] += 1
                return selected
            if pathname == raw: return copy.deepcopy(ready['source'])
            if pathname == '/dev/mapper/' + name and state['binding'] is not None:
                return dict(path=pathname, resolved='/dev/dm-0', device=device,
                    source=dict(dev=1, ino=102, mode=stat.S_IFBLK | 0o600, target=None))
            return dict(path=pathname, resolved=pathname, source=None, device=None)
        def process(argv, **kw):
            self.assertGreater(current().scope._workers, 1)
            if argv == ['/usr/sbin/cryptsetup', '--help']:
                return b'cryptsetup 2.7.0\n\tplain: aes-xts-plain64, Key: 512 bits, Password hashing: ripemd160\n'
            if 'luksDump' in argv: return json.dumps(OrdinaryCryptTest().metadata()).encode()
            if 'luksUUID' in argv: return (uuids.header + '\n').encode()
            self.assertEqual(['/usr/sbin/cryptsetup', 'remove' if plain else 'luksClose', name], argv)
            self.assertIn('define', effects)
            effects.append('crypto-close'); state['binding'] = None
            state['link'] = dict(link, resolved='/dev/mapper/' + name, device=None)
            if failure == 'old_crypto_close': raise RuntimeError('lost old crypto close')
            return dict(version=1, exit_code=0)
        original_unlink = os.unlink
        def unlink(selected, *a, **kw):
            if selected != path: return original_unlink(selected, *a, **kw)
            self.assertIn('fc-remove', effects)
            effects.append('final-link')
            state['link'] = dict(path=path, resolved=path, source=None, device=None)
            if failure == 'old_unlink': raise RuntimeError('lost final unlink')
        actual_profile = crypto.ordinary_crypt._profile
        for target, attribute, kwargs in (
                (nova.privsep.sys_admin_pctxt, 'client_mode', dict(new=False)),
                (crypto.ordinary_crypt, '_supported', {}),
                (crypto.ordinary_crypt, '_profile', dict(side_effect=lambda kind: actual_profile(kind) if kind == 'plain' else profile)),
                (crypto.ordinary_crypt, '_binary', dict(return_value=profile['binary'])),
                (header, '_ready_scsi', dict(return_value=ready)),
                (header, 'inspect_scsi', dict(side_effect=AssertionError('plain has no header')) if plain else dict(return_value=proof)),
                (crypto, '_path_state', dict(side_effect=observed)),
                (crypto, '_mapping', dict(side_effect=lambda *a: copy.deepcopy(state['binding']))),
                (crypto.process, 'run', dict(side_effect=process)),
                (os, 'unlink', dict(side_effect=unlink)),
                (ordinary_secret, 'fetch', dict(side_effect=AssertionError('old close needs no key'))),
                (storage_adapters.rootwrap, 'unlink_root', dict(side_effect=AssertionError('unqualified link cleanup')))):
            self.useFixture(fixtures.MockPatchObject(target, attribute, **kwargs))

    def _swap_scsi_io(self, current, effects, old_path, new_path, protocol, failure):
        import os
        from os_brick.initiator import linuxfc, linuxscsi
        from os_brick.initiator.connectors import iscsi
        from nova.privsep import libvirt as privileged
        from nova.virt.libvirt import storage_adapters
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='os_brick')
        self.flags(volume_use_multipath=False, group='libvirt')
        removed = []
        real_exists, real_path, real_glob = os.path.exists, os.path.realpath, linuxscsi.glob.glob
        def exists(path):
            if path in (old_path, '/dev/sdb', '/sys/block/sdb/device/delete'):
                return not removed
            if path in (new_path, '/dev/sdc'):
                return True
            return real_exists(path)
        def execute(*args, **kwargs):
            self.assertGreater(current().scope._workers, 1)
            self.assertEqual(1, kwargs['attempts']); self.assertTrue(kwargs['raise_timeout'])
            if args == ('multipathd', 'show', 'status'):
                return 'error receiving packet', ''
            if args[0] == 'dd':
                self.assertIn('if=' + new_path, args); return '', ''
            if args == ('blockdev', '--flushbufs', '/dev/sdb'):
                effects.append('fc-flush'); return '', ''
            if args == ('tee', '-a', '/sys/block/sdb/device/delete'):
                self.assertEqual('1', kwargs['process_input'])
                self.assertIn('define', effects)
                effects.append('fc-remove')
                if failure == 'fc_remove':
                    raise TimeoutError('lost-scsi-delete')
                removed.append('sdb'); return '', ''
            if args == ('iscsiadm', '--login'):
                effects.append('iscsi-connect'); return '', ''
            if args == ('iscsiadm', '-m', 'discoverydb', '-o', 'show', '-P', 1):
                return '', ''
            if args[:2] == ('iscsiadm', '-m'):
                self.assertIn('define', effects)
                self.assertEqual(('iscsiadm', '-m', 'node', '-T', 'iqn.2026-01.test:old',
                    '-p', '192.0.2.10:3260'), args[:7])
                self.assertIn(args[7:], (('--op', 'update', '-n', 'node.startup', '-v', 'manual'),
                    ('--logout',), ('--op', 'delete')))
                effects.append('iscsi-admin'); return '', ''
            self.fail('unexpected fixed SCSI command')
        self.useFixture(fixtures.MockPatchObject(os.path, 'exists', side_effect=exists))
        self.useFixture(fixtures.MockPatchObject(os.path, 'realpath', side_effect=lambda path, **kw:
            '/dev/sdb' if path == old_path else '/dev/sdc' if path == new_path else real_path(path, **kw)))
        self.useFixture(fixtures.MockPatchObject(linuxscsi.glob, 'glob', side_effect=lambda pattern, **kw:
            [] if pattern in ('/dev/disk/by-id/scsi-*', '/sys/block/sdb/holders/dm-*') else
            ['/sys/class/scsi_host/host1/device/session1/target1:0:0/1:0:0:1/block/sdb']
            if protocol == 'iscsi' and '/session1/' in pattern else real_glob(pattern, **kw)))
        self.useFixture(fixtures.MockPatchObject(storage_adapters.rootwrap, 'execute', side_effect=execute))
        self.useFixture(fixtures.MockPatchObject(linuxfc.LinuxFibreChannel, 'get_fc_hbas_info', return_value=[
            dict(port_name='1234', node_name='5678', host_device='host1',
                device_path='/sys/devices/pci0000:00/0000:00:01.0/host1/fc_host/host1')]))
        def wwn(path):
            self.assertEqual(new_path, path); effects.append('fc-connect')
            if failure == 'fc_identity':
                raise TimeoutError('lost-scsi-identity')
            return 'selected-scsi-wwid'
        self.useFixture(fixtures.MockPatchObject(linuxscsi.LinuxSCSI, 'get_scsi_wwn', side_effect=wwn))
        self.useFixture(fixtures.MockPatchObject(linuxscsi.LinuxSCSI, 'requires_flush', return_value=True))
        def bind(path, names):
            self.assertEqual(old_path, path); self.assertEqual(['sdb'], names)
            self.assertFalse(removed); return dict(version=1, names=names)
        self.useFixture(fixtures.MockPatchObject(privileged, 'inspect_connection_devices', side_effect=bind))
        self.useFixture(fixtures.MockPatchObject(privileged, 'connection_devices_absent',
            side_effect=lambda proof: removed == ['sdb']))
        if protocol == 'iscsi':
            original = storage_adapters.volume_driver
            self.scsi_volume_factory = original
            def factory(host, scope, ci):
                backend = original(host, scope, ci)
                connector = backend.connector
                def login(props):
                    connector._execute('iscsiadm', '--login')
                    return '1', True
                connector._connect_to_iscsi_portal = login
                scsi = connector._linuxscsi._helper
                scsi.get_hctl = lambda *a: ('1', '0', '0', '1')
                scsi.scan_iscsi = lambda *a: None
                scsi.device_name_by_hctl = lambda *a: 'sdc'
                scsi.get_sysfs_wwn = lambda *a: 'selected-scsi-wwid'
                return backend
            self.useFixture(fixtures.MockPatchObject(storage_adapters, 'volume_driver', side_effect=factory))
            self.useFixture(fixtures.MockPatchObject(iscsi.ISCSIConnector, '_get_iscsi_nodes',
                return_value=[('192.0.2.10:3260', 'iqn.2026-01.test:old')]))
            self.useFixture(fixtures.MockPatchObject(iscsi.ISCSIConnector, '_get_iscsi_sessions_full',
                return_value=[('tcp:', '1', '192.0.2.10:3260', '', 'iqn.2026-01.test:old')]))

    def _fixed_connect_step(self, guest_mode=None, failure=None, old_protocol=None, new_protocol='nvmeof', manager=False, attachments=True, migration=False, scsi_encrypted=False, scsi_external=False, old_scsi_crypto=False, nfs_qcow=False, nfs_resize=False, nfs_last=False, frontend_serial=False, next_extend=False, nfs_needed=False, next_pvs=False, next_nfs_detach=False, indexed_source=False, metadata_refresh=False, next_metadata_detach=False):
        import copy
        from os_brick.initiator import linuxscsi
        from os_brick.initiator.connectors import nvmeof
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.compute import ordinary_md_runtime as runtime, volume_secret_contract
        from nova.virt.libvirt.volume import nvme
        from nova.virt.libvirt import guest as libvirt_guest
        from nova.volume import cinder
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.old_volume, uuids.instance)
        target_dev = 'sdb' if metadata_refresh else 'vdb'
        if metadata_refresh:
            bdm.device_name, bdm.disk_bus, bdm.tag = '/dev/sdb', 'scsi', 'data'
            bdm.save()
        attachment = uuids.new_attachment if attachments else None
        if not attachments:
            bdm.attachment_id = None
            bdm.save()
        fc_old = '/dev/disk/by-path/pci-0000:00:01.0-fc-0x5006016843e00def-lun-1'
        fc_new = '/dev/disk/by-path/pci-0000:00:01.0-fc-0x5006016843e00abc-lun-1'
        if failure == 'scsi_crypto_unbound':
            from os_brick import utils as brick_utils
            fc_old = brick_utils._symlink_name_from_device_path(fc_old)
        if old_protocol == 'iscsi':
            fc_old = '/dev/sdb'
        if new_protocol == 'iscsi':
            fc_new = '/dev/sdc'
        old_scsi_raw = fc_old
        if old_scsi_crypto:
            from os_brick import utils as brick_utils
            fc_old = brick_utils._symlink_name_from_device_path(old_scsi_raw)
        if 'nfs' in (old_protocol, new_protocol):
            from nova.virt.libvirt.volume import nfs
            self.flags(nfs_mount_point_base='/mnt/test-nfs', group='libvirt')
            nfs_ci = dict(driver_volume_type='nfs', data=dict(export='192.0.2.55:/test-export',
                name='volume-old' if old_protocol == 'nfs' else 'volume-new', format='raw'))
            if nfs_needed:
                nfs_ci['data']['options'] = '-o rw,hard,vers=4.2,proto=tcp,sec=sys,port=2049,clientaddr=192.0.2.60,timeo=600,retrans=2'
            nfs_path = nfs.LibvirtNFSVolumeDriver(None)._get_device_path(nfs_ci)
            if nfs_qcow:
                import os
                from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsGraphFiles, NfsPinnedABI
                self.flags(nfs_mount_point_base=self.useFixture(fixtures.TempDir()).path, group='libvirt')
                parent = nfs.LibvirtNFSVolumeDriver(None)._get_mount_path(nfs_ci)
                os.mkdir(parent)
                files = NfsGraphFiles(parent, base='volume-old' if old_protocol == 'nfs' else 'volume-new')
                if old_protocol == 'nfs':
                    nfs_path = files.chain(encrypted=False)
                else:
                    files.image(files.base, encrypted=False)
                    nfs_path = os.path.join(parent, files.base)
                nfs_ci['data'].update(name=os.path.basename(nfs_path), format='qcow2')
                with open(os.path.join(parent, 'peer-file'), 'wb') as peer_file:
                    peer_file.write(b'ordinary raw peer')
                    peer_file.truncate(1024**2)
                nfs_abi = self.useFixture(NfsPinnedABI())
            nfs_ci['data']['device_path'] = nfs_path
        if guest_mode:
            old_ci = jsonutils.loads(bdm.connection_info)
            old_ci['data']['device_path'] = '/dev/old'
            if guest_mode == 'complete' and old_protocol != 'rbd':
                old_ci = dict(driver_volume_type='nvmeof', data=dict(
                    device_path='/dev/nvme3n1', target_nqn='nqn.test:old',
                    host_nqn='nqn.test:host', vol_uuid=uuids.old_namespace,
                    portals=[['192.0.2.70', '4420', 'tcp']], encrypted=False))
            elif guest_mode == 'old_rbd' or old_protocol == 'rbd':
                old_ci = dict(driver_volume_type='rbd', data=dict(name='pool/old',
                    hosts=['192.0.2.80'], ports=['6789'], auth_enabled=True,
                    auth_username='nova', secret_type='ceph', secret_uuid=uuids.rbd_secret))
            if old_protocol == 'fibre_channel':
                old_ci = dict(driver_volume_type='fibre_channel', data=dict(device_path=fc_old,
                    target_wwn='5006016843e00def', target_lun=1, encrypted=False))
            if old_protocol == 'iscsi':
                old_ci = dict(driver_volume_type='iscsi', data=dict(device_path=fc_old,
                    target_portal='192.0.2.10:3260', target_iqn='iqn.2026-01.test:old', target_lun=1, encrypted=False))
            if old_protocol == 'nfs':
                old_ci = copy.deepcopy(nfs_ci)
            if failure == 'scsi_crypto_unbound' or old_scsi_crypto:
                old_ci['data']['encrypted'] = True
            bdm.connection_info = jsonutils.dumps(old_ci)
            bdm.save()
            instance.flavor = objects.Flavor(memory_mb=512, vcpus=1,
                root_gb=1, ephemeral_gb=0, swap=0, extra_specs={})
        guard = self.make_guard(); native = guard._driver; api = cinder.API()
        native._volume_api, native.volume_drivers = api, {}
        native._host._supports_amd_sev = False
        native.disk_cachemodes = {}
        native._disk_cachemode = 'none'
        self.wire()
        call = guard.swap(self.context, native, instance, bdm,
            dict(id=uuids.new_volume, size=2 if nfs_resize else 1, multiattach=False), attachment, 2 if nfs_resize else 0, migration, api)
        ci = dict(driver_volume_type='nvmeof', data=dict(target_nqn='nqn.test:new',
            host_nqn='nqn.test:host', vol_uuid=uuids.namespace,
            portals=[['192.0.2.70', '4420', 'tcp']], encrypted=guest_mode in (None, 'native_luks')))
        if new_protocol == 'rbd':
            ci = dict(driver_volume_type='rbd', data=dict(name='pool/new',
                hosts=['192.0.2.81'], ports=['6789'], auth_enabled=True,
                auth_username='new-user', secret_type='ceph', secret_uuid=uuids.new_rbd_secret))
        if new_protocol == 'fibre_channel':
            ci = dict(driver_volume_type='fibre_channel', data=dict(target_wwn='5006016843e00abc',
                target_lun=1, encrypted=False))
        if new_protocol == 'iscsi':
            ci = dict(driver_volume_type='iscsi', data=dict(target_portal='192.0.2.10:3260',
                target_iqn='iqn.2026-01.test:new', target_lun=1, encrypted=False))
        import copy
        nfs_manager = None
        nfs_policy = ['rw,vers=4.2']
        nfs_created = [not nfs_needed]
        nfs_removed = [False]
        nfs_readonly_restoration = [False]
        if 'nfs' in (old_protocol, new_protocol):
            from types import SimpleNamespace
            import os
            from nova.virt.libvirt.volume import mount, nfs
            from nova.privsep import ordinary_nfs_graph as nfs_native
            if not nfs_qcow:
                self.flags(nfs_mount_point_base='/mnt/test-nfs', group='libvirt')
            if new_protocol == 'nfs':
                ci = copy.deepcopy(nfs_ci)
            nfs_backend = nfs.LibvirtNFSVolumeDriver(native._host)
            nfs_path = nfs_backend._get_device_path(nfs_ci)
            mounted = dict(mountpoint=os.path.dirname(nfs_path), fstype='nfs4', export=nfs_ci['data']['export'])
            graph = dict(version=1, source=nfs_path, encrypted=False, control=None,
                directory=dict(path=mounted['mountpoint'], resolved=mounted['mountpoint'], file=dict(dev=11, ino=40, mount_id=77)),
                mount=dict(id=77, parent=1, device=[0,11], root='/', **mounted),
                nodes=[dict(name=nfs_ci['data']['name'], format='raw', file=dict(dev=11, ino=42, mount_id=77),
                    physical_size=1024**3, container=None, header=None, dirty=None, backing=None)])
            if failure == 'nfs_resize_shrink':
                graph['nodes'][0]['physical_size'] = 3 * 1024 ** 3
            if nfs_qcow:
                nfs_abi.mounts[mounted['mountpoint']] = mounted
                graph = nfs_native._observe_swap(nfs_path, 'qcow2', mounted)['graph']
            nfs_native.validate(graph, nfs_path, 'qcow2' if nfs_qcow else 'raw', False, {})
            def nfs_observe(path, fmt, expected):
                if path == nfs_path and nfs_removed[0]:
                    raise AssertionError('historical old file reopened after settled release')
                if not nfs_readonly_restoration[0]:
                    self.assertGreater(call.scope._workers, 1)
                self.assertEqual(('qcow2' if nfs_qcow and path == nfs_path else 'raw', mounted), (fmt, expected))
                self.assertIn(path, (nfs_path, os.path.join(mounted['mountpoint'], 'peer-file')))
                if nfs_qcow:
                    return nfs_native._observe_swap(path, fmt, expected)
                observed_graph = copy.deepcopy(graph)
                if path != nfs_path:
                    observed_graph['source'] = path
                    observed_graph['nodes'][0]['name'] = 'peer-file'
                    observed_graph['nodes'][0]['file']['ino'] = 43
                return dict(version=1, graph=observed_graph, policy=dict(mount=copy.deepcopy(graph['mount']),
                    mount_options='rw', optional=[], super_options=nfs_policy[0]))
            if failure in ('nfs_advance', 'nfs_last_advance'):
                from nova.virt.libvirt.ordinary_nfs_swap import Mounted
                original_advance = Mounted.advance
                def advance(value, saved, output):
                    original_advance(value, saved, output)
                    raise RuntimeError('local-reference-advancement-loss')
                self.stub_out('nova.virt.libvirt.ordinary_nfs_swap.Mounted.advance', advance)
            nfs_manager = mount._HostMountStateManager()
            nfs_manager.state = mount._HostMountState(SimpleNamespace(list_guests=lambda only_running: []), 1,
                nfs_manager.pending_mounts, nfs_manager.owned_mounts)
            self.useFixture(fixtures.MockPatchObject(mount, 'get_manager', return_value=nfs_manager))
            self.useFixture(fixtures.MockPatchObject(mount, 'read_mount', side_effect=lambda path: mounted if path == mounted['mountpoint'] and nfs_created[0] and not (nfs_last and nfs_removed[0]) else None))
            self.useFixture(fixtures.MockPatchObject(nfs_native, 'observe_swap', side_effect=nfs_observe))
        if scsi_encrypted:
            ci['data']['encrypted'] = True
        effects = []
        if nfs_needed:
            from nova.compute import ceph_directory_contract as directories
            from nova.privsep import ordinary_nfs_create as creation
            nfs_policy[0] = 'rw,vers=4.2,hard,proto=tcp,timeo=600,retrans=2,sec=sys,clientaddr=192.0.2.60,addr=192.0.2.55'
            ctx = dict(version=1, directory=dict(boot_id=uuids.boot, namespace=dict(dev=7, ino=8),
                credentials=dict(uid=[0]*4, gid=[0]*4, groups=[0], umask=0o022, cap_effective='0000000000200000', no_new_privs=0)), network_namespace=dict(dev=9, ino=10))
            caller = dict(boot_id=uuids.boot, namespace=dict(dev=7, ino=8), network_namespace=dict(dev=9, ino=10))
            def identity(ino):
                return dict(device=[0, 3], ino=ino, mode=0o40755, uid=0, gid=0, mount_unique_id=2**32+3)
            recipe = dict(version=1, base=nfs_backend._get_mount_point_base(), path=mounted['mountpoint'], export=mounted['export'], context=ctx['directory'], missing=[],
                existing=[dict(path=path, identity=identity(i+1)) for i, path in enumerate(directories.paths(mounted['mountpoint']))])
            parent = dict(version=1, boot_id=uuids.boot, namespace=dict(dev=7, ino=8), mount_unique_id=2**32+3,
                mount=dict(version=1, id=1, parent=2, device=[0, 3], root='/', mountpoint='/', mount_options=['rw'], propagation=[], fstype='ext4'))
            plan = dict(version=1, context=ctx, parent=parent, recipe=recipe,
                policy=creation.policy(mounted['export'], nfs_backend._mount_options(nfs_ci)), filename=nfs_ci['data']['name'], format='raw')
            if nfs_needed == 'missing':
                recipe['missing'] = [node['path'] for node in recipe['existing'][-2:]]
                recipe['existing'] = recipe['existing'][:-2]
            creation.validate_plan(plan)
            mkdir_results = []
            if failure == 'nfs_needed_namespace':
                caller['network_namespace']['ino'] += 1
            def inspect_create(base, export, argv, filename, fmt, expected):
                self.assertGreater(call.scope._workers, 1)
                self.assertEqual((recipe['base'], mounted['export'], nfs_backend._mount_options(nfs_ci), nfs_ci['data']['name'], 'raw', ctx), (base, export, argv, filename, fmt, expected))
                self.assertEqual([], effects)
                if failure == 'nfs_needed_profile':
                    raise exception.DeviceMutationConflict()
                output = copy.deepcopy(plan)
                if failure == 'nfs_needed_plan':
                    output['filename'] = 'other-file'
                return output
            def mount_create(selected, confirmed):
                self.assertGreater(call.scope._workers, 1)
                self.assertEqual(plan, selected); self.assertEqual(mkdir_results, confirmed)
                directories.ready(recipe, confirmed)
                self.assertFalse(nfs_created[0]); self.assertTrue(runtime.STATE.pending)
                effects.append('nfs-mount'); nfs_created[0] = True
                if failure == 'nfs_needed_loss':
                    raise TimeoutError('private-mount-result-loss')
                result = dict(version=1, context=ctx, parent=parent, directory=dict(identity(40), device=[0, 11], mount_unique_id=2**32+77), observed=nfs_observe(nfs_path, 'raw', mounted))
                creation.validate_result(plan, result)
                if failure == 'nfs_needed_result':
                    result['directory']['mount_unique_id'] = parent['mount_unique_id']
                return copy.deepcopy(result)
            def mkdir_create(selected, index, confirmed):
                self.assertGreater(call.scope._workers, 1)
                self.assertEqual(plan, selected); self.assertEqual(mkdir_results, confirmed)
                directories.creation(recipe, index, confirmed)
                effects.append('nfs-mkdir')
                if failure == 'nfs_needed_mkdir_loss':
                    raise TimeoutError('private-mkdir-result-loss')
                output = dict(recipe_sha256=creation.common.digest(recipe), index=index, context=ctx['directory'], node=dict(path=recipe['missing'][index], identity=identity(index+50)))
                directories.result(recipe, index, output)
                mkdir_results.append(copy.deepcopy(output))
                return output
            self.stub_out('nova.privsep.ordinary_nfs_create.caller_namespace', lambda: copy.deepcopy(caller))
            self.stub_out('nova.privsep.ordinary_nfs_create.capture_context', lambda: copy.deepcopy(ctx))
            self.stub_out('nova.privsep.ordinary_nfs_create.inspect_create', inspect_create)
            self.stub_out('nova.privsep.ordinary_nfs_create.mount_owned', mount_create)
            self.stub_out('nova.privsep.ordinary_nfs_create.mkdir_owned', mkdir_create)
        if nfs_last:
            from nova.compute import ceph_directory_contract as directories
            from nova.privsep import ceph_mount_observation as epochs
            from nova.privsep import ordinary_nfs_mount as removal
            epoch = dict(boot_id=uuids.boot, namespace=dict(dev=1, ino=90))
            def inspect_remove(before):
                self.assertEqual([], effects)  # Before new connect and Guest copy.
                self.assertGreater(call.scope._workers, 1)
                if failure == 'nfs_last_profile':
                    raise exception.DeviceMutationConflict()
                identity = dict(device=[0, 1], ino=10, mode=0o40755, uid=0, gid=0,
                                mount_unique_id=2**32 + 1)
                return dict(version=1, epoch=copy.deepcopy(epoch),
                    parents=[dict(path=path, identity=copy.deepcopy(identity))
                        for path in directories.paths(os.path.dirname(mounted['mountpoint']))],
                    directory=dict(identity, device=[0, 11], ino=40, mount_unique_id=2**32 + 77),
                    parent=dict(version=1, **copy.deepcopy(epoch), mount_unique_id=2**32 + 1,
                        mount=dict(version=1, id=1, parent=2, device=[0, 1], root='/',
                            mountpoint='/', mount_options=['rw'], propagation=[], fstype='ext4')),
                    policy=copy.deepcopy(before['policy']))
            def umount(before, witness):
                self.assertEqual(['connect', 'copy', 'pivot', 'define'], effects)
                self.assertGreater(call.scope._workers, 1)
                self.assertTrue(runtime.STATE.pending)
                removal._validate(witness, before)
                self.assertEqual(epoch, witness['epoch'])
                effects.append('nfs-umount')
                nfs_removed[0] = True
                if failure == 'nfs_last_loss':
                    raise TimeoutError('lost-owned-nfs-remove')
                return dict(outcome='unmounted')
            def verify_removed(before, witness):
                self.assertTrue(nfs_removed[0])
                self.assertEqual(1, effects.count('nfs-umount'))
                removal._validate(witness, before)
                if failure == 'nfs_last_post':
                    raise exception.DeviceMutationConflict()
                return {'outcome': 'unmounted'}
            self.useFixture(fixtures.MockPatchObject(removal, 'verify_removed', side_effect=verify_removed, create=True))
            self.useFixture(fixtures.MockPatchObject(epochs, 'epoch', side_effect=lambda: copy.deepcopy(epoch)))
            self.useFixture(fixtures.MockPatchObject(removal, 'inspect_remove', side_effect=inspect_remove))
            self.useFixture(fixtures.MockPatchObject(removal, 'umount_owned', side_effect=umount))
        unbound_selections = []
        if failure == 'scsi_crypto_unbound':
            from nova.virt.libvirt import ordinary_nvme_crypto
            def unbound_selection(*args):
                unbound_selections.append(True)
                raise exception.DeviceMutationConflict()
            self.useFixture(fixtures.MockPatchObject(ordinary_nvme_crypto, '_selection', side_effect=unbound_selection))
        if 'iscsi' in (old_protocol, new_protocol):
            self._swap_scsi_io(lambda: call, effects, old_scsi_raw if old_scsi_crypto else fc_old, fc_new, 'iscsi', failure)
        if 'fibre_channel' in (old_protocol, new_protocol):
            self._swap_scsi_io(lambda: call, effects, old_scsi_raw if old_scsi_crypto else fc_old, fc_new, 'fibre_channel', failure)
        if old_scsi_crypto:
            self._swap_old_scsi_crypto_io(lambda: call, effects, old_ci, old_scsi_raw,
                noop=old_scsi_crypto == 'noop', failure=failure, plain=old_scsi_crypto == 'plain')
        if scsi_encrypted:
            import os, copy
            import stat as statmod
            import nova.privsep
            from os_brick import utils as brick_utils
            from nova.compute import storage_contract
            from nova.privsep import ordinary_nvme_header as header, ordinary_nvme_crypto as crypto
            from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
            raw = fc_new
            fc_new = brick_utils._symlink_name_from_device_path(raw)
            ready = SelectedHeaderTest().scsi_ready()
            ready['mapping'] = storage_contract.connection_mapping(ci)
            ready['evidence']['protocol'] = new_protocol
            ready['evidence']['graph']['transport'] = ready['mapping']['paths'][0]
            ready['source']['path'], ready['source']['resolved'] = raw, '/dev/sdc'
            ready['source']['device']['number'] = [8, 32]
            ready['evidence']['graph']['number'] = [8, 32]
            ready['node']['path'] = '/sys/devices/host3/target3:0:2/3:0:2:1/block/sdc'
            absent = dict(path=fc_new, resolved=fc_new, source=None, device=None)
            linked = dict(path=fc_new, resolved='/dev/sdc', device=ready['source']['device'],
                source=dict(dev=1, ino=99, mode=statmod.S_IFLNK | 0o777, target='/dev/sdc'))
            current_link = {'value': absent}
            def publish(target, link):
                self.assertGreater(call.scope._workers, 1)
                self.assertTrue(runtime.STATE.pending)
                if target == '/dev/sdc':
                    self.assertEqual(fc_new, link)
                    current_link['value'] = linked; effects.append('raw-link')
                    if failure == 'raw_link': raise RuntimeError('lost raw link')
                else:
                    self.assertTrue(scsi_external)
                    self.assertEqual(('/dev/mapper/' + mapping_name, fc_new), (target, link))
                    current_link['value'] = dict(path=fc_new, resolved='/dev/dm-0',
                        source=dict(dev=1, ino=101, mode=statmod.S_IFLNK | 0o777, target=target),
                        device=dict(dev=1, ino=102, mode=statmod.S_IFBLK | 0o600, number=[253, 0]))
                    effects.append('crypto-link')
                    if failure == 'crypto_link': raise RuntimeError('lost crypt link')
            self.useFixture(fixtures.MockPatchObject(nova.privsep.sys_admin_pctxt, 'client_mode', False))
            self.useFixture(fixtures.MockPatchObject(crypto.ordinary_crypt, '_supported'))
            ready_reads = []
            def current_ready(*args):
                ready_reads.append(True)
                observed = copy.deepcopy(ready)
                if failure == 'scsi_graph' and len(ready_reads) >= 4:
                    observed['evidence']['graph']['identifier'] = 'replacement-scsi-wwid'
                return observed
            self.useFixture(fixtures.MockPatchObject(header, '_ready_scsi', side_effect=current_ready))
            path_mock = self.useFixture(fixtures.MockPatchObject(crypto, '_path_state', side_effect=lambda *a, **kw: copy.deepcopy(current_link['value']))).mock
            self.useFixture(fixtures.MockPatchObject(os, 'symlink', side_effect=publish))
            if scsi_external:
                import json
                from nova.virt.libvirt import ordinary_secret
                from nova.tests.unit.privsep.test_ordinary_crypt import OrdinaryCryptTest
                from nova.tests.unit.privsep.test_ordinary_nvme_crypto import TypedLegacyCryptoTest
                profile = TypedLegacyCryptoTest().candidate()
                mapping_name = 'crypt-' + os.path.basename(fc_new)
                mapping_uuid = ('CRYPT-LUKS2-' + uuids.header.replace('-', '') + '-' + mapping_name)[:128]
                binding = dict(version=1, format='luks2', mapping=dict(name=mapping_name, uuid=mapping_uuid, number=[253, 0]),
                    raw=dict(number=[8, 32], sysfs=ready['node']['path'], sectors=40 * 1024 * 1024 // 512),
                    table=dict(version=1, uuid=mapping_uuid, number=[253, 0], event=1, readonly=False,
                        segments=[dict(kind='crypt', start=0, sectors=49152, number=[8, 32], offset=32768,
                            cipher='aes-xts-plain64', key_size=512, iv_offset=0, options=['sector_size:4096'])]))
                if scsi_external == 'plain':
                    binding['format'] = 'plain'
                    binding['mapping']['uuid'] = binding['table']['uuid'] = ('CRYPT-PLAIN-' + mapping_name)[:128]
                    binding['table']['segments'][0].update(offset=0, sectors=81920, options=[])
                current_mapping = {'value': None}
                proof = dict(version=2, ready=ready, capacity=40 * 1024 * 1024,
                    kind='recognized_header', signature='luks2', header=None, uuid=None, offsets=[0])
                def observed_path(path, **kw):
                    if path == fc_new: return copy.deepcopy(current_link['value'])
                    if path == raw: return copy.deepcopy(ready['source'])
                    if path == '/dev/mapper/' + mapping_name and current_mapping['value'] is not None:
                        return dict(path=path, resolved='/dev/dm-0', source=dict(dev=1, ino=102,
                            mode=statmod.S_IFBLK | 0o600, target=None), device=dict(dev=1, ino=102,
                            mode=statmod.S_IFBLK | 0o600, number=[253, 0]))
                    return dict(path=path, resolved=path, source=None, device=None)
                def process(argv, **kw):
                    self.assertGreater(call.scope._workers, 1)
                    if argv == ['/usr/sbin/cryptsetup', '--help']:
                        return b'cryptsetup 2.7.0\n\tplain: aes-xts-plain64, Key: 512 bits, Password hashing: ripemd160\n'
                    if 'luksDump' in argv: return json.dumps(OrdinaryCryptTest().metadata()).encode()
                    if 'luksUUID' in argv: return (uuids.header + '\n').encode()
                    self.assertIn('create' if scsi_external == 'plain' else 'luksOpen', argv)
                    self.assertEqual(b'616263', kw['value'])
                    current_mapping['value'] = binding; effects.append('crypto-open')
                    if failure == 'crypto_open': raise RuntimeError('lost crypt open')
                    return dict(version=1, exit_code=0)
                def unlink(path):
                    self.assertEqual(fc_new, path)
                    self.assertGreater(call.scope._workers, 1)
                    current_link['value'] = absent; effects.append('crypto-unlink')
                def key(*a, **kw):
                    self.assertEqual(1, call.scope._workers)
                    return '616263'
                path_mock.side_effect = observed_path
                actual_profile = crypto.ordinary_crypt._profile
                self.useFixture(fixtures.MockPatchObject(crypto.ordinary_crypt, '_profile',
                    side_effect=lambda kind: actual_profile(kind) if kind == 'plain' else profile))
                self.useFixture(fixtures.MockPatchObject(crypto.ordinary_crypt, '_binary', return_value=profile['binary']))
                self.useFixture(fixtures.MockPatchObject(header, 'inspect_scsi',
                    side_effect=AssertionError('plain has no header')) if scsi_external == 'plain' else
                    fixtures.MockPatchObject(header, 'inspect_scsi', return_value=proof))
                self.useFixture(fixtures.MockPatchObject(crypto, '_mapping', side_effect=lambda *a: copy.deepcopy(current_mapping['value'])))
                self.useFixture(fixtures.MockPatchObject(crypto.process, 'run', side_effect=process))
                self.useFixture(fixtures.MockPatchObject(os, 'unlink', side_effect=unlink))
                self.useFixture(fixtures.MockPatchObject(ordinary_secret, 'fetch', side_effect=key))
        if manager:
            from nova.compute import manager as compute_manager
            self.flags(device_mutation_enabled=False, group='compute')
            compute = object.__new__(compute_manager.ComputeManager)
            compute.driver, compute.volume_api, compute.host = native, api, 'compute1'
            original_swap = guard.swap
            def capture(*args, **kwargs):
                nonlocal call
                call = original_swap(*args, **kwargs)
                return call
            self.useFixture(fixtures.MockPatchObject(guard, 'swap', side_effect=capture))
            self.useFixture(fixtures.MockPatchObject(native, 'get_volume_connector', return_value=dict(host='compute1')))
            self.useFixture(fixtures.MockPatchObject(api, 'get', side_effect=lambda context, volume:
                dict(id=volume, size=2 if nfs_resize and volume == uuids.new_volume else 1, multiattach=False, migration_status='migrating'
                     if migration and volume == uuids.old_volume else None)))
            self.useFixture(fixtures.MockPatch('nova.compute.manager.compute_utils.notify_about_volume_swap'))
            for name in ('attachment_update', 'attachment_complete', 'attachment_delete',
                         'terminate_connection', 'migrate_volume_completion', 'roll_detaching'):
                self.useFixture(fixtures.MockPatchObject(api, name,
                    side_effect=AssertionError('unowned Cinder operation')))
        connector = object.__new__(nvmeof.NVMeOFConnector)
        connector._root_helper = 'fixed-test-helper'
        connector._execute = mock.Mock(side_effect=AssertionError('unexpected command'))
        if guest_mode == 'complete':
            def execute(*args, **kwargs):
                self.assertEqual(('blockdev', '--flushbufs', '/dev/nvme3n1'), args)
                self.assertEqual(1, kwargs['attempts'])
                self.assertGreater(call.scope._workers, 1)
                effects.append('flush-old'); return '', ''
            connector._execute = execute
        connector.check_multipath = lambda data: None
        connector._linuxscsi = object.__new__(linuxscsi.LinuxSCSI)
        connector._linuxscsi._execute = connector._execute
        connector._linuxscsi._root_helper = connector._root_helper
        connector._connect_target = lambda target: effects.append('connect') or '/dev/nvme4n2'
        connector.connect_volume = lambda *a, **kw: self.fail('unowned connector')
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector = native._host, connector
        native.volume_drivers['nvmeof'] = backend
        secret = mock.Mock()
        secret.UUIDString.return_value = uuids.secret
        secret.usageType.return_value = fakelibvirt.VIR_SECRET_USAGE_TYPE_VOLUME
        secret.usageID.return_value = uuids.new_volume
        secret.XMLDesc.return_value = volume_secret_contract.secret_xml(uuids.secret, uuids.new_volume)
        connection = mock.Mock()
        connection.secretLookupByUsage.return_value = secret
        connection.secretLookupByUUIDString.return_value = secret
        if guest_mode and guest_mode != 'native_luks':
            missing = fakelibvirt.libvirtError('no secret')
            missing.err = (fakelibvirt.VIR_ERR_NO_SECRET,)
            def absent_secret(*args):
                if new_protocol == 'rbd':
                    self.assertGreater(call.scope._workers, 1)
                raise missing
            connection.secretLookupByUsage.side_effect = absent_secret
        domain = mock.Mock()
        state = dict(copied=False, pivoted=False, autostart=True)
        def xml(*args, **kwargs):
            inactive = bool(kwargs.get('flags', args[0] if args else 0) & fakelibvirt.VIR_DOMAIN_XML_INACTIVE)
            source = ('/dev/nvme4n2' if state['pivoted'] else
                      '/dev/nvme3n1' if guest_mode == 'complete' else '/dev/old')
            if state['pivoted'] and guest_mode == 'wrong_source':
                source = '/dev/foreign'
            mirror = ('<mirror type="block" job="copy" ready="yes"><format type="raw"/><source dev="/dev/nvme4n2"/></mirror>'
                      if state['copied'] and not state['pivoted'] else '')
            if not state['pivoted'] and old_protocol in ('fibre_channel', 'iscsi'):
                source = fc_old
            if state['pivoted'] and new_protocol in ('fibre_channel', 'iscsi'):
                source = fc_new
            if mirror and new_protocol in ('fibre_channel', 'iscsi'):
                mirror = '<mirror type="block" job="copy" ready="yes"><format type="raw"/><source dev="' + fc_new + '"/></mirror>'
            source_xml = '<source dev="' + source + '"/>'
            disk_type = 'block'
            if guest_mode == 'old_rbd' or old_protocol == 'rbd':
                if not state['pivoted']:
                    disk_type = 'network'
                    source_xml = ('<auth username="nova"><secret type="ceph" uuid="' + uuids.rbd_secret +
                        '"/></auth><source protocol="rbd" name="pool/old"' +
                        ('' if inactive else ' index="3"') + '><host name="192.0.2.80" port="6789"/></source>')
                else:
                    source_xml = '<source dev="/dev/nvme4n2"' + ('' if inactive else ' index="7"') + '/>'
                if mirror:
                    mirror = '<mirror type="block" job="copy" ready="yes"><format type="raw"/><source dev="/dev/nvme4n2" index="7"/></mirror>'
            if new_protocol == 'rbd':
                new_auth = '<auth username="new-user"><secret type="ceph" uuid="' + (uuids.foreign_secret if state.get('pvs_bad_auth') else uuids.new_rbd_secret) + '"/></auth>'
                new_source = ('<source protocol="rbd" name="pool/new"' +
                    ('' if inactive and state['pivoted'] else ' index="7"') +
                    '><host name="192.0.2.81" port="6789"/>' + new_auth + '</source>')
                if state['pivoted']:
                    disk_type, source_xml = 'network', new_source
                if mirror:
                    mirror = '<mirror type="network" job="copy" ready="yes"><format type="raw"/>' + new_source + '</mirror>'
            if old_protocol == 'nfs' and not state['pivoted']:
                disk_type, source_xml = 'file', '<source file="' + nfs_path + '"/>'
            if new_protocol == 'nfs':
                if state['pivoted']:
                    disk_type, source_xml = 'file', '<source file="' + (nfs_path + '.foreign' if failure == 'nfs_resize_pivot' else nfs_path) + '"/>'
                if mirror:
                    fmt = 'qcow2' if nfs_qcow else 'raw'
                    mirror = '<mirror type="file" file="' + nfs_path + '" format="' + fmt + '" job="copy" ready="yes"><format type="' + fmt + '"/><source file="' + nfs_path + '"/></mirror>'
            if indexed_source:
                if not inactive:
                    source_xml = source_xml.replace('<source ', '<source index="' + ('7' if state['pivoted'] else '3') + '" ', 1)
                if mirror:
                    mirror = mirror.replace('<source ', '<source index="7" ', 1)
            old_backing = ''
            current_format = 'raw'
            if nfs_qcow and old_protocol == 'nfs' and not state['pivoted']:
                from lxml import etree
                from nova.compute import ordinary_nfs_graph
                current_format = 'qcow2'
                if not inactive:
                    volume = dict(crypto=None, connection_info=dict(data=dict(device_path=nfs_path, format='qcow2')))
                    old_backing = etree.tostring(ordinary_nfs_graph.backing(volume, graph), encoding='unicode')
            if nfs_qcow and new_protocol == 'nfs' and state['pivoted']:
                current_format = 'qcow2'
            runtime_id = (' id="7"' if guest_mode == 'distinct_scopes' and
                not (kwargs.get('flags', args[0] if args else 0) & fakelibvirt.VIR_DOMAIN_XML_INACTIVE) else '')
            firmware = '<os><type>hvm</type><nvram>/var/lib/nova/nvram.fd</nvram></os>' if guest_mode == 'nvram' else ''
            result = ('<domain type="kvm"' + runtime_id + '><name>guest</name><uuid>' + instance.uuid +
                '</uuid>' + firmware + '<devices><disk type="' + disk_type + '" device="disk"><driver name="qemu" type="%s"/>' % current_format +
                source_xml + old_backing + ('<serial>' + uuids.old_volume + '</serial>' if frontend_serial else '') +
                '<target dev="' + target_dev + '" bus="' + ('scsi' if metadata_refresh else 'virtio') + '"/>' +
                ('<address type="drive" controller="0" bus="0" target="0" unit="1"/>' if metadata_refresh else
                 '<address type="pci" domain="0x0000" bus="0x00" slot="0x05" function="0x0"/>') + mirror +
                '</disk>' + ('<controller type="scsi" index="0" model="virtio-scsi"><address type="pci" domain="0x0000" bus="0x00" slot="0x05" function="0x0"/></controller>' if metadata_refresh else '') + '</devices></domain>')
            if failure == 'metadata_occupancy' or metadata_refresh == 'peer':
                unit = '2' if metadata_refresh == 'peer' else '1'
                result = result.replace('</devices>', '<disk type="block" device="disk"><driver name="qemu" type="raw"/><source dev="/dev/peer"/><target dev="sdc" bus="scsi"/><address type="drive" controller="0" bus="0" target="0" unit="' + unit + '"/></disk></devices>')
            if state.get('detach_config' if inactive else 'detach_live'):
                from lxml import etree
                root = etree.fromstring(result.encode())
                for node in root.findall('./devices/disk'):
                    root.find('devices').remove(node)
                result = etree.tostring(root, encoding='unicode')
            if state.get('filesystem_peer'):
                result = result.replace('</devices>', '<filesystem type="mount" accessmode="passthrough"><source dir="' + mounted['mountpoint'] + '/shared"/><target dir="guest-share"/></filesystem></devices>')
            if state.get('pvs_index_drift'):
                result = result.replace('index="7"', 'index="8"')
            if state.get('pvs_duplicate'):
                from lxml import etree
                root = etree.fromstring(result.encode())
                duplicate = copy.deepcopy(root.find('./devices/disk'))
                if 'index' in duplicate.find('source').attrib:
                    duplicate.find('source').set('index', '9')
                duplicate.find('address').set('slot', '0x06')
                root.find('devices').append(duplicate)
                result = etree.tostring(root, encoding='unicode')
            return result
        if metadata_refresh:
            from lxml import etree
            from nova.virt.libvirt import config
            conf = config.LibvirtConfigGuestDisk()
            conf.parse_dom(etree.fromstring(xml().encode()).find('./devices/disk'))
            generated = native._build_disk_metadata(conf, {target_dev: bdm})
            self.assertEqual(uuids.old_volume, generated.serial)
            self.assertEqual('SCSIDeviceBus', generated.bus.obj_name())
            self.assertFalse(generated.bus.obj_attr_is_set('address'))
            metadata_instance = objects.Instance.get_by_uuid(self.context, instance.uuid)
            metadata_instance.device_metadata = objects.InstanceDeviceMetadata(devices=[generated])
            metadata_instance.save()
        if failure in ('metadata_before_copy', 'metadata_duplicate'):
            from nova.db.main import ordinary_nvme_swap as swap_publisher
            original_publish = swap_publisher.publish
            metadata_injected = []
            def changed_metadata(*args, **kwargs):
                record = original_publish(*args, **kwargs)
                self.assertEqual(2, record['action_receipts']['ordinary_nvme_swap']['version'])
                current_context = args[0]
                with db.get_context_manager(current_context).writer.using(current_context):
                    extra = current_context.session.query(models.InstanceExtra).filter_by(instance_uuid=instance.uuid).one()
                    value = jsonutils.loads(extra.device_metadata)
                    entries = value['nova_object.data']['devices']
                    if failure == 'metadata_duplicate':
                        entries.append(copy.deepcopy(entries[0]))
                    else:
                        entries[0]['nova_object.data']['tags'] = ['changed']
                    extra.device_metadata = jsonutils.dumps(value)
                metadata_injected.append('after-publication')
                return record
            self.stub_out('nova.db.main.ordinary_nvme_swap.publish', changed_metadata)
        if failure == 'metadata_after_cinder':
            from nova.db.main import ordinary_nvme_swap as swap_publisher
            original_atomic_save = swap_publisher.save
            def changed_before_atomic_save(*args, **kwargs):
                self.assertEqual(['fc-connect', 'copy', 'pivot', 'define', 'flush-old', 'cinder-complete', 'cinder-delete'], effects)
                current_context = args[0]
                with db.get_context_manager(current_context).writer.using(current_context):
                    extra = current_context.session.query(models.InstanceExtra).filter_by(instance_uuid=instance.uuid).one()
                    value = jsonutils.loads(extra.device_metadata)
                    value['nova_object.data']['devices'][0]['nova_object.data']['tags'] = ['changed']
                    extra.device_metadata = jsonutils.dumps(value)
                return original_atomic_save(*args, **kwargs)
            self.stub_out('nova.db.main.ordinary_nvme_swap.save', changed_before_atomic_save)
        domain.XMLDesc.side_effect = xml
        domain.UUIDString.return_value = instance.uuid
        domain.info.return_value = (1, 512, 512, 1, 0)
        domain.isPersistent.return_value = True
        domain.hasManagedSaveImage.return_value = int(guest_mode == 'managed_save')
        if guest_mode == 'managed_save_loss':
            domain.hasManagedSaveImage.side_effect = TimeoutError('lost-managed-save-read')
        elif guest_mode == 'managed_save_malformed':
            domain.hasManagedSaveImage.return_value = False
        def undefine(flags):
            state['autostart'] = False
            if guest_mode == 'nvram' and flags & 4:
                effects.append('nvram-delete')
            if guest_mode == 'managed_save' and flags & 1:
                effects.append('managed-save-delete')
            if guest_mode == 'nvram':
                self.assertEqual(8, flags)
            effects.append('undefine')
        domain.undefineFlags.side_effect = undefine
        def copy_disk(*args, **kwargs):
            self.assertEqual(6, kwargs['flags'])
            effects.append('copy')
            if guest_mode == 'copy_loss':
                raise RuntimeError('lost-copy-reply')
            state['copied'] = True
        domain.blockCopy.side_effect = copy_disk
        domain.blockJobInfo.side_effect = lambda *a, **kw: (
            dict(type=2, bandwidth=0, cur=4096, end=4096)
            if guest_mode == 'existing_job' or state['copied'] and not state['pivoted'] else {})
        def pivot(*args, **kwargs):
            effects.append('pivot'); state['pivoted'] = True
            if guest_mode == 'pivot_loss':
                raise RuntimeError('lost-pivot-reply')
        domain.blockJobAbort.side_effect = pivot
        if nfs_resize:
            def resize(target, size, flags=0):
                self.assertEqual('vdb', target)
                self.assertEqual(2 * 1024 ** 3, size)
                self.assertGreater(call.scope._workers, 1)
                effects.append('resize')
                if nfs_qcow:
                    import struct
                    with open(nfs_path, 'r+b') as stream:
                        stream.seek(24)
                        stream.write(struct.pack('>Q', size - 512 if failure == 'nfs_resize_short' else size))
                else:
                    graph['nodes'][0]['physical_size'] = size - 512 if failure == 'nfs_resize_short' else size
                if failure == 'nfs_resize_loss':
                    raise TimeoutError('lost-resize-reply')
                if failure == 'nfs_resize_identity':
                    graph['nodes'][0]['file']['ino'] += 1
                if failure == 'nfs_resize_policy':
                    nfs_policy[0] = 'ro,vers=4.2'
            domain.blockResize.side_effect = resize
        def define(value):
            if failure == 'nfs_resize_reentry':
                self.assertRaises(exception.DeviceMutationConflict, call._nfs.begin_resize)
                self.assertRaises(exception.DeviceMutationConflict, call._nfs.confirm_resize)
            if failure == 'nfs_last_epoch':
                epoch['namespace']['ino'] += 1
            if failure == 'nfs_after_define':
                nfs_policy[0] = 'ro,vers=4.2'
            if failure == 'nfs_witness':
                nfs_manager.state.mountpoints[graph['directory']['path']].nfs_swaps[('foreign',)] = dict(witness='changed')
            effects.append('define')
            if guest_mode == 'define_loss':
                raise RuntimeError('lost-define-reply')
            return domain
        connection.defineXML.side_effect = define
        guest = libvirt_guest.Guest(domain)
        if old_protocol == 'nfs':
            peer_path = nfs_path if failure == 'nfs_peer_uses_old' else os.path.join(mounted['mountpoint'], 'peer-file')
            peer_xml = ('<domain><uuid>' + uuids.peer_instance + '</uuid><devices><disk type="file" device="disk">'
                '<driver name="qemu" type="raw"/><source file="' + peer_path + '"/><target dev="vdc" bus="virtio"/>'
                '<backingStore/></disk></devices></domain>')
            peer = SimpleNamespace(uuid=uuids.peer_instance, get_xml_desc=lambda **kw: peer_xml)
            self.useFixture(fixtures.MockPatchObject(native._host, 'list_guests', side_effect=lambda **kw:
                [guest] if (nfs_last and not (failure == 'nfs_last_peer' and state['pivoted'])) or failure == 'nfs_peer_gone' and state['pivoted'] else [guest, peer]))
            point = nfs_manager.state.mountpoints[mounted['mountpoint']]
            point.identity = mounted
            for inst, path, target in ([(instance.uuid, nfs_path, 'vdb')] if nfs_last else [(instance.uuid, nfs_path, 'vdb'), (uuids.peer_instance, peer_path, 'vdc')]):
                point.observe_disk(inst, SimpleNamespace(source_path=path, target_dev=target, serial=None,
                    target_bus='virtio', source_device='disk', driver_format='qcow2' if nfs_qcow and path == nfs_path else 'raw'))
        if failure == 'nfs_foreign_ref':
            ref = dict(version=1, kind='ordinary_nfs_swap', host='compute1', instance_uuid=instance.uuid,
                bdm_uuid=uuids.foreign_bdm, volume_id=uuids.old_volume, attachment_id=uuids.old_attachment,
                target='/dev/vdb', serial=None, source=nfs_path, export=mounted['export'], format='raw')
            point.add_reference(ref)
        reached = []
        def run():
            if manager:
                compute._do_swap_volume(self.context, uuids.old_volume, uuids.new_volume,
                                        instance, attachment)
                reached.extend(['connected', 'switched', 'completed'])
                return
            with call:
                call.discover(dict(host='compute1'))
                call.connect_new()
                reached.append('connected')
                if guest_mode:
                    call.switch_guest()
                    reached.append('switched')
                    if guest_mode == 'complete':
                        if failure == 'role_reentry':
                            self.assertRaises(exception.DeviceMutationConflict, call.native._connect_volume,
                                self.context, call.new, instance, encryption=call.new_encryption)
                        call.disconnect_old()
                        if failure == 'role_reentry':
                            self.assertRaises(exception.DeviceMutationConflict, call.native._disconnect_volume,
                                self.context, call.old, instance, encryption=call.old_encryption)
                        call.complete()
                        reached.append('completed')
                    return
                try:
                    call.connect_new()
                except exception.OrdinaryNVMeConsumerIncomplete:
                    reached.append('repeat-refused')
        def cinder_complete(context, attachment):
            self.assertIs(call.context, context)
            self.assertEqual(uuids.new_attachment, attachment)
            self.assertGreater(call.scope._workers, 1)
            self.assertTrue(runtime.STATE.pending)
            if old_scsi_crypto and failure == 'role_reentry':
                before_effects = list(effects)
                adapter = call._scsi_backends['disconnect'].connector._mutation_scope
                self.assertRaises(exception.DeviceMutationConflict, adapter.unlink_ordinary_scsi_publication, fc_old)
                self.assertEqual(before_effects, effects)
            if nfs_last:
                before_effects = list(effects)
                self.assertRaises(exception.DeviceMutationConflict, call._nfs.retain_old)
                self.assertEqual(before_effects, effects)
            effects.append('cinder-complete')
            if failure == 'cinder_complete':
                raise TimeoutError('lost-complete-reply')
        def cinder_delete(context, attachment):
            self.assertIs(call.context, context)
            self.assertEqual(uuids.old_attachment, attachment)
            effects.append('cinder-delete')
            if failure == 'nfs_old_removed':
                nfs_removed[0] = True
            if failure == 'nfs_after_cinder':
                nfs_policy[0] = 'ro,vers=4.2'
            if failure == 'cinder_delete':
                raise TimeoutError('lost-delete-reply')
        def cinder_terminate(context, volume, selected_connector):
            self.assertIs(call.context, context)
            self.assertEqual(uuids.old_volume, volume)
            self.assertEqual(dict(host='compute1'), selected_connector)
            self.assertGreater(call.scope._workers, 1)
            effects.append('cinder-terminate')
        def cinder_migrate(context, old, new, error):
            self.assertIs(call.context, context)
            self.assertEqual((uuids.old_volume, uuids.new_volume, False), (old, new, error))
            self.assertGreater(call.scope._workers, 1)
            effects.append('cinder-migrate')
            if failure == 'migration_loss':
                raise TimeoutError('lost-migration-completion')
            return dict(save_volume_id=uuids.new_volume if failure == 'migration_identity' or not migration else uuids.old_volume)
        original_save = objects.InstanceDeviceMutation.ordinary_nvme_swap_save
        def save(*args):
            if not db.DISABLE_DB_ACCESS:
                return original_save(*args)
            self.assertEqual(0, call.scope._workers)
            saved = original_save(*args)
            if failure == 'nfs_ack':
                saved = copy.deepcopy(saved)
                saved['phase_results']['legacy_nvme_swap']['grant']['id'] = uuids.foreign_grant
            if failure == 'metadata_ack':
                from nova.compute import device_mutation_contract as common
                saved = copy.deepcopy(saved)
                result = saved['phase_results']['legacy_nvme_swap']
                result['output']['metadata_refresh']['after_hash'] = 'f' * 64
                result['output_hash'] = common.digest(result['output'])
            if failure == 'save_reply':
                raise TimeoutError('lost-save-reply')
            return saved
        original_stat = nvmeof.os.stat
        def stat(path, *args, **kwargs):
            if path == '/dev/nvme3n1':
                from types import SimpleNamespace
                return SimpleNamespace(st_mode=0o60660, st_rdev=1234)
            return original_stat(path, *args, **kwargs)
        with mock.patch.object(api, 'initialize_connection_once', return_value=ci), \
                mock.patch.object(api, 'terminate_connection_once', side_effect=cinder_terminate), \
                mock.patch.object(api, 'migrate_volume_completion_once', side_effect=cinder_migrate), \
                mock.patch.object(api, 'attachment_update_once', return_value=dict(connection_info=ci)), \
                mock.patch.object(api, 'attachment_complete_once', side_effect=cinder_complete), \
                mock.patch.object(api, 'attachment_delete_once', side_effect=cinder_delete), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_swap_save', side_effect=save), \
                mock.patch.object(api, 'get_volume_encryption_metadata',
                    side_effect=lambda context, volume: dict(provider='plain' if scsi_external == 'plain' else 'luks2', control_location='front-end',
                        cipher='aes-xts-plain64', key_size=512, encryption_key_id=uuids.key)
                    if scsi_external and volume == uuids.new_volume else dict(provider='plain' if old_scsi_crypto == 'plain' else 'luks2', control_location='front-end')
                    if (failure == 'scsi_crypto_unbound' or old_scsi_crypto and old_scsi_crypto != 'noop') and volume == uuids.old_volume else
                    dict(provider='luks', control_location='front-end') if guest_mode == 'native_luks' else {}), \
                mock.patch.object(native._host, 'get_connection', return_value=connection), \
                mock.patch.object(native._host, 'get_guest', return_value=guest), \
                mock.patch.object(nvmeof.os, 'stat', side_effect=stat), \
                mock.patch.object(nvmeof.Target, 'set_portals_controllers'), \
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root', side_effect=
                    AssertionError('permissive encrypted decorator') if scsi_encrypted else lambda *a, **kw: effects.append('link')):
            if guest_mode == 'complete':
                try:
                    run()
                except exception.OrdinaryNVMeConsumerIncomplete:
                    reached.append('incomplete')
            else:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        if metadata_refresh and failure in ('metadata_before_copy', 'metadata_duplicate', 'metadata_occupancy', 'metadata_after_cinder', 'save_reply', 'metadata_ack'):
            self.assertEqual(['incomplete'], reached)
            early = failure in ('metadata_before_copy', 'metadata_duplicate', 'metadata_occupancy')
            self.assertEqual(['fc-connect'] if early else
                ['fc-connect', 'copy', 'pivot', 'define', 'flush-old', 'cinder-complete', 'cinder-delete'], effects)
            if early:
                if failure != 'metadata_occupancy':
                    self.assertEqual(['after-publication'], metadata_injected)
                self.assertFalse(call._complete_started)
            current_id = uuids.new_volume if failure in ('save_reply', 'metadata_ack') else uuids.old_volume
            current_bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, current_id, instance.uuid)
            self.assertEqual(uuids.bdm, current_bdm.uuid)
            metadata_instance = objects.Instance.get_by_uuid(self.context, instance.uuid, expected_attrs=['device_metadata'])
            self.assertEqual(current_id, metadata_instance.device_metadata.devices[0].serial)
            if failure == 'metadata_after_cinder':
                self.assertEqual(['changed'], metadata_instance.device_metadata.devices[0].tags)
                retained = objects.InstanceDeviceMutation.get(self.context, call.record['id'],
                    instance_uuid=instance.uuid, project_id=instance.project_id)
                self.assertEqual('UNKNOWN', retained['phases']['legacy_nvme_swap']['state'])
                self.assertFalse(retained['phase_results'])
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_host_available, 'compute1')
            previous = list(effects)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.complete)
            self.assertEqual(previous, effects)
            return
        if failure and failure.startswith('nfs_needed_'):
            self.assertEqual(['incomplete'], reached)
            expected = [] if failure in ('nfs_needed_namespace', 'nfs_needed_profile', 'nfs_needed_plan') else ['nfs-mkdir'] if failure == 'nfs_needed_mkdir_loss' else ['nfs-mount']
            self.assertEqual(expected, effects)
            self.assertEqual('UNKNOWN', call.record['phases']['legacy_nvme_swap']['state'])
            reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
            self.assertTrue(reader.values)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_mount_available, 'compute1')
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, instance.uuid)
            self.assertEqual(uuids.old_attachment, current.attachment_id)
            self.assertFalse(nfs_manager.owned_mounts)
            before_effects = list(effects)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.connect_new)
            self.assertEqual(before_effects, effects)
            self.assertEqual(0, nfs_manager.use_count)
        elif failure and failure.startswith('nfs_last_'):
            self.assertEqual(['incomplete'], reached)
            expected = [] if failure == 'nfs_last_profile' else ['connect', 'copy', 'pivot', 'define']
            if failure in ('nfs_last_loss', 'nfs_last_advance', 'nfs_last_post'):
                expected.append('nfs-umount')
            if failure == 'nfs_last_advance':
                expected += ['cinder-complete', 'cinder-delete']
            self.assertEqual(expected, effects)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_mount_available, 'compute1')
            self.assertEqual('DISPATCHED' if failure == 'nfs_last_advance' else 'UNKNOWN', call.record['phases']['legacy_nvme_swap']['state'])
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context,
                uuids.new_volume if failure == 'nfs_last_advance' else uuids.old_volume, instance.uuid)
            self.assertEqual(uuids.new_attachment if failure == 'nfs_last_advance' else uuids.old_attachment, current.attachment_id)
            before_effects = list(effects)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.disconnect_old)
            self.assertEqual(before_effects, effects)
            self.assertEqual(0, nfs_manager.use_count)
            if failure == 'nfs_last_advance':
                reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
                self.assertEqual([], reader.values)  # DB confirmed, local ACK still lost.
                self.assertIsNone(nfs_manager.state.mountpoints[mounted['mountpoint']].identity)
                nfs_manager.host_down()
                self.assertRaises(exception.DeviceMutationConflict, nfs_manager.refresh_reservations,
                                  'compute1', mounted['mountpoint'])
        elif failure and failure.startswith('nfs_resize_') and failure != 'nfs_resize_reentry':
            self.assertEqual(['incomplete'], reached)
            self.assertEqual((['connect'] if new_protocol == 'nvmeof' else []) + ['copy', 'pivot'] + ([] if failure in ('nfs_resize_shrink', 'nfs_resize_pivot') else ['resize']), effects)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_mount_available, 'compute1')
            self.assertEqual('UNKNOWN', call.record['phases']['legacy_nvme_swap']['state'])
            self.assertEqual(uuids.old_attachment, objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.old_volume, instance.uuid).attachment_id)
            before_effects = list(effects)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.switch_guest)
            self.assertEqual(before_effects, effects)
        elif failure in ('nfs_peer_uses_old', 'nfs_peer_gone', 'nfs_foreign_ref'):
            self.assertEqual(['incomplete'], reached)
            self.assertEqual(['connect', 'copy', 'pivot', 'define'] if failure == 'nfs_peer_gone' else [], effects)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_mount_available, 'compute1')
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, instance.uuid)
            self.assertEqual(uuids.old_attachment, current.attachment_id)
        elif failure in ('nfs_after_define', 'nfs_witness'):

            self.assertEqual(['incomplete'], reached)
            self.assertEqual(['copy', 'pivot', 'define'], effects)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_mount_available, 'compute1')
        elif failure in ('nfs_advance', 'nfs_ack'):

            self.assertEqual(['incomplete'], reached)
            self.assertEqual((['nfs-mount'] if nfs_needed else []) + ['copy', 'pivot', 'define', 'flush-old', 'cinder-complete', 'cinder-delete'], effects)
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
            self.assertEqual(uuids.new_attachment, current.attachment_id)
            self.assertEqual(uuids.old_volume, bdm.volume_id)
            reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
            self.assertEqual([], reader.values)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_mount_available, 'compute1')
            point = nfs_manager.state.mountpoints[graph['directory']['path']]
            self.assertEqual(failure == 'nfs_advance', bool(point.references))
            nfs_manager.host_down()
            self.assertRaises(exception.DeviceMutationConflict, nfs_manager.refresh_reservations, 'compute1', graph['directory']['path'])
            self.assertEqual(0, nfs_manager.use_count)
        elif failure in ('old_crypto_close', 'old_link_replaced', 'old_unlink'):

            self.assertEqual(['incomplete'], reached)
            expected = ['connect', 'copy', 'pivot', 'define', 'crypto-close']
            if failure != 'old_crypto_close': expected += ['fc-flush', 'fc-remove']
            if failure == 'old_unlink': expected.append('final-link')
            self.assertEqual(expected, effects)
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, instance.uuid)
            self.assertEqual(uuids.old_attachment, current.attachment_id)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_host_available, 'compute1')
        elif failure in ('raw_link', 'crypto_open', 'crypto_link', 'scsi_graph'):
            self.assertEqual(['incomplete'], reached)
            expected = ['fc-connect', 'raw-link']
            if failure not in ('raw_link', 'scsi_graph'): expected.append('crypto-open')
            if failure == 'crypto_link': expected += ['crypto-unlink', 'crypto-link']
            self.assertEqual(expected, effects)
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, instance.uuid)
            self.assertEqual(uuids.old_attachment, current.attachment_id)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_host_available, 'compute1')
        elif failure == 'scsi_crypto_unbound':
            self.assertEqual([], unbound_selections)
            self.assertEqual(['incomplete'], reached)
            self.assertEqual(['connect', 'copy', 'pivot', 'define'], effects)
        elif failure in ('fc_identity', 'fc_remove'):
            self.assertEqual(['incomplete'], reached)
            self.assertEqual(['fc-connect'] if failure == 'fc_identity' else
                ['connect', 'copy', 'pivot', 'define', 'fc-flush', 'fc-remove'], effects)
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, instance.uuid)
            self.assertEqual(uuids.old_attachment, current.attachment_id)
            self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_host_available, 'compute1')
        elif guest_mode == 'complete' and failure not in (None, 'role_reentry', 'nfs_old_removed', 'nfs_resize_reentry'):
            self.assertEqual(['incomplete'] if manager else ['connected', 'switched', 'incomplete'], reached)
            expected = ([] if new_protocol == 'nfs' else ['connect']) + ['copy', 'pivot', 'define', 'flush-old', 'cinder-complete']
            if failure != 'cinder_complete':
                expected.append('cinder-delete')
            if failure in ('migration_loss', 'migration_identity'):
                expected.append('cinder-migrate')
            self.assertEqual(expected, effects)
            self.assertEqual(uuids.old_volume, bdm.volume_id)
            self.assertEqual(uuids.old_attachment, bdm.attachment_id)
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context,
                uuids.new_volume if failure == 'save_reply' else uuids.old_volume, uuids.instance)
            self.assertEqual(uuids.new_attachment if failure == 'save_reply' else uuids.old_attachment,
                             current.attachment_id)
            reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
            self.assertEqual(failure != 'save_reply', bool(reader.values))
            self.assertRaises(exception.DeviceMutationConflict,
                              runtime.STATE.require_host_available, 'compute1')
        elif guest_mode == 'complete':
            self.assertEqual(['connected', 'switched', 'completed'], reached, str(effects))
            expected = (['connect'] if new_protocol == 'nvmeof' else ['fc-connect'] if new_protocol == 'fibre_channel' else ['iscsi-connect'] if new_protocol == 'iscsi' else []) + ['copy', 'pivot', 'define']
            if nfs_needed: expected[0:0] = (['nfs-mkdir'] * 2 if nfs_needed == 'missing' else []) + ['nfs-mount']
            if nfs_resize: expected.insert(expected.index('define'), 'resize')
            if scsi_encrypted: expected.insert(1, 'raw-link')
            if scsi_external: expected[2:2] = ['crypto-open', 'crypto-unlink', 'crypto-link']
            if old_protocol in ('fibre_channel', 'iscsi'):
                if old_scsi_crypto and old_scsi_crypto != 'noop': expected.append('crypto-close')
                expected += ['fc-flush', 'fc-remove']
                if old_protocol == 'iscsi':
                    expected += ['iscsi-admin'] * 3
                if old_scsi_crypto: expected.append('final-link')
            elif old_protocol not in ('rbd', 'nfs'):
                expected.append('flush-old')
            if nfs_last: expected.append('nfs-umount')
            expected += ['cinder-complete', 'cinder-delete'] if attachments else ['cinder-terminate']
            if migration or not attachments:
                expected.append('cinder-migrate')
            self.assertEqual(expected, effects)
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.old_volume if migration else uuids.new_volume, uuids.instance)
            self.assertEqual(attachment, current.attachment_id)
            current_ci = jsonutils.loads(current.connection_info)
            save_id = uuids.old_volume if migration else uuids.new_volume
            self.assertEqual([save_id] * 3, [current_ci['serial'], current_ci['volume_id'], current_ci['data']['volume_id']])
            self.assertEqual(new_protocol, current_ci['driver_volume_type'])
            if frontend_serial:
                from lxml import etree
                for inactive in (False, True):
                    disk = etree.fromstring(guest.get_xml_desc(dump_inactive=inactive).encode()).find('./devices/disk')
                    self.assertEqual(uuids.old_volume, disk.findtext('serial'))
                    self.assertEqual(target_dev, disk.find('target').get('dev'))
                    attribute, expected_source = ('file', nfs_path) if new_protocol == 'nfs' else ('name', 'pool/new') if new_protocol == 'rbd' else ('dev', fc_new) if new_protocol in ('fibre_channel', 'iscsi') else ('dev', '/dev/nvme4n2')
                    self.assertEqual(expected_source, disk.find('source').get(attribute))
                self.assertEqual(uuids.new_volume, current_ci['serial'])
                output = call.record['phase_results']['legacy_nvme_swap']['output']
                self.assertEqual(4 if metadata_refresh else 3, output['version'])
                self.assertEqual(dict(version=1, instance_uuid=instance.uuid, bdm_uuid=bdm.uuid,
                    volume_id=save_id, attachment_id=attachment, target='/dev/' + target_dev, serial=uuids.old_volume), output['frontend'])


            self.assertEqual('/dev/nvme4n2' if new_protocol == 'nvmeof' else fc_new if new_protocol in ('fibre_channel', 'iscsi') else nfs_path if new_protocol == 'nfs' else 'pool/new',
                current_ci['data']['name' if new_protocol == 'rbd' else 'device_path'])
            if old_protocol == 'nfs':
                output = call.record['phase_results']['legacy_nvme_swap']['output']
                self.assertEqual('unmounted' if nfs_last else 'retained', output['nfs']['old']['outcome'])
                point = nfs_manager.state.mountpoints[mounted['mountpoint']]
                self.assertEqual(set() if nfs_last else {uuids.peer_instance}, {key[0] for key in point.observations})
                self.assertFalse(point.attachments)
                if nfs_last:
                    self.assertIsNone(point.identity)
                    self.assertFalse(point.references)
                    self.assertNotIn(mounted['mountpoint'], nfs_manager.owned_mounts)
                self.assertEqual(0, nfs_manager.use_count)
            if new_protocol == 'nfs':
                output = call.record['phase_results']['legacy_nvme_swap']['output']
                self.assertEqual(4 if metadata_refresh else 3, output['version'])
                if nfs_resize:
                    self.assertEqual(2, current.volume_size)
                    resized = call._nfs.slots['new']['observed']['graph']['nodes'][0]
                    self.assertEqual(2 * 1024 ** 3, resized['container']['virtual_size'] if nfs_qcow else resized['physical_size'])
                    domain.blockResize.assert_called_once_with('vdb', 2 * 1024 ** 3, flags=fakelibvirt.VIR_DOMAIN_BLOCK_RESIZE_BYTES)
                self.assertEqual(uuids.old_volume if frontend_serial else None, output['nfs']['new']['reference']['serial'])
                point = nfs_manager.owned_mounts[graph['directory']['path']]
                self.assertEqual('ordinary_nfs_swap', next(iter(point.references.values()))['kind'])
                self.assertEqual(0, nfs_manager.use_count)
            if metadata_refresh:
                fresh = objects.Instance.get_by_uuid(self.context, instance.uuid, expected_attrs=['device_metadata'])
                self.assertEqual([save_id], [entry.serial for entry in fresh.device_metadata.devices])
                self.assertEqual(['data'], fresh.device_metadata.devices[0].tags)
                self.assertEqual('SCSIDeviceBus', fresh.device_metadata.devices[0].bus.obj_name())
                self.assertEqual(4, call.record['phase_results']['legacy_nvme_swap']['output']['version'])
            self.assertEqual('CONFIRMED', call.record['phases']['legacy_nvme_swap']['state'])
        elif guest_mode == 'native_luks':
            self.assertEqual([], effects)
            self.assertEqual([], reached)
        elif guest_mode in ('existing_job', 'managed_save', 'managed_save_loss', 'managed_save_malformed',
                            'pivot_loss', 'define_loss', 'wrong_source'):
            expected = ['connect']
            if guest_mode not in ('existing_job', 'managed_save', 'managed_save_loss', 'managed_save_malformed'):
                expected += ['copy', 'pivot']
            if guest_mode == 'define_loss':
                expected += ['define']
            self.assertEqual(expected, effects)
            self.assertEqual(['connected'], reached)
        elif guest_mode == 'autostart':
            self.assertTrue(state['autostart'])
            self.assertEqual(['connect', 'copy', 'pivot', 'define'], effects)
            self.assertEqual(['connected', 'switched'], reached)
        elif guest_mode in ('success', 'distinct_scopes', 'old_rbd', 'nvram'):
            self.assertEqual(['connect', 'copy', 'pivot', 'define'], effects)
            self.assertEqual(['connected', 'switched'], reached)
        elif guest_mode == 'copy_loss':
            self.assertEqual(['connect', 'copy'], effects)
            self.assertEqual(['connected'], reached)
        else:
            self.assertEqual(['connect', 'link'], effects)
            self.assertEqual(['connected', 'repeat-refused'], reached)
        self.assertIs(backend, native.volume_drivers['nvmeof'])
        self.assertIs(connector, backend.connector)
        self.assertEqual(guest_mode != 'complete' or failure not in (None, 'role_reentry', 'nfs_old_removed', 'nfs_resize_reentry'), bool(runtime.STATE.pending))
        if next_metadata_detach:
            import os, stat
            from types import SimpleNamespace
            from nova.compute import api as compute_api, storage_mutation
            from nova.tests.unit.compute.test_device_mutation_wire import install_wire
            from nova.virt.libvirt import storage_adapters, driver as metadata_driver, event as metadata_event
            self.flags(host='compute1')
            self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
            admitted = object.__new__(compute_api.API)
            admitted.volume_api = api
            admitted._record_action_start = lambda *a: None
            wire = install_wire(self, admitted, compute, '_storage_mutation_transport')
            native._device_event_handler = metadata_driver.AsyncDeviceEventsHandler()
            next_events = []
            def no_secret(*args):
                raise fakelibvirt.make_libvirtError(fakelibvirt.libvirtError,
                    'No selected secret', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
            def detach_device(device, flags):
                persistent = bool(flags & fakelibvirt.VIR_DOMAIN_AFFECT_CONFIG)
                next_events.append('detach-config' if persistent else 'detach-live')
                state['detach_config' if persistent else 'detach_live'] = True
                if not persistent:
                    self.assertTrue(native._device_event_handler.notify_waiters(
                        metadata_event.DeviceRemovedEvent(instance.uuid, None)))
            domain.detachDeviceFlags.side_effect = detach_device
            def connector_factory(scope, *args, **kwargs):
                def disconnect(*args, **kwargs):
                    scope.require_removal()
                    next_events.append('disconnect')
                return SimpleNamespace(disconnect_volume=disconnect)
            original_stat = os.stat
            def next_stat(path, *args, **kwargs):
                if path == fc_new:
                    return SimpleNamespace(st_mode=stat.S_IFBLK | 0o600, st_rdev=2050)
                return original_stat(path, *args, **kwargs)
            api.get.side_effect = lambda *a, **kw: dict(id=save_id,
                attachments={instance.uuid: dict(attachment_id=attachment)})
            with mock.patch.object(storage_adapters, 'volume_driver', new=getattr(self, 'scsi_volume_factory', storage_adapters.volume_driver)), mock.patch.object(api, 'begin_detaching_once', side_effect=lambda *a: next_events.append('begin')), mock.patch.object(native._host, 'get_guest', return_value=guest), mock.patch.object(native._host, 'get_connection', return_value=SimpleNamespace(secretLookupByUsage=no_secret)), mock.patch.object(os, 'stat', side_effect=next_stat), mock.patch.object(storage_adapters, 'fc_connector' if new_protocol == 'fibre_channel' else 'iscsi_connector', side_effect=connector_factory), mock.patch.object(api, 'attachment_delete_once', side_effect=lambda *a: next_events.append('delete')), mock.patch.object(api, 'get_volume_encryption_metadata', return_value={}), mock.patch('nova.compute.utils.notify_about_volume_attach_detach'), mock.patch.object(compute, '_notify_about_instance_usage'):
                fresh = objects.Instance.get_by_uuid(self.context, instance.uuid, expected_attrs=['device_metadata'])
                self.assertEqual([save_id], [entry.serial for entry in fresh.device_metadata.devices])
                storage_mutation.detach(admitted, self.context, fresh,
                    dict(id=save_id, attachments={instance.uuid: dict(attachment_id=attachment)}),
                    storage_mutation.selected_transport(admitted))
                detached = wire.deliver(wire.queue[0])
                duplicate = wire.deliver(wire.queue[0])
            self.assertEqual('succeeded', detached['status'])
            self.assertEqual(detached, duplicate)
            self.assertEqual(['begin', 'detach-config', 'detach-live', 'disconnect', 'delete'], next_events)
            self.assertRaises(exception.VolumeBDMNotFound, objects.BlockDeviceMapping.get_by_volume_and_instance,
                self.context, save_id, instance.uuid)
            fresh = objects.Instance.get_by_uuid(self.context, instance.uuid, expected_attrs=['device_metadata'])
            self.assertEqual([], list(fresh.device_metadata.devices))
            intent = detached['phases']['compute_volume_detach']['intent']['arguments']
            self.assertEqual(dict(version=2, kind='SCSIDeviceBus', volume_id=save_id, tag='data'), intent['frontend_metadata'])
            self.assertEqual(uuids.old_volume if frontend_serial else None, intent['frontend']['frontend']['serial'])
        if next_nfs_detach:
            self.flags(host='compute1')
            full_detach = next_nfs_detach in ('complete', 'umount_loss', 'post_drift', 'confirm_loss', 'advance_loss', 'shared', 'cinder_loss', 'bad_ack', 'bdm_drift', 'graph_drift')
            import os, stat
            from types import SimpleNamespace
            from nova.compute import api as compute_api, lun_startup, storage_mutation
            from nova.tests.unit.compute.test_device_mutation_wire import install_wire
            from nova.virt.libvirt import storage_adapters
            self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
            nfs_readonly_restoration[0] = True
            graph['mount']['id'] = 88
            graph['directory']['file'].update(ino=340, mount_id=88)
            graph['nodes'][0]['file'].update(ino=342, mount_id=88)
            restored = mount._HostMountStateManager()
            mount.get_manager.return_value = restored
            self.stub_out('nova.virt.libvirt.volume.mount.__manager__', restored)
            restored_guests = [guest]
            native_host = SimpleNamespace(list_guests=lambda only_running: restored_guests)
            self.useFixture(fixtures.MockPatchObject(native._host, 'list_guests', side_effect=native_host.list_guests))
            with mock.patch.object(os.path, 'ismount', side_effect=lambda path: path == mounted['mountpoint']), lun_startup.mount_gate('compute1'):
                lun_startup._restore_mounts(self.context, 'compute1', restored, native_host)
            point = restored.state.mountpoints[mounted['mountpoint']]
            self.assertEqual({('ordinary_nfs_swap', bdm.uuid, instance.uuid)}, set(point.references))
            saved_reference = copy.deepcopy(next(iter(point.references.values())))
            self.assertEqual(uuids.old_volume, saved_reference['binding']['serial'])
            self.assertEqual(342, next(iter(point.nfs_swaps.values()))['graph']['nodes'][0]['file']['ino'])
            self.assertTrue(point.observations)
            self.assertEqual(0, restored.use_count)
            if next_nfs_detach == 'shared':
                peer_path = os.path.join(mounted['mountpoint'], 'peer-file')
                peer_xml = ('<domain><uuid>' + uuids.peer_instance + '</uuid><devices><disk type="file" device="disk">'
                    '<driver name="qemu" type="raw"/><source file="' + peer_path + '"/><target dev="vdc" bus="virtio"/>'
                    '<backingStore/></disk></devices></domain>')
                restored_guests.append(SimpleNamespace(uuid=uuids.peer_instance, get_xml_desc=lambda **kw: peer_xml))
                point.observe_disk(uuids.peer_instance, SimpleNamespace(source_path=peer_path, target_dev='vdc', serial=None,
                    target_bus='virtio', source_device='disk', driver_format='raw'))
            if next_nfs_detach == 'filesystem_peer':
                state['filesystem_peer'] = True
            if next_nfs_detach == 'stale_peer':
                foreign = copy.deepcopy(saved_reference['binding'])
                foreign.update(instance_uuid=uuids.foreign_instance, bdm_uuid=uuids.foreign_bdm, volume_id=uuids.foreign_volume, target='/dev/vdc')
                point.add_reference(foreign)
            admitted = object.__new__(compute_api.API)
            admitted.volume_api = api
            admitted._record_action_start = lambda *a: None
            wire = install_wire(self, admitted, compute, '_storage_mutation_transport')
            next_events = []
            duplicate_stage = []
            if next_nfs_detach == 'duplicate':
                from nova.db.main import ordinary_frontend_detach as publisher
                original_seal = publisher.seal
                def duplicate_before_seal(*args, **kwargs):
                    from nova.compute import ordinary_nvme_swap as contract
                    from nova.db.main import device_mutation as journal
                    duplicate = copy.deepcopy(call.record)
                    duplicate['id'] = uuids.duplicate_operation
                    duplicate['phases'][contract.PHASE]['grant']['token_id'] = duplicate['id']
                    duplicate['phase_results'][contract.PHASE]['grant']['token_id'] = duplicate['id']
                    contract.state(duplicate)
                    values = copy.deepcopy(duplicate)
                    for key in journal.JSON_FIELDS:
                        if values[key] is not None:
                            values[key] = jsonutils.dumps(values[key])
                    with db.get_context_manager(self.context).writer.using(self.context):
                        original = self.context.session.query(models.InstanceDeviceMutation).filter_by(id=call.record['id']).one()
                        for field in ('created_at', 'updated_at', 'closed_at'):
                            values[field] = getattr(original, field)
                        created = models.InstanceDeviceMutation(**values)
                        self.context.session.add(created)
                        self.context.session.flush()
                        validated = journal._dict(created)
                        self.assertEqual('CONFIRMED', contract.state(validated)[0])
                        from nova.compute import ordinary_nfs_swap, storage_contract
                        selected_slot = validated['phase_results'][contract.PHASE]['output']['nfs']['new']
                        self.assertTrue(ordinary_nfs_swap.matches_binding(selected_slot['reference'], storage_contract.bdm_binding(
                            objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, save_id, instance.uuid))))
                    duplicate_stage.append('inserted')
                    result = original_seal(*args, **kwargs)
                    duplicate_stage.append('sealed')
                    return result
                self.stub_out('nova.db.main.ordinary_frontend_detach.seal', duplicate_before_seal)
            if next_nfs_detach in ('bdm_drift', 'graph_drift'):
                from nova.db.main import ordinary_frontend_detach as publisher
                original_seal = publisher.seal
                def drift_at_seal(*args, **kwargs):
                    duplicate_stage.append('entered')
                    if next_nfs_detach == 'bdm_drift':
                        with db.get_context_manager(self.context).writer.using(self.context):
                            selected = self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=bdm.uuid).one()
                            selected.attachment_id = uuids.foreign_attachment
                    saved = original_seal(*args, **kwargs)
                    duplicate_stage.append('sealed')
                    if next_nfs_detach == 'graph_drift':
                        graph['nodes'][0]['file']['ino'] += 1
                    return saved
                self.stub_out('nova.db.main.ordinary_frontend_detach.seal', drift_at_seal)
            original_stat = os.stat
            def selected_stat(path, *args, **kwargs):
                if path == nfs_path:
                    return SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_dev=11, st_ino=342)
                return original_stat(path, *args, **kwargs)
            def reached_native(underlying, scope):
                wrapped = scope.snapshot['phases']['compute_volume_detach']['intent']['arguments']['ordinary_nfs_mount']
                key = point.require_reference(wrapped['selected_swap'])
                self.assertEqual(saved_reference, point.references[key])
                next_events.append('detach-entered')
                raise RuntimeError('intentional-next-native-marker')
            original_driver_for_detach = storage_adapters.driver_for_detach
            if next_nfs_detach:
                from nova.virt.libvirt import driver as lv_driver, event as lv_event
                from nova.privsep import ordinary_nfs_mount as removal
                from nova.compute import ceph_directory_contract as directories
                native._device_event_handler = lv_driver.AsyncDeviceEventsHandler()
                def no_secret(*args):
                    raise fakelibvirt.make_libvirtError(fakelibvirt.libvirtError, 'No selected secret', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
                self.useFixture(fixtures.MockPatchObject(native._host, 'get_connection', return_value=SimpleNamespace(secretLookupByUsage=no_secret)))
                def detach_device(device, flags):
                    persistent = bool(flags & fakelibvirt.VIR_DOMAIN_AFFECT_CONFIG)
                    next_events.append('detach-config' if persistent else 'detach-live')
                    state['detach_config' if persistent else 'detach_live'] = True
                    if not persistent:
                        self.assertTrue(native._device_event_handler.notify_waiters(lv_event.DeviceRemovedEvent(instance.uuid, None)))
                domain.detachDeviceFlags.side_effect = detach_device
                def inspect_next(before):
                    self.assertNotEqual('shared', next_nfs_detach, 'retained peer must not need unmount profile')
                    self.assertEqual(['begin'], next_events)
                    identity = dict(device=[0, 1], ino=10, mode=0o40755, uid=0, gid=0, mount_unique_id=2**32 + 1)
                    epoch = dict(boot_id=uuids.boot, namespace=dict(dev=1, ino=90))
                    return dict(version=1, epoch=epoch,
                        parents=[dict(path=path, identity=copy.deepcopy(identity)) for path in directories.paths(os.path.dirname(mounted['mountpoint']))],
                        directory=dict(identity, device=[0, 11], ino=340, mount_unique_id=2**32 + 88),
                        parent=dict(version=1, **epoch, mount_unique_id=2**32 + 1, mount=dict(version=1, id=1, parent=2, device=[0, 1], root='/', mountpoint='/', mount_options=['rw'], propagation=[], fstype='ext4')),
                        policy=copy.deepcopy(before['policy']))
                def remove_next(before, witness):
                    removal._validate(witness, before)
                    self.assertEqual(['begin', 'detach-config', 'detach-live'], next_events)
                    self.assertTrue(restored.pending_mounts)
                    next_events.append('nfs-umount'); nfs_removed[0] = True
                    if next_nfs_detach == 'umount_loss':
                        raise TimeoutError('lost-own-umount-result')
                    return dict(outcome='unmounted')
                def verified_next(before, witness):
                    self.assertTrue(nfs_removed[0]); removal._validate(witness, before)
                    if next_nfs_detach == 'post_drift':
                        raise exception.DeviceMutationConflict()
                    return dict(outcome='unmounted')
                self.stub_out('nova.privsep.ordinary_nfs_mount.inspect_remove', inspect_next)
                self.stub_out('nova.privsep.ordinary_nfs_mount.umount_owned', remove_next)
                self.stub_out('nova.privsep.ordinary_nfs_mount.verify_removed', verified_next)
                self.stub_out('nova.privsep.fs.umount_once', lambda *a: self.fail('unqualified generic removal'))
            from nova.compute import device_mutation_repository as detach_repository
            if next_nfs_detach in ('confirm_loss', 'bad_ack'):
                original_confirm = detach_repository.confirm
                def lost_confirm(*args, **kwargs):
                    saved = original_confirm(*args, **kwargs)
                    if kwargs['grant']['phase'] == 'compute_volume_detach':
                        if next_nfs_detach == 'confirm_loss':
                            raise TimeoutError('lost-confirmed-detach-reply')
                        saved = copy.deepcopy(saved)
                        saved['phase_results']['compute_volume_detach']['grant']['id'] = uuids.foreign_grant
                    return saved
                self.stub_out('nova.compute.device_mutation_repository.confirm', lost_confirm)
            if next_nfs_detach == 'advance_loss':
                original_remove = point.remove_reference
                def lost_advance(ref):
                    original_remove(ref)
                    raise RuntimeError('local-reference-advance-loss')
                point.remove_reference = lost_advance
            api.get.side_effect = lambda *a, **kw: dict(id=save_id, attachments={instance.uuid: dict(attachment_id=uuids.new_attachment)})
            def cinder_delete(*args):
                next_events.append('cinder-delete')
                if next_nfs_detach == 'cinder_loss':
                    raise TimeoutError('lost-cinder-delete-reply')
                if next_nfs_detach == 'shared':
                    nfs_removed[0] = True  # old file no longer exists after Cinder
            with mock.patch.object(api, 'begin_detaching_once', side_effect=lambda *a: next_events.append('begin')), mock.patch.object(native._host, 'get_guest', return_value=guest), mock.patch.object(os, 'stat', side_effect=selected_stat), mock.patch.object(storage_adapters, 'driver_for_detach', side_effect=original_driver_for_detach if full_detach else reached_native), mock.patch.object(api, 'attachment_delete_once', side_effect=cinder_delete), mock.patch.object(api, 'get_volume_encryption_metadata', return_value={}), mock.patch('nova.compute.utils.notify_about_volume_attach_detach'), mock.patch.object(compute, '_notify_about_instance_usage'):
                fresh = objects.Instance.get_by_uuid(self.context, instance.uuid)
                storage_mutation.detach(admitted, self.context, fresh, dict(id=save_id, attachments={instance.uuid: dict(attachment_id=uuids.new_attachment)}), storage_mutation.selected_transport(admitted))
                failure_frames = []
                try:
                    detached = wire.deliver(wire.queue[0])
                except Exception as exc:
                    import traceback
                    failure_frames = [type(exc).__name__] + [(os.path.basename(frame.filename), frame.lineno, frame.name) for frame in traceback.extract_tb(exc.__traceback__)]
            if next_nfs_detach == 'duplicate':
                self.assertEqual(['inserted'], duplicate_stage, str(failure_frames))
                self.assertEqual('DeviceMutationConflict', failure_frames[0], str(failure_frames))
                self.assertIn('check_nfs_reference', [frame[2] for frame in failure_frames[1:]], str(failure_frames))
            if next_nfs_detach in ('complete', 'shared'):
                self.assertEqual(['begin', 'detach-config', 'detach-live'] + ([] if next_nfs_detach == 'shared' else ['nfs-umount']) + ['cinder-delete'], next_events, str(failure_frames))
                self.assertEqual([], failure_frames)
                self.assertEqual('succeeded', detached['status'])
                self.assertFalse(restored.pending_mounts)
                self.assertFalse(point.references)
                self.assertFalse(point.nfs_swaps)
                if next_nfs_detach == 'shared':
                    self.assertEqual({uuids.peer_instance}, {key[0] for key in point.observations})
                    self.assertEqual(mounted, point.identity)
                    self.assertIn(mounted['mountpoint'], restored.owned_mounts)
                    self.assertEqual('retained', detached['phase_results']['compute_volume_detach']['output']['ordinary_nfs_mount']['outcome'])
                self.assertRaises(exception.VolumeBDMNotFound, objects.BlockDeviceMapping.get_by_volume_and_instance, self.context, save_id, instance.uuid)
            elif next_nfs_detach in ('bdm_drift', 'graph_drift'):
                self.assertEqual(['begin'], next_events, str(failure_frames))
                self.assertEqual(['entered'] + (['sealed'] if next_nfs_detach == 'graph_drift' else []), duplicate_stage)
                self.assertTrue(failure_frames)
                self.assertIn('prepare_nfs_detach' if next_nfs_detach == 'graph_drift' else '_seal', [frame[2] for frame in failure_frames[1:]], str(failure_frames))
                self.assertFalse(nfs_removed[0])
                self.assertEqual(saved_reference, point.references[('ordinary_nfs_swap', bdm.uuid, instance.uuid)])
            elif full_detach:
                expected = ['begin', 'detach-config', 'detach-live', 'nfs-umount']
                if next_nfs_detach in ('confirm_loss', 'advance_loss', 'cinder_loss', 'bad_ack'):
                    expected.append('cinder-delete')
                self.assertEqual(expected, next_events, str(failure_frames))
                self.assertTrue(failure_frames)
                self.assertTrue(restored.pending_mounts)
                self.assertEqual(0, restored.use_count)
                pending = restored.pending_mounts[mounted['mountpoint']][0]
                self.assertEqual(saved_reference['binding'], pending['selected_swap'])
                saved = detach_repository.get(self.context, pending['grant']['token_id'], instance_uuid=instance.uuid, project_id=instance.project_id)
                self.assertEqual('CONFIRMED' if next_nfs_detach in ('confirm_loss', 'advance_loss', 'bad_ack') else 'UNKNOWN', saved['phases']['compute_volume_detach']['state'])
                before_repeat = list(next_events)
                wire.deliver(wire.queue[0])
                self.assertEqual(before_repeat, next_events)
                restored.host_down()
                restored.restore_lifecycle([], [], 'compute1')
                self.assertEqual(saved_reference['binding'], next(iter(restored.owned_mounts[mounted['mountpoint']].references.values()))['binding'])
                self.assertTrue(restored.pending_mounts)
            else:
                self.assertEqual(['begin'] if next_nfs_detach in ('duplicate', 'stale_peer', 'filesystem_peer') else ['begin', 'detach-entered'], next_events, str(failure_frames))
                self.assertEqual(saved_reference, point.references[('ordinary_nfs_swap', bdm.uuid, instance.uuid)])
                if next_nfs_detach == 'filesystem_peer':
                    self.assertIn('current_users', [frame[2] for frame in failure_frames[1:]], str(failure_frames))
                    self.assertFalse(nfs_removed[0])
                if next_nfs_detach == 'stale_peer':
                    self.assertIn('__init__', [frame[2] for frame in failure_frames[1:]], str(failure_frames))
                    self.assertFalse(nfs_removed[0])
                    self.assertEqual(2, len(point.references))
        if next_pvs:
            from types import SimpleNamespace
            from nova.compute import pvs_events
            self.flags(device_mutation_enabled=True, group='compute')
            self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
            native.capabilities = dict(native.capabilities, supports_extend_volume=True)
            compute._pvs_mutation_transport = SimpleNamespace(require_pvs_contract=lambda *a: 1, wake_pvs_events=lambda *a: None)
            if next_pvs == 'bad_auth':
                state['pvs_bad_auth'] = True
            if next_pvs == 'duplicate_target':
                state['pvs_duplicate'] = True
            before_xml = {key: guest.get_xml_desc(dump_inactive=key) for key in (True, False)}
            prior_size = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, save_id, instance.uuid).volume_size
            capacities, resizes = [1024**3], []
            def resize(path, size, flags):
                self.assertEqual('vdb', path)
                self.assertEqual(2 * 1024**3, size)
                resizes.append((path, size)); capacities[0] = size
                if next_pvs == 'auth_drift':
                    state['pvs_bad_auth'] = True
                if next_pvs == 'index_drift':
                    state['pvs_index_drift'] = True
            domain.blockResize.side_effect = resize
            domain.blockInfo.side_effect = lambda *a: (capacities[0], 0, 0)
            api.get.side_effect = lambda *a: dict(id=save_id, size=2)
            import contextlib
            from nova.virt.libvirt import storage_adapters
            commands = []
            original_factory = storage_adapters.volume_driver
            def extension_factory(host, scope, connection):
                result = original_factory(host, scope, connection)
                result.connector.get_volume_paths = lambda props: ['/dev/sda']
                result.connector._linuxscsi._helper.find_multipath_device_path = lambda wwn: '/dev/dm-1'
                return result
            def extension_execute(*cmd, **kwargs):
                self.assertEqual(1, kwargs['attempts'])
                self.assertTrue(kwargs['raise_timeout'])
                commands.append(cmd)
                if cmd[0] == 'lsscsi': return '[1:0:0:1] disk FAKE VOLUME 1 /dev/sda', ''
                if cmd[:2] == ('blockdev', '--getsize64'): return str(2 * 1024**3), ''
                if cmd[0].endswith('scsi_id'): return 'wwid', ''
                if cmd[:3] == ('multipathd', 'resize', 'map'): return 'ok', ''
                if cmd[0] == 'tee' or cmd[:2] == ('multipathd', 'reconfigure'): return '', ''
                self.fail('Unexpected finite PVS extension command')
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(api, 'get_volume_encryption_metadata', return_value={}))
                stack.enter_context(mock.patch.object(native._host, 'get_guest', return_value=guest))
                if new_protocol in ('fibre_channel', 'iscsi'):
                    self.flags(volume_use_multipath=True, group='libvirt')
                    stack.enter_context(mock.patch.object(storage_adapters, 'volume_driver', new=extension_factory))
                    stack.enter_context(mock.patch.object(storage_adapters.rootwrap, 'execute', new=extension_execute))
                    stack.enter_context(mock.patch.object(storage_adapters.linuxscsi.utils, 'check_valid_device', new=lambda *a: True))
                    stack.enter_context(mock.patch.object(linuxscsi.LinuxSCSI, 'get_scsi_wwn', new=lambda *a: 'wwid'))
                fresh = objects.Instance.get_by_uuid(self.context, instance.uuid)
                queued = compute.extend_volume(self.context, fresh, save_id)
                self.assertEqual('waiting', queued['status'])
                self.assertEqual([], resizes)
                if next_pvs in ('bad_auth', 'duplicate_target', 'auth_drift', 'index_drift'):
                    self.assertRaises(exception.DeviceMutationConflict, pvs_events.receive,
                        compute, self.context, fresh, queued['id'])
                    from nova.compute import device_mutation_repository as repository
                    result = repository.get(self.context, queued['id'], instance_uuid=instance.uuid, project_id=instance.project_id)
                    self.assertEqual([('vdb', 2 * 1024**3)] if next_pvs in ('auth_drift', 'index_drift') else [], resizes)
                    if next_pvs in ('auth_drift', 'index_drift'):
                        self.assertEqual('UNKNOWN', result['phases']['compute_volume_extended']['state'])
                    else:
                        self.assertEqual({}, result['phases'])
                    current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, save_id, instance.uuid)
                    self.assertEqual(prior_size, current.volume_size)
                    before_resizes = list(resizes)
                    pvs_events.receive(compute, self.context, fresh, queued['id'])
                    self.assertEqual(before_resizes, resizes)
                    return
                result = pvs_events.receive(compute, self.context, fresh, queued['id'])
                self.assertEqual('succeeded', result['status'])
            if new_protocol in ('fibre_channel', 'iscsi'):
                self.assertEqual(1, sum(cmd[0] == 'tee' for cmd in commands))
                self.assertEqual(1, sum(cmd[:3] == ('multipathd', 'resize', 'map') for cmd in commands))
            self.assertNotEqual(call.record['id'], result['id'])
            self.assertEqual([('vdb', 2 * 1024**3)], resizes)
            self.assertEqual(before_xml, {key: guest.get_xml_desc(dump_inactive=key) for key in (True, False)})
            current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, save_id, instance.uuid)
            self.assertEqual(2, current.volume_size)
            self.assertEqual(uuids.old_volume, call.record['phase_results']['legacy_nvme_swap']['output']['frontend']['serial'])
        if next_extend:
            # New owner/process-local state, current BDM and actual old serial.
            self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
            extension_calls, extension_effects = [], []
            original_consumer = guard.consumer
            def consumer(*args, **kwargs):
                fresh = original_consumer(*args, **kwargs)
                extension_calls.append(fresh)
                return fresh
            size = 2 * 1024**3
            def execute_extend(*args, **kwargs):
                self.assertEqual(('nvme', 'id-ns', '-ojson', '/dev/nvme4n2'), args)
                self.assertGreater(extension_calls[0].scope._workers, 1)
                self.assertNotEqual(call.scope.grant, extension_calls[0].scope.grant)
                extension_effects.append('lower')
                return jsonutils.dumps(dict(nsze=size//512, lbafs=[dict(ds=9)])), ''
            connector._execute = execute_extend
            domain.ID.return_value = 7
            def resize_extend(*args, **kwargs):
                self.assertGreater(extension_calls[0].scope._workers, 1)
                extension_effects.append('qemu')
            domain.blockResize.side_effect = resize_extend
            original_publish = objects.InstanceDeviceMutation.ordinary_nvme_publish
            def publish_extend(*args, **kwargs):
                self.assertIsNone(extension_calls[0].scope)
                self.assertIn('expected_binding', kwargs)
                if next_extend == 'attachment_drift':
                    changed = objects.BlockDeviceMapping.get_by_volume_and_instance(
                        self.context, save_id, instance.uuid)
                    changed.attachment_id = uuids.changed_attachment
                    changed.save()
                result = original_publish(*args, **kwargs)
                if next_extend == 'returned_frontend':
                    result = copy.deepcopy(result)
                    result['request']['arguments']['frontend']['frontend']['serial'] = uuids.foreign_serial
                return result
            with mock.patch.object(guard, 'consumer', side_effect=consumer), \
                    mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_publish', side_effect=publish_extend), \
                    mock.patch.object(native._host, 'get_guest', return_value=guest), \
                    mock.patch.object(api, 'get_volume_encryption_metadata', return_value={}), \
                    mock.patch.object(nvmeof.Target, 'set_portals_controllers'), \
                    mock.patch.object(nvmeof, 'blk_property', return_value=str(size//512)):
                if next_extend is True:
                    native.extend_volume(self.context, current_ci, instance, size)
                else:
                    self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                                      native.extend_volume, self.context, current_ci, instance, size)
            if next_extend is not True:
                self.assertEqual([], extension_effects)
                self.assertEqual(1, len(extension_calls))
                self.assertIsNone(extension_calls[0].scope)
                if next_extend == 'returned_frontend':
                    reader = runtime.Reader(self.context, 'compute1')
                    reader.refresh()
                    self.assertTrue(reader.values)
                return
            self.assertEqual(['lower', 'qemu'], extension_effects)
            self.assertEqual(1, len(extension_calls))
            extended = extension_calls[0]
            self.assertEqual('CONFIRMED', extended.record['phases']['legacy_nvme_extend']['state'])
            ref = extended.record['request']['arguments']['frontend']
            self.assertEqual(call.record['id'], ref['operation_id'])
            self.assertEqual(uuids.old_volume, ref['frontend']['serial'])
            self.assertFalse(runtime.STATE.pending)


    def _frontend_detach_fixture(self):
        from nova.compute import device_mutation_contract as common
        from nova.compute import ordinary_frontend_metadata
        from nova.compute import storage_mutation
        from nova.compute import device_mutation_repository as journal
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.tests.unit.virt.libvirt import test_device_mutation as disks
        from nova.virt.libvirt import device_mutation as descriptors
        self.wire()
        old = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        old.tag = 'data'; old.save()
        self.before = storage_contract.bdm_binding(old)
        saved, binding = self._frontend_fixture()
        reply = objects.InstanceDeviceMutation.ordinary_swap_frontend(self.context, 'compute1', self.cell.uuid, 'project', binding)
        reference = reply['reference']
        metadata = common.metadata_value(objects.InstanceDeviceMetadata(devices=[
            objects.DiskMetadata(serial=uuids.earliest_volume, tags=['data'], bus=objects.PCIDeviceBus(address='0000:00:07.0')),
            objects.DiskMetadata(serial=None, tags=['unrelated'], bus=objects.PCIDeviceBus(address='0000:00:08.0'))]).obj_to_primitive())
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        instance.device_metadata = objects.InstanceDeviceMetadata.obj_from_primitive(metadata); instance.save()
        xml = fixture.XML.replace(fixture.UUID, uuids.instance)
        disk = disks.DISK.replace('domain="0" bus="0" slot="7" function="0"', 'domain="0x0000" bus="0x00" slot="0x07" function="0x0"').replace('<target', '<serial>%s</serial><target' % uuids.old_volume)
        observations = dict(config=xml.replace('</devices>', disk + '</devices>'), live=xml.replace('</devices>', disk + '</devices>'))
        baseline = descriptors.capture_disk_detach(uuids.instance, observations, storage_mutation._descriptor_binding(binding), disks.SOURCE, running=True, topology=None, connection_info=binding['connection_info'], frontend=reference)
        selector = ordinary_frontend_metadata.capture(reference, binding, observations, metadata)
        request = dict(version=1, volume_id=binding['volume_id'], binding=binding, detach_attachment_id=binding['attachment_id'], attachment_mode='attachment')
        row, replay = journal.begin(self.context, uuids.detach_operation, instance_uuid=uuids.instance, project_id='project', kind='volume_detach', request=request, admitted_host='compute1', initial_owner=dict(role='api', host='api1', id='api-owner', generation=0))
        def action(record, method, **kwargs):
            return getattr(journal, method)(self.context, record['id'], expected_revision=record['revision'], owner=device_mutation.owner(record), **kwargs)
        row = action(row, 'seal', phase='begin_detaching', intent=storage_contract.identities(row))
        row, grant = action(row, 'dispatch', phase='begin_detaching', intent_hash=row['phases']['begin_detaching']['hash'])
        row = action(row, 'confirm', grant=grant, result=dict(storage_contract.identities(row), begun=True))
        row = action(row, 'handoff', next_role='compute', next_host='compute1', next_step='detach')
        row = journal.claim(self.context, row['id'], expected_revision=row['revision'], handoff_generation=row['handoff']['generation'], step='detach', receiver=dict(role='compute', host='compute1', id='compute-owner'))
        intent = dict(binding=binding, baseline=baseline, metadata_before=common.canonical(metadata), frontend=reference, frontend_metadata=selector)
        return row, intent, metadata

    def test_generic_detach_seal_cannot_bypass_frontend_publisher(self):
        from nova.compute import device_mutation_repository as journal
        row, intent, metadata = self._frontend_detach_fixture()
        self.assertRaises(exception.DeviceMutationConflict, journal.seal, self.context, row['id'], expected_revision=row['revision'], owner=device_mutation.owner(row), phase='compute_volume_detach', intent=intent)

    def test_fixed_frontend_detach_seal_and_selected_metadata_commit(self):
        from nova.compute import device_mutation_contract as common
        from nova.compute import ordinary_frontend_metadata
        from nova.compute import device_mutation_repository as journal
        row, intent, metadata = self._frontend_detach_fixture()
        saved = objects.InstanceDeviceMutation.ordinary_frontend_detach_seal(self.context, row['id'], 'compute1', self.cell.uuid, row['revision'], device_mutation.owner(row), intent)
        self.assertEqual(intent, saved['phases']['compute_volume_detach']['intent']['arguments'])
        saved, grant = journal.dispatch(self.context, row['id'], expected_revision=saved['revision'], owner=device_mutation.owner(saved), phase='compute_volume_detach', intent_hash=saved['phases']['compute_volume_detach']['hash'])
        # A concurrent unrelated metadata update must survive the selected CAS.
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        instance.device_metadata.devices[1].tags = ['changed-unrelated']
        instance.device_metadata = objects.InstanceDeviceMetadata(devices=instance.device_metadata.devices); instance.save()
        fresh = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        self.assertEqual(['changed-unrelated'], fresh.device_metadata.devices[1].tags)
        after = ordinary_frontend_metadata.remove(metadata, intent['frontend_metadata'])
        completed = journal.write_volume_detach_state(self.context, row['id'], expected_revision=saved['revision'], owner=device_mutation.owner(saved), grant=grant, metadata_after=common.canonical(after))
        receipt = completed['phases']['compute_volume_detach']['local_receipts']['storage_detached']
        self.assertEqual('disk_frontend_v1', receipt['output']['metadata_mode'])
        stored = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        self.assertEqual([['changed-unrelated']], [entry.tags for entry in stored.device_metadata.devices])
        self.assertEqual([], list(objects.BlockDeviceMappingList.get_by_instance_uuid(self.context, uuids.instance)))

    def test_frontend_detach_publisher_current_order_and_binding_drift(self):
        from sqlalchemy import event
        row, intent, unused = self._frontend_detach_fixture()
        engine, sql, own_reads = db.get_engine(context=self.context), [], set()
        def capture(conn, cursor, statement, parameters, context_, executemany):
            sql.append(statement.lower())  # Never capture parameters/private CI.
            if ('from instance_device_mutations' in statement.lower() and
                    'where instance_device_mutations.id =' in statement.lower() and parameters == (row['id'],)):
                own_reads.add(len(sql) - 1)
        event.listen(engine, 'before_cursor_execute', capture)
        try:
            objects.InstanceDeviceMutation.ordinary_frontend_detach_seal(self.context, row['id'], 'compute1', self.cell.uuid, row['revision'], device_mutation.owner(row), intent)
        finally:
            event.remove(engine, 'before_cursor_execute', capture)
        barrier = next(i for i, text in enumerate(sql) if text.startswith('update services'))
        own = next(i for i, text in enumerate(sql) if i > barrier and 'from instances' in text)
        journals = [i for i, text in enumerate(sql) if i > barrier and 'from instance_device_mutations' in text]
        bdm = next(i for i, text in enumerate(sql) if i > barrier and 'from block_device_mapping' in text)
        self.assertLess(barrier, own); self.assertLess(own, min(journals))
        self.assertTrue(all(i < bdm or i in own_reads for i in journals))
        # Every journal read in the writer, including _locked's first row,
        # follows the explicit Instance lock; outside initial lookup is separate.

    def test_frontend_detach_publisher_refuses_current_attachment_and_history_drift(self):
        from nova.compute import ordinary_nvme_swap as contract
        row, intent, unused = self._frontend_detach_fixture()
        binding = intent['binding']
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, binding['volume_id'], uuids.instance)
        current.attachment_id = uuids.changed_attachment; current.save()
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_frontend_detach_seal, self.context, row['id'], 'compute1', self.cell.uuid, row['revision'], device_mutation.owner(row), intent)
        current.attachment_id = binding['attachment_id']; current.save()
        # Conflicting confirmed history is inserted via the same finite parser
        # fixture used by the current-reader tests, never an arbitrary bool.
        from nova.compute import device_mutation_repository as repository
        previous = repository.get(self.context, intent['frontend']['operation_id'], instance_uuid=uuids.instance, project_id='project')
        previous['id'] = uuids.conflicting_frontend
        phase = previous['phases'][contract.PHASE]
        phase['grant']['token_id'] = previous['id']
        previous['phase_results'][contract.PHASE]['grant']['token_id'] = previous['id']
        # Keep immutable request/grant validation exact by using existing helper
        # to mutate only the acknowledged output and its output hash.
        output = previous['phase_results'][contract.PHASE]['output']
        output['frontend']['serial'] = uuids.foreign_serial
        from nova.compute import device_mutation_contract as common
        previous['phase_results'][contract.PHASE]['output_hash'] = common.digest(output)
        contract.state(previous)
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            self._insert_frontend_record(previous)
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_frontend_detach_seal, self.context, row['id'], 'compute1', self.cell.uuid, row['revision'], device_mutation.owner(row), intent)

    def _current_metadata_source(self, bus='scsi', *, historical=False, duplicate=False):
        from lxml import etree
        from nova.compute import device_mutation_contract as common
        from nova.virt.libvirt import config, driver
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        bdm.device_name = '/dev/hdb' if bus == 'ide' else '/dev/sdb'
        bdm.disk_bus, bdm.tag = bus, 'data'
        bdm.save()
        self.request['arguments']['mountpoint'] = bdm.device_name
        self.before = storage_contract.bdm_binding(bdm)
        address = ('<address type="usb" bus="0" port="1"/>' if bus == 'usb' else
                   '<address type="drive" controller="0" bus="0" target="0" unit="1"/>')
        disk = etree.fromstring(('<disk type="block" device="disk"><source dev="/dev/old"/>'
            '<target dev="%s" bus="%s"/><serial>%s</serial>%s</disk>' %
            (bdm.device_name[5:], bus, uuids.unrelated_guest_serial, address)).encode())
        conf = config.LibvirtConfigGuestDisk(); conf.parse_dom(disk)
        generated = object.__new__(driver.LibvirtDriver)._build_disk_metadata(conf, {bdm.device_name[5:]: bdm})
        self.assertEqual(uuids.old_volume, generated.serial)
        self.assertFalse(generated.bus.obj_attr_is_set('address'))
        if historical:
            generated.serial = uuids.unproven_historical_volume
        devices = [generated]
        if duplicate:
            devices.append(objects.DiskMetadata(serial=uuids.old_volume, tags=['other'], bus=objects.SCSIDeviceBus()))
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        instance.device_metadata = objects.InstanceDeviceMetadata(devices=devices)
        instance.save()
        return common.metadata_value(instance.device_metadata.obj_to_primitive())

    def test_swap_publication_seals_actual_current_addressless_metadata_candidate(self):
        from nova.compute import device_mutation_contract as common
        original = self._current_metadata_source()
        self.wire()
        record = self.publish()
        correlation = record['action_receipts']['ordinary_nvme_swap']
        self.assertEqual(2, correlation['version'])
        self.assertEqual(dict(version=1,
            selector=dict(version=2, kind='SCSIDeviceBus', volume_id=uuids.old_volume, tag='data'),
            entry_hash=common.digest(original['nova_object.data']['devices'][0])), correlation['metadata_refresh'])
        self.assertEqual(correlation, record['phases']['legacy_nvme_swap']['intent']['correlation'])
        self.assertNotIn('DiskMetadata', jsonutils.dumps(record))
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [value['operation_id'] for value in reader.values])
        saved = self.transition(record, self.output())
        self.assertEqual('CONFIRMED', saved['phases']['legacy_nvme_swap']['state'])
        current = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        self.assertEqual(original, common.metadata_value(current.device_metadata.obj_to_primitive()))

    def _refreshed_metadata_output(self, original):
        from nova.compute import device_mutation_contract as common
        output = self.swapped_output()
        selected = original['nova_object.data']['devices'][0]
        refreshed = copy.deepcopy(selected)
        refreshed['nova_object.data']['serial'] = output['save_volume_id']
        output.update(version=4, nfs=None, frontend=dict(version=1,
            instance_uuid=uuids.instance, bdm_uuid=uuids.bdm,
            volume_id=output['save_volume_id'], attachment_id=uuids.new_attachment,
            target=self.request['arguments']['mountpoint'], serial=uuids.unrelated_guest_serial),
            metadata_refresh=dict(version=1, before_hash=common.digest(selected), after_hash=common.digest(refreshed)))
        return output, refreshed

    def test_atomic_swap_refreshes_only_selected_metadata_serial_with_bdm(self):
        from nova.compute import device_mutation_contract as common
        original = self._current_metadata_source()
        self.wire()
        record = self.publish()
        output, expected = self._refreshed_metadata_output(original)
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        peer = objects.NetworkInterfaceMetadata(mac='52:54:00:00:00:02', tags=['peer'])
        instance.device_metadata = objects.InstanceDeviceMetadata(devices=list(instance.device_metadata.devices) + [peer])
        instance.save()
        saved = self.save_swap(record, output)
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        actual = common.metadata_value(actual.device_metadata.obj_to_primitive())
        self.assertEqual(expected, actual['nova_object.data']['devices'][0])
        self.assertEqual(common.metadata_value(peer.obj_to_primitive()), actual['nova_object.data']['devices'][1])
        self.assertEqual(output, saved['phase_results']['legacy_nvme_swap']['output'])
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
        self.assertEqual(uuids.bdm, current.uuid)

    def test_captured_metadata_selected_drift_cannot_be_skipped_at_atomic_save(self):
        self._captured_metadata_save_refuses('drift')

    def test_captured_metadata_destination_uuid_collision_cannot_be_skipped(self):
        self._captured_metadata_save_refuses('destination')

    def _captured_metadata_save_refuses(self, mutation):
        original = self._current_metadata_source()
        self.wire()
        record = self.publish()
        output, unused = self._refreshed_metadata_output(original)
        current = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        devices = list(current.device_metadata.devices)
        if mutation == 'drift':
            devices[0].tags = ['changed']
        elif mutation == 'destination':
            devices.append(objects.DiskMetadata(serial=uuids.new_volume, tags=['other'], bus=objects.IDEDeviceBus()))
        current.device_metadata = objects.InstanceDeviceMetadata(devices=devices)
        current.save()
        self.assertRaises(exception.DeviceMutationConflict, self.save_swap, record, output)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        self.assertEqual(uuids.bdm, bdm.uuid)
        row = objects.InstanceDeviceMutation.get(self.context, record['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('DISPATCHED', row['phases']['legacy_nvme_swap']['state'])

    def test_atomic_metadata_bdm_and_receipt_roll_back_together(self):
        from nova.compute import device_mutation_contract as common
        from nova.db.main import device_mutation as journal
        original = self._current_metadata_source()
        self.wire()
        record = self.publish()
        output, unused = self._refreshed_metadata_output(original)
        original_cas = journal._cas
        reached = []
        def fail_cas(context, row, values):
            if row.id == record['id'] and values.get('status') == 'succeeded':
                bdm = context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).one()
                extra = context.session.query(models.InstanceExtra).filter_by(instance_uuid=uuids.instance).one()
                self.assertEqual(uuids.new_volume, bdm.volume_id)
                self.assertEqual(uuids.new_volume, jsonutils.loads(extra.device_metadata)['nova_object.data']['devices'][0]['nova_object.data']['serial'])
                reached.append('both-flushed-before-receipt')
                raise exception.DeviceMutationConflict()
            return original_cas(context, row, values)
        with mock.patch.object(journal, '_cas', side_effect=fail_cas):
            self.assertRaises(exception.DeviceMutationConflict, self.save_swap, record, output)
        self.assertEqual(['both-flushed-before-receipt'], reached)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        self.assertEqual(uuids.old_attachment, current.attachment_id)
        fresh = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        self.assertEqual(original, common.metadata_value(fresh.device_metadata.obj_to_primitive()))
        row = objects.InstanceDeviceMutation.get(self.context, record['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('DISPATCHED', row['phases']['legacy_nvme_swap']['state'])
        self.assertEqual({}, row['phase_results'])

    def test_captured_metadata_database_rejects_output_downgrade_and_forged_after_hash(self):
        original = self._current_metadata_source()
        self.wire()
        record = self.publish()
        self.assertRaises(exception.DeviceMutationConflict, self.save_swap, record, self.swapped_output())
        output, unused = self._refreshed_metadata_output(original)
        output['metadata_refresh']['after_hash'] = 'f' * 64
        self.assertRaises(exception.DeviceMutationConflict, self.save_swap, record, output)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.old_volume, uuids.instance)
        self.assertEqual(uuids.old_attachment, current.attachment_id)

    def test_initial_historical_and_ambiguous_metadata_keep_not_nvme_unchanged(self):
        from nova.compute import device_mutation_contract as common
        for index, kwargs in enumerate((dict(historical=True), dict(duplicate=True))):
            with self.subTest(profile=kwargs):
                original = self._current_metadata_source(**kwargs)
                if index == 0:
                    self.wire()
                record = self.publish(uuids.historical_operation if index == 0 else uuids.ambiguous_operation)
                self.assertEqual(1, record['action_receipts']['ordinary_nvme_swap']['version'])
                saved = self.transition(record, self.output())
                self.assertEqual('CONFIRMED', saved['phases']['legacy_nvme_swap']['state'])
                current = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
                self.assertEqual(original, common.metadata_value(current.device_metadata.obj_to_primitive()))

    def test_sequential_swaps_capture_current_refreshed_metadata_not_original_uuid(self):
        from nova.compute import device_mutation_contract as common
        original = self._current_metadata_source()
        self.wire()
        first = self.publish()
        output, expected = self._refreshed_metadata_output(original)
        self.save_swap(first, output)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.new_volume, uuids.instance)
        self.before = storage_contract.bdm_binding(current)
        self.request['consumer'].update(old_volume_id=uuids.new_volume, new_volume_id=uuids.third_volume)
        self.request['footprint']['keys'] = [['all_host', '*'], ['md_parent', '/dev/md']] + [list(key) for key in sorted({('volume', uuids.new_volume), ('volume', uuids.third_volume)})]
        self.request['arguments']['new_attachment_id'] = uuids.third_attachment
        second = self.publish(uuids.second_operation)
        selected = second['action_receipts']['ordinary_nvme_swap']['metadata_refresh']
        self.assertEqual(uuids.new_volume, selected['selector']['volume_id'])
        self.assertEqual(common.digest(expected), selected['entry_hash'])
        current_metadata = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        value = common.metadata_value(current_metadata.device_metadata.obj_to_primitive())
        output, unused = self._refreshed_metadata_output(value)
        output['old_protocol'] = 'nvmeof'
        output['frontend']['attachment_id'] = uuids.third_attachment
        saved = self.save_swap(second, output)
        fresh = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        self.assertEqual([uuids.third_volume], [entry.serial for entry in fresh.device_metadata.devices])
        self.assertEqual('CONFIRMED', saved['phases']['legacy_nvme_swap']['state'])
