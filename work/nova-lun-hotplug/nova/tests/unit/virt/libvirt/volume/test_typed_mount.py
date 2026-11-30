# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Distinct protected share/BDM mount users; native mount leaves are fake."""
from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test
from nova.compute import storage_contract
from nova.tests.unit.virt.libvirt.volume.test_owned_share_mount import Child
from nova.virt.libvirt import config
from nova.virt.libvirt import share_mount
from nova.virt.libvirt.volume import mount


class OrdinaryNfsReference:
    def __init__(self):
        self.ci = dict(driver_volume_type='nfs', serial=uuids.volume, data=dict(
            export='server:/share', name=uuids.share, device_path='/mnt/share/' + uuids.share,
            format='raw'))
        binding = dict.fromkeys(storage_contract.BDM_FIELDS)
        binding.update(uuid=uuids.bdm, instance_uuid=uuids.instance, volume_id=uuids.volume,
            attachment_id=uuids.attachment, device_name='/dev/vdb', disk_bus='virtio',
            device_type='disk', source_type='volume', destination_type='volume',
            delete_on_termination=False, volume_size=1, connection_info=self.ci)
        self.intent = dict(version=1, resource_kind='ordinary_nfs_bdm', action='mount',
            instance_uuid=uuids.instance, host='compute1', operation_id=uuids.operation,
            binding=binding, connection_info=self.ci, mountpoint='/mnt/share', options=[])
        self.mounted = dict(mountpoint='/mnt/share', export='server:/share', fstype='nfs')
        self.result = dict(outcome='mounted', mount=self.mounted, bdm_uuid=uuids.bdm,
            instance_uuid=uuids.instance, resource=dict(host='compute1', mountpoint='/mnt/share'))

    def disk(self):
        disk = config.LibvirtConfigGuestDisk()
        disk.source_type, disk.source_device = 'file', 'disk'
        disk.source_path = self.ci['data']['device_path']
        disk.target_dev, disk.target_bus = 'vdb', 'virtio'
        disk.serial, disk.driver_format = uuids.volume, 'raw'
        return disk


