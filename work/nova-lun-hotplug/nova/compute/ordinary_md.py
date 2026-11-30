# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite replicated NVMe retention evidence; no MD creation authority."""
import copy
import re
import struct

from nova.compute import device_mutation_contract as common


def replica_source(ci, binding, original, frontend=None):
    from lxml import etree
    replicas = targets(ci)
    path = ci['data'].get('device_path')
    if (len(replicas) != 1 or not isinstance(path, str) or
            not path.startswith('/dev/') or original is None or
            ci['data']['vol_uuid'] != binding['volume_id']):
        common.conflict()
    target = binding['device_name'].removeprefix('/dev/')
    root = etree.fromstring(original.encode())
    disks = [disk for disk in root.findall('./devices/disk')
             if disk.find('target') is not None and disk.find('target').get('dev') == target]
    if frontend is not None:
        from nova.compute import ordinary_nvme_swap
        ordinary_nvme_swap.frontend_disk(frontend, binding, original)
        serials = disks  # The closed helper validated this same unique target.
    else:
        serials = [disk for disk in root.findall('./devices/disk')
                   if disk.findtext('serial') == binding['volume_id']]
    if (len(disks) != 1 or serials != disks or disks[0].get('type') != 'block' or
            disks[0].find('source') is None or disks[0].find('source').get('dev') != path):
        common.conflict()


def replica_evidence(ci, value):
    from nova.compute import ordinary_power_contract as ordinary
    common.exact(value, ('version', 'path', 'block', 'namespace', 'holders'))
    replicas = targets(ci)
    if (type(value['version']) is not int or value['version'] != 1 or
            len(replicas) != 1 or value['path'] != ci['data'].get('device_path')):
        common.conflict()
    ordinary.nvme_evidence(replicas[0], value['namespace'])
    common.exact(value['holders'], ('sysfs_inode', 'entries'))
    common.exact(value['holders']['sysfs_inode'], ('dev', 'ino'))
    _ints(value['holders']['sysfs_inode'], ('dev', 'ino'))
    if value['block'] != value['namespace']['block'] or value['holders']['entries'] != []:
        common.conflict()


