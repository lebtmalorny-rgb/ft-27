# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Swap lifetime exclusions, not native execution or device identity proof."""
import copy

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception, test
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as resources
from nova.compute import volume_secret_contract as secrets


class SwapContractTest(test.NoDBTestCase):
    def record(self):
        request = dict(version=1, action='swap', source_cell_uuid=uuids.cell,
            consumer=dict(instance_uuid=uuids.instance, project_id='project',
                old_volume_id=uuids.old_volume, new_volume_id=uuids.new_volume,
                bdm_uuid=uuids.bdm),
            footprint=dict(version=1, keys=sorted([
                ['all_host', '*'], ['md_parent', '/dev/md'],
                ['volume', uuids.old_volume], ['volume', uuids.new_volume]])),
            arguments=dict(mountpoint='/dev/vdb', new_attachment_id=uuids.new_attachment,
                           resize_to=0, is_cinder_migration=False))
        correlation = dict(version=1, kind='swap_call', bdm_uuid=uuids.bdm,
            old_volume_id=uuids.old_volume, old_attachment_id=uuids.old_attachment,
            old_protocol='fibre_channel')
        record = dict(id=uuids.operation, instance_uuid=uuids.instance, project_id='project',
            kind='ordinary_nvme_swap', flow_version=1, request=request,
            request_hash=common.digest(request), admitted_host='compute1', admission_generation=1,
            revision=1, owner_generation=1, owner_role='compute', owner_id=uuids.executor,
            owner_host='compute1', status='running', closed_at=None, phase_results={},
            action_receipts=dict(ordinary_nvme_swap=correlation))
        intent = dict(version=1, action='swap', request=copy.deepcopy(request),
                      correlation=copy.deepcopy(correlation))
        grant = dict(id=uuids.grant, token_id=record['id'], phase='legacy_nvme_swap',
                     seal_hash=common.digest(intent), revision=1, owner_generation=1)
        record['phases'] = dict(legacy_nvme_swap=dict(state='DISPATCHED', intent=intent,
            hash=common.digest(intent), grant=grant))
        return record

    def confirm(self, record, output):
        state = record['phases']['legacy_nvme_swap']; state['state'] = 'CONFIRMED'
        record['phase_results']['legacy_nvme_swap'] = dict(output=output,
            output_hash=common.digest(output), seal_hash=state['hash'],
            grant=copy.deepcopy(state['grant']), dispatch_revision=1, owner_generation=1)

    def test_frontend_v3_is_closed_current_binding_association(self):
        from nova.compute import ordinary_nvme_swap as swap
        record = self.record()
        front = dict(version=1, instance_uuid=uuids.instance, bdm_uuid=uuids.bdm,
            volume_id=uuids.new_volume, attachment_id=uuids.new_attachment,
            target='/dev/vdb', serial=uuids.old_volume)
        output = dict(version=3, completed=True, disposition='swapped',
            old_protocol='fibre_channel', new_protocol='nvmeof', save_volume_id=uuids.new_volume,
            nfs=None, frontend=front)
        swap.validate_output(record, output)
        for key, value in (('bdm_uuid', uuids.foreign), ('target', '/dev/vdc'),
                           ('attachment_id', uuids.foreign), ('volume_id', uuids.old_volume),
                           ('serial', ''), ('version', True)):
            changed = copy.deepcopy(output); changed['frontend'][key] = value
            self.assertRaises(exception.DeviceMutationConflict, swap.validate_output, record, changed)
        output['frontend']['serial'] = None
        self.confirm(record, output)
        self.assertEqual([], resources.pending(record))

    def test_frontend_disk_requires_unique_target_and_present_serial(self):
        from nova.compute import ordinary_nvme_swap as swap
        record = self.record()
        front = dict(version=1, instance_uuid=uuids.instance, bdm_uuid=uuids.bdm,
            volume_id=uuids.new_volume, attachment_id=uuids.new_attachment,
            target='/dev/vdb', serial=uuids.old_volume)
        ref = dict(operation_id=record['id'], grant=record['phases']['legacy_nvme_swap']['grant'], frontend=front)
        binding = dict(instance_uuid=uuids.instance, uuid=uuids.bdm,
            volume_id=uuids.new_volume, attachment_id=uuids.new_attachment, device_name='/dev/vdb')
        disk = '<disk><target dev="vdb"/><serial>%s</serial></disk>' % uuids.old_volume
        xml = '<domain><devices>%s</devices></domain>'
        swap.frontend_disk(ref, binding, xml % disk)
        for other in (disk, disk.replace('vdb', 'vdc')):
            self.assertRaises(exception.DeviceMutationConflict, swap.frontend_disk,
                              ref, binding, xml % (disk + other))
        self.assertRaises(exception.DeviceMutationConflict, swap.frontend_disk,
                          ref, binding, xml % disk.replace(uuids.old_volume, uuids.new_volume))
        ref['frontend']['serial'] = None
        absent = '<disk><target dev="vdb"/></disk>'
        swap.frontend_disk(ref, binding, xml % (absent + absent.replace('vdb', 'vdc')))
        self.assertRaises(exception.DeviceMutationConflict, swap.frontend_disk,
                          ref, binding, xml % disk)

    def test_discovery_and_closed_unknown_keep_both_secrets_and_host_exclusion(self):
        record = self.record()
        self.assertEqual(({uuids.old_volume, uuids.new_volume}, False), secrets.exclusion(record))
        value, = resources.pending(record)
        resources.validate(value)
        self.assertEqual(4, value['version'])
        self.assertEqual('swap', value['slot'])
        self.assertIn(['all_host', '*'], value['keys'])
        self.assertIn(['md_parent', '/dev/md'], value['keys'])
        record['status'], record['closed_at'] = 'succeeded', 'not-authority'
        record['phases']['legacy_nvme_swap']['state'] = 'UNKNOWN'
        self.assertEqual([value], resources.pending(record))
        self.assertEqual(({uuids.old_volume, uuids.new_volume}, False), secrets.exclusion(record))

    def test_only_positive_known_protocols_and_exact_grant_release_not_nvme(self):
        record = self.record()
        output = dict(version=1, completed=True, disposition='not_nvme',
            old_protocol='fibre_channel', new_protocol='rbd', save_volume_id=None)
        self.confirm(record, output)
        self.assertEqual([], resources.pending(record))
        self.assertEqual((set(), False), secrets.exclusion(record))
        for field, value in (('new_protocol', 'nvmeof'), ('new_protocol', 'unknown'),
                             ('old_protocol', 'iscsi'), ('completed', 1),
                             ('save_volume_id', uuids.new_volume)):
            changed = self.record(); bad = dict(output, **{field: value})
            self.confirm(changed, bad)
            self.assertRaises(exception.DeviceMutationConflict, resources.pending, changed)
        record['phase_results']['legacy_nvme_swap']['grant']['id'] = uuids.foreign
        self.assertRaises(exception.DeviceMutationConflict, resources.pending, record)

    def test_committed_discovery_release_needs_exact_original_owner_local_ack(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime
        record = self.record()
        phase = record['phases']['legacy_nvme_swap']
        scope = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        state = runtime.State()
        state.register('compute1', record, scope)
        values = resources.pending(record)
        output = scope.run(lambda: dict(version=1, completed=True, disposition='not_nvme',
            old_protocol='fibre_channel', new_protocol='rbd', save_volume_id=None))
        self.confirm(record, output)
        self.assertEqual([], resources.pending(record))
        self.assertRaises(exception.DeviceMutationConflict, state.require_available, 'compute1', values)
        owner = scope._owner_thread; scope._owner_thread = -1
        self.assertRaises(exception.DeviceMutationConflict, state.acknowledge, 'compute1', record, scope, output)
        scope._owner_thread = owner
        state.acknowledge('compute1', record, scope, output)
        state.require_available('compute1', values)

    def test_unresolved_swap_excludes_mount_consumers_without_fabricated_path(self):
        from nova.compute import share_reservations
        record = self.record()
        values = share_reservations.pending(record)
        self.assertEqual(1, len(values))
        value = values[0]
        self.assertEqual('ordinary_nvme_swap', value['kind'])
        self.assertIs(True, value['potential_host_mount'])
        self.assertNotIn('path', value)
        self.assertNotIn('anchor', value)
        self.assertNotIn('mapping_uuid', value)
        share_reservations.validate(value)
        reader = share_reservations.Reader(None, 'compute1')
        reader.cell_uuid, reader.values = uuids.cell, values
        self.assertRaises(exception.DeviceMutationConflict, reader.require_unreserved, '/var/lib/nova/mnt/another')
        reader.require_available('/var/lib/nova/mnt/another', record)
        record['status'], record['closed_at'] = 'succeeded', 'not-settlement'
        record['phases']['legacy_nvme_swap']['state'] = 'UNKNOWN'
        reader.values = share_reservations.pending(record)
        self.assertRaises(exception.DeviceMutationConflict, reader.require_available,
                          '/var/lib/nova/mnt/another', record)
        cleared = self.record()
        self.confirm(cleared, dict(version=1, completed=True, disposition='not_nvme',
            old_protocol='fibre_channel', new_protocol='rbd', save_volume_id=None))
        self.assertEqual([], share_reservations.pending(cleared))

    def test_mount_refresh_retains_swap_local_lost_ack_after_durable_confirmation(self):
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import lun_startup, ordinary_md_runtime as runtime, share_reservations
        from nova.virt.libvirt.volume import mount
        record = self.record()
        phase = record['phases']['legacy_nvme_swap']
        scope = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        state = runtime.State(); state.register('compute1', record, scope)
        output = scope.run(lambda: dict(version=1, completed=True, disposition='not_nvme',
            old_protocol='fibre_channel', new_protocol='rbd', save_volume_id=None))
        self.confirm(record, output)
        reader = share_reservations.Reader(None, 'compute1')
        reader.cell_uuid = uuids.cell
        singleton = mount._HostMountStateManager(); singleton.reservation_reader = reader
        with mock.patch.object(runtime, 'STATE', state), mock.patch.object(reader, 'refresh'):
            self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                              'compute1', '/another/mount')
            singleton.host_down()
            self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                              'compute1', '/another/mount')
            state.acknowledge('compute1', record, scope, output)
            singleton.refresh_reservations('compute1', '/another/mount')

    def test_confirmed_ack_validation_retains_local_exclusion_until_retirement(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime
        record = self.record(); phase = record['phases']['legacy_nvme_swap']
        scope = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        state = runtime.State(); state.register('compute1', record, scope)
        output = scope.run(lambda: dict(version=1, completed=True, disposition='not_nvme',
            old_protocol='fibre_channel', new_protocol='rbd', save_volume_id=None))
        self.confirm(record, output)
        state.validate_ack('compute1', record, scope, output)
        self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1')
        impostor = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        impostor.run(lambda: output)
        self.assertRaises(exception.DeviceMutationConflict, state.validate_ack,
                          'compute1', record, impostor, output)
        bad = copy.deepcopy(record); bad['phase_results']['legacy_nvme_swap']['grant']['id'] = uuids.other_grant
        self.assertRaises(exception.DeviceMutationConflict, state.validate_ack,
                          'compute1', bad, scope, output)
        state.acknowledge('compute1', record, scope, output)
        state.require_mount_available('compute1')

    def test_mount_local_override_requires_exact_active_registered_invocation(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime
        record = self.record(); phase = record['phases']['legacy_nvme_swap']
        scope = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        state = runtime.State(); state.register('compute1', record, scope)
        impostor = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        def run():
            state.require_mount_available('compute1', scope)
            self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1', impostor)
            self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1', copy.deepcopy(record))
            owner = scope._owner_thread; scope._owner_thread = -1
            self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1', scope)
            scope._owner_thread = owner
        scope.run(run)
        self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1', scope)

    def nfs_output(self):
        record = self.record()
        record['action_receipts']['ordinary_nvme_swap']['old_protocol'] = 'nvmeof'
        reference = dict(version=1, kind='ordinary_nfs_swap', host='compute1',
            instance_uuid=uuids.instance, bdm_uuid=uuids.bdm, volume_id=uuids.new_volume,
            attachment_id=uuids.new_attachment, target='/dev/vdb', serial=uuids.old_volume,
            source='/mnt/nfs/volume-new', export='server.example:/export', format='raw')
        resource = dict(file=dict(dev=11, ino=42, mount_id=9), mount=dict(id=9, parent=1,
            device=[0, 11], root='/', mountpoint='/mnt/nfs', fstype='nfs4', export=reference['export']))
        output = dict(version=2, completed=True, disposition='swapped', old_protocol='nvmeof',
            new_protocol='nfs', save_volume_id=uuids.new_volume,
            nfs=dict(version=1, old=None, new=dict(reference=reference, resource=resource, outcome='mounted')))
        return record, output

    def test_optional_nfs_output_keeps_original_serial_and_exact_current_binding(self):
        from nova.compute import ordinary_nvme_swap
        record, output = self.nfs_output()
        ordinary_nvme_swap.validate_output(record, output)
        self.assertNotEqual(output['save_volume_id'], output['nfs']['new']['reference']['serial'])
        for target in ('/dev/sdb', '/dev/vdb'):
            record['request']['arguments']['mountpoint'] = target
            record['request_hash'] = common.digest(record['request'])
            output['nfs']['new']['reference']['target'] = target
            ordinary_nvme_swap.validate_output(record, output)
        for name, value in (('volume_id', uuids.foreign), ('target', '/dev/vdc'),
                            ('source', '/mnt/nfs/../foreign'), ('attachment_id', uuids.foreign),
                            ('export', 'user:password@server:/export'), ('connection_info', {})):
            bad = copy.deepcopy(output); bad['nfs']['new']['reference'][name] = value
            self.assertRaises(exception.DeviceMutationConflict, ordinary_nvme_swap.validate_output, record, bad)
        for mutation in ('missing', 'non_nfs', 'mount_id', 'outcome'):
            bad = copy.deepcopy(output)
            if mutation == 'missing': bad['nfs']['new'] = None
            elif mutation == 'non_nfs': bad['new_protocol'] = 'rbd'
            elif mutation == 'mount_id': bad['nfs']['new']['resource']['file']['mount_id'] += 1
            else: bad['nfs']['new']['outcome'] = 'retained'
            self.assertRaises(exception.DeviceMutationConflict, ordinary_nvme_swap.validate_output, record, bad)

    def metadata_record(self):
        record = self.record()
        correlation = record['action_receipts']['ordinary_nvme_swap']
        correlation.update(version=2, metadata_refresh=dict(version=1,
            selector=dict(version=2, kind='SCSIDeviceBus', volume_id=uuids.old_volume, tag='data'),
            entry_hash='a' * 64))
        phase = record['phases']['legacy_nvme_swap']
        phase['intent']['correlation'] = copy.deepcopy(correlation)
        phase['hash'] = phase['grant']['seal_hash'] = common.digest(phase['intent'])
        return record

    def metadata_output(self):
        return dict(version=4, completed=True, disposition='swapped',
            old_protocol='fibre_channel', new_protocol='nvmeof', save_volume_id=uuids.new_volume,
            nfs=None, frontend=dict(version=1, instance_uuid=uuids.instance, bdm_uuid=uuids.bdm,
                volume_id=uuids.new_volume, attachment_id=uuids.new_attachment, target='/dev/vdb', serial=None),
            metadata_refresh=dict(version=1, before_hash='a' * 64, after_hash='b' * 64))

    def test_captured_metadata_requires_v4_and_cannot_downgrade_or_forge_source_hash(self):
        from nova.compute import ordinary_nvme_swap as swap
        record, output = self.metadata_record(), self.metadata_output()
        swap.validate_output(record, output)
        pending = resources.pending(record)
        self.assertEqual(1, len(pending))
        self.assertEqual(({uuids.old_volume, uuids.new_volume}, False), secrets.exclusion(record))
        for version in (1, 3):
            bad = {key: value for key, value in output.items() if key != 'metadata_refresh'}
            bad['version'] = version
            if version == 1:
                bad.pop('nfs'); bad.pop('frontend')
            self.assertRaises(exception.DeviceMutationConflict, swap.validate_output, record, bad)
        for mutate in (lambda value: value['metadata_refresh'].update(before_hash='c' * 64),
                       lambda value: value['metadata_refresh'].update(after_hash='not-a-hash'),
                       lambda value: value['metadata_refresh'].update(version=True)):
            bad = copy.deepcopy(output); mutate(bad)
            self.assertRaises(exception.DeviceMutationConflict, swap.validate_output, record, bad)
        self.assertRaises(exception.DeviceMutationConflict, swap.validate_output, self.record(), output)
        self.confirm(record, output)
        self.assertEqual([], resources.pending(record))

    def test_captured_metadata_does_not_change_positive_non_nvme_completion(self):
        record = self.metadata_record()
        self.confirm(record, dict(version=1, completed=True, disposition='not_nvme',
            old_protocol='fibre_channel', new_protocol='rbd', save_volume_id=None))
        self.assertEqual([], resources.pending(record))
        self.assertEqual((set(), False), secrets.exclusion(record))
