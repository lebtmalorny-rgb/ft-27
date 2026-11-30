# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Filesystem/proc peers only; no real FIFO, device or native syscall."""
import contextlib
import os
import stat
import types
import unittest
from unittest import mock

from nova.virt.libvirt import firmware_protocol as wire
from nova.virt.libvirt import firmware_runtime as runtime


class FilesystemTest(unittest.TestCase):
    def test_maps_retains_actual_objects_and_conflicting_same_path_segments(
            self):
        maps = ('1000-2000 r-xp 00000000 08:01 111 /lib/driver.so\n'
                '2000-3000 r--p 00001000 08:01 111 /lib/driver.so\n'
                '3000-4000 rw-p 00000000 08:01 222 /lib/driver.so\n'
                '4000-5000 rw-p 00000000 00:00 0 [heap]\n')
        values = {'status': 'Uid:\t0 0 0 0\nGid:\t0 0 0 0\nSeccomp:\t0\n',
            'stat': '77 (virtqemud) ' + ' '.join(['0'] * 20), 'maps': maps,
            'uid_map': '0 0 4294967295\n', 'gid_map': '0 0 4294967295\n',
            'mountinfo': '', 'boot_id': 'boot'}
        with mock.patch.object(runtime, '_raw', side_effect=lambda path:
                values[path.rsplit('/', 1)[-1]]), \
                mock.patch.object(runtime.os, 'stat', return_value=
                    types.SimpleNamespace(st_dev=8, st_ino=9)), \
                mock.patch.object(runtime.os, 'readlink',
                                  return_value=runtime.DAEMON):
            observed = runtime.process(77)
        self.assertEqual([dict(path='/lib/driver.so', dev=os.makedev(8, 1),
                               ino=111),
                          dict(path='/lib/driver.so', dev=os.makedev(8, 1),
                               ino=222)], observed['maps'])

    @contextlib.contextmanager
    def filesystem_peer(self, kind=stat.S_IFREG, substitute=False):
        handles, calls = {}, []
        opath = 0x200000
        reads = []

        def opened(path, flags, **kwargs):
            calls.append((path, flags))
            if path.startswith('/proc/self/fd/'):
                value = dict(handles[int(path.rsplit('/', 1)[-1])])
                if substitute:
                    value['st_ino'] += 1
            else:
                leaf = path in ('firmware', 'guest.fd')
                value = dict(st_dev=8, st_ino=200 if leaf else 100,
                    st_uid=0, st_gid=0,
                    st_mode=(kind if leaf else stat.S_IFDIR) | 0o644,
                    st_size=4, st_mtime_ns=1, st_ctime_ns=1)
                if leaf and not flags & opath:
                    raise AssertionError('ordinary open before regular proof')
            handle = max(handles, default=10) + 1
            handles[handle] = value
            return handle

        def read(fd, size):
            reads.append(fd)
            return b'data' if len(reads) == 1 else b''

        def pathname_stat(path):
            if path in ('/run/nscd/socket', '/var/run/nscd/socket'):
                raise FileNotFoundError(path)
            self.assertTrue(path.startswith('/proc/self/fd/'), path)
            handle = int(path.rsplit('/', 1)[-1])
            return types.SimpleNamespace(**handles[handle])

        def xattr(path, name):
            pathname_stat(path)  # O_PATH cannot use fgetxattr(fd).
            return b''

        with mock.patch.object(runtime.os, 'O_PATH', opath, create=True), \
                mock.patch.object(runtime.os, 'O_NOATIME', 0x40000,
                                  create=True), \
                mock.patch.object(runtime.os, 'open', side_effect=opened), \
                mock.patch.object(runtime.os, 'close'), \
                mock.patch.object(runtime.os, 'fstat', side_effect=lambda fd:
                    types.SimpleNamespace(**handles[fd])), \
                mock.patch.object(runtime.os, 'stat',
                                  side_effect=pathname_stat), \
                mock.patch.object(runtime.os, 'fstatvfs', return_value=
                    types.SimpleNamespace(f_flag=os.ST_RDONLY)), \
                mock.patch.object(runtime.os, 'getxattr', side_effect=xattr,
                                  create=True), \
                mock.patch.object(runtime.os, 'read', side_effect=read), \
                mock.patch.object(runtime, '_raw',
                                  return_value='mnt_id:\t1\n'):
            yield calls, reads

    def test_special_objects_refuse_without_data_open(self):
        for kind in (stat.S_IFIFO, stat.S_IFBLK, stat.S_IFCHR, stat.S_IFSOCK):
            for immutable in (True, False):
                with self.subTest(kind=kind, immutable=immutable), \
                        self.filesystem_peer(kind) as (calls, reads):
                    self.assertRaises(wire.Refused, runtime.file_snapshot,
                                      '/safe/firmware', immutable=immutable)
                    self.assertEqual([], reads)
                    self.assertFalse(any(path.startswith('/proc/self/fd/')
                                         for path, flags in calls))

    def test_actual_observer_special_nvram_refuses_before_helper(self):
        from nova import objects
        from nova.tests.unit.virt.libvirt import test_lun_firmware_host
        from nova.tests.unit.virt.libvirt import test_lun_firmware_observer
        from nova.virt.libvirt import firmware_helper
        from nova.virt.libvirt import firmware_observer
        import sys

        class NoDomain(Exception):
            def get_error_code(self):
                return 42
        libvirt = types.SimpleNamespace(libvirtError=NoDomain,
            VIR_ERR_NO_DOMAIN=42, VIR_DOMAIN_XML_INACTIVE=2)
        inputs, request = test_lun_firmware_observer.ObserverTest.fixture(self)
        snapshot = runtime.file_snapshot
        for kind in (stat.S_IFIFO, stat.S_IFBLK, stat.S_IFCHR, stat.S_IFSOCK):
            with self.subTest(kind=kind), \
                    test_lun_firmware_host.HostTest.runtime_peer(self) as (
                        qualified, files, launch), \
                    mock.patch.dict(sys.modules, libvirt=libvirt), \
                    mock.patch.object(objects.InstanceDeviceMutation,
                        'startup_firmware_inputs', return_value=inputs), \
                    mock.patch.object(firmware_helper.subprocess,
                                      'run') as helper:
                qualified.connection.lookupByUUIDString.side_effect = (
                    NoDomain())
                external_files = runtime.file_snapshot

                def select(path, **kwargs):
                    if path.endswith('/guest.fd'):
                        return snapshot(path, **kwargs)
                    return external_files(path, **kwargs)
                observer = firmware_observer.Observer(qualified, mock.Mock())
                with self.filesystem_peer(kind) as (calls, reads), \
                        mock.patch.object(runtime, 'file_snapshot',
                                          side_effect=select):
                    self.assertRaises(wire.Refused, observer.observe, request)
                    self.assertTrue(any(p == 'guest.fd' for p, f in calls))
                    self.assertEqual([], reads)
                    self.assertTrue(all(flags & runtime.os.O_PATH
                                        for path, flags in calls))
                helper.assert_not_called()

    def test_mutable_snapshot_is_metadata_only(self):
        with self.filesystem_peer() as (calls, reads):
            data, identity = runtime.file_snapshot('/safe/firmware', False)
            self.assertEqual(b'', data)
            self.assertEqual(200, identity['ino'])
            self.assertEqual([], reads)
            self.assertTrue(all(flags & runtime.os.O_PATH
                                for path, flags in calls))

    def test_immutable_hash_uses_verified_object_and_refuses_substitution(
            self):
        with self.filesystem_peer() as (calls, reads):
            data, identity = runtime.file_snapshot('/safe/firmware')
            self.assertEqual(b'data', data)
            self.assertEqual(200, identity['ino'])
            self.assertEqual(1, sum(path.startswith('/proc/self/fd/')
                                    for path, flags in calls))
        with self.filesystem_peer(substitute=True) as (calls, reads):
            self.assertRaises(wire.Refused, runtime.file_snapshot,
                              '/safe/firmware')
            self.assertEqual([], reads)
