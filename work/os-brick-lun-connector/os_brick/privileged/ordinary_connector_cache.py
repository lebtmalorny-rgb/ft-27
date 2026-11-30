# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Pure finite glibc cache1.1 observation for the reference NVMe closure.

No filesystem reads, RPC, executable/dependency grant or build attestation.
This deliberately supports only standalone little-endian new-format writer
frames. Old/combined caches, required hwcaps/default fallback and other loader
profiles still require qualification. Returned paths are observations only.
"""
import re
import struct

from os_brick.privileged import ordinary_connector as origin

_REQUIRED = frozenset((b'libz.so.1', b'libnvme.so.1', b'libnvme-mi.so.1',
                       b'libkeyutils.so.1', b'libjson-c.so.5', b'libgcc_s.so.1',
                       b'libcrypto.so.3', b'libc.so.6', b'ld-linux-x86-64.so.2'))
_LIMIT = 8 * 1024 * 1024


def _name(value):
    if (not 0 < len(value) <= 255 or any(c < 33 or c > 126 for c in value)
            or b'/' in value):
        origin._fail()
    # The source comparator accumulates into signed C int. This profile never
    # attempts to emulate overflow or rely on undefined signed arithmetic.
    if any(len(part) > 10 or int(part) > 2147483647
           for part in re.findall(rb'[0-9]+', value)):
        origin._fail()
    return value


def _compare(left, right):
    """glibc _dl_cache_libcmp on already bounded ASCII/numeric names."""
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i], right[j]
        ad, bd = 48 <= a <= 57, 48 <= b <= 57
        if ad and bd:
            ie, je = i, j
            while ie < len(left) and 48 <= left[ie] <= 57:
                ie += 1
            while je < len(right) and 48 <= right[je] <= 57:
                je += 1
            delta = int(left[i:ie]) - int(right[j:je])
            if delta:
                return delta
            i, j = ie, je
        elif ad != bd:
            return 1 if ad else -1
        elif a != b:
            return a - b
        else:
            i += 1
            j += 1
    return (i < len(left)) - (j < len(right))


def _path(value):
    if (not 1 < len(value) <= 4096 or not value.startswith(b'/') or
            any(c < 33 or c > 126 for c in value) or
            any(part in (b'', b'.', b'..') for part in value[1:].split(b'/'))):
        origin._fail()
    return value.decode('ascii')


def _extensions(data, offset, strings_end, string):
    if offset == 0:
        if strings_end != len(data):
            origin._fail()
        return ()
    # This is the supported ldconfig writer framing, not every layout a future
    # permissive loader could consume. Only alignment padding may be a gap.
    if (offset != (strings_end + 3) & ~3 or offset + 8 > len(data) or
            any(data[strings_end:offset])):
        origin._fail()
    magic, count = struct.unpack_from('<II', data, offset)
    if magic != 0xeaa42174 or count not in (1, 2):
        origin._fail()
    end = offset + 8 + 16 * count
    if end > len(data):
        origin._fail()
    sections = {}
    ranges = []
    for index in range(count):
        tag, flags, start, size = struct.unpack_from('<IIII', data, offset + 8 + index * 16)
        if (tag not in (0, 1) or tag in sections or flags != 0 or
                size == 0 or start < end or size > len(data) - start):
            origin._fail()
        sections[tag] = (start, size)
        ranges.append((start, start + size))
    # The writer emits contiguous payload sections. This also rejects overlap,
    # unexplained trailing bytes and payload claims inside any preceding table.
    for start, finish in sorted(ranges):
        if start != end:
            origin._fail()
        end = finish
    if end != len(data) or 0 not in sections:
        origin._fail()
    start, size = sections[0]
    if size > 1024 or any(c < 32 or c > 126 for c in data[start:start + size]):
        origin._fail()
    if 1 not in sections:
        return ()
    start, size = sections[1]
    if start % 4 or size % 4 or size // 4 > 4096:
        origin._fail()
    names = []
    for at in range(start, start + size, 4):
        name = _name(string(struct.unpack_from('<I', data, at)[0]))
        if names and names[-1] >= name:
            origin._fail()
        names.append(name)
    return tuple(names)


def _parse(data):
    if type(data) is not bytes or not 48 < len(data) <= _LIMIT:
        origin._fail()
    magic, version, nlibs, length, flags, extension, a, b, c = struct.unpack_from(
        '<17s3sIIB3xI3I', data)
    if (magic != b'glibc-ld.so.cache' or version != b'1.1' or flags != 2 or
            any(data[29:32]) or (a, b, c) != (0, 0, 0) or
            not 1 <= nlibs <= 65536):
        origin._fail()
    start = 48 + 24 * nlibs
    end = start + length
    if length == 0 or start > len(data) or end > len(data):
        origin._fail()

    def string(index):
        if not start <= index < end:
            origin._fail()
        # Names and paths share the pool, including suffix offsets. Never read
        # into extensions merely because the loader's mapped range is larger.
        nul = data.find(b'\0', index, min(end, index + 4097))
        if nul < 0:
            origin._fail()
        return data[index:nul]

    hwcaps = _extensions(data, extension, end, string)
    result = {}
    previous = None
    for index in range(nlibs):
        abi, key, value, osversion, hwcap = struct.unpack_from('<iIIIQ', data, 48 + index * 24)
        name = _name(string(key))
        path = _path(string(value))
        if previous is not None and _compare(previous, name) < 0:
            origin._fail()
        previous = name
        # Validate the referenced extension even for an unrelated library;
        # do not evaluate CPU compatibility or select an hwcaps alternative.
        if ((hwcap >> 32) & ~1023) == (1 << 30):
            if (hwcap & 0xffffffff) >= len(hwcaps):
                origin._fail()
        equivalent = [required for required in _REQUIRED if _compare(name, required) == 0]
        if not equivalent:
            continue
        if name != equivalent[0]:
            origin._fail()
        if abi != 0x303:
            continue  # Other ABIs are not eligible x86_64 mappings.
        if osversion != 0 or hwcap != 0 or name in result:
            origin._fail()
        result[name] = path
    if result.keys() != _REQUIRED:
        origin._fail()
    return {name.decode('ascii'): result[name] for name in sorted(result)}


def nvme_libraries(data):
    """Return the closed reference names' observed paths, never load authority."""
    try:
        return _parse(data)
    except BaseException:
        origin._fail()
