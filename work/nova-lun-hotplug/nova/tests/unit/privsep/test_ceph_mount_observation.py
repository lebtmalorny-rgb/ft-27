# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Exact Ceph mount generation observation, fake FD/syscall leaves only."""
import ctypes
import fixtures
import os
import struct
from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test


class CephMountObservationTest(test.NoDBTestCase):
    def _stat(self):
        return SimpleNamespace(st_dev=os.makedev(0, 55), st_ino=99,
                               st_mode=0o40755, st_uid=0, st_gid=0)

    def test_fixed_statx_abi_requires_unique_mask_and_matching_fd(self):
        from nova.privsep import ceph_mount_observation as observed
        libc = mock.Mock()
        mask, inode = 0x47ff, 99
        def syscall(number, fd, path, flags, requested, pointer):
            self.assertEqual(332, number.value)
            self.assertEqual(17, fd.value)
            self.assertEqual(b'', path.value)
            self.assertEqual(0x1100, flags.value)
            self.assertEqual(0x47ff, requested.value)
            buffer = bytearray(256)
            struct.pack_into('<I', buffer, 0, mask)
            struct.pack_into('<H', buffer, 28, 0o40755)
            struct.pack_into('<Q', buffer, 32, inode)
            struct.pack_into('<IIQ', buffer, 136, 0, 55, 2**32 + 44)
            ctypes.memmove(pointer, bytes(buffer), 256)
            return 0
        libc.syscall.side_effect = syscall
        with mock.patch.object(observed.kernel, '_uname', return_value={}), \
                mock.patch.object(observed.ctypes, 'CDLL', return_value=libc), \
                mock.patch.object(observed.os, 'fstat', return_value=self._stat()):
            result = observed._statx(17)
            self.assertEqual(2**32 + 44, result['mount_unique_id'])
            self.assertEqual([0, 55], result['device'])
            mask = 0x17ff
            self.assertRaises(exception.DeviceMutationConflict, observed._statx, 17)
            mask, inode = 0x47ff, 100
            self.assertRaises(exception.DeviceMutationConflict, observed._statx, 17)
        self.assertEqual(3, libc.syscall.call_count)

    def _peer(self):
        from nova.privsep import ceph_mount_observation as observed
        line = ('41 20 0:55 / /nova/share rw,relatime - ceph '
                '192.0.2.1:/export rw,name=nova,secret=<hidden>,acl\n')
        files = {'/proc/self/mountinfo': line.encode(),
                 '/proc/self/fdinfo/217': b'pos:\t0\nmnt_id:\t41\n',
                 '/proc/sys/kernel/random/boot_id': (uuids.boot + '\n').encode()}
        self.stub_out('nova.privsep.ceph_mount_observation.kernel._uname', lambda: {})
        self.stub_out('nova.privsep.ceph_mount_observation.kernel._read', lambda path, **kw: files[path])
        identity = dict(device=[0, 55], ino=99, uid=0, gid=0, mode=0o40755,
                        mount_unique_id=2**32 + 44)
        self.stub_out('nova.privsep.ceph_mount_observation._statx', lambda fd: dict(identity))
        self.stub_out('nova.privsep.ceph_mount_observation.os.open', lambda path, flags:
            218 if path == '/proc/self/ns/mnt' else 217)
        self.stub_out('nova.privsep.ceph_mount_observation.os.close', lambda fd: None)
        self.stub_out('nova.privsep.ceph_mount_observation.os.fstat', lambda fd:
            SimpleNamespace(st_dev=4, st_ino=33, st_mode=0o100444) if fd == 218 else self._stat())
        self.stub_out('nova.privsep.ceph_mount_observation.kernel.firmware_runtime._magic', lambda fd: 0x6e736673)
        original_stat = observed.os.stat
        self.stub_out('nova.privsep.ceph_mount_observation.os.stat', lambda path, *a, **kw:
            self._stat() if path == '/nova/share' else original_stat(path, *a, **kw))
        return observed, files, identity

    def test_epoch_uses_only_actual_boot_and_namespace_and_refuses_drift(self):
        observed, files, identity = self._peer()
        self.useFixture(fixtures.MockPatchObject(observed.os, 'O_PATH', 0x200000, create=True))
        self.assertEqual(dict(boot_id=uuids.boot, namespace=dict(dev=4, ino=33)), observed.epoch())
        with mock.patch.object(observed, '_boot', side_effect=[uuids.boot, uuids.other_boot]):
            self.assertRaises(exception.DeviceMutationConflict, observed.epoch)
        calls = []
        def fstat(fd):
            self.assertEqual(218, fd)
            calls.append(fd)
            return SimpleNamespace(st_dev=4, st_ino=33 + len(calls), st_mode=0o100444)
        with mock.patch.object(observed.os, 'fstat', side_effect=fstat):
            self.assertRaises(exception.DeviceMutationConflict, observed.epoch)
        with mock.patch.object(observed.kernel, '_read', side_effect=OSError('private diagnostic')):
            error = self.assertRaises(exception.DeviceMutationConflict, observed.epoch)
        self.assertNotIn('private diagnostic', str(error))

    def test_actual_observer_binds_boot_namespace_fd_and_both_mount_ids(self):
        observed, files, identity = self._peer()
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True):
            result = observed.observe('/nova/share')
        self.assertEqual(uuids.boot, result['boot_id'])
        self.assertEqual(dict(dev=4, ino=33), result['namespace'])
        self.assertEqual(identity, result['directory'])
        self.assertEqual(41, result['mount']['id'])
        self.assertEqual(2**32 + 44, result['directory']['mount_unique_id'])

    def test_same_numeric_id_cannot_hide_unique_generation_drift(self):
        observed, files, identity = self._peer()
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True):
            result = observed.observe('/nova/share')
            identity['mount_unique_id'] += 1
            self.assertRaises(exception.DeviceMutationConflict, observed.revalidate, '/nova/share', result)

    def test_fd_mount_association_and_path_substitution_refuse(self):
        observed, files, identity = self._peer()
        files['/proc/self/fdinfo/217'] = b'mnt_id:\t42\n'
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True):
            self.assertRaises(exception.DeviceMutationConflict, observed.observe, '/nova/share')

    def test_target_replacement_and_namespace_drift_refuse(self):
        observed, files, identity = self._peer()
        real_stat = observed.os.stat
        replaced = self._stat()
        replaced.st_ino += 1
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.os, 'stat', side_effect=lambda path, *a, **kw:
                    replaced if path == '/nova/share' else real_stat(path, *a, **kw)):
            self.assertRaises(exception.DeviceMutationConflict, observed.observe, '/nova/share')
        calls = []
        def fstat(fd):
            if fd != 218:
                return self._stat()
            calls.append(fd)
            return SimpleNamespace(st_dev=4, st_ino=33 + len(calls), st_mode=0o100444)
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.os, 'fstat', side_effect=fstat):
            self.assertRaises(exception.DeviceMutationConflict, observed.observe, '/nova/share')

    def test_boot_drift_refuses_and_absence_never_opens_target(self):
        observed, files, identity = self._peer()
        calls = []
        def read(path, **kwargs):
            if path == '/proc/sys/kernel/random/boot_id':
                calls.append(path)
                return ((uuids.boot if len(calls) == 1 else uuids.other_boot) + '\n').encode()
            return files[path]
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.kernel, '_read', side_effect=read):
            self.assertRaises(exception.DeviceMutationConflict, observed.observe, '/nova/share')
        files['/proc/self/mountinfo'] = b''
        opened = observed.os.open
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.os, 'open', side_effect=opened) as open_fd:
            self.assertIsNone(observed.observe('/nova/share'))
        self.assertTrue(all(call.args[0] == '/proc/self/ns/mnt' for call in open_fd.call_args_list))

    def test_bound_capture_rechecks_default_and_accepts_only_effective_stability(self):
        observed, files, identity = self._peer()
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.kernel, '_memory', return_value=dict(page_size=4096, memtotal_kb=1000, default_congestion_kb=8192)):
            before = observed.capture('/nova/share')
        files['/proc/self/mountinfo'] = files['/proc/self/mountinfo'].replace(
            b',acl', b',acl,write_congestion_kb=8192')
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.kernel, '_memory', return_value=dict(page_size=4096, memtotal_kb=2000, default_congestion_kb=16384)):
            after = observed.revalidate_binding('/nova/share', before)
        self.assertEqual(8192, after['effective_congestion_kb'])
        self.assertEqual(16384, after['default_congestion_kb'])
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.kernel, '_memory', side_effect=[
                    dict(page_size=4096, memtotal_kb=1000, default_congestion_kb=8192), dict(page_size=4096, memtotal_kb=2000, default_congestion_kb=16384)]):
            self.assertRaises(exception.DeviceMutationConflict, observed.capture, '/nova/share')
