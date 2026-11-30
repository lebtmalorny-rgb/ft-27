# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Closed reference ELF byte equality, not execution/loader authority.

Inventory: official Rocky9.8 nvme-cli2.16-1, libnvme1.16.1-3,
glibc2.34-284.el9_8.4, json-c0.14-11, keyutils1.6.3-1, libgcc11.5.0-14,
openssl-libs3.5.8-2.el9_8, zlib1.2.11-40 (x86_64). Exact bytes equal the
inspected ELF structure; no general ELF parser or caller manifest is needed.

This static NEEDED inventory is NOT completed initializer/environment review,
a statement about the target image, source rebuild proof, or a load grant.
Held original selection/path/cache/interpreter/origin and actual owner binding,
conventional loader/environment and process settlement remain separate work.
No I/O, RPC, process, library loading or mutable caller-supplied policy here.
"""
import hashlib
from types import MappingProxyType

from os_brick.privileged import ordinary_connector as origin

# (exact full file byte count, SHA256, ordered DT_NEEDED). No runtime path is chosen
# by this inventory. The fixed main PT_INTERP is /lib64/ld-linux-x86-64.so.2;
# future current resolution must corroborate it with the loader SONAME object.
_REFERENCES = MappingProxyType({
    'nvme': (1689288,
             'fc9c5cd5c16849f8dbfe2a0c7ef49bbe439c9dd2d41a1a12c511f2adb581b4c4',
             ('libnvme.so.1', 'libnvme-mi.so.1', 'libjson-c.so.5', 'libgcc_s.so.1', 'libc.so.6')),
    'libnvme.so.1': (229304,
             '8d1b8a16dd23c337b7a3fd068482a69c2d477aa1971801a7c463ae1b95f82dc8',
             ('libjson-c.so.5', 'libcrypto.so.3', 'libkeyutils.so.1', 'libgcc_s.so.1', 'libc.so.6')),
    'libnvme-mi.so.1': (53336,
             'e34f61edc3a769d18d899187c9e587afa99f684cba18cd006fde4cc19d9ebfe2',
             ('libgcc_s.so.1', 'libc.so.6')),
    'ld-linux-x86-64.so.2': (939544,
             '054d2512e12ea01a0d89abcedd3769ba817f87db19b33d1a811fdc760f025a00', ()),
    'libc.so.6': (2549360,
             'bb8110ab255193b69d1491b8064fec29f510cfce2a3fb91e63d3e447961eb8a1',
             ('ld-linux-x86-64.so.2',)),
    'libjson-c.so.5': (75680,
             '41911dcc512f9b9b10db9cbd19aa381f776a8b258f6c804589fd28afb57e0b24',
             ('libc.so.6', 'ld-linux-x86-64.so.2')),
    'libkeyutils.so.1': (23992,
             '1a026bfe7326ec43967dfa4adedce780c8154b4ca92bc2f5bf868111fa0b59b4',
             ('libc.so.6',)),
    'libcrypto.so.3': (6167016,
             'c37e28d8705c4e7b6ff12d3fe461beb34847279228fb7e38390085d1c7ca2a3e',
             ('libz.so.1', 'libc.so.6')),
    'libgcc_s.so.1': (116408,
             '6e7aa8810311b391a45e97dfaedef85d85b9790ce43da903fd740e2c5862c3f6',
             ('libc.so.6',)),
    'libz.so.1': (102552,
             'a3a41e5539e19c5617404a657cdff4cad75774c3c683c1c2e7557e2001088425',
             ('libc.so.6',)),
})


def _check(data, size, digest):
    # Size equality is checked BEFORE hashing; oversized/mutable data never
    # changes a bound or substitutes for a complete immutable file observation.
    if (type(data) is not bytes or len(data) != size or
            hashlib.sha256(data).hexdigest() != digest):
        origin._fail()


def verify(role, data):
    """Validate one closed role's bytes. Return no capability or load grant."""
    try:
        if type(role) is not str or role not in _REFERENCES:
            origin._fail()
        size, digest = _REFERENCES[role][:2]
        _check(data, size, digest)
    except BaseException:
        origin._fail()
