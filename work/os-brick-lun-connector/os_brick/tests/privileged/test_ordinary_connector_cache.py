# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Pure writer-shaped cache bytes; no target filesystem or loader execution."""
import importlib
import struct
import unittest


# Hand-ordered with the glibc descending numeric-name comparator.  These are
# the fixed reference's names, not an execution/dependency manifest authority.
_NAMES = (b'libz.so.1', b'libnvme.so.1', b'libnvme-mi.so.1',
          b'libkeyutils.so.1', b'libjson-c.so.5', b'libgcc_s.so.1',
          b'libcrypto.so.3', b'libc.so.6', b'ld-linux-x86-64.so.2')


def table(rows=None, hwcaps=(), extensions=True):
    if rows is None:
        rows = [(name, b'/usr/lib64/' + name, 0x303, 0, 0)
                for name in _NAMES]
    start = 48 + 24 * len(rows)
    strings = bytearray()

    def intern(value):
        # Actual writer may share suffixes. In particular the SONAME key may
        # point inside its path rather than after a preceding NUL.
        needle = value + b'\0'
        index = strings.find(needle)
        if index < 0:
            index = len(strings)
            strings.extend(needle)
        return start + index

    entries = []
    for name, path, flags, osversion, hwcap in rows:
        value = intern(path)
        key = intern(name)
        entries.append(struct.pack('<iIIIQ', flags, key, value, osversion, hwcap))
    indices = [intern(name) for name in hwcaps]
    end = start + len(strings)
    offset = (end + 3) & ~3 if extensions else 0
    header = struct.pack('<17s3sIIB3xI3I', b'glibc-ld.so.cache', b'1.1',
                         len(rows), len(strings), 2, offset, 0, 0, 0)
    result = header + b''.join(entries) + bytes(strings)
    if extensions:
        generator = b'ldconfig (GNU libc) stable release version 2.34'
        count = 2 if indices else 1
        data_offset = offset + 8 + 16 * count
        caps = b''.join(struct.pack('<I', index) for index in indices)
        sections = struct.pack('<IIII', 0, 0, data_offset + len(caps), len(generator))
        if indices:
            sections += struct.pack('<IIII', 1, 0, data_offset, len(caps))
        result += b'\0' * (offset - end)
        result += struct.pack('<II', 0xeaa42174, count) + sections + caps + generator
    return result