class TypedMountTest(test.NoDBTestCase):
    def test_same_name_share_and_bdm_restore_as_distinct_users(self):
        bdm, share = OrdinaryNfsReference(), Child('mount')
        manager = mount._HostMountStateManager()
        manager.restore_owned([(bdm.intent, bdm.result),
            (share.intent, share_mount.result(share.intent, 'mounted', bdm.mounted))], 'compute1')
        manager.host_up(SimpleNamespace(list_guests=lambda **kw: []))
        point = manager.state.mountpoints['/mnt/share']
        self.assertEqual(2, len(point.references))
        self.assertEqual(set(), point.attachments)
        child = Child('umount')
        with mock.patch.object(mount, 'read_mount', return_value=bdm.mounted), mock.patch(
                'nova.privsep.fs.umount_once') as native:
            result = manager.state.umount(uuids.share, '/mnt/share',
                SimpleNamespace(uuid=uuids.instance, host='compute1'), mutation_scope=child)
        child.acknowledge(manager.state, result)
        self.assertEqual('retained', result['outcome'])
        native.assert_not_called()
        self.assertEqual(1, len(point.references))

    def test_unscoped_matching_removal_refuses_without_count_mutation(self):
        bdm = OrdinaryNfsReference()
        manager = mount._HostMountStateManager()
        manager.restore_owned([(bdm.intent, bdm.result)], 'compute1')
        manager.host_up(SimpleNamespace(list_guests=lambda **kw: []))
        point = manager.state.mountpoints['/mnt/share']
        point.add_attachment(uuids.share, uuids.instance)
        self.assertRaises(exception.DeviceMutationConflict, manager.state.umount,
                          uuids.share, '/mnt/share', SimpleNamespace(uuid=uuids.instance))
        self.assertEqual({(uuids.share, uuids.instance)}, point.attachments)
        self.assertEqual(1, len(point.references))

    def test_inventory_correlates_only_exact_current_bdm_disk(self):
        bdm = OrdinaryNfsReference()
        for foreign in (False, True):
            manager = mount._HostMountStateManager()
            manager.restore_owned([(bdm.intent, bdm.result)], 'compute1')
            disk = bdm.disk()
            if foreign:
                disk.serial = uuids.other_volume
            guest = SimpleNamespace(uuid=uuids.instance, get_all_disks=lambda: [disk])
            with mock.patch.object(mount.os.path, 'ismount', return_value=True):
                manager.host_up(SimpleNamespace(list_guests=lambda **kw: [guest]))
            point = manager.state.mountpoints['/mnt/share']
            self.assertEqual(foreign, point.other_users(bdm.intent))
            point.remove_reference(bdm.intent)
            self.assertEqual(foreign, point.in_use())

    def test_all_unknown_children_on_same_resource_keep_each_typed_reference(self):
        bdm, share = OrdinaryNfsReference(), Child('mount')
        manager = mount._HostMountStateManager()
        child = Child('mount')
        child.intent = bdm.intent
        manager.restore_lifecycle([], [child.pending, share.pending], 'compute1')
        manager.host_up(SimpleNamespace(list_guests=lambda **kw: []))
        point = manager.state.mountpoints['/mnt/share']
        self.assertEqual(2, len(point.references))
        self.assertEqual(2, len(manager.pending_resources()))
        self.assertRaises(exception.DeviceMutationConflict, manager.state.umount,
            uuids.share, '/mnt/share', SimpleNamespace(uuid=uuids.instance, host='compute1'),
            mutation_scope=Child('umount'))

    def test_equal_share_intents_keep_distinct_grants_until_exact_ack(self):
        first, second = Child('mount'), Child('mount')
        manager = mount._HostMountStateManager()
        manager.restore_lifecycle([], [first.pending, second.pending], 'compute1')
        manager.host_up(SimpleNamespace(list_guests=lambda **kw: []))
        point = manager.state.mountpoints['/mnt/share']
        mounted = share_mount.expected_mount(first.intent)
        point.identity = mounted
        result = share_mount.result(first.intent, 'mounted', mounted)
        self.assertEqual(2, len(manager.pending_resources()))
        first.acknowledge(manager.state, result)
        self.assertEqual([second.pending], manager.pending_resources())
        self.assertEqual(1, len(point.references))
        self.assertRaises(exception.DeviceMutationConflict, first.acknowledge, manager.state, result)
        self.assertEqual([second.pending], manager.pending_resources())
        second.acknowledge(manager.state, result)
        self.assertEqual([], manager.pending_resources())
        self.assertEqual(1, len(point.references))

    def test_ack_substitution_cannot_change_pending_or_reference(self):
        import copy
        first, foreign = Child('mount'), Child('mount')
        manager = mount._HostMountStateManager()
        manager.restore_lifecycle([], [first.pending], 'compute1')
        manager.host_up(SimpleNamespace(list_guests=lambda **kw: []))
        point = manager.state.mountpoints['/mnt/share']
        mounted = share_mount.expected_mount(first.intent)
        point.identity = mounted
        result = share_mount.result(first.intent, 'mounted', mounted)
        original = first.confirmed(result)
        candidates = []
        changed = copy.deepcopy(original)
        changed['phase_results'][first.grant['phase']]['output_hash'] = '0' * 64
        candidates.append((changed, first.grant, result))
        candidates.append((foreign.confirmed(result), foreign.grant, result))
        changed = copy.deepcopy(original)
        changed['phases'][first.grant['phase']]['state'] = 'DISPATCHED'
        candidates.append((changed, first.grant, result))
        changed = copy.deepcopy(original)
        changed['instance_uuid'] = uuids.other
        candidates.append((changed, first.grant, result))
        for record, grant, output in candidates:
            self.assertRaises(exception.DeviceMutationConflict, manager.state.acknowledge, record, grant, output)
            self.assertEqual([first.pending], manager.pending_resources())
            self.assertEqual(1, len(point.references))

    def test_unknown_first_mount_keeps_typed_user_before_native_send(self):
        state = mount._HostMountState(SimpleNamespace(list_guests=lambda **kw: []), 0)
        scope = Child('mount')
        def uncertain(*args):
            self.assertEqual(1, len(state.mountpoints['/mnt/share'].references))
            raise TimeoutError('mount uncertain')
        with mock.patch.object(mount, 'read_mount', return_value=None), mock.patch.object(
                mount.fileutils, 'ensure_tree'), mock.patch('nova.privsep.fs.mount', side_effect=uncertain) as native:
            self.assertRaises(TimeoutError, state.mount, 'nfs', 'server:/share', uuids.share,
                '/mnt/share', SimpleNamespace(uuid=uuids.instance, host='compute1'), [], mutation_scope=scope)
        native.assert_called_once()
        self.assertEqual(1, len(state.mountpoints['/mnt/share'].references))
        self.assertIn('/mnt/share', state.pending_mounts)
