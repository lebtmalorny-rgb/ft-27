# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Synthetic MD1 public metadata; no block device or MD operation."""
import struct
import os
import stat
from types import SimpleNamespace
from unittest import mock

from nova import exception
from nova import test


CAPACITY = 16384 * 512


def checksum(header):
    size = 256 + 2 * struct.unpack_from('<I', header, 220)[0]
    struct.pack_into('<I', header, 216, 0)
    value = sum(int.from_bytes(header[i:i + 4], 'little') for i in range(0, size, 4))
    struct.pack_into('<I', header, 216, ((value & 0xffffffff) + (value >> 32)) & 0xffffffff)
    return bytes(header)


def member(role=0):
    header = bytearray(260)
    struct.pack_into('<IIII', header, 0, 0xa92b4efc, 1, 1, 0)
    header[16:32] = b'a' * 16
    header[32:37] = b'array'
    struct.pack_into('<QIIQIIi', header, 64, 123, 1, 0, 8192, 0, 2, 8)
    struct.pack_into('<QQQQI', header, 128, 2048, 8192, 8, 0, role)
    header[168:184] = bytes([role + 1]) * 16
    header[184] = 2  # os-brick failfast member
    struct.pack_into('<QQQII', header, 192, 456, 90, 0xffffffffffffffff, 0, 2)
    struct.pack_into('<HH', header, 256, 0, 1)
    bitmap = bytearray(256)
    struct.pack_into('<II', bitmap, 0, 0x6d746962, 4)
    bitmap[8:24] = b'a' * 16
    struct.pack_into('<QQQIIIIII', bitmap, 24, 90, 89, 8192, 0, 4096, 5, 0, 8, 0)
    return bytearray(checksum(header)), bitmap


