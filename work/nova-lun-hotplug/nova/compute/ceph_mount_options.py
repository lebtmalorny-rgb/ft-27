# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite Ceph19.2 old-source helper / Linux6.8 option realization.

Requested public options remain exact. Helper-consumed options, actual syscall
flags, effective kernel values and printed options are separate representations.
This is not a generic mount parser or authority to remount an existing resource.
"""
import copy
import re

from nova.compute import device_mutation_contract as common

_NUMERIC = dict(rsize=67108864, wsize=67108864, rasize=8388608,
    caps_wanted_delay_min=5, caps_wanted_delay_max=60, caps_max=0,
    readdir_max_entries=1024, readdir_max_bytes=524288,
    mount_timeout=60, osdkeepalive=5, osd_idle_ttl=60, osd_request_timeout=0)
_BOOLEAN = dict(dirstat=False, rbytes=False, asyncreaddir=True, dcache=True,
    ino32=False, poolperm=True, require_active_mds=True, quotadf=True,
    copyfrom=False, wsync=False, pagecache=True, sparseread=False,
    share=True, crc=True, cephx_sign_messages=True, tcp_nodelay=True)
_SET_FLAGS = dict(ro=1, nosuid=2, nodev=4, noexec=8, sync=16, mandlock=64,
                  noatime=1024, nodiratime=2048, relatime=2097152, strictatime=16777216)
_CLEAR_FLAGS = dict(rw=1, suid=2, dev=4, exec=8, nobrl=64, nolock=64)
_MODES = ('legacy', 'crc', 'secure', 'prefer-crc', 'prefer-secure')


def tokens(configured):
    if (not isinstance(configured, list) or len(configured) > 128 or
            any(not isinstance(value, str) or '\0' in value or
                len(value.encode('utf-8')) > 4096 for value in configured)):
        common.conflict()
    values = ','.join(configured).split(',') if configured else []
    if len(values) > 128:
        common.conflict()
    # mount.ceph permits a final comma, not arbitrary empty internal fields.
    if values and values[-1] == '':
        values.pop()
    if any(not value for value in values):
        common.conflict()
    return values


def _uint(value, maximum=2**32 - 1):
    if not isinstance(value, str) or not re.fullmatch(r'\+?(?:0[xX][0-9a-fA-F]+|[0-9]+)', value):
        common.conflict()
    plain = value.lstrip('+')
    base = 16 if plain.lower().startswith('0x') else (8 if len(plain) > 1 and plain[0] == '0' else 10)
    try:
        parsed = int(plain, base)
    except ValueError:
        common.conflict()
    if not 0 <= parsed <= maximum:
        common.conflict()
    return parsed


def _string(value):
    if (not isinstance(value, str) or not value or len(value.encode('utf-8')) > 2048 or
            any(char in value for char in ('\0', ','))):
        common.conflict()
    return value


def _escape(value):
    return ''.join('\\%03o' % ord(char) if char in ', \t\n\\' else char for char in value)


def _show(effective, kernel):
    output = ['name=nova', 'secret=<hidden>', 'fsid=' + effective['fsid']]
    positive = ('dirstat', 'rbytes', 'ino32', 'copyfrom', 'wsync', 'sparseread', 'rxbounce')
    negative = ('asyncreaddir', 'dcache', 'poolperm', 'quotadf', 'pagecache',
                'share', 'crc', 'cephx_sign_messages', 'tcp_nodelay')
    output += [name for name in positive if effective[name]]
    output += ['no' + name for name in negative if not effective[name]]
    if kernel['configuration']['values']['CEPH_FS_POSIX_ACL'] == 'y':
        output.append('acl' if effective['acl'] else 'noacl')
    if effective['fsc']:
        output.append('fsc' + ('=' + _escape(effective['fsc_name']) if effective['fsc_name'] is not None else ''))
    for name, default in dict(_NUMERIC, write_congestion_kb=kernel['default_congestion_kb']).items():
        if effective[name] != default:
            printed = 'osdkeepalivetimeout' if name == 'osdkeepalive' else name
            output.append(printed + '=' + str(effective[name]))
    for name, default in (('snapdirname', '.snap'), ('mds_namespace', None),
                          ('recover_session', 'no'), ('ms_mode', 'legacy'),
                          ('read_from_replica', 'no')):
        if effective[name] != default:
            output.append(name + '=' + _escape(effective[name]))
    if effective['crush_location']:
        output.append('crush_location=' + '|'.join(':'.join(pair) for pair in effective['crush_location']))
    if effective['test_dummy_encryption'] is not None:
        output.append('test_dummy_encryption=' + effective['test_dummy_encryption'])
    return sorted(output)


def _vfs(flags):
    mount = ['ro' if flags & 1 else 'rw']
    mount += [name for bit, name in ((2, 'nosuid'), (4, 'nodev'), (8, 'noexec')) if flags & bit]
    if flags & 1024 and not flags & 16777216:
        mount.append('noatime')
    if flags & 2048:
        mount.append('nodiratime')
    if not flags & (1024 | 16777216):
        mount.append('relatime')
    superblock = ['ro' if flags & 1 else 'rw']
    superblock += [name for bit, name in ((16, 'sync'), (64, 'mand')) if flags & bit]
    return mount, superblock


def _crush(value):
    _string(value)
    # This kernel printer uses seq_printf without escaping. Keep the actual
    # public tuple representable instead of inventing a quoting convention.
    if any(char.isspace() or char == '\\' for char in value):
        common.conflict()
    pairs = []
    for item in value.split('|'):
        kind, colon, name = item.partition(':')
        if not colon or not kind or not name or [kind, name] in pairs:
            common.conflict()
        pairs.append([kind, name])
    return sorted(pairs)


def prepare(configured, fsid, kernel):
    """Only the nonempty old-source route; its monitors override mon_addr."""
    common.uuid(fsid)
    if fsid == '00000000-0000-0000-0000-000000000000' or kernel['page_size'] != 4096:
        common.conflict()
    build = kernel['configuration']['values']
    effective = dict(_NUMERIC, **_BOOLEAN, write_congestion_kb=kernel['default_congestion_kb'],
        acl=build['CEPH_FS_POSIX_ACL'] == 'y', fsc=False, fsc_name=None,
        snapdirname='.snap', mds_namespace=None, recover_session='no',
        ms_mode='legacy', read_from_replica='no', abort_on_full=False, rxbounce=False,
        fsid=fsid, crush_location=[], test_dummy_encryption=None)
    flags, conf, native = 0, None, []
    for item in tokens(configured):
        name, separator, value = item.partition('=')
        value = value if separator else None
        if name in ('secret', 'secretfile', 'key', 'source', 'remount', 'bind', 'move'):
            common.conflict()
        if name in _SET_FLAGS or name in _CLEAR_FLAGS:
            if value is not None:
                common.conflict()
            if name in _SET_FLAGS:
                flags |= _SET_FLAGS[name]
            else:
                flags &= ~_CLEAR_FLAGS[name]
            continue
        if name in ('noauto', '_netdev', 'nofail', 'nofallback'):
            if value is not None:
                common.conflict()
            continue
        if name == 'conf':
            conf = _string(value)
            continue
        if name == 'mon_addr':
            _string(value)  # Consumed and replaced by protected nonempty source.
            continue
        if name == 'name':
            if value != 'nova':
                common.conflict()
            continue
        if name == 'fs':
            name = 'mds_namespace'
            item = name + '=' + _string(value)
        if name == 'fsid':
            common.uuid(value)
            native.append(item)  # Actual helper appends fetched FSID last.
            continue
        if name in _NUMERIC or name == 'write_congestion_kb':
            number = _uint(value, 2**31 - 1 if name == 'caps_max' else 2**32 - 1)
            if ((name in ('rsize', 'wsize') and not 4096 <= number <= 67108864) or
                    (name in ('caps_wanted_delay_min', 'caps_wanted_delay_max', 'readdir_max_entries') and number < 1) or
                    (name == 'readdir_max_bytes' and number != 0 and number < 4096) or
                    (name == 'write_congestion_kb' and number < 1024) or
                    (name in ('mount_timeout', 'osdkeepalive', 'osd_idle_ttl', 'osd_request_timeout') and number > 2147483) or
                    (name in ('osdkeepalive', 'osd_idle_ttl') and number < 1)):
                common.conflict()
            effective[name] = ((number + 4095) & ~4095) & 0xffffffff if name in ('rsize', 'wsize', 'rasize') else number
        elif name in _BOOLEAN or (name.startswith('no') and name[2:] in _BOOLEAN):
            if value is not None:
                common.conflict()
            negated = name not in _BOOLEAN
            effective[name[2:] if negated else name] = not negated
        elif name in ('acl', 'noacl'):
            if value is not None or (name == 'acl' and build['CEPH_FS_POSIX_ACL'] != 'y'):
                common.conflict()
            effective['acl'] = name == 'acl'
        elif name in ('fsc', 'nofsc'):
            if build['CEPH_FSCACHE'] != 'y' or (name == 'nofsc' and value is not None):
                common.conflict()
            effective['fsc'] = name == 'fsc'
            effective['fsc_name'] = _string(value) if value is not None else None
        elif name in ('rxbounce', 'abort_on_full', 'cephx_require_signatures', 'nocephx_require_signatures'):
            if value is not None:
                common.conflict()
            if name in ('rxbounce', 'abort_on_full'):
                effective[name] = True
        elif name in ('snapdirname', 'mds_namespace'):
            _string(value)
            if name == 'mds_namespace' and effective[name] is not None and effective[name] != value:
                common.conflict()
            effective[name] = value
        elif name in ('recover_session', 'ms_mode', 'read_from_replica'):
            allowed = {'recover_session': ('no', 'clean'), 'ms_mode': _MODES,
                       'read_from_replica': ('no', 'balance', 'localize')}[name]
            if value not in allowed:
                common.conflict()
            effective[name] = value
        elif name == 'crush_location':
            effective[name] = _crush(value)
        elif name == 'test_dummy_encryption':
            if build['FS_ENCRYPTION'] != 'y' or value not in (None, '', 'v1', 'v2'):
                common.conflict()
            effective[name] = value or 'v2'
        else:
            common.conflict()
        native.append(item)
    native.append('fsid=' + fsid)
    final = ','.join(native + ['name=nova', 'key=nova-ceph-' + '0' * 36 + '-' + '0' * 36])
    if len(final.encode('utf-8')) + 1 > kernel['page_size']:
        common.conflict()
    mount_flags, super_flags = _vfs(flags)
    return dict(version=1, configured=copy.deepcopy(configured), conf=conf,
                flags=flags, options=native, effective=effective,
                mode=effective['ms_mode'], show=_show(effective, kernel),
                dummy_encryption=effective['test_dummy_encryption'],
                mount_flags=mount_flags, super_flags=super_flags)
