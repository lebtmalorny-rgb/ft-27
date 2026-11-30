# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""QEMU8.2 public LUKS1 structure, with no key/digest/salt reads."""
import struct

from nova import exception
from nova import test


class OrdinaryLuksTest(test.NoDBTestCase):
    def header(self):
        data = bytearray(592)
        data[:8] = b'LUKS\xba\xbe\x00\x01'
        for offset, value in ((8, b'aes'), (40, b'xts-plain64'), (72, b'sha256')):
            data[offset:offset + len(value)] = value
        struct.pack_into('>II', data, 104, 4096, 64)
        struct.pack_into('>I', data, 164, 1)
        for index in range(8):
            start = 208 + 48 * index
            struct.pack_into('>II', data, start, 0xAC71F3 if index == 0 else 0xDEAD, 1)
            struct.pack_into('>II', data, start + 40, 8 + 504 * index, 4000)
        return data

    def parse(self, data=None, capacity=8 * 1024 * 1024, encryption=None):
        from nova.privsep import ordinary_luks
        data = self.header() if data is None else data
        self.reads = []

        def read(size, offset):
            self.reads.append((offset, size))
            return bytes(data[offset:offset + size])
        return ordinary_luks.public_header(read, capacity, encryption or {})

    def qcow_header(self):
        data = bytearray(136)
        struct.pack_into('>IIQIIQIIQQIIQQQQII', data, 0,
            0x514649fb, 3, 0, 0, 16, 1024 ** 3, 2, 1,
            34 * 65536, 33 * 65536, 1, 0, 0, 0, 0, 0, 4, 104)
        struct.pack_into('>IIQQ', data, 104, 0x0537be77, 16, 65536, 4096 * 512)
        return data

    def qcow_bytes(self):
        image = bytearray(35 * 65536)
        image[:136] = self.qcow_header()
        image[65536:65536 + 592] = self.header()
        image[65536 + 112:65536 + 164] = b'X' * 52
        return image

    def qcow_parse(self, data=None):
        from nova.privsep import ordinary_luks
        data = self.qcow_bytes() if data is None else data
        self.reads = []
        def read(size, offset):
            self.reads.append((offset, size))
            return bytes(data[offset:offset + size])
        return ordinary_luks.public_qcow(read, len(data), {})

    def test_qcow_public_reader_rebases_only_public_luks_ranges(self):
        value = self.qcow_parse()
        self.assertEqual((65536, 4096 * 512),
            (value['container']['crypto_offset'], value['container']['crypto_length']))
        self.assertEqual(1024 ** 3, value['container']['virtual_size'])
        embedded = [(offset - 65536, size) for offset, size in self.reads if offset >= 65536]
        self.assertEqual([(0, 112), (164, 4)] + [entry for index in range(8)
            for entry in ((208 + 48 * index, 8), (248 + 48 * index, 8))], embedded)
        self.assertNotIn('XXXX', repr(value))

    def test_qcow_bad_crypto_extent_duplicate_and_corrupt_flag_refuse(self):
        variants = []
        for offset, value in ((112, 1), (112, 100 * 65536), (120, 591), (72, 2)):
            image = self.qcow_bytes()
            struct.pack_into('>Q', image, offset, value)
            variants.append(image)
        image = self.qcow_bytes()
        image[128:152] = image[104:128]
        variants.append(image)
        for image in variants:
            self.assertRaises(exception.DeviceMutationConflict, self.qcow_parse, image)

    def test_qcow_known_layout_and_backing_bounds_are_observations(self):
        image = self.qcow_bytes()
        struct.pack_into('>Q', image, 8, 160)
        struct.pack_into('>I', image, 16, 12)
        struct.pack_into('>Q', image, 72, 17)  # dirty and extended L2
        struct.pack_into('>Q', image, 80, 0x8000000000000001)
        struct.pack_into('>Q', image, 88, 0x8000000000000001)
        value = self.qcow_parse(image)
        self.assertEqual(16, value['container']['incompatible'])
        self.assertEqual(160, value['container']['backing_offset'])
        self.assertTrue(value['dirty'])
        self.assertFalse(any(offset <= 160 < offset + size for offset, size in self.reads))
        struct.pack_into('>Q', image, 8, 120)  # extension crosses its bound
        self.assertRaises(exception.DeviceMutationConflict, self.qcow_parse, image)

    def test_qcow_unknown_layout_never_follows_crypto_pointer(self):
        image = self.qcow_bytes()
        struct.pack_into('>Q', image, 72, 32)
        self.assertRaises(exception.DeviceMutationConflict, self.qcow_parse, image)
        self.assertFalse(any(offset >= 65536 for offset, size in self.reads))

    def test_qcow_fd_growth_and_normal_header_rewrite_keep_crypto_identity(self):
        import os
        import tempfile
        from nova.privsep import ordinary_luks
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'volume')
            with open(path, 'wb') as stream:
                stream.write(self.qcow_bytes())
            before = ordinary_luks._inspect(path, 'file_qcow2', {})
            with open(path, 'r+b') as stream:
                stream.seek(72)
                stream.write(struct.pack('>Q', 1))
                stream.seek(88)
                stream.write(struct.pack('>Q', 1))
                stream.seek(100)
                stream.write(struct.pack('>I', 112))
                stream.write(bytes(8))
                stream.write(self.qcow_header()[104:136])
                stream.truncate(36 * 65536)
            after = ordinary_luks._inspect(path, 'file_qcow2', {})
            self.assertEqual(ordinary_luks.stable_header(before),
                             ordinary_luks.stable_header(after))
            self.assertNotEqual(before, after)
            self.assertEqual(36 * 65536, after['physical_size'])

    def test_qcow_unknown_extensions_and_unused_backing_size_are_not_private_reads(self):
        image = self.qcow_bytes()
        struct.pack_into('>I', image, 16, 0xffffffff)  # undefined without offset
        image[128:144] = struct.pack('>II8s', 0x12345678, 3, b'XYZ' + bytes(5))
        value = self.qcow_parse(image)
        self.assertEqual(0xffffffff, value['container']['backing_size'])
        self.assertNotIn((136, 3), self.reads)
        self.assertNotIn('XYZ', repr(value))

    def test_qcow_feature_compression_and_refcount_grammar(self):
        image = self.qcow_bytes()
        struct.pack_into('>Q', image, 72, 8)
        struct.pack_into('>I', image, 100, 112)
        image[104:112] = bytes([1]) + bytes(7)
        image[112:144] = self.qcow_header()[104:136]
        value = self.qcow_parse(image)
        self.assertEqual(1, value['container']['compression'])
        # Structural recognition of zstd is not actual QEMU CONFIG_ZSTD proof.
        for offset, fmt, value in ((104, '>B', 0), (104, '>B', 2),
                                   (96, '>I', 7), (88, '>Q', 2)):
            bad = bytearray(image)
            struct.pack_into(fmt, bad, offset, value)
            self.assertRaises(exception.DeviceMutationConflict, self.qcow_parse, bad)
            self.assertFalse(any(offset >= 65536 for offset, size in self.reads))
        external = self.qcow_bytes()
        struct.pack_into('>Q', external, 72, 4)
        struct.pack_into('>Q', external, 88, 2)
        self.assertEqual(4, self.qcow_parse(external)['container']['incompatible'])
        struct.pack_into('>Q', external, 8, 160)
        self.assertRaises(exception.DeviceMutationConflict, self.qcow_parse, external)

    def test_exact_public_ranges_skip_digest_salts_and_key_material(self):
        value = self.parse(encryption=dict(cipher='aes-xts-plain64', key_size=512))
        self.assertEqual((1, 64, 4096),
            (value['version'], value['key_bytes'], value['payload_sector']))
        self.assertEqual([(0, 112), (164, 4)] + [entry for index in range(8)
            for entry in ((208 + 48 * index, 8), (248 + 48 * index, 8))], self.reads)
        self.assertEqual(1, sum(slot['active'] for slot in value['slots']))

    def test_version2_and_truncated_public_ranges_refuse(self):
        header = self.header()
        header[7] = 2
        self.assertRaises(exception.DeviceMutationConflict, self.parse, header)
        self.assertRaises(exception.DeviceMutationConflict, self.parse, self.header()[:591])

    def test_all_slots_require_disjoint_in_capacity_ranges(self):
        for offset, value in ((248 + 48, 8), (248, 0xFFFFFFFF),
                              (252, 3999), (208, 17), (212, 0)):
            with self.subTest(offset=offset, value=value):
                header = self.header()
                struct.pack_into('>I', header, offset, value)
                self.assertRaises(exception.DeviceMutationConflict, self.parse, header)
        self.assertRaises(exception.DeviceMutationConflict, self.parse,
                          capacity=4096 * 512)

    def test_explicit_metadata_extent_allows_payload_at_end_only(self):
        from nova.privsep import ordinary_luks
        header = self.header()
        reads = []
        def read(size, offset):
            reads.append((offset, size))
            return bytes(header[offset:offset + size])
        result = ordinary_luks.public_header(read, 4096 * 512, {}, metadata_extent=True)
        self.assertEqual(4096, result['payload_sector'])
        self.assertEqual([(0, 112), (164, 4)] + [entry for index in range(8)
            for entry in ((208 + 48 * index, 8), (248 + 48 * index, 8))], reads)
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_luks.public_header, read, 4096 * 512, {})
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_luks.public_header, read, 4096 * 512 - 1, {}, metadata_extent=True)

    def test_key_size_metadata_and_algorithm_constraints_refuse(self):
        self.assertRaises(exception.DeviceMutationConflict, self.parse,
                          encryption=dict(key_size=256))
        self.assertRaises(exception.DeviceMutationConflict, self.parse,
                          encryption=dict(cipher='aes-cbc-plain'))
        header = self.header()
        struct.pack_into('>I', header, 108, 63)
        self.assertRaises(exception.DeviceMutationConflict, self.parse, header)
        header = self.header()
        header[40:72] = b'cbc-essiv\0' + bytes(22)
        self.assertRaises(exception.DeviceMutationConflict, self.parse, header)

    def test_no_enabled_slot_is_not_native_new_io_evidence(self):
        header = self.header()
        struct.pack_into('>I', header, 208, 0xDEAD)
        self.assertRaises(exception.DeviceMutationConflict, self.parse, header)

    def test_actual_file_reader_binds_fd_identity_capacity_and_public_fields(self):
        import os
        import tempfile
        from nova.privsep import ordinary_luks
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'ordinary-volume')
            with open(path, 'wb') as stream:
                stream.write(self.header())
                stream.truncate(8 * 1024 * 1024)
            value = ordinary_luks._inspect(path, 'file', {})
            self.assertEqual('file', value['kind'])
            self.assertEqual(os.stat(path).st_ino, value['identity']['ino'])
            self.assertEqual(8 * 1024 * 1024, value['capacity'])
            self.assertEqual(64, value['header']['key_bytes'])

    def block_reader(self, drift=False, failed=False):
        import os
        import stat
        from types import SimpleNamespace
        from unittest import mock
        from nova.privsep import ordinary_luks
        identity = SimpleNamespace(st_mode=stat.S_IFBLK | 0o600,
            st_rdev=os.makedev(8, 1), st_dev=2, st_ino=3, st_size=0)
        header = self.header()
        calls = []

        def ioctl(fd, command, value, mutate):
            self.assertEqual((7, 0x80081272, True), (fd, command, mutate))
            self.assertEqual(8, len(value))
            if failed:
                raise OSError('synthetic capacity failure')
            calls.append(command)
            struct.pack_into('=Q', value, 0,
                8 * 1024 * 1024 + (512 if drift and len(calls) > 1 else 0))
            return 0
        with mock.patch.object(ordinary_luks.os.path, 'realpath', return_value='/dev/test'), \
                mock.patch.object(ordinary_luks.os, 'stat', return_value=identity), \
                mock.patch.object(ordinary_luks.os, 'fstat', return_value=identity), \
                mock.patch.object(ordinary_luks.os, 'open', return_value=7) as opened, \
                mock.patch.object(ordinary_luks.os, 'close') as closed, \
                mock.patch.object(ordinary_luks.os, 'pread', side_effect=lambda fd, size, off:
                    bytes(header[off:off + size])), \
                mock.patch.object(ordinary_luks.fcntl, 'ioctl', side_effect=ioctl):
            try:
                result = ordinary_luks._inspect('/dev/link', 'block', {})
            finally:
                closed.assert_called_once_with(7)
                self.assertEqual(os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
                                 opened.call_args[0][1])
        return result

    def test_block_reader_uses_exact_readonly_capacity_abi(self):
        value = self.block_reader()
        self.assertEqual(('block', 8 * 1024 * 1024),
                         (value['kind'], value['capacity']))

    def test_failed_or_changed_fd_capacity_never_returns_header_evidence(self):
        self.assertRaises(exception.DeviceMutationConflict, self.block_reader, drift=True)
        self.assertRaises(exception.DeviceMutationConflict, self.block_reader, failed=True)