class MetadataTest(test.NoDBTestCase):
    def clean_reader(self, tail=0xfe, version=4):
        read, calls, ranges = self.reader()
        raw = bytearray(ranges[4096])
        struct.pack_into('<Q', raw, 80, 8193)
        struct.pack_into('<Q', raw, 136, 8193)
        ranges[4096] = checksum(raw)
        bitmap = bytearray(ranges[8192])
        struct.pack_into('<I', bitmap, 4, version)
        struct.pack_into('<Q', bitmap, 40, 8193)
        ranges[8192] = bytes(bitmap) + bytes(128) + bytes([tail]) + b'ignored-padding'
        return read, calls, ranges

    def test_restore_clean_bitmap_reads_only_meaningful_bits_and_allows_tail_padding(self):
        from nova.privsep import ordinary_md
        for version in (3, 4):
            read, calls, ranges = self.clean_reader(version=version)
            public = ordinary_md.read_member(read, CAPACITY, '1.2', 512)
            calls.clear()
            result = ordinary_md.clean_bitmap(read, public, CAPACITY)
            self.assertEqual(dict(version=1, chunks=1025, clean_chunks=1025,
                                  bitmap_version=version, events=90, events_cleared=89), result)
            self.assertEqual([(129, 8192 + 256)], calls)

    def test_restore_clean_bitmap_refuses_dirty_checkpoint_and_stale_events(self):
        from nova.privsep import ordinary_md
        read, calls, ranges = self.clean_reader(tail=0xff)
        public = ordinary_md.read_member(read, CAPACITY, '1.2', 512)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.clean_bitmap, read, public, CAPACITY)
        read, calls, ranges = self.clean_reader()
        public = ordinary_md.read_member(read, CAPACITY, '1.2', 512)
        public['metadata']['state']['resync_offset'] = 0
        calls.clear()
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.clean_bitmap, read, public, CAPACITY)
        self.assertEqual([], calls)
        public['metadata']['state']['resync_offset'] = 2 ** 64 - 1
        public['bitmap']['state']['events'] = 89
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.clean_bitmap, read, public, CAPACITY)
        self.assertEqual([], calls)

    def test_absent_classifier_selects_bounded_md1_versions(self):
        from nova.privsep import ordinary_md
        for version in ('1.0', '1.1', '1.2'):
            read, calls, ranges = self.reader(version)
            if version == '1.1':
                header = bytearray(ranges.pop(4096))
                struct.pack_into('<Q', header, 144, 0)
                ranges[0] = checksum(header)
                ranges[4096] = ranges.pop(8192)
            proof = ordinary_md.classify(read, CAPACITY, 512)
            self.assertEqual(version, proof['metadata']['identity']['version'])
            for position in (0, 4096, ((CAPACITY // 512 - 16) & ~7) * 512):
                self.assertIn((8, position), calls)
            self.assertTrue(all(size <= 4096 for size, offset in calls))

    def test_absent_classifier_rejects_zero_ambiguous_and_private_errors(self):
        from nova.privsep import ordinary_md
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.classify,
                          lambda size, offset: bytes(size), CAPACITY, 512)
        read, calls, ranges = self.reader()
        second = bytearray(ranges[4096])
        end = ((CAPACITY // 512 - 16) & ~7) * 512
        struct.pack_into('<QQQ', second, 128, 0, 8192, end // 512)
        struct.pack_into('<i', second, 96, -8)
        ranges[end] = checksum(second)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.classify, read, CAPACITY, 512)
        self.assertNotIn((256, 8192), calls)  # no bitmap pointer follows ambiguity
        canary = 'private-candidate-payload-canary'
        def failed(size, offset):
            raise ValueError(canary)
        error = self.assertRaises(exception.DeviceMutationConflict,
            ordinary_md.classify, failed, CAPACITY, 512)
        self.assertNotIn(canary, str(error))
        self.assertTrue(error.__suppress_context__)

    def test_absent_classifier_refuses_md_looking_truncated_or_invalid_candidate(self):
        from nova.privsep import ordinary_md
        for change in ('checksum', 'version', 'short'):
            read, calls, ranges = self.reader()
            raw = bytearray(ranges[4096])
            if change == 'checksum':
                raw[216] ^= 1
            elif change == 'version':
                struct.pack_into('<I', raw, 4, 9)
            ranges[4096] = bytes(raw)
            def candidate(size, offset):
                if change == 'short' and offset == 4096 and size == 256:
                    return b'private-short-payload'
                return read(size, offset)
            self.assertRaises(exception.DeviceMutationConflict,
                              ordinary_md.classify, candidate, CAPACITY, 512)

    def test_absent_classifier_refuses_bad_sector_before_read(self):
        from nova.privsep import ordinary_md
        read = mock.Mock(side_effect=AssertionError('invalid sector must precede data read'))
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.classify, read, CAPACITY, True)
        read.assert_not_called()

    def test_absent_classifier_refuses_changed_header(self):
        from nova.privsep import ordinary_md
        reader, calls, ranges = self.reader()
        def changed(size, offset):
            if offset == 4096 and size == 256 and (256, 4096) in calls:
                raw = bytearray(ranges[4096])
                raw[32:37] = b'other'
                ranges[4096] = checksum(raw)
            return reader(size, offset)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.classify, changed, CAPACITY, 512)

    def test_absent_classifier_duplicate_physical_candidates_are_not_guessed(self):
        from nova.privsep import ordinary_md
        raw, unused = member()
        struct.pack_into('<I', raw, 8, 0)
        struct.pack_into('<Q', raw, 80, 10)
        struct.pack_into('<QQ', raw, 128, 9, 10)
        raw = checksum(raw)
        calls = []
        def read(size, offset):
            calls.append((size, offset))
            if 4096 <= offset and offset + size <= 4096 + len(raw):
                return raw[offset - 4096:offset - 4096 + size]
            return bytes(size)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.classify, read, 24 * 512, 512)
        self.assertEqual(1, calls.count((8, 4096)))

    def test_header_rejects_kernel_invalid_short_data_extent(self):
        from nova.privsep import ordinary_md
        header, unused = member()
        struct.pack_into('<Q', header, 80, 8)
        struct.pack_into('<Q', header, 136, 8)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.header,
                          checksum(header), CAPACITY, '1.2')

    def reader(self, version='1.2'):
        header, bitmap = member()
        if version == '1.0':
            offset = ((CAPACITY // 512 - 16) & ~7) * 512
            struct.pack_into('<QQQ', header, 128, 0, 8192, offset // 512)
            struct.pack_into('<i', header, 96, -8)
            header = bytearray(checksum(header))
        else:
            offset = 4096
        bitmap_offset = offset + struct.unpack_from('<i', header, 96)[0] * 512
        ranges = {offset: bytes(header), bitmap_offset: bytes(bitmap)}
        calls = []
        def read(size, position):
            calls.append((size, position))
            for start, value in ranges.items():
                if start <= position and position + size <= start + len(value):
                    return value[position - start:position - start + size]
            return bytes(size)
        return read, calls, ranges

    def test_member_reader_uses_named_md10_extent_without_payload_scan(self):
        from nova.privsep import ordinary_md
        read, calls, unused = self.reader('1.0')
        value = ordinary_md.read_member(read, CAPACITY, '1.0')
        self.assertEqual('1.0', value['metadata']['identity']['version'])
        self.assertTrue(calls)
        self.assertTrue(all(offset >= 8192 * 512 for size, offset in calls))
        self.assertFalse(any(size > 256 for size, offset in calls))

    def test_member_reader_refuses_ambiguous_nondata_signature_and_unsafe_bitmap_pointer(self):
        from nova.privsep import ordinary_md
        read, calls, ranges = self.reader()
        other, unused = member()
        struct.pack_into('<I', other, 8, 0)
        struct.pack_into('<Q', other, 144, 0)
        ranges[0] = checksum(other)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.read_member,
                          read, CAPACITY, '1.2')
        read, calls, ranges = self.reader()
        bad = bytearray(ranges[4096])
        struct.pack_into('<i', bad, 96, 2040)  # bitmap would point into payload
        ranges[4096] = checksum(bad)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.read_member,
                          read, CAPACITY, '1.2')
        self.assertFalse(any(offset >= 2048 * 512 and offset < 10240 * 512
                             for size, offset in calls))

    def test_reserved_empty_badblock_log_is_not_an_alternate_signature_probe(self):
        from nova.privsep import ordinary_md
        read, calls, ranges = self.reader()
        value = bytearray(ranges[4096])
        struct.pack_into('<Hi', value, 186, 8, -8)
        ranges[4096] = checksum(value)
        ordinary_md.read_member(read, CAPACITY, '1.2')
        self.assertFalse(any(offset == 0 for size, offset in calls))

    def test_four_kn_reserved_superblock_cannot_overlap_member_payload(self):
        from nova.privsep import ordinary_md
        read, calls, ranges = self.reader()
        value = bytearray(ranges[4096])
        struct.pack_into('<I', value, 8, 0)
        struct.pack_into('<Q', value, 128, 9)
        ranges[4096] = checksum(value)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.read_member,
                          read, CAPACITY, '1.2', logical_sector=4096)
        self.assertEqual([(256, 4096)], calls)

    def test_named_md12_header_and_bitmap_projection_is_public_and_bounded(self):
        from nova.privsep import ordinary_md
        header, bitmap = member()
        value = ordinary_md.header(bytes(header), CAPACITY, '1.2')
        self.assertEqual('61' * 16, value['identity']['array_uuid'])
        self.assertEqual([0, 1], value['identity']['roles'])
        self.assertEqual(0, value['identity']['role'])
        self.assertEqual(8192, value['identity']['component_sectors'])
        self.assertEqual(90, value['state']['events'])
        proof = ordinary_md.bitmap(bytes(bitmap), value, CAPACITY)
        self.assertEqual(8192, proof['identity']['offset'])
        self.assertEqual(384, proof['identity']['meaningful_bytes'])
        self.assertEqual(89, proof['state']['events_cleared'])

    def test_checksum_roles_feature_and_geometry_cannot_be_accepted_as_md_identity(self):
        from nova.privsep import ordinary_md
        header, unused = member()
        corrupt = bytearray(header)
        corrupt[32] ^= 1
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.header,
                          bytes(corrupt), CAPACITY, '1.2')
        for offset, fmt, value in ((160, '<I', 2), (256, '<H', 0xffff),
                (8, '<I', 5), (136, '<Q', 16384), (144, '<Q', 0)):
            corrupt = bytearray(header)
            struct.pack_into(fmt, corrupt, offset, value)
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.header,
                              checksum(corrupt), CAPACITY, '1.2')
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.header,
                          bytes(header[:255]), CAPACITY, '1.2')

    def test_clustered_feature_cannot_masquerade_as_nonclustered_bitmap(self):
        from nova.privsep import ordinary_md
        header, unused = member()
        struct.pack_into('<I', header, 8, 0x101)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.header,
                          checksum(header), CAPACITY, '1.2')

    def test_kernel_reserved_padding_is_not_an_unrecognized_future_feature(self):
        from nova.privsep import ordinary_md
        for offset in (12, 224, 255):
            header, unused = member()
            header[offset] = 1
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.header,
                              checksum(header), CAPACITY, '1.2')

    def test_bitmap_range_uuid_state_and_cluster_profile_are_not_silently_normalized(self):
        from nova.privsep import ordinary_md
        header, bitmap = member()
        value = ordinary_md.header(bytes(header), CAPACITY, '1.2')
        for offset, fmt, bad in ((4, '<I', 5), (48, '<I', 2),
                (52, '<I', 513), (64, '<I', 0), (68, '<I', 2)):
            corrupt = bytearray(bitmap)
            struct.pack_into(fmt, corrupt, offset, bad)
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.bitmap,
                              bytes(corrupt), value, CAPACITY)
        bitmap[8] ^= 1
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.bitmap,
                          bytes(bitmap), value, CAPACITY)


