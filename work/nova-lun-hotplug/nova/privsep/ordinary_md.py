# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite public MD1 metadata grammar, qualified against mdadm4.2/Linux6.8.

This module never opens an MD device: create_on_open can allocate an array.
Metadata validity is not assembly authority, bitmap cleanliness or I/O fencing.
"""
import copy
import ctypes
import os
import platform
import re
import stat
import struct
import uuid

import nova.privsep

from nova.compute import device_mutation_contract as common
from nova import exception
from nova.privsep import ordinary_luks


MAX_MEMBERS = 1920
SECTOR = 512


def _write_once(fd, data):
    """Fixed local leaf: one libc write, including EINTR, never os.write."""
    if (platform.system() != 'Linux' or platform.machine() != 'x86_64' or
            type(fd) is not int or not 0 <= fd < 2 ** 31 or
            not isinstance(data, bytes) or not 1 <= len(data) <= 4096 or b'\0' in data):
        common.conflict()
    libc = ctypes.CDLL(None, use_errno=True)
    write = libc.write
    write.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    write.restype = ctypes.c_ssize_t
    buffer = ctypes.create_string_buffer(data)
    result = (write(fd, buffer, len(data)), ctypes.get_errno())
    # Any non-full result, including EINTR, has no safe no-effect meaning.
    # The owning NativeControl records uncertainty; this leaf never retries.
    if result[0] != len(data):
        common.conflict()
    return result[0]



def _write_allocate(name, module_inode):
    """One named kernel allocation; no MD node open or arbitrary module leaf."""
    from nova.virt.libvirt import firmware_runtime
    common.exact(module_inode, ('dev', 'ino'))
    if (not isinstance(name, str) or len(name) >= 32 or
            not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name) or
            name[2:].isdigit() and int(name[2:]) > 2 ** 20 - 1 or
            any(type(value) is not int or value < 0 for value in module_inode.values())):
        common.conflict()
    fds = []
    try:
        root = _sysfs_fd('/sys/module/md_mod', directory=True)
        fds.append(root)
        observed = os.fstat(root)
        if (not stat.S_ISDIR(observed.st_mode) or
                dict(dev=observed.st_dev, ino=observed.st_ino) != module_inode):
            common.conflict()
        parent = os.open('parameters', os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=root)
        fds.append(parent)
        if firmware_runtime._magic(parent) != 0x62656572 or not stat.S_ISDIR(os.fstat(parent).st_mode):
            common.conflict()
        fd = os.open('new_array', os.O_WRONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        fds.append(fd)
        if firmware_runtime._magic(fd) != 0x62656572 or not stat.S_ISREG(os.fstat(fd).st_mode):
            common.conflict()
        return _write_once(fd, (name + '\n').encode('ascii'))
    finally:
        for fd in reversed(fds):
            os.close(fd)

def _write_setup(identity, leaf, data):
    """Private fixed-leaf send; caller must own the exact durable child.

    This is deliberately not an arbitrary privsep writer or an RPC endpoint.
    The held kernel object, not a later class symlink lookup, selects the leaf.
    """
    from nova.virt.libvirt import firmware_runtime
    common.exact(identity, ('name', 'block', 'sysfs_inode'))
    common.exact(identity['block'], ('major', 'minor'))
    common.exact(identity['sysfs_inode'], ('dev', 'ino'))
    if (not isinstance(identity['name'], str) or
            not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', identity['name']) or
            any(type(value) is not int or value < 0 for value in
                list(identity['block'].values()) + list(identity['sysfs_inode'].values())) or
            not isinstance(data, bytes)):
        common.conflict()
    permitted = (leaf == 'metadata_version' and data in (b'1.0\n', b'1.1\n', b'1.2\n') or
                 leaf == 'new_dev' and re.fullmatch(rb'[0-9]{1,10}:[0-9]{1,10}\n', data) or
                 leaf == 'array_state' and data in (b'active\n', b'readonly\n'))
    if not permitted:
        common.conflict()
    fds = []
    try:
        root = _sysfs_fd('/sys/class/block/' + identity['name'], directory=True)
        fds.append(root)
        current = os.fstat(root)
        if (not stat.S_ISDIR(current.st_mode) or
                dict(dev=current.st_dev, ino=current.st_ino) != identity['sysfs_inode']):
            common.conflict()
        dev = os.open('dev', os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
        fds.append(dev)
        if firmware_runtime._magic(dev) != 0x62656572 or not stat.S_ISREG(os.fstat(dev).st_mode):
            common.conflict()
        value = os.read(dev, 64)
        if len(value) >= 64 or _block(value.decode('ascii').strip()) != identity['block']:
            common.conflict()
        directory = os.open('md', os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=root)
        fds.append(directory)
        if firmware_runtime._magic(directory) != 0x62656572 or not stat.S_ISDIR(os.fstat(directory).st_mode):
            common.conflict()
        target = os.open(leaf, os.O_WRONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        fds.append(target)
        if firmware_runtime._magic(target) != 0x62656572 or not stat.S_ISREG(os.fstat(target).st_mode):
            common.conflict()
        return _write_once(target, data)
    finally:
        for fd in reversed(fds):
            os.close(fd)


def location(capacity, version):
    if (type(capacity) is not int or capacity < 24 * SECTOR or
            capacity % SECTOR or capacity > (1 << 63) - 1 or
            version not in ('1.0', '1.1', '1.2')):
        common.conflict()
    return {'1.0': ((capacity // SECTOR - 16) & ~7) * SECTOR,
            '1.1': 0, '1.2': 4096}[version]


def _number(data, offset, code='Q'):
    return struct.unpack_from('<' + code, data, offset)[0]


def header(data, capacity, version):
    offset = location(capacity, version)
    if not isinstance(data, bytes) or not 256 <= len(data) <= 4096:
        common.conflict()
    count = _number(data, 220, 'I')
    size = 256 + 2 * count
    if not 1 <= count <= MAX_MEMBERS or len(data) < size:
        common.conflict()
    content = bytearray(data[:size])
    expected = _number(content, 216, 'I')
    struct.pack_into('<I', content, 216, 0)
    total = sum(int.from_bytes(content[i:i + 4], 'little')
                for i in range(0, size, 4))
    if ((total & 0xffffffff) + (total >> 32)) & 0xffffffff != expected:
        common.conflict()
    magic, major, features = struct.unpack_from('<III', data)
    disks, device = _number(data, 92, 'I'), _number(data, 160, 'I')
    roles = list(struct.unpack_from('<' + 'H' * count, data, 256))
    assigned = [role for role in roles if role < disks]
    component, start, length, super_sector = (
        _number(data, at) for at in (80, 128, 136, 144))
    if (magic != 0xa92b4efc or major != 1 or
            any(data[12:16]) or any(data[224:256]) or
            features & ~1 or
            _number(data, 72, 'i') != 1 or _number(data, 76, 'I') != 0 or
            not 1 <= disks <= count or device >= count or roles[device] >= disks or
            sorted(assigned) != list(range(disks)) or
            any(role >= disks and role not in (0xfffe, 0xffff) for role in roles) or
            not component or component > length or length < 10 or
            (start + length) * SECTOR > capacity or super_sector * SECTOR != offset or
            offset + size > capacity or data[184] & ~3 or
            not any(data[16:32]) or not any(data[168:184])):
        common.conflict()
    try:
        name = data[32:64].rstrip(b'\0').decode('ascii')
    except UnicodeError:
        common.conflict()
    if not name or any(ord(char) < 32 or ord(char) > 126 for char in name):
        common.conflict()
    identity = dict(version=version, offset=offset, header_bytes=size,
        array_uuid=data[16:32].hex(), name=name, created=_number(data, 64),
        feature_map=features, level=1, layout=0,
        component_sectors=component, chunk_sectors=_number(data, 88, 'I'),
        raid_disks=disks, max_dev=count, roles=roles, device_number=device,
        role=roles[device], device_uuid=data[168:184].hex(),
        data_offset=start, data_sectors=length, devflags=data[184],
        bitmap_offset=_number(data, 96, 'i') if features & 1 else None,
        badblock_log=dict(shift=data[185], sectors=_number(data, 186, 'H'),
                         offset=_number(data, 188, 'i')))
    return dict(identity=identity, state=dict(updated=_number(data, 192),
        events=_number(data, 200), resync_offset=_number(data, 208),
        corrected_reads=_number(data, 164, 'I')))


def _disjoint(first, second):
    return first[1] <= second[0] or second[1] <= first[0]


def bitmap(data, metadata, capacity):
    m = metadata['identity']
    if (not isinstance(data, bytes) or len(data) != 256 or
            m['bitmap_offset'] is None):
        common.conflict()
    magic, version = struct.unpack_from('<II', data)
    offset = m['offset'] + m['bitmap_offset'] * SECTOR
    sync, state = _number(data, 40), _number(data, 48, 'I')
    chunk, delay, behind, reserved, nodes = (
        _number(data, at, 'I') for at in (52, 56, 60, 64, 68))
    if (magic != 0x6d746962 or version not in (3, 4) or
            data[8:24].hex() != m['array_uuid'] or sync != m['component_sectors'] or
            state & ~0x8000 or chunk < 512 or chunk & (chunk - 1) or
            not delay or behind > 16383 or not reserved or nodes or
            any(data[72:136])):
        common.conflict()
    bits = (sync * SECTOR + chunk - 1) // chunk
    meaningful = 256 + (bits + 7) // 8
    extent = (offset, offset + reserved * SECTOR)
    payload = (m['data_offset'] * SECTOR,
               (m['data_offset'] + m['data_sectors']) * SECTOR)
    superblock = (m['offset'], m['offset'] + m['header_bytes'])
    if (offset < 0 or meaningful > reserved * SECTOR or extent[1] > capacity or
            not _disjoint(extent, payload) or not _disjoint(extent, superblock)):
        common.conflict()
    # Events and bitmap bits vary with normal writes. This public projection
    # neither claims clean bits nor gives permission to start an absent array.
    return dict(identity=dict(version=version, offset=offset,
        array_uuid=m['array_uuid'], sync_sectors=sync, chunk_bytes=chunk,
        daemon_seconds=delay, write_behind=behind, reserved_sectors=reserved,
        meaningful_bytes=meaningful), state=dict(flags=state,
            events=_number(data, 24), events_cleared=_number(data, 32)))


def clean_bitmap(read, public, capacity):
    """Absent restoration only; meaningful v3/v4 bits on qualified x86_64.

    Linux6.8 adds the 256-byte superblock and tests only counts.chunks.
    Native v3 and LE v4 bit order coincide on the selected little-endian ABI.
    High tail bits and reserved bytes are not required to be zero.
    """
    try:
        m, state = public['metadata']['identity'], public['metadata']['state']
        bm = public['bitmap']
        if state['resync_offset'] != 2 ** 64 - 1:
            common.conflict()
        if bm is None:
            if m['feature_map'] & 1:
                common.conflict()
            return dict(version=1, chunks=0, clean_chunks=0,
                        bitmap_version=None, events=state['events'], events_cleared=None)
        b, s = bm['identity'], bm['state']
        chunks = (m['component_sectors'] * SECTOR + b['chunk_bytes'] - 1) // b['chunk_bytes']
        length = (chunks + 7) // 8
        start = b['offset'] + 256
        if (b['version'] not in (3, 4) or s['flags'] & ~0x8000 or
                s['events'] != state['events'] or not 0 <= s['events_cleared'] <= s['events'] or
                b['meaningful_bytes'] != length + 256 or
                b['meaningful_bytes'] > b['reserved_sectors'] * SECTOR or
                start < 0 or start + length > capacity):
            common.conflict()
        consumed = 0
        while consumed < length:
            size = min(4096, length - consumed)
            data = read(size, start + consumed)
            if not isinstance(data, bytes) or len(data) != size:
                common.conflict()
            last = consumed + size == length
            if last and chunks % 8:
                if any(data[:-1]) or data[-1] & ((1 << (chunks % 8)) - 1):
                    common.conflict()
            elif any(data):
                common.conflict()
            consumed += size
        return dict(version=1, chunks=chunks, clean_chunks=chunks,
                    bitmap_version=b['version'], events=s['events'], events_cleared=s['events_cleared'])
    except Exception:
        raise exception.DeviceMutationConflict() from None


def classify(read, capacity, logical_sector):
    """Legacy-absent only: three private MD1 candidate reads, never a scan.

    Candidate bytes may be payload until a valid header has been recognized.
    Neither bytes nor reader diagnostics may cross this public boundary.
    """
    try:
        if (type(logical_sector) is not int or not 512 <= logical_sector <= 4096 or
                logical_sector & (logical_sector - 1)):
            common.conflict()
        locations = {}
        for version in ('1.0', '1.1', '1.2'):
            locations.setdefault(location(capacity, version), []).append(version)
        candidates = []
        def exact(size, offset):
            if offset < 0 or offset + size > capacity:
                common.conflict()
            data = read(size, offset)
            if not isinstance(data, bytes) or len(data) != size:
                common.conflict()
            return data
        for offset, versions in locations.items():
            prefix = exact(8, offset)
            if _number(prefix, 0, 'I') != 0xa92b4efc:
                continue
            if _number(prefix, 4, 'I') != 1:
                common.conflict()
            fixed = exact(256, offset)
            count = _number(fixed, 220, 'I')
            if not 1 <= count <= MAX_MEMBERS:
                common.conflict()
            data = fixed + exact(count * 2, offset + 256)
            for version in versions:
                candidates.append(header(data, capacity, version))
        if len(candidates) != 1:
            common.conflict()
        selected = candidates[0]
        result = read_member(exact, capacity, selected['identity']['version'], logical_sector)
        if result['metadata'] != selected:
            common.conflict()
        return result
    except Exception:
        raise exception.DeviceMutationConflict() from None


def read_member(read, capacity, version, logical_sector=512):
    """Read only the named format and proved non-data candidate extents.

    The live array's bound metadata_version selects the format. This function
    is not an absent-array auto-detection or an assertion that payload bytes
    cannot contain another signature. read is tied to one verified namespace FD.
    """
    offset = location(capacity, version)
    if (type(logical_sector) is not int or not 512 <= logical_sector <= 4096 or
            logical_sector & (logical_sector - 1)):
        common.conflict()
    def reserved(size):
        return (size + logical_sector - 1) & ~(logical_sector - 1)
    def exact(size, position):
        if position < 0 or position + size > capacity:
            common.conflict()
        value = read(size, position)
        if not isinstance(value, bytes) or len(value) != size:
            common.conflict()
        return value

    def metadata(position, selected):
        prefix = exact(256, position)
        count = _number(prefix, 220, 'I')
        if not 1 <= count <= MAX_MEMBERS:
            common.conflict()
        size = 256 + count * 2
        data_start, data_size = _number(prefix, 128), _number(prefix, 136)
        if position + reserved(size) > capacity or not _disjoint((position, position + reserved(size)),
                (data_start * SECTOR, (data_start + data_size) * SECTOR)):
            common.conflict()
        return header(prefix + exact(count * 2, position + 256), capacity, selected)

    value = metadata(offset, version)
    m = value['identity']
    payload = (m['data_offset'] * SECTOR,
               (m['data_offset'] + m['data_sectors']) * SECTOR)
    excluded = [payload, (offset, offset + reserved(m['header_bytes']))]
    bblog = m['badblock_log']
    if bblog['sectors'] and bblog['offset']:
        start = offset + bblog['offset'] * SECTOR
        extent = (start, start + bblog['sectors'] * SECTOR)
        if (start < 0 or extent[1] > capacity or
                any(not _disjoint(extent, item) for item in excluded)):
            common.conflict()
        excluded.append(extent)
    bitmap_value = None
    if m['bitmap_offset'] is not None:
        at = offset + m['bitmap_offset'] * SECTOR
        if any(not _disjoint((at, at + 256), extent) for extent in excluded):
            common.conflict()
        bitmap_value = bitmap(exact(256, at), value, capacity)
        extent = (at, at + bitmap_value['identity']['reserved_sectors'] * SECTOR)
        if any(not _disjoint(extent, item) for item in excluded):
            common.conflict()
        excluded.append(extent)
    checked = []
    for candidate in ('1.0', '1.1', '1.2'):
        if candidate == version:
            continue
        position = location(capacity, candidate)
        extent = (position, position + 4096)
        if extent[1] > capacity or any(not _disjoint(extent, item) for item in excluded):
            continue
        prefix = exact(256, position)
        checked.append(candidate)
        if _number(prefix, 0, 'I') == 0xa92b4efc:
            # A readable competing signature is not resolved by ctime/events.
            # Invalid framing is also a refusal, not permission to repair it.
            metadata(position, candidate)
            common.conflict()
    return dict(metadata=value, bitmap=bitmap_value, checked_alternates=checked,
                logical_sector=logical_sector, super_reserved_bytes=reserved(m['header_bytes']))


def namespace(path, block, version, logical_sector):
    """One selected NVMe namespace, never an MD-node open or auto-detection."""
    if version not in ('1.0', '1.1', '1.2'):
        common.conflict()
    return _namespace(path, block, lambda read, capacity:
        read_member(read, capacity, version, logical_sector))


def absent_namespace(path, block):
    """Classify one proved unheld namespace; no array creation authority."""
    try:
        before = observe_raw(path, path, block)
        sector_path = '/sys/dev/block/%s:%s/queue/logical_block_size' % (block['major'], block['minor'])
        sector = int(_text(sector_path))
        clean = {}
        def public(read, capacity):
            value = classify(read, capacity, sector)
            clean.update(clean_bitmap(read, value, capacity))
            if read_member(read, capacity, value['metadata']['identity']['version'], sector) != value:
                common.conflict()
            return value
        member = _namespace(path, block, public)
        if observe_raw(path, path, block) != before or int(_text(sector_path)) != sector:
            common.conflict()
        return dict(member=member, holders=before, clean=clean)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _namespace(path, block, read_public):
    if (not isinstance(path, str) or
            not re.fullmatch(r'/dev/nvme[0-9]+(?:c[0-9]+)?n[0-9]+', path)):
        common.conflict()
    common.exact(block, ('major', 'minor'))
    if any(type(value) is not int or value < 0 for value in block.values()):
        common.conflict()
    resolved = os.path.realpath(path)
    if resolved != path:
        common.conflict()
    def identity(value):
        if (not stat.S_ISBLK(value.st_mode) or
                dict(major=os.major(value.st_rdev), minor=os.minor(value.st_rdev)) != block):
            common.conflict()
        return dict(dev=value.st_dev, ino=value.st_ino, rdev=value.st_rdev)
    before = identity(os.stat(path))
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if identity(os.fstat(fd)) != before:
            common.conflict()
        capacity = ordinary_luks._capacity(fd, 'block')
        public = read_public(lambda size, offset: os.pread(fd, size, offset), capacity)
        if (identity(os.fstat(fd)) != before or identity(os.stat(path)) != before or
                os.path.realpath(path) != resolved or ordinary_luks._capacity(fd, 'block') != capacity):
            common.conflict()
        return dict(path=path, block=dict(block), inode=before, capacity=capacity, public=public)
    finally:
        os.close(fd)


def _sysfs_fd(path, directory=False):
    from nova.virt.libvirt import firmware_runtime
    if not isinstance(path, str) or not path.startswith('/sys/') or '/..' in path:
        common.conflict()
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK |
                 (os.O_DIRECTORY if directory else os.O_NOFOLLOW))
    try:
        if firmware_runtime._magic(fd) != 0x62656572:
            common.conflict()
    except BaseException:
        os.close(fd)
        raise
    return fd


def _text(path):
    fd = _sysfs_fd(path)
    try:
        data = os.read(fd, 4097)
        if len(data) > 4096:
            common.conflict()
        return data.decode('ascii').strip()
    finally:
        os.close(fd)


def _entries(path):
    fd = _sysfs_fd(path, directory=True)
    try:
        values = os.listdir(fd)
        if len(values) > MAX_MEMBERS + 128:
            common.conflict()
        return sorted(values)
    finally:
        os.close(fd)


def _sysfs_inode(path):
    fd = _sysfs_fd(path, directory=True)
    try:
        value = os.fstat(fd)
        return dict(dev=value.st_dev, ino=value.st_ino)
    finally:
        os.close(fd)


def _integer(value):
    if not isinstance(value, str) or not re.fullmatch(r'0|[1-9][0-9]{0,19}', value):
        common.conflict()
    return int(value)


def _block(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,10}:[0-9]{1,10}', value):
        common.conflict()
    major, minor = map(int, value.split(':'))
    return dict(major=major, minor=minor)


def _snapshot(selected):
    names, logical = [], {}
    for item in selected:
        common.exact(item, ('path', 'block'))
        if not isinstance(item['path'], str) or not re.fullmatch(
                r'/dev/nvme[0-9]+(?:c[0-9]+)?n[0-9]+', item['path']):
            common.conflict()
        common.exact(item['block'], ('major', 'minor'))
        if any(type(v) is not int or v < 0 for v in item['block'].values()):
            common.conflict()
        source = '/sys/dev/block/%s:%s' % (item['block']['major'], item['block']['minor'])
        holders = _entries(source + '/holders')
        if len(holders) != 1 or not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', holders[0]):
            common.conflict()
        names.append(holders[0])
        logical[item['path']] = _integer(_text(source + '/queue/logical_block_size'))
    if len(set(names)) != 1:
        common.conflict()
    name = names[0]
    base = '/sys/class/block/' + name
    inode = _sysfs_inode(base)
    block = _block(_text(base + '/dev'))
    attrs = {key: _text(base + '/md/' + key) for key in (
        'metadata_version', 'uuid', 'level', 'layout', 'raid_disks', 'component_size',
        'chunk_size', 'array_state', 'sync_action', 'degraded', 'reshape_position')}
    if (attrs['metadata_version'] not in ('1.0', '1.1', '1.2') or
            attrs['level'] != 'raid1' or attrs['layout'] != '0' or
            attrs['array_state'] not in ('active', 'active-idle', 'clean',
                'write-pending', 'read-auto', 'readonly') or
            attrs['sync_action'] != 'idle' or attrs['degraded'] != '0' or
            attrs['reshape_position'] != 'none' or
            _integer(attrs['raid_disks']) != len(selected)):
        common.conflict()
    selected_blocks = {common.canonical(item['block']) for item in selected}
    members = []
    for child in _entries(base + '/md'):
        if not child.startswith('dev-'):
            continue
        if not re.fullmatch(r'dev-nvme[0-9]+(?:c[0-9]+)?n[0-9]+', child):
            common.conflict()
        part = base + '/md/' + child
        dev = _block(_text(part + '/block/dev'))
        flags = _text(part + '/state').split(',')
        if ('in_sync' not in flags or len(flags) != len(set(flags)) or
                set(flags) - {'in_sync', 'failfast', 'write_mostly'}):
            common.conflict()
        members.append(dict(block=dev, role=_integer(_text(part + '/slot')),
            offset=_integer(_text(part + '/offset')),
            size_kib=_integer(_text(part + '/size')), flags=sorted(flags)))
    if (len(members) != len(selected) or
            {common.canonical(item['block']) for item in members} != selected_blocks or
            sorted(item['role'] for item in members) != list(range(len(selected))) or
            _sysfs_inode(base) != inode):
        common.conflict()
    common.uuid(attrs['uuid'])
    return dict(name=name, path='/dev/' + name, block=block, sysfs_inode=inode,
        array_uuid=uuid.UUID(attrs['uuid']).hex,
        metadata_version=attrs['metadata_version'], raid_disks=len(selected),
        component_kib=_integer(attrs['component_size']),
        chunk_bytes=_integer(attrs['chunk_size']), size_sectors=_integer(_text(base + '/size')),
        logical_sectors=logical, members=sorted(members, key=lambda item: item['role']),
        health=dict(state=attrs['array_state'], sync_action='idle', degraded=0))



def inventory():
    """Bounded current MD sysfs objects, without opening any MD device node."""
    names = [name for name in _entries('/sys/class/block') if re.fullmatch(
        r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name)]
    result = []
    for name in names:
        base = '/sys/class/block/' + name
        inode = _sysfs_inode(base)
        block = _block(_text(base + '/dev'))
        identifier = _text(base + '/md/uuid')
        common.uuid(identifier)
        members = []
        for child in _entries(base + '/md'):
            if child.startswith('dev-'):
                if not re.fullmatch(r'dev-[A-Za-z0-9_.!-]{1,255}', child):
                    common.conflict()
                members.append(_block(_text(base + '/md/' + child + '/block/dev')))
        if (len({common.canonical(item) for item in members}) != len(members) or
                _sysfs_inode(base) != inode or _block(_text(base + '/dev')) != block or
                _text(base + '/md/uuid') != identifier):
            common.conflict()
        result.append(dict(name=name, block=block, sysfs_inode=inode,
            array_uuid=uuid.UUID(identifier).hex,
            members=sorted(members, key=lambda item: (item['major'], item['minor']))))
    if names != [name for name in _entries('/sys/class/block') if re.fullmatch(
            r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name)]:
        common.conflict()
    return result


def require_absent(current, name, array_uuid, blocks):
    if (not isinstance(current, list) or len(current) > MAX_MEMBERS + 128 or
            not isinstance(name, str) or not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name) or
            array_uuid is not None and (not isinstance(array_uuid, str) or
                not re.fullmatch('[0-9a-f]{32}', array_uuid)) or
            not isinstance(blocks, list) or len(blocks) > MAX_MEMBERS):
        common.conflict()
    selected = set()
    for block in blocks:
        common.exact(block, ('major', 'minor'))
        if any(type(value) is not int or not 0 <= value < 2 ** 32 for value in block.values()):
            common.conflict()
        selected.add(common.canonical(block))
    for item in current:
        if (item['name'] == name or array_uuid is not None and item['array_uuid'] == array_uuid or
                selected & {common.canonical(block) for block in item['members']}):
            common.conflict()

def inactive(name):
    """Observe only the actual pre-start kernel prefix, never adopt it."""
    if not isinstance(name, str) or not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name):
        common.conflict()
    base = '/sys/class/block/' + name
    inode = _sysfs_inode(base)
    block = _block(_text(base + '/dev'))
    attrs = {key: _text(base + '/md/' + key) for key in (
        'metadata_version', 'level', 'raid_disks', 'component_size',
        'chunk_size', 'uuid', 'array_state')}
    if (attrs['metadata_version'] not in ('none', '1.0', '1.1', '1.2') or
            attrs['level'] != '' or attrs['raid_disks'] != '' or
            attrs['chunk_size'] != '0' or _text(base + '/size') != '0' or
            attrs['uuid'] != '00000000-0000-0000-0000-000000000000'):
        common.conflict()
    members = []
    for child in _entries(base + '/md'):
        if not child.startswith('dev-'):
            continue
        if not re.fullmatch(r'dev-nvme[0-9]+(?:c[0-9]+)?n[0-9]+', child):
            common.conflict()
        part = base + '/md/' + child
        member_inode = _sysfs_inode(part)
        slot, state = _text(part + '/slot'), _text(part + '/state')
        if slot != 'none' or state != 'spare':
            common.conflict()
        members.append(dict(path='/dev/' + child[4:],
            block=_block(_text(part + '/block/dev')), sysfs_inode=member_inode,
            offset=_integer(_text(part + '/offset')),
            size_kib=_integer(_text(part + '/size')), slot=slot, state=state))
        if _sysfs_inode(part) != member_inode:
            common.conflict()
    if (attrs['array_state'] != ('inactive' if members else 'clear') or
            _integer(attrs['component_size']) != min(
                (member['size_kib'] for member in members), default=0) or
            members and attrs['metadata_version'] == 'none' or
            len({common.canonical(member['block']) for member in members}) != len(members) or
            _sysfs_inode(base) != inode):
        common.conflict()
    return dict(version=1, name=name, block=block, sysfs_inode=inode,
        metadata_version=attrs['metadata_version'], state=attrs['array_state'],
        component_kib=_integer(attrs['component_size']), members=members)


def observe(selected, candidate, readonly=False, candidate_required=False):
    if (not isinstance(selected, list) or not 1 <= len(selected) <= MAX_MEMBERS or
            type(readonly) is not bool or type(candidate_required) is not bool or len({item['path'] for item in selected}) != len(selected) or
            len({common.canonical(item['block']) for item in selected}) != len(selected) or
            not isinstance(candidate, str) or not re.fullmatch(
                r'/dev/(?:md[0-9]+|md_[A-Za-z0-9_.-]{1,28}|md/[A-Za-z0-9_.:-]{1,128})', candidate)):
        common.conflict()
    before = _snapshot(selected)
    if before['health']['state'] == 'readonly' and not readonly:
        common.conflict()
    def node(path, absent=False):
        try:
            value = os.stat(path)
        except FileNotFoundError:
            if absent:
                return
            raise
        if not stat.S_ISBLK(value.st_mode) or dict(major=os.major(value.st_rdev),
                minor=os.minor(value.st_rdev)) != before['block']:
            common.conflict()
    node(candidate, absent=not candidate_required)
    node(before['path'])
    members = [namespace(item['path'], item['block'], before['metadata_version'],
                         before['logical_sectors'][item['path']]) for item in selected]
    first = members[0]['public']['metadata']['identity']
    array_fields = ('array_uuid', 'name', 'created', 'version', 'feature_map',
        'level', 'layout', 'component_sectors', 'chunk_sectors', 'raid_disks', 'roles')
    device_ids = set()
    for member in members:
        m = member['public']['metadata']['identity']
        actual = next(item for item in before['members'] if item['block'] == member['block'])
        flags = ['in_sync'] + (['failfast'] if m['devflags'] & 2 else []) + (
            ['write_mostly'] if m['devflags'] & 1 else [])
        if (any(m[key] != first[key] for key in array_fields) or
                m['role'] != actual['role'] or m['data_offset'] != actual['offset'] or
                m['data_sectors'] // 2 != actual['size_kib'] or sorted(flags) != actual['flags'] or
                m['device_uuid'] in device_ids):
            common.conflict()
        device_ids.add(m['device_uuid'])
    if (before['array_uuid'] != first['array_uuid'] or
            before['component_kib'] != first['component_sectors'] // 2 or
            before['raid_disks'] != first['raid_disks'] or
            before['chunk_bytes'] != first['chunk_sectors'] * SECTOR or
            before['size_sectors'] != first['component_sectors']):
        common.conflict()
    after = _snapshot(selected)
    stable_before, stable_after = copy.deepcopy(before), copy.deepcopy(after)
    stable_before.pop('health')
    stable_after.pop('health')
    if stable_before != stable_after or (after['health']['state'] == 'readonly' and not readonly):
        common.conflict()
    node(candidate, absent=not candidate_required)
    node(before['path'])
    return dict(version=1, path=before['path'], block=before['block'],
        sysfs_inode=before['sysfs_inode'], array_uuid=first['array_uuid'],
        metadata_version=before['metadata_version'], raid_disks=before['raid_disks'],
        component_sectors=first['component_sectors'], size_sectors=before['size_sectors'],
        chunk_bytes=before['chunk_bytes'], members=members, health=after['health'],
        readonly=readonly)


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect(selected, candidate, readonly=False):
    try:
        if platform.system() != 'Linux' or platform.machine() != 'x86_64':
            common.conflict()
        return observe(selected, candidate, readonly)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def observe_raw(path, namespace, block):
    if (not isinstance(path, str) or not path.startswith('/dev/') or
            not re.fullmatch(r'/dev/nvme[0-9]+(?:c[0-9]+)?n[0-9]+', namespace)):
        common.conflict()
    directory = '/sys/dev/block/%s:%s' % (block['major'], block['minor'])
    def snapshot():
        node = os.stat(path)
        if (os.path.realpath(path) != namespace or not stat.S_ISBLK(node.st_mode) or
                dict(major=os.major(node.st_rdev), minor=os.minor(node.st_rdev)) != block or
                _text(directory + '/dev') != '%s:%s' % (block['major'], block['minor'])):
            common.conflict()
        proof = dict(sysfs_inode=_sysfs_inode(directory), entries=_entries(directory + '/holders'))
        if proof['entries']:
            common.conflict()
        return proof
    before = snapshot()
    if snapshot() != before:
        common.conflict()
    return before


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_raw(path, namespace, block):
    try:
        if platform.system() != 'Linux' or platform.machine() != 'x86_64':
            common.conflict()
        return observe_raw(path, namespace, block)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def restore_members(classified, name, prefix):
    """Pre-start clean metadata, accepting only the exact owned holder prefix."""
    joined = {common.canonical(item['block']) for item in prefix['members']}
    for item in classified['members']:
        member, expected = item['member'], item['member']['public']
        block = member['block']
        source = '/sys/dev/block/%s:%s' % (block['major'], block['minor'])
        holders = [name] if common.canonical(block) in joined else []
        inode = item['holders']['sysfs_inode']
        logical = expected['logical_sector']
        def check():
            if (_entries(source + '/holders') != holders or _sysfs_inode(source) != inode or
                    _integer(_text(source + '/queue/logical_block_size')) != logical):
                common.conflict()
        def read_public(read, capacity):
            public = read_member(read, capacity, classified['metadata_version'], logical)
            if public != expected or clean_bitmap(read, public, capacity) != item['clean']:
                common.conflict()
            if read_member(read, capacity, classified['metadata_version'], logical) != public:
                common.conflict()
            return public
        check()
        if _namespace(member['path'], block, read_public) != member:
            common.conflict()
        check()


@nova.privsep.sys_admin_pctxt.entrypoint
def select_metadata(ci, classified, name, profile, previous):
    """Fixed owned child; select existing format, never format member bytes."""
    from nova.compute import ordinary_md as contract
    from nova.privsep import ordinary_md_profile
    try:
        contract.setup_prefix(ci, classified, name, previous, None)
        if ordinary_md_profile.capture() != profile or inactive(name) != previous:
            common.conflict()
        restore_members(classified, name, previous)
        identity = {key: previous[key] for key in ('name', 'block', 'sysfs_inode')}
        payload = (classified['metadata_version'] + '\n').encode('ascii')
        written = _write_setup(identity, 'metadata_version', payload)
        current = inactive(name)
        contract.setup_prefix(ci, classified, name, current, 0, previous)
        if type(written) is not int or written != len(payload):
            common.conflict()
        return dict(written=written, prefix=current)
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def bind_member(ci, classified, name, profile, previous, index):
    """One existing member claim, no retry/remove/cleanup after uncertainty."""
    from nova.compute import ordinary_md as contract
    from nova.privsep import ordinary_md_profile
    try:
        if type(index) is not int or not 0 <= index < len(classified['members']):
            common.conflict()
        contract.setup_prefix(ci, classified, name, previous, index)
        if ordinary_md_profile.capture() != profile or inactive(name) != previous:
            common.conflict()
        restore_members(classified, name, previous)
        selected = sorted(classified['members'], key=lambda item:
                          item['member']['public']['metadata']['identity']['role'])[index]
        block = selected['member']['block']
        payload = ('%s:%s\n' % (block['major'], block['minor'])).encode('ascii')
        identity = {key: previous[key] for key in ('name', 'block', 'sysfs_inode')}
        written = _write_setup(identity, 'new_dev', payload)
        current = inactive(name)
        contract.setup_prefix(ci, classified, name, current, index + 1, previous)
        if type(written) is not int or written != len(payload):
            common.conflict()
        return dict(written=written, prefix=current)
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def allocate(ci, classified, name, profile):
    """Allocate one new kernel object from a published existing-data intent."""
    from nova.compute import ordinary_md as contract
    from nova.privsep import ordinary_md_profile
    try:
        contract.classification(ci, classified)
        if ordinary_md_profile.capture() != profile:
            common.conflict()
        require_absent(inventory(), name, classified['array_uuid'],
                       [item['member']['block'] for item in classified['members']])
        restore_members(classified, name, dict(members=[]))
        modules = [item for item in profile['modules'] if item['name'] == 'md_mod']
        if len(modules) != 1:
            common.conflict()
        written = _write_allocate(name, modules[0]['identity'])
        current = inactive(name)
        contract.setup_prefix(ci, classified, name, current, None)
        if type(written) is not int or written != len(name.encode('ascii')) + 1:
            common.conflict()
        return dict(written=written, prefix=current)
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def start_existing(ci, classified, name, profile, previous, readonly):
    """One normal start, including intrinsic kernel bookkeeping/module request.

    This is not a harmless readonly trial. Any error can leave an active array;
    no stop, removal, retry or receipt settlement belongs in this fixed leaf.
    """
    from nova.compute import ordinary_md as contract
    from nova.privsep import ordinary_md_profile
    try:
        if type(readonly) is not bool or readonly != (ci['data'].get('access_mode') == 'ro'):
            common.conflict()
        contract.setup_prefix(ci, classified, name, previous, len(classified['members']))
        if ordinary_md_profile.capture() != profile or inactive(name) != previous:
            common.conflict()
        restore_members(classified, name, previous)
        payload = b'readonly\n' if readonly else b'active\n'
        written = _write_setup({key: previous[key] for key in ('name', 'block', 'sysfs_inode')},
                               'array_state', payload)
        selected = [{key: item['member'][key] for key in ('path', 'block')}
                    for item in classified['members']]
        array = observe(selected, '/dev/' + name, readonly)
        contract.started(ci, classified, name, previous, array)
        if type(written) is not int or written != len(payload):
            common.conflict()
        return dict(written=written, array=array)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def membership(selected):
    """Read-only routing from exact namespace holders, not absence-by-error."""
    if (not isinstance(selected, list) or not 1 <= len(selected) <= MAX_MEMBERS or
            len({common.canonical(item['block']) for item in selected}) != len(selected)):
        common.conflict()
    before = []
    for item in selected:
        common.exact(item, ('path', 'block'))
        common.exact(item['block'], ('major', 'minor'))
        if (not isinstance(item['path'], str) or not re.fullmatch(r'/dev/nvme[0-9]+(?:c[0-9]+)?n[0-9]+', item['path']) or
                any(type(number) is not int or not 0 <= number < 2 ** 32 for number in item['block'].values())):
            common.conflict()
        source = '/sys/dev/block/%s:%s' % (item['block']['major'], item['block']['minor'])
        inode = _sysfs_inode(source)
        if _block(_text(source + '/dev')) != item['block']:
            common.conflict()
        holders = _entries(source + '/holders')
        if len(holders) > 1 or holders and not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', holders[0]):
            common.conflict()
        before.append((source, inode, holders, item['block']))
    names = {tuple(item[2]) for item in before}
    if len(names) != 1:
        common.conflict()
    for source, inode, holders, block in before:
        if (_sysfs_inode(source) != inode or _entries(source + '/holders') != holders or
                _block(_text(source + '/dev')) != block):
            common.conflict()
    names = next(iter(names))
    return dict(version=1, mode='bound' if names else 'unheld', name=names[0] if names else None)


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_membership(selected):
    try:
        return membership(selected)
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def classify_existing(ci, namespaces, name):
    """Fixed legacy-absent public classification, never fresh-array authority."""
    from nova.compute import ordinary_md as contract
    from nova.compute import ordinary_power_contract
    try:
        targets = contract.targets(ci)
        if not isinstance(namespaces, list) or len(namespaces) != len(targets):
            common.conflict()
        for target, namespace in zip(targets, namespaces):
            ordinary_power_contract.nvme_evidence(target, namespace)
        selected = [{key: item[key] for key in ('path', 'block')} for item in namespaces]
        if membership(selected) != dict(version=1, mode='unheld', name=None):
            common.conflict()
        before = inventory()
        require_absent(before, name, None, [item['block'] for item in selected])
        members = [absent_namespace(item['path'], item['block']) for item in selected]
        identity = members[0]['member']['public']['metadata']['identity']
        value = dict(version=1, array_uuid=identity['array_uuid'],
            metadata_version=identity['version'], namespaces=namespaces, members=members)
        contract.classification(ci, value)
        after = inventory()
        require_absent(after, name, value['array_uuid'], [item['block'] for item in selected])
        if before != after or membership(selected) != dict(version=1, mode='unheld', name=None):
            common.conflict()
        return value
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def check_deferred(name, selected):
    """Check known pre-transport resources without inventing missing members."""
    try:
        blocks = [item['block'] for item in selected]
        require_absent(inventory(), name, None, blocks)
        if selected and membership(selected)['mode'] != 'unheld':
            common.conflict()
        require_absent(inventory(), name, None, blocks)
    except Exception:
        raise exception.DeviceMutationConflict() from None
