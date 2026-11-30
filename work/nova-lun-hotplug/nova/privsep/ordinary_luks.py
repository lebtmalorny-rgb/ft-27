# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Selective public LUKS1 observations for QEMU8.2 native decryption.

This never reads master-key digest, salt, password material or encrypted keys.
Public structure is not password verification or installed crypto qualification.
"""
import fcntl
import os
import platform
import stat
import struct
import sys

import nova.privsep

from nova.compute import device_mutation_contract as common
from nova import exception

HASHES = {'md5': 16, 'sha1': 20, 'sha224': 28, 'sha256': 32,
          'sha384': 48, 'sha512': 64, 'ripemd160': 20}
CIPHERS = {'aes': (16, 24, 32), 'serpent': (16, 24, 32),
           'twofish': (16, 24, 32), 'cast5': (16,)}


def _string(data):
    if b'\0' not in data:
        common.conflict()
    try:
        return data.split(b'\0', 1)[0].decode('ascii')
    except UnicodeError:
        raise exception.DeviceMutationConflict() from None


def public_header(read, capacity, encryption, *, metadata_extent=False):
    """read(size, offset) is bound to one opened object, checked by the caller."""
    def exact(size, offset):
        value = read(size, offset)
        if not isinstance(value, bytes) or len(value) != size:
            common.conflict()
        return value

    if type(capacity) is not int or not 592 <= capacity < 2 ** 64:
        common.conflict()
    prefix = exact(112, 0)
    if prefix[:8] != b'LUKS\xba\xbe\x00\x01':
        common.conflict()
    cipher, mode, hash_name = (_string(prefix[offset:offset + 32])
                              for offset in (8, 40, 72))
    payload, key_bytes = struct.unpack('>II', prefix[104:112])
    iterations = struct.unpack('>I', exact(4, 164))[0]
    slots = []
    for index in range(8):
        offset = 208 + 48 * index
        active, count = struct.unpack('>II', exact(8, offset))
        start, stripes = struct.unpack('>II', exact(8, offset + 40))
        if active not in (0xDEAD, 0xAC71F3):
            common.conflict()
        slots.append(dict(active=active == 0xAC71F3, iterations=count,
                          start_sector=start, stripes=stripes))
    result = dict(version=1, cipher=cipher, mode=mode, hash=hash_name,
                  payload_sector=payload, key_bytes=key_bytes,
                  master_iterations=iterations, slots=slots)
    validate_public(result, capacity, encryption, metadata_extent=metadata_extent)
    return result


def validate_public(value, capacity, encryption, *, metadata_extent=False):
    common.exact(value, ('version', 'cipher', 'mode', 'hash', 'payload_sector',
                         'key_bytes', 'master_iterations', 'slots'))
    cipher, mode, hash_name = (value[key] for key in ('cipher', 'mode', 'hash'))
    payload, key_bytes, iterations = (value[key] for key in
        ('payload_sector', 'key_bytes', 'master_iterations'))
    if (type(value['version']) is not int or value['version'] != 1 or
            type(capacity) is not int or not 592 <= capacity < 2 ** 64 or
            any(type(v) is not int or not 0 <= v < 2 ** 32
                for v in (payload, key_bytes, iterations)) or
            not isinstance(cipher, str) or not isinstance(hash_name, str) or
            not isinstance(mode, str) or len(mode) >= 32 or
            cipher not in CIPHERS or hash_name not in HASHES or
            not 1 <= key_bytes <= 64 or payload < 8 or
            type(metadata_extent) is not bool or payload * 512 > capacity or
            not metadata_extent and payload * 512 == capacity or iterations == 0):
        common.conflict()
    mode_name, separator, iv = mode.partition('-')
    iv_name, colon, iv_hash = iv.partition(':')
    if (not separator or mode_name not in ('ecb', 'cbc', 'xts', 'ctr') or
            iv_name not in ('plain', 'plain64', 'essiv') or
            colon and iv_hash not in HASHES):
        common.conflict()
    effective_bytes = key_bytes
    if mode_name == 'xts':
        if key_bytes % 2:
            common.conflict()
        effective_bytes //= 2
    if effective_bytes not in CIPHERS[cipher]:
        common.conflict()
    if iv_name == 'essiv' and (not colon or cipher == 'cast5' or
                               HASHES[iv_hash] not in CIPHERS[cipher]):
        common.conflict()
    expected_cipher = encryption.get('cipher')
    expected_size = encryption.get('key_size')
    if ((expected_cipher is not None and expected_cipher != cipher + '-' + mode)
            or expected_size is not None and (type(expected_size) is not int or
                                             expected_size != key_bytes * 8)):
        common.conflict()
    length = ((key_bytes * 4000 + 511) // 512 + 7) // 8 * 8
    slots, ranges = value['slots'], []
    if not isinstance(slots, list) or len(slots) != 8:
        common.conflict()
    for slot in slots:
        common.exact(slot, ('active', 'iterations', 'start_sector', 'stripes'))
        active, count, start, stripes = (slot[key] for key in
            ('active', 'iterations', 'start_sector', 'stripes'))
        if (type(active) is not bool or any(type(v) is not int or
                not 0 <= v < 2 ** 32 for v in (count, start, stripes))):
            common.conflict()
        end = start + length
        if (stripes != 4000 or active and count == 0 or start < 8 or
                end > payload or end >= 2 ** 32 or end * 512 > capacity or
                any(start < old_end and old_start < end
                    for old_start, old_end in ranges)):
            common.conflict()
        ranges.append((start, end))
    if not any(slot['active'] for slot in slots):
        common.conflict()


def qcow_layout(read, physical_size, *, encrypted=True):
    """Bounded public QEMU8.2 layout; no data or embedded crypto reads."""
    if type(physical_size) is not int or not 104 <= physical_size < 2 ** 63:
        common.conflict()
    def exact(size, offset):
        if offset < 0 or size < 0 or offset + size > physical_size:
            common.conflict()
        value = read(size, offset)
        if not isinstance(value, bytes) or len(value) != size:
            common.conflict()
        return value
    prefix = exact(72, 0)
    magic, version = struct.unpack_from('>II', prefix)
    backing_offset, backing_size, cluster_bits, virtual_size, method = struct.unpack_from(
        '>QIIQI', prefix, 8)
    if (magic != 0x514649fb or version not in (2, 3) or
            not 9 <= cluster_bits <= 21 or not 0 < virtual_size < 2 ** 63 or
            type(encrypted) is not bool or method != (2 if encrypted else 0)):
        common.conflict()
    incompatible = compatible = autoclear = 0
    header_length, refcount_order, compression = 72, 4, 0
    if version == 3:
        incompatible, compatible, autoclear, refcount_order, header_length = struct.unpack(
            '>QQQII', exact(32, 72))
        if incompatible & 2:
            common.conflict()
    cluster = 1 << cluster_bits
    if (header_length < (104 if version == 3 else 72) or
            header_length % 8 or header_length > cluster or
            backing_offset > cluster or backing_offset and
            backing_size > min(1023, cluster - backing_offset)):
        common.conflict()
    if version == 3 and header_length > 104:
        compression = exact(1, 104)[0]
    extension_end = backing_offset or cluster
    if header_length > extension_end:
        common.conflict()
    offset, crypto, seen, backing_format = header_length, None, set(), None
    while offset + 8 <= extension_end:
        kind, length = struct.unpack('>II', exact(8, offset))
        offset += 8
        padded = (length + 7) & ~7
        if offset + padded > extension_end:
            common.conflict()
        if kind == 0:
            if length != 0:
                common.conflict()
            break
        if kind in seen:
            common.conflict()
        seen.add(kind)
        if kind == 0x0537be77:
            if crypto is not None or length != 16:
                common.conflict()
            crypto = struct.unpack('>QQ', exact(16, offset))
        elif kind == 0xe2792aca:
            if not 1 <= length <= 15:
                common.conflict()
            backing_format = exact(length, offset).decode('ascii')
            if backing_format not in ('raw', 'qcow2'):
                raise exception.DeviceMutationUnsupported()
        offset += padded
    else:
        common.conflict()
    if encrypted and crypto is None or not encrypted and crypto is not None:
        common.conflict()
    crypto_offset, crypto_length = crypto if crypto is not None else (None, None)
    container = dict(version=version, cluster_bits=cluster_bits,
        header_length=header_length, virtual_size=virtual_size,
        crypto_offset=crypto_offset, crypto_length=crypto_length,
        backing_offset=backing_offset, backing_size=backing_size,
        incompatible=incompatible & ~1, compatible=compatible, autoclear=autoclear,
        compression=compression, refcount_order=refcount_order)
    _qcow_layout(container, physical_size, bool(incompatible & 1), encrypted=encrypted)
    return dict(container=container, dirty=bool(incompatible & 1),
                backing_format=backing_format)


def public_qcow(read, physical_size, encryption):
    """Selective public embedded LUKS1 fields after checked public pointers."""
    layout = qcow_layout(read, physical_size)
    container = layout['container']
    def embedded(size, offset):
        if offset < 0 or offset + size > container['crypto_length']:
            common.conflict()
        return read(size, container['crypto_offset'] + offset)
    header = public_header(embedded, container['crypto_length'], encryption, metadata_extent=True)
    result = dict(container=container, dirty=layout['dirty'], header=header)
    validate_qcow(result, physical_size, encryption)
    return result


def validate_qcow(value, physical_size, encryption):
    common.exact(value, ('container', 'header', 'dirty'))
    c = value['container']
    _qcow_layout(c, physical_size, value['dirty'])
    validate_public(value['header'], c['crypto_length'], encryption, metadata_extent=True)


def _qcow_layout(c, physical_size, dirty, *, encrypted=True):
    common.exact(c, ('version', 'cluster_bits', 'header_length', 'virtual_size',
        'crypto_offset', 'crypto_length', 'backing_offset', 'backing_size',
        'incompatible', 'compatible', 'autoclear', 'compression', 'refcount_order'))
    numeric = {key: value for key, value in c.items()
               if encrypted or key not in ('crypto_offset', 'crypto_length')}
    if (type(encrypted) is not bool or any(type(v) is not int or not 0 <= v < 2 ** 64
            for v in numeric.values()) or
            not encrypted and (c['crypto_offset'] is not None or c['crypto_length'] is not None) or
            type(dirty) is not bool or type(physical_size) is not int or
            not 104 <= physical_size < 2 ** 63 or c['version'] not in (2, 3) or
            not 9 <= c['cluster_bits'] <= 21 or not 0 < c['virtual_size'] < 2 ** 63):
        common.conflict()
    cluster = 1 << c['cluster_bits']
    if (c['header_length'] < (72 if c['version'] == 2 else 104) or
            c['header_length'] % 8 or c['header_length'] > cluster or
            c['backing_offset'] > cluster or c['backing_offset'] and (
                c['backing_offset'] < c['header_length'] or
                c['backing_size'] > min(1023, cluster - c['backing_offset'])) or
            encrypted and (c['crypto_offset'] < cluster or c['crypto_offset'] % cluster or
                c['crypto_length'] < 592 or
                c['crypto_offset'] + c['crypto_length'] > physical_size) or
            c['incompatible'] & ~0x1c or
            c['incompatible'] & 16 and c['cluster_bits'] < 14 or
            c['compression'] not in (0, 1) or
            bool(c['incompatible'] & 8) != bool(c['compression']) or
            c['header_length'] <= 104 and c['compression'] or
            c['refcount_order'] > 6 or
            c['autoclear'] & 2 and (not c['incompatible'] & 4 or c['backing_offset'])):
        common.conflict()
    if c['version'] == 2 and (c['header_length'] != 72 or c['refcount_order'] != 4 or
            any(c[k] for k in ('incompatible', 'compatible', 'autoclear', 'compression'))
            or dirty):
        common.conflict()


def stable_header(proof):
    """Compare validated evidence, excluding qualified QEMU allocation observations."""
    if proof is None or proof.get('format') != 'qcow2':
        return proof
    result = {key: value for key, value in proof.items()
              if key not in ('physical_size', 'dirty', 'container')}
    c = proof['container']
    result['container'] = {key: value for key, value in c.items()
        if key not in ('header_length', 'backing_offset', 'backing_size',
                       'compatible', 'autoclear')}
    result['container'].update(has_backing=bool(c['backing_offset']),
        backing_size=c['backing_size'] if c['backing_offset'] else None,
        raw_external=bool(c['autoclear'] & 2))
    return result


def _identity(value, kind):
    if not (stat.S_ISBLK(value.st_mode) if kind == 'block'
            else stat.S_ISREG(value.st_mode)):
        common.conflict()
    return dict(dev=value.st_dev, ino=value.st_ino, rdev=value.st_rdev)


def _capacity(fd, kind):
    if kind == 'file':
        return os.fstat(fd).st_size
    value = bytearray(8)
    # Linux5.14 x86_64 _IOR(0x12,114,size_t), direct u64 capacity result.
    status = fcntl.ioctl(fd, 0x80081272, value, True)
    if status != 0 or len(value) != 8:
        common.conflict()
    return struct.unpack('=Q', value)[0]


def _opened(path, kind, encryption):
    qcow = kind == 'file_qcow2'
    if qcow:
        kind = 'file'
    if kind not in ('block', 'file') or not os.path.isabs(path):
        common.conflict()
    resolved = os.path.realpath(path)
    before = _identity(os.stat(path), kind)
    fd = os.open(resolved, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        if _identity(os.fstat(fd), kind) != before:
            common.conflict()
        size = _capacity(fd, kind)
        read = lambda length, offset: os.pread(fd, length, offset)
        if qcow:
            first = dict(format='qcow2', physical_size=size,
                         **public_qcow(read, size, encryption))
            size = _capacity(fd, kind)
            current = dict(format='qcow2', physical_size=size,
                           **public_qcow(read, size, encryption))
            if stable_header(first) != stable_header(current):
                common.conflict()
            latest_size = _capacity(fd, kind)
            validate_qcow({k: current[k] for k in ('container', 'header', 'dirty')},
                          latest_size, encryption)
            current['physical_size'] = latest_size
        else:
            header = public_header(read, size, encryption)
            if public_header(read, size, encryption) != header or _capacity(fd, kind) != size:
                common.conflict()
            current = dict(capacity=size, header=header)
        if (
                _identity(os.fstat(fd), kind) != before or
                _identity(os.stat(path), kind) != before or
                os.path.realpath(path) != resolved):
            common.conflict()
        number = [os.major(before['rdev']), os.minor(before['rdev'])] if (
            kind == 'block') else None
        return dict(kind=kind, source=path, path=resolved, identity=before, number=number,
                    **current)
    finally:
        # Read-only observation descriptor; no volume, mapping or key cleanup.
        os.close(fd)


def _inspect(path, kind, encryption):
    try:
        return _opened(path, kind, encryption)
    except (OSError, ValueError, TypeError, struct.error):
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect(path, kind, encryption):
    if (sys.platform != 'linux' or platform.machine() != 'x86_64' or
            struct.calcsize('P') != 8):
        raise exception.DeviceMutationUnsupported()
    return _inspect(path, kind, encryption)