class NamespaceTest(test.NoDBTestCase):
    reader = MetadataTest.reader
    def io(self):
        from nova.privsep import ordinary_md
        read, calls, ranges = self.reader()
        identity = SimpleNamespace(st_mode=stat.S_IFBLK, st_dev=4, st_ino=9,
                                   st_rdev=os.makedev(25, 2))
        fake = mock.Mock(wraps=os)
        for name in ('O_RDONLY', 'O_CLOEXEC', 'O_NOFOLLOW', 'O_NONBLOCK'):
            setattr(fake, name, getattr(os, name))
        fake.path = mock.Mock(wraps=os.path)
        fake.path.realpath.return_value = '/dev/nvme4n2'
        fake.stat.return_value = fake.fstat.return_value = identity
        fake.open.return_value = 40
        fake.close.return_value = None
        fake.pread.side_effect = lambda fd, size, offset: read(size, offset)
        return fake, identity, calls

    def test_absent_namespace_classifier_uses_pinned_fd_and_empty_current_holders(self):
        from nova.privsep import ordinary_luks, ordinary_md
        fake, identity, calls = self.io()
        with mock.patch.object(ordinary_md, 'os', fake), \
                mock.patch.object(ordinary_luks, '_capacity', return_value=CAPACITY), \
                mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=81)), \
                mock.patch.object(ordinary_md, '_text', side_effect=lambda path: '512' if path.endswith('logical_block_size') else '25:2'), \
                mock.patch.object(ordinary_md, '_entries', return_value=[]):
            value = ordinary_md.absent_namespace('/dev/nvme4n2', dict(major=25, minor=2))
        self.assertEqual('1.2', value['member']['public']['metadata']['identity']['version'])
        self.assertEqual(1024, value['clean']['clean_chunks'])
        self.assertEqual([], value['holders']['entries'])
        self.assertEqual('/dev/nvme4n2', fake.open.call_args[0][0])
        fake.open.assert_called_once()
        fake.close.assert_called_once_with(40)
        self.assertIn((8, 0), calls)

    def test_absent_namespace_dirty_bitmap_refuses_before_returning_public_proof(self):
        from nova.privsep import ordinary_luks, ordinary_md
        fake, identity, calls = self.io()
        read = fake.pread.side_effect
        fake.pread.side_effect = lambda fd, size, offset: (
            b'\1' + bytes(size - 1) if offset == 8192 + 256 else read(fd, size, offset))
        with mock.patch.object(ordinary_md, 'os', fake), \
                mock.patch.object(ordinary_luks, '_capacity', return_value=CAPACITY), \
                mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=81)), \
                mock.patch.object(ordinary_md, '_text', side_effect=lambda path: '512' if path.endswith('logical_block_size') else '25:2'), \
                mock.patch.object(ordinary_md, '_entries', return_value=[]):
            self.assertRaises(exception.DeviceMutationConflict,
                ordinary_md.absent_namespace, '/dev/nvme4n2', dict(major=25, minor=2))
        fake.close.assert_called_once_with(40)

    def test_absent_namespace_nonempty_or_late_holder_refuses(self):
        from nova.privsep import ordinary_luks, ordinary_md
        for holders in ([['md0']], [[], [], ['md0']]):
            fake, identity, calls = self.io()
            with mock.patch.object(ordinary_md, 'os', fake), \
                    mock.patch.object(ordinary_luks, '_capacity', return_value=CAPACITY), \
                    mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=81)), \
                    mock.patch.object(ordinary_md, '_text', side_effect=lambda path: '512' if path.endswith('logical_block_size') else '25:2'), \
                    mock.patch.object(ordinary_md, '_entries', side_effect=holders):
                self.assertRaises(exception.DeviceMutationConflict,
                    ordinary_md.absent_namespace, '/dev/nvme4n2', dict(major=25, minor=2))
            if len(holders) == 1:
                fake.open.assert_not_called()
            else:
                fake.close.assert_called_once_with(40)

    def test_selected_namespace_fd_reads_metadata_and_never_opens_md(self):
        from nova.privsep import ordinary_luks, ordinary_md
        fake, identity, calls = self.io()
        with mock.patch.object(ordinary_md, 'os', fake), \
                mock.patch.object(ordinary_luks, '_capacity', return_value=CAPACITY):
            value = ordinary_md.namespace('/dev/nvme4n2', dict(major=25, minor=2), '1.2', 512)
        self.assertEqual(CAPACITY, value['capacity'])
        self.assertEqual('61' * 16, value['public']['metadata']['identity']['array_uuid'])
        fake.open.assert_called_once_with('/dev/nvme4n2',
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
        fake.close.assert_called_once_with(40)
        self.assertTrue(calls)

    def test_namespace_fd_replacement_refuses_before_header_read(self):
        from nova.privsep import ordinary_luks, ordinary_md
        fake, identity, calls = self.io()
        fake.fstat.return_value = SimpleNamespace(st_mode=stat.S_IFBLK,
            st_dev=4, st_ino=10, st_rdev=identity.st_rdev)
        with mock.patch.object(ordinary_md, 'os', fake), \
                mock.patch.object(ordinary_luks, '_capacity', return_value=CAPACITY):
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.namespace,
                '/dev/nvme4n2', dict(major=25, minor=2), '1.2', 512)
        self.assertEqual([], calls)
        fake.close.assert_called_once_with(40)

    def test_md_node_and_foreign_namespace_dev_t_never_open(self):
        from nova.privsep import ordinary_md
        fake, identity, calls = self.io()
        with mock.patch.object(ordinary_md, 'os', fake):
            for path, block in (('/dev/md0', dict(major=9, minor=0)),
                                ('/dev/nvme4n2', dict(major=25, minor=3))):
                self.assertRaises(exception.DeviceMutationConflict, ordinary_md.namespace,
                                  path, block, '1.2', 512)
        fake.open.assert_not_called()


