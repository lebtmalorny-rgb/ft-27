# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Owned selected header reads; only fake device FDs and temporary sysfs."""
import copy
import os
from pathlib import Path
import stat
from types import SimpleNamespace
from unittest import mock

import fixtures
from oslo_utils.fixture import uuidsentinel as uuids
from nova import exception, test
import nova.privsep


class SelectedHeaderTest(test.NoDBTestCase):
    def test_existing_md_readiness_refuses_missing_inactive_and_binds_identity(self):
        from nova.privsep import ordinary_nvme_header as native
        root = Path(self.useFixture(fixtures.TempDir()).path)
        node = root / 'devices/virtual/block/md127'
        (node / 'md').mkdir(parents=True); (root / 'dev/block').mkdir(parents=True)
        (root / 'dev/block/9:127').symlink_to(node)
        (node / 'dev').write_text('9:127')
        (node / 'md/uuid').write_text(uuids.array)
        source = dict(path='/dev/md/array', resolved='/dev/md127',
                      device=dict(number=[9, 127]), source={})
        with mock.patch.object(native.crypto, '_path_state', return_value=source), \
                mock.patch('os.open', side_effect=AssertionError('readiness never opens block')):
            for state in ('active', 'active-idle', 'clean', 'read-auto', 'readonly'):
                (node / 'md/array_state').write_text(state)
                result = native._ready('/dev/md/array', root)
                self.assertEqual(state, result['state'])
                self.assertEqual(uuids.array, result['md']['uuid'])
            for state in ('inactive', 'clear', 'write-pending', 'broken'):
                (node / 'md/array_state').write_text(state)
                self.assertRaises(exception.DeviceMutationConflict, native._ready, '/dev/md/array', root)
            (node / 'md/array_state').unlink()
            self.assertRaises(FileNotFoundError, native._ready, '/dev/md/array', root)

    def ready(self, state='active'):
        rdev = os.makedev(9, 127)
        return dict(version=1, source=dict(path='/dev/md/array', resolved='/dev/md127',
            source=dict(dev=1, ino=2, mode=stat.S_IFBLK | 0o600, target=None),
            device=dict(dev=1, ino=2, mode=stat.S_IFBLK | 0o600, number=[9, 127])),
            node=dict(path='/sys/devices/virtual/block/md127', dev=3, ino=4),
            md=dict(directory=dict(dev=3, ino=5), uuid=uuids.array), state=state)

    def scsi_ready(self, capacity=40 * 1024 * 1024):
        mapping = dict(protocol='fibre_channel', paths=[dict(target='5006016843e00abc', lun=7)])
        return dict(version=2, mapping=mapping,
            evidence=dict(version=1, protocol='fibre_channel', graph=dict(kind='scsi', number=[8, 0],
                sectors=capacity // 512, identifier='bound-scsi-identifier', transport=mapping['paths'][0])),
            source=dict(path='/dev/sda', resolved='/dev/sda',
                source=dict(dev=1, ino=2, mode=stat.S_IFBLK | 0o600, target=None),
                device=dict(dev=1, ino=2, mode=stat.S_IFBLK | 0o600, number=[8, 0])),
            node=dict(path='/sys/devices/host3/target3:0:2/3:0:2:7/block/sda', dev=3, ino=4))

    def test_scsi_luks1_uuid_is_read_twice_from_same_owned_fd(self):
        from nova.privsep import ordinary_nvme_header as native
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        raw = OrdinaryLuksTest().header()
        raw[168:208] = uuids.header.encode('ascii') + b'\0' * 4
        ready = self.scsi_ready()
        node = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFBLK | 0o600,
                               st_rdev=os.makedev(8, 0))
        for changed in (False, True):
            reads = []
            def read(fd, size, offset):
                self.assertEqual(71, fd); reads.append((offset, size))
                if changed and offset == 168 and reads.count((168, 40)) == 2:
                    return uuids.other.encode('ascii') + b'\0' * 4
                return bytes(raw[offset:offset + size])
            with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                    mock.patch.object(native.crypto.ordinary_crypt, '_supported'), \
                    mock.patch.object(native, '_ready_scsi', return_value=ready), \
                    mock.patch.object(os, 'open', return_value=71) as opened, \
                    mock.patch.object(os, 'fstat', return_value=node), \
                    mock.patch.object(os, 'pread', side_effect=read), \
                    mock.patch.object(os, 'close') as close, \
                    mock.patch.object(native.luks, '_capacity', return_value=40 * 1024 * 1024):
                if changed:
                    self.assertRaises(exception.DeviceMutationConflict, native.inspect_scsi, '/dev/sda', ready, {})
                else:
                    result = native.inspect_scsi('/dev/sda', ready, {})
                    self.assertEqual(uuids.header, result.get('uuid'))
                    native.validate_scsi(result, {})
            self.assertEqual(2, reads.count((168, 40)))
            self.assertTrue(all(offset + size <= 112 or offset >= 164 for offset, size in reads))
            opened.assert_called_once(); close.assert_called_once_with(71)

    def test_resize_uuid_public_read_same_fd_and_exact_repeated_identity(self):
        from nova.privsep import ordinary_nvme_header as native
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        raw = OrdinaryLuksTest().header()
        raw[168:208] = uuids.header.encode('ascii') + b'\0' * 4
        ready = self.ready()
        node = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFBLK | 0o600,
                               st_rdev=os.makedev(9, 127))
        reads = []
        def read(fd, size, offset):
            self.assertEqual(17, fd); reads.append((offset, size))
            return bytes(raw[offset:offset + size])
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.crypto.ordinary_crypt, '_supported'), \
                mock.patch.object(native, '_ready', return_value=ready), \
                mock.patch.object(native.os, 'open', return_value=17) as opened, \
                mock.patch.object(native.os, 'fstat', return_value=node), \
                mock.patch.object(native.os, 'pread', side_effect=read), \
                mock.patch.object(native.os, 'close') as close, \
                mock.patch.object(native.luks, '_capacity', return_value=1 << 24):
            result = native.inspect_resize('/dev/md/array', ready, {})
        self.assertEqual(uuids.header, result['uuid'])
        self.assertEqual('luks1', result['proof']['kind'])
        self.assertEqual(2, reads.count((168, 40)))
        self.assertTrue(all(offset + size <= 112 or offset >= 164 for offset, size in reads))
        opened.assert_called_once(); close.assert_called_once_with(17)

    def test_resize_uuid_truncated_unterminated_and_changed_refuse(self):
        from nova.privsep import ordinary_nvme_header as native
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        for variant in ('short', 'unterminated', 'changed'):
            raw = OrdinaryLuksTest().header()
            raw[168:208] = uuids.header.encode('ascii') + b'\0' * 4
            ready = self.ready(); uuid_reads = []
            node = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFBLK | 0o600,
                                   st_rdev=os.makedev(9, 127))
            def read(fd, size, offset):
                if offset == 168:
                    uuid_reads.append(offset)
                    if variant == 'short': return b'x' * 39
                    if variant == 'unterminated': return uuids.header.encode('ascii') + b'xxxx'
                    if len(uuid_reads) == 2: return uuids.other.encode('ascii') + b'\0' * 4
                return bytes(raw[offset:offset + size])
            with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                    mock.patch.object(native.crypto.ordinary_crypt, '_supported'), \
                    mock.patch.object(native, '_ready', return_value=ready), \
                    mock.patch.object(native.os, 'open', return_value=17), \
                    mock.patch.object(native.os, 'fstat', return_value=node), \
                    mock.patch.object(native.os, 'pread', side_effect=read), \
                    mock.patch.object(native.os, 'close') as close, \
                    mock.patch.object(native.luks, '_capacity', return_value=1 << 24):
                self.assertRaises(exception.DeviceMutationConflict, native.inspect_resize,
                                  '/dev/md/array', ready, {})
            close.assert_called_once_with(17)

    def test_one_open_fixed_zero_regions_checks_before_after_and_closes(self):
        from nova.privsep import ordinary_nvme_header as native
        ready = self.ready()
        node = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFBLK | 0o600,
                               st_rdev=os.makedev(9, 127))
        reads = []
        def read(fd, size, offset): reads.append((size, offset)); return b'\0' * size
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.crypto.ordinary_crypt, '_supported'), \
                mock.patch.object(native, '_ready', side_effect=[ready, self.ready('clean'), ready, ready]) as check, \
                mock.patch.object(native.os, 'open', return_value=17) as opened, \
                mock.patch.object(native.os, 'fstat', return_value=node), \
                mock.patch.object(native.os, 'pread', side_effect=read), \
                mock.patch.object(native.os, 'close') as close, \
                mock.patch.object(native.luks, '_capacity', return_value=1 << 24):
            result = native.inspect('/dev/md/array', ready, {})
        self.assertEqual('zero_regions', result['kind'])
        self.assertEqual([0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000,
                         0x80000, 0x100000, 0x200000, 0x400000], result['offsets'])
        self.assertEqual([(8, 0)] + [(4096, offset) for offset in result['offsets']], reads)
        self.assertEqual(1, opened.call_count)
        self.assertEqual(4, check.call_count)
        close.assert_called_once_with(17)

    def test_replaced_after_open_refuses_before_payload_and_closes(self):
        from nova.privsep import ordinary_nvme_header as native
        ready = self.ready(); changed = copy.deepcopy(ready); changed['md']['uuid'] = uuids.other
        node = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFBLK | 0o600,
                               st_rdev=os.makedev(9, 127))
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.crypto.ordinary_crypt, '_supported'), \
                mock.patch.object(native, '_ready', side_effect=[ready, changed]), \
                mock.patch.object(native.os, 'open', return_value=17), \
                mock.patch.object(native.os, 'fstat', return_value=node), \
                mock.patch.object(native.os, 'pread') as read, \
                mock.patch.object(native.os, 'close') as close:
            self.assertRaises(exception.DeviceMutationConflict, native.inspect, '/dev/md/array', ready, {})
        read.assert_not_called(); close.assert_called_once_with(17)

    def test_nonzero_initial_prefix_cannot_become_later_zero_proof(self):
        from nova.privsep import ordinary_nvme_header as native
        def read(fd, size, offset):
            return b'PRIVATE!' if size == 8 else b'\0' * size
        with mock.patch.object(native.os, 'pread', side_effect=read) as pread:
            self.assertRaises(exception.DeviceMutationConflict, native._contents, 17, 1 << 24, {})
        self.assertEqual(1, pread.call_count)

    def test_primary_signature_version_is_distinct_from_other_recognized_bytes(self):
        from nova.privsep import ordinary_nvme_header as native
        for prefix, signature in ((b'LUKS\xba\xbe\x00\x02', 'luks2'),
                                  (b'LUKS\xba\xbe\x00\x03', 'other'),
                                  (b'SKUL\xba\xbe\x00\x02', 'other')):
            with mock.patch.object(native.os, 'pread', return_value=prefix) as read:
                result = native._contents(17, 1 << 24, {})
            self.assertEqual('recognized_header', result['kind'])
            self.assertEqual(signature, result['signature'])
            read.assert_called_once_with(17, 8, 0)