def targets(ci):
    data = ci['data']
    replicas = data.get('volume_replicas')
    if (not isinstance(replicas, list) or not 1 <= len(replicas) <= 1920 or
            'replica_count' not in data or type(data.get('replica_count')) not in (int, type(None)) or
            (data.get('replica_count') or len(replicas)) != len(replicas) or
            not isinstance(data.get('alias'), str) or
            not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', data['alias']) or data['alias'] in ('.', '..')):
        common.conflict()
    common.uuid(data['vol_uuid'])
    return [dict(ci, data=copy.deepcopy(target)) for target in replicas]


def _ints(value, keys, limit=2 ** 64):
    for key in keys:
        if type(value[key]) is not int or not 0 <= value[key] < limit:
            common.conflict()


def _public(public, capacity):
    # Reconstruct only the finite public fields and use the source-qualified
    # parser for semantic/range checks. No raw header/key/payload is serialized.
    from nova.privsep import ordinary_md as grammar
    common.exact(public, ('metadata', 'bitmap', 'checked_alternates', 'logical_sector', 'super_reserved_bytes'))
    common.exact(public['metadata'], ('identity', 'state'))
    m, state = public['metadata']['identity'], public['metadata']['state']
    common.exact(m, ('version', 'offset', 'header_bytes', 'array_uuid', 'name', 'created',
        'feature_map', 'level', 'layout', 'component_sectors', 'chunk_sectors', 'raid_disks',
        'max_dev', 'roles', 'device_number', 'role', 'device_uuid', 'data_offset',
        'data_sectors', 'devflags', 'bitmap_offset', 'badblock_log'))
    common.exact(state, ('updated', 'events', 'resync_offset', 'corrected_reads'))
    _ints(state, state)
    _ints(m, ('offset', 'header_bytes', 'created', 'feature_map', 'level', 'layout',
        'component_sectors', 'chunk_sectors', 'raid_disks', 'max_dev', 'device_number',
        'role', 'data_offset', 'data_sectors', 'devflags'))
    if not 1 <= m['max_dev'] <= 1920 or not isinstance(m['roles'], list) or len(m['roles']) != m['max_dev']:
        common.conflict()
    if any(type(role) is not int for role in m['roles']):
        common.conflict()
    common.exact(m['badblock_log'], ('shift', 'sectors', 'offset'))
    _ints(m['badblock_log'], ('shift', 'sectors'))
    if (type(m['badblock_log']['offset']) is not int or
            m['bitmap_offset'] is not None and type(m['bitmap_offset']) is not int):
        common.conflict()
    for key in ('array_uuid', 'device_uuid'):
        if not isinstance(m[key], str) or not re.fullmatch('[0-9a-f]{32}', m[key]):
            common.conflict()
    raw = bytearray(256 + 2 * m['max_dev'])
    struct.pack_into('<IIII', raw, 0, 0xa92b4efc, 1, m['feature_map'], 0)
    raw[16:32] = bytes.fromhex(m['array_uuid'])
    name = m['name'].encode('ascii')
    if not 1 <= len(name) <= 32:
        common.conflict()
    raw[32:32 + len(name)] = name
    struct.pack_into('<QIIQIIi', raw, 64, m['created'], m['level'], m['layout'],
        m['component_sectors'], m['chunk_sectors'], m['raid_disks'], m['bitmap_offset'] or 0)
    struct.pack_into('<QQQQII', raw, 128, m['data_offset'], m['data_sectors'],
        m['offset'] // 512, 0, m['device_number'], state['corrected_reads'])
    raw[168:184] = bytes.fromhex(m['device_uuid'])
    struct.pack_into('<BBHi', raw, 184, m['devflags'], m['badblock_log']['shift'],
        m['badblock_log']['sectors'], m['badblock_log']['offset'])
    struct.pack_into('<QQQII', raw, 192, state['updated'], state['events'], state['resync_offset'], 0, m['max_dev'])
    struct.pack_into('<' + 'H' * m['max_dev'], raw, 256, *m['roles'])
    total = sum(int.from_bytes(raw[i:i + 4], 'little') for i in range(0, len(raw), 4))
    struct.pack_into('<I', raw, 216, ((total & 0xffffffff) + (total >> 32)) & 0xffffffff)
    if grammar.header(bytes(raw), capacity, m['version']) != public['metadata']:
        common.conflict()
    bm = public['bitmap']
    if bm is None:
        if m['feature_map'] & 1:
            common.conflict()
    else:
        common.exact(bm, ('identity', 'state'))
        b, s = bm['identity'], bm['state']
        common.exact(b, ('version', 'offset', 'array_uuid', 'sync_sectors', 'chunk_bytes',
            'daemon_seconds', 'write_behind', 'reserved_sectors', 'meaningful_bytes'))
        common.exact(s, ('flags', 'events', 'events_cleared'))
        _ints(b, ('version', 'offset', 'sync_sectors', 'chunk_bytes', 'daemon_seconds',
                  'write_behind', 'reserved_sectors', 'meaningful_bytes'))
        _ints(s, s)
        raw_bitmap = bytearray(256)
        struct.pack_into('<II', raw_bitmap, 0, 0x6d746962, b['version'])
        raw_bitmap[8:24] = bytes.fromhex(b['array_uuid'])
        struct.pack_into('<QQQIIIIII', raw_bitmap, 24, s['events'], s['events_cleared'],
            b['sync_sectors'], s['flags'], b['chunk_bytes'], b['daemon_seconds'],
            b['write_behind'], b['reserved_sectors'], 0)
        if grammar.bitmap(bytes(raw_bitmap), public['metadata'], capacity) != bm:
            common.conflict()
    sector = public['logical_sector']
    if (type(sector) is not int or not 512 <= sector <= 4096 or sector & (sector - 1) or
            public['super_reserved_bytes'] != (m['header_bytes'] + sector - 1) & ~(sector - 1) or
            not isinstance(public['checked_alternates'], list) or
            len(set(public['checked_alternates'])) != len(public['checked_alternates']) or
            any(v not in ('1.0', '1.1', '1.2') or v == m['version'] for v in public['checked_alternates'])):
        common.conflict()
    ranges = {m['offset']: bytes(raw)}
    if bm is not None:
        ranges[bm['identity']['offset']] = bytes(raw_bitmap)
    def read(size, offset):
        for start, data in ranges.items():
            if start <= offset and offset + size <= start + len(data):
                return data[offset - start:offset - start + size]
        return bytes(size)
    if grammar.read_member(read, capacity, m['version'], sector) != public:
        common.conflict()


def evidence(ci, value):
    try:
        _evidence(ci, value)
    except (KeyError, TypeError, ValueError, OverflowError, struct.error, UnicodeError):
        common.conflict()


def _evidence(ci, value):
    from nova.compute import ordinary_power_contract as ordinary
    common.exact(value, ('version', 'path', 'block', 'array', 'namespaces'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    replicas = targets(ci)
    if not isinstance(value['namespaces'], list) or len(value['namespaces']) != len(replicas):
        common.conflict()
    for source, namespace in zip(replicas, value['namespaces']):
        ordinary.nvme_evidence(source, namespace)
    a = value['array']
    common.exact(a, ('version', 'path', 'block', 'sysfs_inode', 'array_uuid',
        'metadata_version', 'raid_disks', 'component_sectors', 'size_sectors', 'chunk_bytes',
        'members', 'health', 'readonly'))
    common.exact(a['block'], ('major', 'minor'))
    common.exact(a['sysfs_inode'], ('dev', 'ino'))
    common.exact(a['health'], ('state', 'sync_action', 'degraded'))
    _ints(a['block'], a['block'])
    _ints(a['sysfs_inode'], a['sysfs_inode'])
    _ints(a, ('version', 'raid_disks', 'component_sectors', 'size_sectors', 'chunk_bytes'))
    _ints(a['health'], ('degraded',))
    if (a['version'] != 1 or a['path'] != value['path'] or a['block'] != value['block'] or
            not re.fullmatch(r'/dev/md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', a['path']) or
            not isinstance(a['members'], list) or len(a['members']) != len(replicas) or
            a['raid_disks'] != len(replicas) or a['component_sectors'] != a['size_sectors'] or
            a['health']['state'] not in ('active', 'active-idle', 'clean', 'write-pending', 'read-auto', 'readonly') or
            a['health']['sync_action'] != 'idle' or a['health']['degraded'] != 0 or
            type(a['readonly']) is not bool or a['readonly'] != (ci['data'].get('access_mode') == 'ro') or
            a['health']['state'] == 'readonly' and not a['readonly']):
        common.conflict()
    roles, devices, blocks = [], [], []
    first = None
    array_fields = ('array_uuid', 'name', 'created', 'version', 'feature_map',
        'level', 'layout', 'component_sectors', 'chunk_sectors', 'raid_disks', 'roles')
    for member, namespace in zip(a['members'], value['namespaces']):
        common.exact(member, ('path', 'block', 'inode', 'capacity', 'public'))
        common.exact(member['inode'], ('dev', 'ino', 'rdev'))
        _ints(member['inode'], member['inode'])
        if member['path'] != namespace['path'] or member['block'] != namespace['block']:
            common.conflict()
        _public(member['public'], member['capacity'])
        m = member['public']['metadata']['identity']
        if first is None:
            first = m
        elif any(m[key] != first[key] for key in array_fields):
            common.conflict()
        if (m['array_uuid'] != a['array_uuid'] or m['version'] != a['metadata_version'] or
                m['raid_disks'] != a['raid_disks'] or m['component_sectors'] != a['component_sectors'] or
                m['chunk_sectors'] * 512 != a['chunk_bytes']):
            common.conflict()
        roles.append(m['role'])
        devices.append(m['device_uuid'])
        blocks.append(common.canonical(member['block']))
    if sorted(roles) != list(range(len(replicas))) or len(set(devices)) != len(replicas) or len(set(blocks)) != len(replicas):
        common.conflict()


def resource(value):
    result = copy.deepcopy(value)
    result['array'].pop('health')
    for member in result['array']['members']:
        member['public']['metadata'].pop('state')
        if member['public']['bitmap'] is not None:
            member['public']['bitmap'].pop('state')
    return result


def classification(ci, value):
    """Public absence/classification proof; never initialization authority."""
    from nova.compute import ordinary_power_contract as ordinary
    try:
        common.exact(value, ('version', 'array_uuid', 'metadata_version', 'namespaces', 'members'))
        replicas = targets(ci)
        if (type(value['version']) is not int or value['version'] != 1 or
                not isinstance(value['members'], list) or not isinstance(value['namespaces'], list) or
                len(value['members']) != len(replicas) or len(value['namespaces']) != len(replicas)):
            common.conflict()
        shared = ('array_uuid', 'name', 'created', 'version', 'feature_map', 'level',
                  'layout', 'component_sectors', 'chunk_sectors', 'raid_disks', 'roles')
        first, events, roles, devices, blocks = None, None, [], [], []
        for target, namespace, item in zip(replicas, value['namespaces'], value['members']):
            ordinary.nvme_evidence(target, namespace)
            common.exact(item, ('member', 'holders', 'clean'))
            member = item['member']
            common.exact(member, ('path', 'block', 'inode', 'capacity', 'public'))
            common.exact(member['inode'], ('dev', 'ino', 'rdev'))
            _ints(member['inode'], member['inode'])
            if member['path'] != namespace['path'] or member['block'] != namespace['block']:
                common.conflict()
            _public(member['public'], member['capacity'])
            common.exact(item['holders'], ('sysfs_inode', 'entries'))
            common.exact(item['holders']['sysfs_inode'], ('dev', 'ino'))
            _ints(item['holders']['sysfs_inode'], ('dev', 'ino'))
            if item['holders']['entries'] != []:
                common.conflict()
            public = member['public']
            m, state = public['metadata']['identity'], public['metadata']['state']
            if (m['array_uuid'] != value['array_uuid'] or m['version'] != value['metadata_version'] or
                    m['raid_disks'] != len(replicas) or state['resync_offset'] != 2 ** 64 - 1):
                common.conflict()
            if first is None:
                first, events = m, state['events']
            elif any(m[key] != first[key] for key in shared) or state['events'] != events:
                common.conflict()
            clean = item['clean']
            common.exact(clean, ('version', 'chunks', 'clean_chunks', 'bitmap_version', 'events', 'events_cleared'))
            _ints(clean, ('version', 'chunks', 'clean_chunks', 'events'))
            bm = public['bitmap']
            if bm is None:
                expected = dict(version=1, chunks=0, clean_chunks=0,
                    bitmap_version=None, events=events, events_cleared=None)
            else:
                b, s = bm['identity'], bm['state']
                count = (m['component_sectors'] * 512 + b['chunk_bytes'] - 1) // b['chunk_bytes']
                _ints(clean, ('bitmap_version', 'events_cleared'))
                if s['events'] != events or not 0 <= s['events_cleared'] <= events:
                    common.conflict()
                expected = dict(version=1, chunks=count, clean_chunks=count,
                    bitmap_version=b['version'], events=events, events_cleared=s['events_cleared'])
            if clean != expected:
                common.conflict()
            roles.append(m['role'])
            devices.append(m['device_uuid'])
            blocks.append(common.canonical(member['block']))
        if (sorted(roles) != list(range(len(replicas))) or len(set(devices)) != len(replicas) or
                len(set(blocks)) != len(replicas)):
            common.conflict()
    except (KeyError, TypeError, ValueError, OverflowError, struct.error, UnicodeError):
        common.conflict()


def resource_keys(ci, name, selected_targets, classified=None):
    """Host-local exclusions; adding result keys never releases stable keys."""
    from nova.compute import ordinary_power_contract as ordinary
    replicas = targets(ci)
    if (not isinstance(name, str) or not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name) or
            not isinstance(selected_targets, list) or len(selected_targets) != len(replicas)):
        common.conflict()
    keys = {('volume', ci['data']['vol_uuid']), ('name', name),
            ('alias', '/dev/md/' + ci['data']['alias'])}
    for replica, target in zip(replicas, selected_targets):
        ordinary.nvme_target(replica, target)
        common.identity(target['nqn'])
        # Controller/portal/host-NQN are provenance, not separate namespace
        # ownership. Alternate paths must still collide on this host.
        keys.add(('nqn', target['nqn']))
        keys.add(('namespace', common.canonical(dict(nqn=target['nqn'], namespace=target['namespace']))))
    if classified is not None:
        classification(ci, classified)
        for target, namespace in zip(selected_targets, classified['namespaces']):
            if any(namespace[key] != value for key, value in target.items()):
                common.conflict()
        keys.add(('array_uuid', classified['array_uuid']))
        for item in classified['members']:
            block = item['member']['block']
            keys.add(('block', '%s:%s' % (block['major'], block['minor'])))
    return keys


def setup_prefix(ci, classified, name, value, count, previous=None):
    """Exact kernel prefix under own confirmed allocation, never adoption.

    count=None is the empty allocation result; zero is selected metadata before
    any member. Each positive count adds exactly the next metadata role.
    """
    classification(ci, classified)
    common.exact(value, ('version', 'name', 'block', 'sysfs_inode',
                        'metadata_version', 'state', 'component_kib', 'members'))
    common.exact(value['block'], ('major', 'minor'))
    common.exact(value['sysfs_inode'], ('dev', 'ino'))
    _ints(value['block'], ('major', 'minor'), 2 ** 32)
    _ints(value['sysfs_inode'], ('dev', 'ino'))
    if (type(value['version']) is not int or value['version'] != 1 or
            not isinstance(name, str) or not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name) or
            value['name'] != name or not isinstance(value['members'], list) or
            type(value['component_kib']) is not int or
            count is not None and (type(count) is not int or not 0 <= count <= len(classified['members']))):
        common.conflict()
    expected_count = count or 0
    if (value['metadata_version'] != ('none' if count is None else classified['metadata_version']) or
            value['state'] != ('inactive' if expected_count else 'clear') or
            len(value['members']) != expected_count):
        common.conflict()
    ordered = sorted(classified['members'], key=lambda item:
                     item['member']['public']['metadata']['identity']['role'])[:expected_count]
    actual = {}
    for member in value['members']:
        common.exact(member, ('path', 'block', 'sysfs_inode', 'offset', 'size_kib', 'slot', 'state'))
        common.exact(member['block'], ('major', 'minor'))
        common.exact(member['sysfs_inode'], ('dev', 'ino'))
        _ints(member['block'], ('major', 'minor'), 2 ** 32)
        _ints(member['sysfs_inode'], ('dev', 'ino'))
        _ints(member, ('offset', 'size_kib'))
        key = common.canonical(member['block'])
        if key in actual or member['slot'] != 'none' or member['state'] != 'spare':
            common.conflict()
        actual[key] = member
    for item in ordered:
        member = item['member']
        metadata = member['public']['metadata']['identity']
        current = actual.pop(common.canonical(member['block']), None)
        if (current is None or current['path'] != member['path'] or
                current['offset'] != metadata['data_offset'] or
                current['size_kib'] != metadata['data_sectors'] // 2 or
                value['block'] == member['block']):
            common.conflict()
    if actual or value['component_kib'] != min(
            (member['size_kib'] for member in value['members']), default=0):
        common.conflict()
    if previous is not None:
        # Only the caller's actual confirmed prefix may supply these identities.
        # The outer receipt validator proves that provenance before this helper.
        old_count = None if count == 0 else count - 1
        setup_prefix(ci, classified, name, previous, old_count)
        if any(value[key] != previous[key] for key in ('name', 'block', 'sysfs_inode')):
            common.conflict()
        for old in previous['members']:
            if old not in value['members']:
                common.conflict()


def started(ci, classified, name, previous, array):
    """Bind own start's healthy array while allowing normal counter writes."""
    setup_prefix(ci, classified, name, previous, len(classified['members']))
    value = dict(version=1, path=array['path'], block=array['block'], array=array,
                 namespaces=classified['namespaces'])
    evidence(ci, value)
    if (array['path'] != '/dev/' + name or array['block'] != previous['block'] or
            array['sysfs_inode'] != previous['sysfs_inode'] or
            array['array_uuid'] != classified['array_uuid'] or
            array['metadata_version'] != classified['metadata_version']):
        common.conflict()
    def stable(member):
        result = copy.deepcopy(member)
        result['public']['metadata'].pop('state')
        if result['public']['bitmap'] is not None:
            result['public']['bitmap'].pop('state')
        return result
    if [stable(item['member']) for item in classified['members']] != [
            stable(item) for item in array['members']]:
        common.conflict()
    for member in array['members']:
        public = member['public']
        if public['metadata']['state']['resync_offset'] != 2 ** 64 - 1:
            common.conflict()
        if public['bitmap'] is not None and public['bitmap']['state']['flags'] & ~0x8000:
            common.conflict()