class ArrayTest(test.NoDBTestCase):
    def test_odd_sector_geometry_keeps_exact_header_size_and_sysfs_kib_floor(self):
        selected, attrs, listings, members, namespace = self.fixture()
        attrs['/sys/class/block/md0/size'] = '8193'
        for member in members:
            public = member['public']
            public['metadata']['identity'].update(component_sectors=8193, data_sectors=8193)
            public['bitmap']['identity'].update(sync_sectors=8193, meaningful_bytes=385)
        value = self.observe(selected, attrs, listings, namespace)
        self.assertEqual(8193, value['component_sectors'])
        self.assertEqual(8193, value['size_sectors'])
        attrs['/sys/class/block/md0/md/component_size'] = '4097'
        self.assertRaises(exception.DeviceMutationConflict, self.observe, selected, attrs, listings, namespace)

    def fixture(self):
        from nova.privsep import ordinary_md
        selected = [dict(path='/dev/nvme4n2', block=dict(major=25, minor=2)),
                    dict(path='/dev/nvme5n2', block=dict(major=25, minor=3))]
        base = '/sys/class/block/md0'
        attrs = {base + '/dev': '9:0', base + '/size': '8192',
            base + '/md/metadata_version': '1.2', base + '/md/level': 'raid1',
            base + '/md/layout': '0', base + '/md/raid_disks': '2',
            base + '/md/component_size': '4096', base + '/md/chunk_size': '0',
            base + '/md/array_state': 'active', base + '/md/sync_action': 'idle',
            base + '/md/degraded': '0', base + '/md/reshape_position': 'none'}
        attrs[base + '/md/uuid'] = '61616161-6161-6161-6161-616161616161'
        listings = {base + '/md': ['dev-nvme4n2', 'dev-nvme5n2']}
        members = []
        for index, item in enumerate(selected):
            node = '/sys/dev/block/25:' + str(index + 2)
            attrs[node + '/queue/logical_block_size'] = '512'
            listings[node + '/holders'] = ['md0']
            part = base + '/md/dev-' + item['path'][5:]
            attrs.update({part + '/block/dev': '25:' + str(index + 2),
                part + '/slot': str(index), part + '/offset': '2048',
                part + '/size': '4096', part + '/state': 'in_sync,failfast'})
            raw, bm = member(index)
            ranges = {4096: bytes(raw), 8192: bytes(bm)}
            def read(size, offset):
                for start, data in ranges.items():
                    if start <= offset and offset + size <= start + len(data):
                        return data[offset - start:offset - start + size]
                return bytes(size)
            public = ordinary_md.read_member(read, CAPACITY, '1.2')
            members.append(dict(item, inode=dict(dev=4, ino=9 + index,
                rdev=os.makedev(25, index + 2)), capacity=CAPACITY, public=public))
        def namespace(path, block, version, logical_sector):
            self.assertEqual(('1.2', 512), (version, logical_sector))
            return next(value for value in members if value['path'] == path and value['block'] == block)
        return selected, attrs, listings, members, namespace

    def observe(self, selected, attrs, listings, namespace):
        from nova.privsep import ordinary_md
        with mock.patch.object(ordinary_md, '_text', side_effect=attrs.__getitem__), \
                mock.patch.object(ordinary_md, '_entries', side_effect=listings.__getitem__), \
                mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=80)), \
                mock.patch.object(ordinary_md, 'namespace', side_effect=namespace), \
                mock.patch.object(ordinary_md.os, 'stat', return_value=SimpleNamespace(
                    st_mode=stat.S_IFBLK, st_rdev=os.makedev(9, 0))):
            return ordinary_md.observe(selected, '/dev/md/array')

    def test_required_alias_absence_refuses_but_prepublication_absence_is_allowed(self):
        from nova.privsep import ordinary_md
        selected, attrs, listings, members, namespace = self.fixture()
        fake = mock.Mock(wraps=os)
        def stat_(path):
            if path == '/dev/md/array':
                raise FileNotFoundError()
            return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(9, 0))
        fake.stat.side_effect = stat_
        with mock.patch.object(ordinary_md, '_text', side_effect=attrs.__getitem__), \
                mock.patch.object(ordinary_md, '_entries', side_effect=listings.__getitem__), \
                mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=80)), \
                mock.patch.object(ordinary_md, 'namespace', side_effect=namespace), \
                mock.patch.object(ordinary_md, 'os', fake):
            self.assertRaises(FileNotFoundError, ordinary_md.observe, selected,
                              '/dev/md/array', candidate_required=True)
            self.assertEqual('/dev/md0', ordinary_md.observe(selected, '/dev/md/array')['path'])

    def test_live_raid1_correlates_all_selected_namespaces_roles_bitmap_and_capacity(self):
        selected, attrs, listings, members, namespace = self.fixture()
        value = self.observe(selected, attrs, listings, namespace)
        self.assertEqual('/dev/md0', value['path'])
        self.assertEqual(dict(major=9, minor=0), value['block'])
        self.assertEqual('61' * 16, value['array_uuid'])
        self.assertEqual(8192, value['component_sectors'])
        self.assertEqual(2, len(value['members']))
        self.assertEqual('active', value['health']['state'])

    def test_foreign_role_member_and_unhealthy_array_refuse(self):
        selected, attrs, listings, members, namespace = self.fixture()
        attrs['/sys/class/block/md0/md/dev-nvme5n2/slot'] = '0'
        self.assertRaises(exception.DeviceMutationConflict, self.observe,
                          selected, attrs, listings, namespace)
        attrs['/sys/class/block/md0/md/dev-nvme5n2/slot'] = '1'
        attrs['/sys/class/block/md0/md/degraded'] = '1'
        self.assertRaises(exception.DeviceMutationConflict, self.observe,
                          selected, attrs, listings, namespace)

    def test_live_array_uuid_must_match_member_metadata_not_just_geometry(self):
        selected, attrs, listings, members, namespace = self.fixture()
        attrs['/sys/class/block/md0/md/uuid'] = '62626262-6262-6262-6262-626262626262'
        self.assertRaises(exception.DeviceMutationConflict, self.observe,
                          selected, attrs, listings, namespace)


