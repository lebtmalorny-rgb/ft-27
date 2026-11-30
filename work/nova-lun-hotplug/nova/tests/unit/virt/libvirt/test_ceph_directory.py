# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite compute-owned Ceph directory creation, fake filesystem leaves."""
import copy
import os
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test
from nova import utils


class CephDirectoryPeer:
    def __init__(self, case, native):
        self.native = native
        self.context = dict(boot_id=uuids.boot, namespace=dict(dev=4, ino=33),
            credentials=dict(uid=[1000] * 4, gid=[1000] * 4, groups=[1000],
                             umask=0o022, cap_effective='0000000000000000', no_new_privs=0))
        self.nodes, self.fds, self.calls = {}, {}, []
        self.next_fd = 300
        self.add('/')
        self.add('/nova')
        self.add('/nova/mnt')
        case.stub_out('nova.virt.libvirt.ceph_directory.context', lambda: copy.deepcopy(self.context))
        case.stub_out('nova.virt.libvirt.ceph_directory.kernel._uname', lambda: {})
        case.stub_out('nova.virt.libvirt.ceph_directory.os.open', self.open)
        case.stub_out('nova.virt.libvirt.ceph_directory.os.close', lambda fd: self.fds.pop(fd))
        case.stub_out('nova.virt.libvirt.ceph_directory.observed._statx', lambda fd: copy.deepcopy(self.nodes[self.fds[fd]]))
        case.stub_out('nova.virt.libvirt.ceph_directory.os.mkdir', self.mkdir)
        self.export = '192.0.2.1:/export'
        self.path = '/nova/mnt/' + utils.get_hash_str(self.export)

    def add(self, path, mode=0o40755):
        self.nodes[path] = dict(device=[0, 55], ino=100 + len(self.nodes), mode=mode,
                                uid=1000, gid=1000, mount_unique_id=2**32 + 44)

    def open(self, path, flags, dir_fd=None):
        self.calls.append(('open', path, flags, dir_fd))
        actual = os.path.join(self.fds[dir_fd], path) if dir_fd is not None else path
        if actual not in self.nodes:
            raise FileNotFoundError()
        self.next_fd += 1
        self.fds[self.next_fd] = actual
        return self.next_fd

    def mkdir(self, component, mode, dir_fd):
        self.calls.append(('mkdir', component, mode, dir_fd))
        path = os.path.join(self.fds[dir_fd], component)
        if path in self.nodes:
            raise FileExistsError()
        self.add(path)
        # A setgid/default-ACL parent may give a different resulting gid/mode;
        # record actual kernel output, never chown/chmod to process assumptions.
        self.nodes[path]['gid'] = 2000
        self.nodes[path]['mode'] = 0o42750


class CephDirectoryTest(test.NoDBTestCase):
    def _peer(self):
        from nova.virt.libvirt import ceph_directory as native
        return native, CephDirectoryPeer(self, native)

    def test_capture_existing_and_missing_exact_hash_target(self):
        native, peer = self._peer()
        with mock.patch.object(native.os, 'O_PATH', 0x200000, create=True):
            plan = native.capture('/nova/mnt', peer.export)
            self.assertEqual([peer.path], plan['missing'])
            self.assertEqual('/nova/mnt', plan['existing'][-1]['path'])
            peer.add(peer.path)
            current = native.capture('/nova/mnt', peer.export)
            self.assertEqual([], current['missing'])
            self.assertEqual(peer.path, current['existing'][-1]['path'])
        self.assertEqual({}, peer.fds)
        self.assertFalse(any(call[0] == 'mkdir' for call in peer.calls))

    def test_one_mkdir_uses_pinned_parent_and_records_actual_setgid_result(self):
        native, peer = self._peer()
        with mock.patch.object(native.os, 'O_PATH', 0x200000, create=True):
            plan = native.capture('/nova/mnt', peer.export)
            intent = native.contract.creation(plan, 0, [])
            guard = mock.Mock()
            result = native.create(intent, guard)
        self.assertEqual(1, len([call for call in peer.calls if call[0] == 'mkdir']))
        self.assertEqual(0o777, next(call for call in peer.calls if call[0] == 'mkdir')[2])
        self.assertEqual(2000, result['node']['identity']['gid'])
        self.assertEqual(0o42750, result['node']['identity']['mode'])
        self.assertEqual(peer.path, result['node']['path'])
        self.assertGreaterEqual(guard.call_count, 1)
        self.assertEqual({}, peer.fds)

    def test_missing_ancestors_are_separate_ordered_components(self):
        native, peer = self._peer()
        del peer.nodes['/nova/mnt']
        with mock.patch.object(native.os, 'O_PATH', 0x200000, create=True):
            plan = native.capture('/nova/mnt', peer.export)
            self.assertEqual(['/nova/mnt', peer.path], plan['missing'])
            self.assertRaises(exception.DeviceMutationConflict, native.contract.creation, plan, 1, [])
            first = native.create(native.contract.creation(plan, 0, []), mock.Mock())
            second = native.create(native.contract.creation(plan, 1, [first]), mock.Mock())
            ready = native.contract.ready(plan, [first, second])
        self.assertEqual(peer.path, ready['node']['path'])
        self.assertEqual(2, len([call for call in peer.calls if call[0] == 'mkdir']))

    def test_parent_substitution_or_existing_unknown_component_never_adopted(self):
        native, peer = self._peer()
        with mock.patch.object(native.os, 'O_PATH', 0x200000, create=True):
            plan = native.capture('/nova/mnt', peer.export)
            intent = native.contract.creation(plan, 0, [])
            peer.nodes['/nova/mnt']['ino'] += 1
            self.assertRaises(exception.DeviceMutationConflict, native.create, intent, mock.Mock())
            peer.nodes['/nova/mnt']['ino'] -= 1
            peer.add(peer.path)
            self.assertRaises(exception.DeviceMutationConflict, native.create, intent, mock.Mock())
        self.assertFalse(any(call[0] == 'mkdir' for call in peer.calls))

    def test_symlink_ancestor_refuses_before_mkdir(self):
        native, peer = self._peer()
        peer.nodes['/nova/mnt']['mode'] = 0o120777
        with mock.patch.object(native.os, 'O_PATH', 0x200000, create=True):
            self.assertRaises(exception.DeviceMutationConflict, native.capture, '/nova/mnt', peer.export)
        self.assertFalse(any(call[0] == 'mkdir' for call in peer.calls))

    def test_created_target_replaced_before_publication_refuses(self):
        native, peer = self._peer()
        replaced = []

        def statx(fd):
            path = peer.fds[fd]
            value = copy.deepcopy(peer.nodes[path])
            if path == peer.path and not replaced:
                replaced.append(True)
                peer.nodes[path]['ino'] += 1000
            return value

        with mock.patch.object(native.os, 'O_PATH', 0x200000, create=True):
            plan = native.capture('/nova/mnt', peer.export)
            with mock.patch.object(native.observed, '_statx', side_effect=statx):
                self.assertRaises(exception.DeviceMutationConflict, native.create,
                                  native.contract.creation(plan, 0, []), mock.Mock())
        self.assertEqual([True], replaced)
        self.assertEqual(1, len([call for call in peer.calls if call[0] == 'mkdir']))
        self.assertEqual({}, peer.fds)
