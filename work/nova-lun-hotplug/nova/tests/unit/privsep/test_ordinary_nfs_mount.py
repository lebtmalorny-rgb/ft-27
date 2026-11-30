# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed NFS normal removal with fake kernel/FD/graph peers only."""
import copy
import importlib
import os
import stat
from unittest import mock

from nova import exception, test
from nova.tests.unit.privsep import test_ordinary_nfs_tables as table_tests


class NfsMountTest(test.NoDBTestCase):
    def peer(self, fstype='nfs4'):
        native = importlib.import_module('nova.privsep.ordinary_nfs_mount')
        tables, nodes, fds, epoch, calls = table_tests.NfsTablesTest.peer(self)
        from nova.privsep import ceph_mount_observation as observed
        from nova.privsep import ordinary_nfs_graph as graph
        for path, ino, minor, unique in (('/nova', 200, 3, 3),
                                         ('/nova/share', 201, 11, 77)):
            nodes[path] = dict(identity=dict(mode=stat.S_IFDIR | 0o755,
                uid=0, gid=0, device=[0, minor], ino=ino,
                mount_unique_id=2**32 + unique), data=b'', link=None, proc=False)
        mounted = dict(id=77, parent=20, device=[0, 11], root='/',
                       mountpoint='/nova/share', fstype=fstype, export='server:/share')
        policy = dict(mount=mounted, mount_options='rw,relatime', optional=[],
                      super_options='rw,vers=4.2' if fstype == 'nfs4' else 'rw,vers=3')
        before = dict(version=1, policy=policy, graph=dict(version=1,
            source='/nova/share/volume', encrypted=False, control=None,
            mount=copy.deepcopy(mounted), directory=dict(path='/nova/share',
                resolved='/nova/share', file=dict(dev=os.makedev(0, 11), ino=201, mount_id=77)),
            nodes=[dict(name='volume', format='raw', file=dict(dev=os.makedev(0, 11),
                ino=250, mount_id=77), physical_size=4096, container=None,
                header=None, dirty=None, backing=None)]))
        parent = dict(version=1, boot_id=epoch['boot_id'], namespace=epoch['namespace'],
            mount_unique_id=2**32 + 3, mount=dict(version=1, id=20, parent=1,
                device=[0, 3], root='/', mountpoint='/nova', mount_options=['rw', 'relatime'],
                propagation=[], fstype='ext4'))
        state = dict(mounted=True, child=False, sends=[], loss=False, table_drift=False,
                     parent_drift=False, remain=False, parent=parent)
        def kernel(path):
            if path.startswith('/proc/self/fdinfo/'):
                selected = fds[int(path.rsplit('/', 1)[1])][1]
                return 'mnt_id:\t%d\n' % (77 if selected == '/nova/share' else 20)
            self.assertEqual('/proc/self/mountinfo', path)
            rows = '20 1 0:3 / /nova rw,relatime - ext4 /dev/fake rw\n'
            if state['mounted']:
                rows += '77 20 0:11 / /nova/share rw,relatime - %s server:/share %s\n' % (fstype, policy['super_options'])
            if state['child']:
                rows += '78 77 0:12 / /nova/share/child rw - tmpfs tmpfs rw\n'
            return rows
        self.stub_out('nova.privsep.ordinary_nfs_graph._kernel_text', kernel)
        self.stub_out('nova.privsep.ceph_mount_observation.kernel._uname', lambda: {})
        self.stub_out('nova.privsep.ceph_mount_observation.parent', lambda fd: copy.deepcopy(parent))
        self.stub_out('nova.privsep.ordinary_nfs_graph._observe_swap', lambda *args: copy.deepcopy(before))
        def send(fd, component):
            self.assertEqual('/nova', fds[fd][1])
            self.assertEqual('share', component)
            self.assertFalse(any(item[0]['identity']['mount_unique_id'] == 2**32 + 77 for item in fds.values()))
            state['sends'].append((component, 8))
            if not state['remain']:
                state['mounted'] = False
            if state['loss']:
                raise TimeoutError('private-native-canary')
            if state['table_drift']:
                nodes['/run/mount/utab']['data'] = b'TARGET=/another OPTS=private-native-canary\n'
            if state['parent_drift']:
                parent['mount_unique_id'] += 1
        self.stub_out('nova.privsep.ordinary_nfs_mount._umount_once', send)
        self.stub_out('nova.privsep.sys_admin_pctxt.client_mode', False)
        return native, before, nodes, fds, epoch, state

    def test_actual_fixed_leaf_closes_target_before_one_normal_remove(self):
        native, before, nodes, fds, epoch, state = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            witness = native.inspect_remove(before)
            self.assertEqual(2**32 + 77, witness['directory']['mount_unique_id'])
            self.assertFalse(fds)
            self.assertEqual(dict(outcome='unmounted'), native.umount_owned(before, witness))
            self.assertEqual([('share', 8)], state['sends'])
            self.assertFalse(fds)
            self.assertRaises(exception.DeviceMutationConflict, native.umount_owned, before, witness)
            self.assertEqual(1, len(state['sends']))

    def test_settled_recheck_rejects_parent_table_and_empty_inventory_without_old_file(self):
        native, before, nodes, fds, epoch, state = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            witness = native.inspect_remove(before)
            native.umount_owned(before, witness)
            with mock.patch.object(native.graph, '_observe_swap', side_effect=AssertionError('old file reopened')):
                self.assertEqual({'outcome': 'unmounted'}, native.verify_removed(before, witness))
                original_parent = copy.deepcopy(state['parent'])
                state['parent']['mount_unique_id'] += 1
                self.assertRaises(exception.DeviceMutationConflict, native.verify_removed, before, witness)
                state['parent'].update(original_parent)
                original_table = nodes['/run/mount/utab']['data']
                nodes['/run/mount/utab']['data'] = b'TARGET=/nova/share OPTS=private-canary\n'
                self.assertRaises(exception.DeviceMutationConflict, native.verify_removed, before, witness)
                nodes['/run/mount/utab']['data'] = original_table
                with mock.patch.object(native.graph, '_kernel_text', return_value=''):
                    self.assertRaises(exception.DeviceMutationConflict, native.verify_removed, before, witness)
            self.assertEqual([('share', 8)], state['sends'])
        self.assertFalse(fds)

    def test_actual_nfs3_uses_same_local_removal_without_mountd(self):
        native, before, nodes, fds, epoch, state = self.peer('nfs')
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            witness = native.inspect_remove(before)
            self.assertEqual(dict(outcome='unmounted'), native.umount_owned(before, witness))
            self.assertEqual([('share', 8)], state['sends'])
        self.assertFalse(fds)

    def test_lost_owned_result_never_adopts_later_absence(self):
        native, before, nodes, fds, epoch, state = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            witness = native.inspect_remove(before)
            state['loss'] = True
            error = self.assertRaises(exception.DeviceMutationConflict, native.umount_owned, before, witness)
            self.assertNotIn('private-native-canary', str(error))
            self.assertRaises(exception.DeviceMutationConflict, native.umount_owned, before, witness)
        self.assertEqual(1, len(state['sends']))
        self.assertFalse(fds)

    def test_preflight_target_table_children_or_propagation_never_sends(self):
        native, before, nodes, fds, epoch, state = self.peer()
        original = copy.deepcopy(before)
        raw = nodes['/run/mount/utab']['data']
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            for reason in ('table', 'child', 'parent-propagation', 'target-propagation'):
                with self.subTest(reason=reason):
                    before.clear(); before.update(copy.deepcopy(original))
                    state['child'] = reason == 'child'
                    state['parent']['mount']['propagation'] = ['shared:42'] if reason == 'parent-propagation' else []
                    before['policy']['optional'] = ['shared:43'] if reason == 'target-propagation' else []
                    nodes['/run/mount/utab']['data'] = b'TARGET=/nova/share\n' if reason == 'table' else raw
                    self.assertRaises(exception.DeviceMutationConflict, native.inspect_remove, before)
                    self.assertEqual([], state['sends'])
                    self.assertFalse(fds)

    def test_same_ordinary_id_new_generation_and_namespace_drift_refuse(self):
        native, before, nodes, fds, epoch, state = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            witness = native.inspect_remove(before)
            nodes['/nova/share']['identity']['mount_unique_id'] += 1
            self.assertRaises(exception.DeviceMutationConflict, native.umount_owned, before, witness)
            nodes['/nova/share']['identity']['mount_unique_id'] -= 1
            epoch['namespace']['ino'] += 1
            self.assertRaises(exception.DeviceMutationConflict, native.umount_owned, before, witness)
        self.assertEqual([], state['sends'])
        self.assertFalse(fds)

    def test_post_send_table_parent_drift_or_mount_remaining_is_not_success(self):
        native, before, nodes, fds, epoch, state = self.peer()
        original_parent = copy.deepcopy(state['parent'])
        raw = nodes['/run/mount/utab']['data']
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            for reason in ('table_drift', 'parent_drift', 'remain'):
                with self.subTest(reason=reason):
                    state['parent'].clear(); state['parent'].update(copy.deepcopy(original_parent))
                    state['mounted'] = True
                    nodes['/run/mount/utab']['data'] = raw
                    for option in ('table_drift', 'parent_drift', 'remain'):
                        state[option] = option == reason
                    witness = native.inspect_remove(before)
                    count = len(state['sends'])
                    error = self.assertRaises(exception.DeviceMutationConflict, native.umount_owned, before, witness)
                    self.assertNotIn('private-native-canary', str(error))
                    self.assertEqual(count + 1, len(state['sends']))
                    self.assertFalse(fds)

    def test_empty_or_malformed_mountinfo_never_proves_terminal_absence(self):
        native, before, nodes, fds, epoch, state = self.peer()
        from nova.privsep import ordinary_nfs_graph as graph
        for raw in ('', '20 1 bogus / /nova rw - ext4 /dev/fake rw\n'):
            with mock.patch.object(graph, '_kernel_text', return_value=raw):
                self.assertRaises(exception.DeviceMutationConflict, native._absent, '/nova/share', 77)