class ContractTest(test.NoDBTestCase):
    fixture = ArrayTest.fixture
    observe = ArrayTest.observe

    def proof(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        selected, attrs, listings, members, namespace = self.fixture()
        array = self.observe(selected, attrs, listings, namespace)
        replicas = [dict(target_nqn='nqn.replica.' + str(i), vol_uuid=ident,
            host_nqn='nqn.host', portals=[['192.0.2.70', '4420', 'tcp']])
            for i, ident in enumerate((uuids.namespace, uuids.other_namespace))]
        ci = dict(driver_volume_type='nvmeof', data=dict(volume_replicas=replicas,
            replica_count=2, alias='array', vol_uuid=uuids.volume, device_path=array['path']))
        namespaces = [dict(item, nqn=replicas[i]['target_nqn'], host_nqn='nqn.host',
            namespace=dict(field='uuid', value=replicas[i]['vol_uuid']),
            portals=[dict(address='192.0.2.70', port='4420', transport='tcp')],
            controllers=[dict(controller='nvme' + str(4 + i),
                namespace='/sys/class/nvme-fabrics/ctl/nvme%s/nvme%sn2' % (4 + i, 4 + i),
                portal=dict(address='192.0.2.70', port='4420', transport='tcp'))])
            for i, item in enumerate(selected)]
        return ci, dict(version=1, path=array['path'], block=array['block'],
                        array=array, namespaces=namespaces)

    def test_wire_validator_rejects_reserved_extent_tampering(self):
        from nova.compute import ordinary_md
        ci, value = self.proof()
        ordinary_md.evidence(ci, value)
        value['array']['members'][0]['public']['metadata']['identity']['badblock_log'].update(
            sectors=8, offset=2040)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.evidence, ci, value)


    def test_wire_validator_rejects_boolean_version_and_integer_substitutions(self):
        from nova.compute import ordinary_md
        ci, value = self.proof()
        value['array']['version'] = True
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.evidence, ci, value)

    def test_wire_validator_rejects_conflicting_member_array_identity(self):
        from nova.compute import ordinary_md
        ci, value = self.proof()
        value['array']['members'][1]['public']['metadata']['identity']['name'] = 'foreign'
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.evidence, ci, value)

    def test_wire_keeps_exact_odd_metadata_sectors(self):
        from nova.compute import ordinary_md
        ci, value = self.proof()
        value['array'].update(component_sectors=8193, size_sectors=8193)
        for member in value['array']['members']:
            public = member['public']
            public['metadata']['identity'].update(component_sectors=8193, data_sectors=8193)
            public['bitmap']['identity'].update(sync_sectors=8193, meaningful_bytes=385)
        ordinary_md.evidence(ci, value)
        self.assertEqual(8193, value['array']['component_sectors'])

    def classified_proof(self):
        from nova.privsep import ordinary_md
        ci, retained = self.proof()
        array = retained['array']
        value = dict(version=1, array_uuid=array['array_uuid'], metadata_version=array['metadata_version'],
            namespaces=retained['namespaces'], members=[dict(member=member,
                holders=dict(sysfs_inode=dict(dev=7, ino=90 + index), entries=[]),
                clean=ordinary_md.clean_bitmap(lambda size, offset: bytes(size), member['public'], member['capacity']))
                for index, member in enumerate(array['members'])])
        return ci, value

    def test_classified_members_require_complete_common_array_and_clean_proofs(self):
        from nova.compute import ordinary_md
        ci, value = self.classified_proof()
        ordinary_md.classification(ci, value)
        value['members'][1]['member']['public']['metadata']['identity']['name'] = 'foreign'
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.classification, ci, value)

    def test_classified_members_reject_dirty_counts_event_skew_and_held_namespace(self):
        from nova.compute import ordinary_md
        for kind in ('count', 'events', 'holders', 'version'):
            ci, value = self.classified_proof()
            member = value['members'][1]
            if kind == 'count':
                member['clean']['clean_chunks'] -= 1
            elif kind == 'events':
                member['member']['public']['metadata']['state']['events'] += 1
                member['member']['public']['bitmap']['state']['events'] += 1
                member['clean']['events'] += 1
            elif kind == 'holders':
                member['holders']['entries'] = ['md0']
            else:
                member['clean']['version'] = True
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.classification, ci, value)

    def test_md_resource_keys_preserve_stable_reservations_when_classification_arrives(self):
        from nova.compute import ordinary_md
        ci, value = self.classified_proof()
        targets = [{key: namespace[key] for key in ('nqn', 'host_nqn', 'namespace', 'portals')}
                   for namespace in value['namespaces']]
        before = ordinary_md.resource_keys(ci, 'md_ordinary', targets)
        after = ordinary_md.resource_keys(ci, 'md_ordinary', targets, value)
        self.assertTrue(before < after)
        self.assertIn(('alias', '/dev/md/array'), before)
        self.assertIn(('name', 'md_ordinary'), before)
        self.assertIn(('array_uuid', value['array_uuid']), after)
        self.assertIn(('block', '25:2'), after)
        self.assertEqual(2, len([key for key in before if key[0] == 'namespace']))

    def test_md_namespace_reservation_does_not_split_by_controller_or_portal(self):
        import copy
        from nova.compute import ordinary_md
        ci, value = self.classified_proof()
        targets = [{key: namespace[key] for key in ('nqn', 'host_nqn', 'namespace', 'portals')}
                   for namespace in value['namespaces']]
        before = ordinary_md.resource_keys(ci, 'md_ordinary', targets)
        ci2, targets2 = copy.deepcopy(ci), copy.deepcopy(targets)
        for replica, target in zip(ci2['data']['volume_replicas'], targets2):
            replica['portals'] = [['192.0.2.99', '4420', 'tcp']]
            target['portals'] = [dict(address='192.0.2.99', port='4420', transport='tcp')]
        after = ordinary_md.resource_keys(ci2, 'md_other', targets2)
        self.assertEqual({key for key in before if key[0] == 'namespace'},
                         {key for key in after if key[0] == 'namespace'})


class SetupStateTest(test.NoDBTestCase):
    def fixture(self):
        base = '/sys/class/block/md_ordinary'
        attrs = {base + '/dev': '9:127', base + '/size': '0'}
        attrs.update({base + '/md/' + key: value for key, value in dict(
            metadata_version='none', level='', raid_disks='', component_size='0',
            chunk_size='0', uuid='00000000-0000-0000-0000-000000000000', array_state='clear').items()})
        return base, attrs, []

    def snapshot(self, attrs, children):
        from nova.privsep import ordinary_md
        with mock.patch.object(ordinary_md, '_text', side_effect=attrs.__getitem__), \
                mock.patch.object(ordinary_md, '_entries', return_value=children), \
                mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=82)):
            return ordinary_md.inactive('md_ordinary')

    def test_actual_kernel_clear_empty_fields_and_member_prefix(self):
        base, attrs, children = self.fixture()
        empty = self.snapshot(attrs, children)
        self.assertEqual('clear', empty['state'])
        self.assertEqual([], empty['members'])
        attrs[base + '/md/metadata_version'] = '1.2'
        children.append('dev-nvme4n2')
        part = base + '/md/dev-nvme4n2'
        attrs.update({part + '/' + key: value for key, value in dict(
            slot='none', state='spare', offset='2048', size='4096').items()})
        attrs[part + '/block/dev'] = '25:2'
        attrs[base + '/md/array_state'] = 'inactive'
        attrs[base + '/md/component_size'] = '4096'
        current = self.snapshot(attrs, children)
        self.assertEqual('inactive', current['state'])
        self.assertEqual(4096, current['component_kib'])
        self.assertEqual('none', current['members'][0]['slot'])
        self.assertEqual(dict(major=25, minor=2), current['members'][0]['block'])

    def test_active_or_unexpected_geometry_cannot_be_an_owned_setup_prefix(self):
        base, attrs, children = self.fixture()
        for key, value in (('array_state', 'active'), ('raid_disks', '0'),
                           ('level', 'raid1'), ('component_size', '1')):
            original = attrs[base + '/md/' + key]
            attrs[base + '/md/' + key] = value
            self.assertRaises(exception.DeviceMutationConflict, self.snapshot, attrs, children)
            attrs[base + '/md/' + key] = original