class CacheTest(unittest.TestCase):
    def test_writer_table_preserves_suffix_keys_and_raw_generator(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_cache')
        raw = table()
        self.assertEqual(b'glibc-ld.so.cache1.1', raw[:20])
        key = struct.unpack_from('<I', raw, 52)[0]
        self.assertEqual(ord('/'), raw[key - 1])
        self.assertNotEqual(0, raw[-1])  # Generator is not a C string.
        self.assertEqual({name.decode(): '/usr/lib64/' + name.decode()
                          for name in _NAMES}, native.nvme_libraries(raw))

    def parse(self, raw):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_cache')
        return native.nvme_libraries(raw)

    def refused(self, raw):
        from os_brick.privileged import ordinary_connector as origin
        with self.assertRaises(origin.ObservationIncomplete) as error:
            self.parse(raw)
        self.assertNotIn('PRIVATE-CACHE', str(error.exception))

    def rows(self):
        return [(name, b'/usr/lib64/' + name, 0x303, 0, 0) for name in _NAMES]

    def test_unrelated_numeric_sort_and_hwcaps_do_not_replace_required_path(self):
        rows = [(b'libother.so.10', b'/usr/lib64/glibc-hwcaps/x86-64-v3/libother.so.10',
                 0x303, 0, (1 << 62) | (2 << 32)),
                (b'libother.so.10', b'/usr/lib64/libother.so.10', 0x303, 0, 0),
                (b'libother.so.2', b'/usr/lib64/libother.so.2', 0x303, 0, 0)]
        all_rows = self.rows()
        all_rows[1:1] = rows
        self.assertEqual('/usr/lib64/libnvme.so.1',
                         self.parse(table(all_rows, hwcaps=(b'x86-64-v3',)))['libnvme.so.1'])
        all_rows[1], all_rows[3] = all_rows[3], all_rows[1]
        self.refused(table(all_rows, hwcaps=(b'x86-64-v3',)))

    def test_required_numeric_alias_cannot_hide_beside_exact_or_replace_it(self):
        for exact in (True, False):
            rows = self.rows()
            alias = (b'libnvme.so.01', b'/private/PRIVATE-CACHE', 0x303, 0, 0)
            if exact:
                rows.insert(1, alias)
            else:
                rows[1] = alias
            with self.subTest(exact=exact):
                self.refused(table(rows))

    def test_duplicate_missing_and_required_hwcaps_or_osversion_refuse(self):
        rows = self.rows()
        cases = [rows[:1] + [rows[1]] + rows[1:], rows[:1] + rows[2:]]
        for flags, osversion, hwcap in ((0x303, 1, 0), (0x303, 0, 1),
                                       (0x303, 0, 1 << 62), (3, 0, 0)):
            changed = list(rows)
            changed[1] = rows[1][:2] + (flags, osversion, hwcap)
            cases.append(changed)
        for case in cases:
            with self.subTest(case=cases.index(case)):
                self.refused(table(case, hwcaps=(b'x86-64-v3',)))
        # A genuinely other ABI is not an eligible duplicate.
        rows.insert(2, rows[1][:2] + (3, 0, 0))
        self.assertEqual('/usr/lib64/libnvme.so.1', self.parse(table(rows))['libnvme.so.1'])

    def test_header_and_integer_bounds_are_strict(self):
        good = table()
        mutations = [(0, b'ld.so-1.7.0'), (17, b'1.2'), (31, b'\1'),
                     (20, struct.pack('<I', 0xffffffff)),
                     (24, struct.pack('<I', 0xffffffff)),
                     (28, b'\3'), (29, b'\1'), (36, b'\1')]
        for offset, value in mutations:
            bad = bytearray(good)
            bad[offset:offset + len(value)] = value
            with self.subTest(offset=offset):
                self.refused(bytes(bad))
        for bad in (b'', good[:47], good[:-1], good + b'\0', bytearray(good),
                    b'x' * (8 * 1024 * 1024 + 1)):
            self.refused(bad)

    def test_offsets_must_name_terminated_strings_inside_declared_table(self):
        good = table()
        start = 48 + 24 * len(_NAMES)
        strings_end = start + struct.unpack_from('<I', good, 24)[0]
        extension = struct.unpack_from('<I', good, 32)[0]
        for field in (52, 56):
            for offset in (0, 48, start - 1, strings_end, extension, 0xffffffff):
                bad = bytearray(good)
                struct.pack_into('<I', bad, field, offset)
                with self.subTest(field=field, offset=offset):
                    self.refused(bytes(bad))
        bad = bytearray(good)
        bad[strings_end - 1] = ord('x')
        self.refused(bytes(bad))

    def test_invalid_path_key_numeric_overflow_and_sort_refuse(self):
        for path in (b'relative', b'/usr/../lib64/x', b'/usr//lib64/x',
                     b'/usr/lib64/x\n', b'/usr/lib64/\xff'):
            rows = self.rows()
            rows[1] = (rows[1][0], path, 0x303, 0, 0)
            self.refused(table(rows))
        for key in (b'libother.so.2147483648', b'libother.so.' + b'9' * 300,
                    b'libother.so.\xff'):
            rows = self.rows()
            rows.insert(1, (key, b'/usr/lib64/other', 0x303, 0, 0))
            self.refused(table(rows))
        rows = self.rows()
        rows[0], rows[1] = rows[1], rows[0]
        self.refused(table(rows))

    def test_extension_framing_overlap_and_unknown_sections_refuse(self):
        good = table(hwcaps=(b'x86-64-v3',))
        offset = struct.unpack_from('<I', good, 32)[0]
        mutations = [(32, offset + 1), (offset, 0), (offset + 4, 0xffffffff),
                     (offset + 8, 2), (offset + 12, 1),
                     (offset + 16, 48), (offset + 20, 0xffffffff),
                     (offset + 24, 0), (offset + 28, 1),
                     (offset + 32, offset + 8), (offset + 36, 3)]
        for position, value in mutations:
            bad = bytearray(good)
            struct.pack_into('<I', bad, position, value)
            with self.subTest(position=position):
                self.refused(bytes(bad))
        bad = bytearray(good)
        # Generator overlaps otherwise-valid hwcaps payload.
        caps_offset = struct.unpack_from('<I', good, offset + 32)[0]
        struct.pack_into('<I', bad, offset + 16, caps_offset)
        self.refused(bytes(bad))

    def test_extension_indices_and_generator_bytes_are_not_trusted(self):
        good = table(hwcaps=(b'x86-64-v2', b'x86-64-v3'))
        offset = struct.unpack_from('<I', good, 32)[0]
        caps_offset = struct.unpack_from('<I', good, offset + 32)[0]
        bad = bytearray(good)
        struct.pack_into('<I', bad, caps_offset, 0xffffffff)
        self.refused(bytes(bad))
        bad = bytearray(good)
        bad[caps_offset:caps_offset + 8] = good[caps_offset + 4:caps_offset + 8] + good[caps_offset:caps_offset + 4]
        self.refused(bytes(bad))
        bad = bytearray(good)
        bad[-1] = 0
        self.refused(bytes(bad))
        # The generator label is only framed bytes, never build attestation.
        bad = bytearray(good)
        generator_offset = struct.unpack_from('<I', good, offset + 16)[0]
        bad[generator_offset:] = b'X' * (len(good) - generator_offset)
        self.assertEqual(self.parse(good), self.parse(bytes(bad)))
        self.assertEqual(self.parse(good), self.parse(table(extensions=False)))


    def test_unrelated_hwcap_reference_cannot_escape_supported_extension(self):
        rows = self.rows()
        rows.insert(1, (b'libother.so.1', b'/usr/lib64/other', 0x303, 0, 1 << 62))
        good = table(rows, hwcaps=(b'x86-64-v3',))
        self.assertEqual('/usr/lib64/libc.so.6', self.parse(good)['libc.so.6'])
        self.refused(table(rows))
        rows[1] = rows[1][:4] + ((1 << 62) | 1,)
        self.refused(table(rows, hwcaps=(b'x86-64-v3',)))
        self.refused(table(hwcaps=(b'x86-64-v3', b'x86-64-v3')))
        self.refused(table(hwcaps=(b'x86-64-v3', b'x86-64-v2')))

    def test_framing_alignment_padding_and_limits_have_paired_valid_witness(self):
        rows = self.rows()
        # Deliberately produce an aligned directory preceded by nonempty pad.
        for suffix in (b'', b'x', b'xx', b'xxx'):
            rows[0] = (b'libz.so.1', b'/usr/lib64/libz.so.1' + suffix, 0x303, 0, 0)
            raw = table(rows)
            end = 48 + 24 * len(rows) + struct.unpack_from('<I', raw, 24)[0]
            offset = struct.unpack_from('<I', raw, 32)[0]
            if offset > end:
                break
        self.assertGreater(offset, end)
        self.assertEqual('/usr/lib64/libz.so.1' + suffix.decode(), self.parse(raw)['libz.so.1'])
        bad = bytearray(raw)
        bad[end] = 1
        self.refused(bytes(bad))
        for position, value in ((20, 0), (20, 65537), (24, 0),
                                (offset + 4, 0), (offset + 4, 3)):
            bad = bytearray(raw)
            struct.pack_into('<I', bad, position, value)
            self.refused(bytes(bad))
        for endian in (0, 1, 3, 6):
            bad = bytearray(raw)
            bad[28] = endian
            self.refused(bytes(bad))
        rows = self.rows()
        rows.insert(1, (b'libother.so.2147483647', b'/usr/lib64/other', 0x303, 0, 0))
        self.assertEqual('/usr/lib64/libc.so.6', self.parse(table(rows))['libc.so.6'])