class WriteABITest(test.NoDBTestCase):
    def test_named_allocation_write_uses_bound_module_and_only_new_array(self):
        from nova.privsep import ordinary_md
        from nova.virt.libvirt import firmware_runtime
        fake = mock.Mock(wraps=os)
        for key in ('O_RDONLY', 'O_WRONLY', 'O_CLOEXEC', 'O_NOFOLLOW', 'O_NONBLOCK', 'O_DIRECTORY'):
            setattr(fake, key, getattr(os, key))
        fake.fstat.side_effect = lambda fd: SimpleNamespace(st_dev=7, st_ino=fd,
            st_mode=stat.S_IFDIR if fd in (20, 21) else stat.S_IFREG)
        fake.open.side_effect = lambda path, flags, dir_fd: {'parameters': 21, 'new_array': 22}[path]
        fake.close.return_value = None
        with mock.patch.object(ordinary_md, 'os', fake), \
                mock.patch.object(ordinary_md, '_sysfs_fd', return_value=20) as pinned, \
                mock.patch.object(firmware_runtime, '_magic', return_value=0x62656572), \
                mock.patch.object(ordinary_md, '_write_once', return_value=9) as write:
            self.assertEqual(9, ordinary_md._write_allocate('md_owned', dict(dev=7, ino=20)))
            pinned.assert_called_once_with('/sys/module/md_mod', directory=True)
            write.assert_called_once_with(22, b'md_owned\n')
            self.assertEqual({20, 21, 22}, {call.args[0] for call in fake.close.call_args_list})
            write.reset_mock()
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md._write_allocate,
                              'md_owned', dict(dev=7, ino=999))
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md._write_allocate,
                              'md_owned\nmd_other', dict(dev=7, ino=20))
            write.assert_not_called()

    def test_setup_write_pins_array_and_fixed_leaf_before_single_send(self):
        from nova.privsep import ordinary_md
        from nova.virt.libvirt import firmware_runtime
        fake = mock.Mock(wraps=os)
        for name in ('O_RDONLY', 'O_WRONLY', 'O_CLOEXEC', 'O_NOFOLLOW', 'O_NONBLOCK', 'O_DIRECTORY'):
            setattr(fake, name, getattr(os, name))
        identity = dict(name='md_ordinary', block=dict(major=9, minor=127),
                        sysfs_inode=dict(dev=7, ino=82))
        fake.fstat.side_effect = lambda fd: SimpleNamespace(st_dev=7,
            st_ino=82 if fd == 20 else fd, st_mode=stat.S_IFDIR if fd in (20, 21) else stat.S_IFREG)
        fake.open.side_effect = lambda name, flags, dir_fd: {'md': 21, 'metadata_version': 22, 'dev': 23}[name]
        fake.read.return_value = b'9:127\n'
        fake.close.return_value = None
        with mock.patch.object(ordinary_md, 'os', fake), \
                mock.patch.object(ordinary_md, '_sysfs_fd', return_value=20), \
                mock.patch.object(firmware_runtime, '_magic', return_value=0x62656572), \
                mock.patch.object(ordinary_md, '_write_once', return_value=4) as write:
            self.assertEqual(4, ordinary_md._write_setup(identity, 'metadata_version', b'1.2\n'))
            write.assert_called_once_with(22, b'1.2\n')
            self.assertIn(mock.call('metadata_version',
                os.O_WRONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=21), fake.open.call_args_list)
            self.assertEqual({20, 21, 22, 23}, {call.args[0] for call in fake.close.call_args_list})
            write.reset_mock()
            identity['sysfs_inode']['ino'] = 99
            self.assertRaises(exception.DeviceMutationConflict,
                ordinary_md._write_setup, identity, 'metadata_version', b'1.2\n')
            write.assert_not_called()

    def test_one_libc_write_has_exact_fd_buffer_count_and_no_eintr_retry(self):
        import ctypes
        from nova.privsep import ordinary_md
        data = b'1.2\n'
        for result in (len(data), -1, 0, len(data) - 1):
            sends = []
            def write(fd, buffer, count):
                sends.append((fd, ctypes.string_at(buffer, count)))
                return result
            libc = SimpleNamespace(write=mock.Mock(side_effect=write))
            with mock.patch.object(ordinary_md, 'platform') as platform, \
                    mock.patch.object(ordinary_md.ctypes, 'CDLL', return_value=libc), \
                    mock.patch.object(ordinary_md.ctypes, 'get_errno', return_value=4):
                platform.system.return_value, platform.machine.return_value = 'Linux', 'x86_64'
                if result == len(data):
                    self.assertEqual(len(data), ordinary_md._write_once(40, data))
                else:
                    self.assertRaises(exception.DeviceMutationConflict, ordinary_md._write_once, 40, data)
            self.assertEqual([(40, data)], sends)

    def test_write_rejects_foreign_abi_and_invalid_payload_before_send(self):
        from nova.privsep import ordinary_md
        with mock.patch.object(ordinary_md, 'platform') as platform, \
                mock.patch.object(ordinary_md.ctypes, 'CDLL') as library:
            platform.system.return_value, platform.machine.return_value = 'Darwin', 'arm64'
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md._write_once, 40, b'1.2\n')
            platform.system.return_value, platform.machine.return_value = 'Linux', 'x86_64'
            for payload in (b'', b'a' * 4097, '1.2', b'1\0.2'):
                self.assertRaises(exception.DeviceMutationConflict, ordinary_md._write_once, 40, payload)
            library.assert_not_called()



class RestorePrefixTest(test.NoDBTestCase):
    fixture = ArrayTest.fixture
    observe = ArrayTest.observe
    proof = ContractTest.proof
    classified_proof = ContractTest.classified_proof

    def setUp(self):
        super().setUp()
        self.ci, self.classified = self.classified_proof()
        self.name = 'md_owned'
        self.empty = dict(version=1, name=self.name, block=dict(major=9, minor=7),
            sysfs_inode=dict(dev=7, ino=100), metadata_version='none', state='clear',
            component_kib=0, members=[])

    def prefix(self, count):
        import copy
        value = copy.deepcopy(self.empty)
        value['metadata_version'] = self.classified['metadata_version']
        for index, item in enumerate(sorted(self.classified['members'], key=lambda item:
                item['member']['public']['metadata']['identity']['role'])[:count]):
            member = item['member']; metadata = member['public']['metadata']['identity']
            value['members'].append(dict(path=member['path'], block=member['block'],
                sysfs_inode=dict(dev=7, ino=200 + index), offset=metadata['data_offset'],
                size_kib=metadata['data_sectors'] // 2, slot='none', state='spare'))
        if count:
            value.update(state='inactive', component_kib=min(item['size_kib'] for item in value['members']))
        return value

    def test_empty_metadata_and_each_member_prefix_preserve_allocated_identity(self):
        from nova.compute import ordinary_md
        ordinary_md.setup_prefix(self.ci, self.classified, self.name, self.empty, None)
        previous = self.empty
        for count in range(3):
            current = self.prefix(count)
            ordinary_md.setup_prefix(self.ci, self.classified, self.name, current, count, previous)
            previous = current

    def test_same_name_foreign_inode_reordered_role_or_replaced_member_refuses(self):
        import copy
        from nova.compute import ordinary_md
        previous = self.prefix(1)
        for field in ('inode', 'old_member', 'offset', 'state', 'role'):
            value = self.prefix(2)
            if field == 'inode': value['sysfs_inode']['ino'] += 1
            elif field == 'old_member': value['members'][0]['sysfs_inode']['ino'] += 1
            elif field == 'offset': value['members'][1]['offset'] += 1
            elif field == 'state': value['state'] = 'active'
            else: value['members'] = value['members'][1:]
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.setup_prefix,
                self.ci, self.classified, self.name, value, 2, previous)
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md.setup_prefix,
            self.ci, self.classified, self.name, self.prefix(1), 0, self.empty)


class AbsenceInventoryTest(test.NoDBTestCase):
    def peer(self):
        from nova.privsep import ordinary_md
        lists = {'/sys/class/block': ['md4', 'nvme1n1', 'sda'],
                 '/sys/class/block/md4/md': ['array_state', 'dev-nvme1n1']}
        attrs = {'/sys/class/block/md4/dev': '9:4',
                 '/sys/class/block/md4/md/uuid': '61616161-6161-6161-6161-616161616161',
                 '/sys/class/block/md4/md/dev-nvme1n1/block/dev': '25:1'}
        self.patchers = [mock.patch.object(ordinary_md, '_entries', side_effect=lists.__getitem__),
            mock.patch.object(ordinary_md, '_text', side_effect=attrs.__getitem__),
            mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=40))]
        for patch in self.patchers:
            patch.start(); self.addCleanup(patch.stop)
        return ordinary_md, lists, attrs

    def test_inventory_observes_names_uuid_and_members_without_md_device_open(self):
        native, lists, attrs = self.peer()
        with mock.patch.object(native.os, 'open', side_effect=AssertionError('no MD node open')):
            value = native.inventory()
        self.assertEqual([dict(name='md4', block=dict(major=9, minor=4),
            sysfs_inode=dict(dev=7, ino=40), array_uuid='61' * 16,
            members=[dict(major=25, minor=1)])], value)
        native.require_absent(value, 'md_new', '62' * 16, [dict(major=25, minor=2)])

    def test_any_existing_name_uuid_or_member_conflict_refuses_allocation(self):
        native, lists, attrs = self.peer()
        value = native.inventory()
        for name, array_uuid, members in (
                ('md4', '62' * 16, [dict(major=25, minor=2)]),
                ('md_new', '61' * 16, [dict(major=25, minor=2)]),
                ('md_new', '62' * 16, [dict(major=25, minor=1)])):
            self.assertRaises(exception.DeviceMutationConflict, native.require_absent,
                              value, name, array_uuid, members)
        attrs['/sys/class/block/md4/md/uuid'] = 'malformed'
        self.assertRaises(exception.DeviceMutationConflict, native.inventory)


class RestoreNativeTest(test.NoDBTestCase):
    fixture = ArrayTest.fixture
    observe = ArrayTest.observe
    proof = ContractTest.proof
    classified_proof = ContractTest.classified_proof
    prefix = RestorePrefixTest.prefix

    def setUp(self):
        super().setUp()
        self.stub_out('nova.privsep.sys_admin_pctxt.client_mode', False)
        self.ci, self.classified = self.classified_proof()
        self.name = 'md_owned'
        self.empty = dict(version=1, name=self.name, block=dict(major=9, minor=7),
            sysfs_inode=dict(dev=7, ino=100), metadata_version='none', state='clear',
            component_kib=0, members=[])

    def test_allocate_then_start_use_separate_single_sends_and_allow_settled_counters(self):
        import copy
        from nova.privsep import ordinary_md as native
        from nova.privsep import ordinary_md_profile as profile
        candidate = dict(modules=[dict(name='md_mod', identity=dict(dev=7, ino=70))])
        unused, evidence = self.proof()
        array = evidence['array']
        array.update(path='/dev/' + self.name, block=self.empty['block'], sysfs_inode=self.empty['sysfs_inode'])
        for member in array['members']:
            member['public']['metadata']['state']['events'] += 1
            member['public']['bitmap']['state']['events'] += 1
        with mock.patch.object(profile, 'capture', return_value=candidate), \
                mock.patch.object(native, 'inventory', return_value=[]), \
                mock.patch.object(native, 'restore_members'), \
                mock.patch.object(native, 'inactive', return_value=self.empty), \
                mock.patch.object(native, '_write_allocate', return_value=9) as allocate, \
                mock.patch.object(native, '_write_setup') as send, \
                mock.patch.object(native, 'observe', return_value=array):
            result = native.allocate(self.ci, self.classified, self.name, candidate)
            self.assertEqual(dict(written=9, prefix=self.empty), result)
            allocate.assert_called_once_with(self.name, dict(dev=7, ino=70))
            send.assert_not_called()
            native.inactive.return_value = self.prefix(2)
            send.return_value = 7
            result = native.start_existing(self.ci, self.classified, self.name, candidate, self.prefix(2), False)
            self.assertEqual(array, result['array'])
            self.assertEqual(7, result['written'])
            send.assert_called_once_with({key: self.empty[key] for key in ('name', 'block', 'sysfs_inode')},
                                        'array_state', b'active\n')

    def test_allocation_conflict_and_start_post_identity_refuse_without_cleanup(self):
        import copy
        from nova.privsep import ordinary_md as native
        from nova.privsep import ordinary_md_profile as profile
        candidate = dict(modules=[dict(name='md_mod', identity=dict(dev=7, ino=70))])
        unused, evidence = self.proof()
        with mock.patch.object(profile, 'capture', return_value=candidate), \
                mock.patch.object(native, 'inventory', return_value=[dict(name=self.name)]), \
                mock.patch.object(native, 'restore_members'), \
                mock.patch.object(native, 'inactive', return_value=self.prefix(2)), \
                mock.patch.object(native, '_write_allocate') as allocate, \
                mock.patch.object(native, '_write_setup', return_value=7) as send, \
                mock.patch.object(native, 'observe', return_value=evidence['array']):
            self.assertRaises(exception.DeviceMutationConflict, native.allocate,
                              self.ci, self.classified, self.name, candidate)
            allocate.assert_not_called()
            self.assertRaises(exception.DeviceMutationConflict, native.start_existing,
                              self.ci, self.classified, self.name, candidate, self.prefix(2), False)
            send.assert_called_once()
            self.assertEqual('array_state', send.call_args.args[1])
            self.assertEqual(b'active\n', send.call_args.args[2])

    def test_metadata_and_member_children_have_exact_before_after_and_one_send(self):
        from nova.privsep import ordinary_md as native
        from nova.privsep import ordinary_md_profile as profile
        candidate = dict(candidate='fake external profile leaf')
        previous = self.empty
        with mock.patch.object(profile, 'capture', return_value=candidate), \
                mock.patch.object(native, 'restore_members') as members, \
                mock.patch.object(native, 'inactive') as current, \
                mock.patch.object(native, '_write_setup') as write:
            current.side_effect = [previous, self.prefix(0)]
            write.return_value = 4
            result = native.select_metadata(self.ci, self.classified, self.name, candidate, previous)
            self.assertEqual(dict(written=4, prefix=self.prefix(0)), result)
            write.assert_called_once_with({key: previous[key] for key in ('name', 'block', 'sysfs_inode')},
                                          'metadata_version', b'1.2\n')
            for index in range(2):
                previous = result['prefix']; current.side_effect = [previous, self.prefix(index + 1)]
                block = self.classified['members'][index]['member']['block']
                payload = ('%s:%s\n' % (block['major'], block['minor'])).encode()
                write.reset_mock(); write.return_value = len(payload)
                result = native.bind_member(self.ci, self.classified, self.name, candidate, previous, index)
                self.assertEqual(self.prefix(index + 1), result['prefix'])
                write.assert_called_once_with({key: previous[key] for key in ('name', 'block', 'sysfs_inode')},
                                              'new_dev', payload)
            self.assertEqual(3, members.call_count)

    def test_unexpected_prefix_or_lost_send_never_retries_or_confirms(self):
        from nova.privsep import ordinary_md as native
        from nova.privsep import ordinary_md_profile as profile
        candidate = dict(candidate='fake external profile leaf')
        with mock.patch.object(profile, 'capture', return_value=candidate), \
                mock.patch.object(native, 'restore_members'), \
                mock.patch.object(native, 'inactive', return_value=self.prefix(1)), \
                mock.patch.object(native, '_write_setup') as write:
            self.assertRaises(exception.DeviceMutationConflict, native.select_metadata,
                              self.ci, self.classified, self.name, candidate, self.empty)
            write.assert_not_called()
            native.inactive.return_value = self.empty
            write.side_effect = TimeoutError('private CANARY')
            error = self.assertRaises(exception.DeviceMutationConflict, native.select_metadata,
                              self.ci, self.classified, self.name, candidate, self.empty)
            write.assert_called_once()
            self.assertNotIn('CANARY', str(error))

    def test_bound_members_revalidate_named_metadata_clean_bits_and_exact_holders(self):
        from nova.privsep import ordinary_md as native
        held = self.prefix(1)
        calls = []
        def namespace(path, block, read_public):
            original = next(item['member'] for item in self.classified['members'] if item['member']['path'] == path)
            role = original['public']['metadata']['identity']['role']
            raw, bitmap = member(role)
            ranges = {4096: bytes(raw), 8192: bytes(bitmap)}
            def read(size, offset):
                calls.append((path, offset, size))
                for start, data in ranges.items():
                    if start <= offset and offset + size <= start + len(data):
                        return data[offset - start:offset - start + size]
                return bytes(size)
            self.assertEqual(original['public'], read_public(read, CAPACITY))
            return original
        def holders(path):
            return [self.name] if '/25:2/' in path else []
        with mock.patch.object(native, '_namespace', side_effect=namespace), \
                mock.patch.object(native, '_entries', side_effect=holders), \
                mock.patch.object(native, '_sysfs_inode', side_effect=lambda path: dict(dev=7, ino=90 if '/25:2' in path else 91)), \
                mock.patch.object(native, '_text', return_value='512'):
            native.restore_members(self.classified, self.name, held)
            self.assertTrue(any(offset == 8192 + 256 for unused, offset, size in calls))
            native._entries.side_effect = lambda path: ['foreign']
            self.assertRaises(exception.DeviceMutationConflict, native.restore_members,
                              self.classified, self.name, held)


class MembershipRoutingTest(test.NoDBTestCase):
    def test_empty_holders_are_distinct_from_consistent_existing_md_and_partial_binding(self):
        from nova.privsep import ordinary_md
        selected = [dict(path='/dev/nvme4n2', block=dict(major=25, minor=2)),
                    dict(path='/dev/nvme5n2', block=dict(major=25, minor=3))]
        entries = {'/sys/dev/block/25:2/holders': [], '/sys/dev/block/25:3/holders': []}
        with mock.patch.object(ordinary_md, '_entries', side_effect=entries.__getitem__), \
                mock.patch.object(ordinary_md, '_sysfs_inode', return_value=dict(dev=7, ino=9)), \
                mock.patch.object(ordinary_md, '_text', side_effect=lambda path: path.split('/')[4]):
            self.assertEqual(dict(version=1, mode='unheld', name=None), ordinary_md.membership(selected))
            entries['/sys/dev/block/25:2/holders'] = ['md0']
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.membership, selected)
            entries['/sys/dev/block/25:3/holders'] = ['md0']
            self.assertEqual(dict(version=1, mode='bound', name='md0'), ordinary_md.membership(selected))
            entries['/sys/dev/block/25:3/holders'] = ['dm-1']
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.membership, selected)
