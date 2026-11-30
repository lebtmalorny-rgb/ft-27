# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Exact public Linux6.8 Ceph mountinfo record, not a generation proof alone."""
import re

from nova.compute import device_mutation_contract as common


_FIELDS = ('version', 'id', 'parent', 'device', 'root', 'mountpoint',
           'mount_options', 'propagation', 'fstype', 'source', 'super_options')
_MOUNT_FLAGS = {'nosuid', 'nodev', 'noexec', 'noatime', 'nodiratime',
                'relatime', 'nosymfollow', 'idmapped'}


def _decode(value):
    if (not isinstance(value, str) or len(value.encode('utf-8')) > 4096 or
            '\0' in value or re.search(r'\\(?![0-7]{3})', value)):
        common.conflict()
    value = re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), value)
    if '\0' in value:
        common.conflict()
    return value


def _options(value):
    # Ceph seq_show_option escapes commas. SELinux's four public context
    # options can print a quoted context with literal category commas; retain
    # those complete fields, never strip a security option from comparison.
    output = []
    while value:
        match = re.match(r'(?:context|fscontext|rootcontext|defcontext)="[^"]*"(?=,|$)', value)
        if match:
            part, value = match[0], value[len(match[0]):]
            value = value[1:] if value.startswith(',') else value
        else:
            part, separator, value = value.partition(',')
        _decode(part)
        name, separator, argument = part.partition('=')
        if (not re.fullmatch(r'[A-Za-z0-9_]+', name) or
                name in {old.partition('=')[0] for old in output} or
                name == 'key' or (name == 'secret' and argument != '<hidden>')):
            common.conflict()
        output.append(part)
    if not output or len(output) > 256:
        common.conflict()
    return output


def validate(value):
    common.exact(value, _FIELDS)
    if type(value['version']) is not int or value['version'] != 1 or value['fstype'] != 'ceph':
        common.conflict()
    for name in ('id', 'parent'):
        if type(value[name]) is not int or not 0 < value[name] < 2**31:
            common.conflict()
    device = value['device']
    if (not isinstance(device, list) or len(device) != 2 or
            any(type(number) is not int for number in device) or
            not 0 <= device[0] < 4096 or not 0 <= device[1] < 2**20):
        common.conflict()
    for name in ('root', 'mountpoint', 'source'):
        field = value[name]
        if (not isinstance(field, str) or not field or '\0' in field or
                len(field.encode('utf-8')) > 4096):
            common.conflict()
    if not value['root'].startswith('/') or not value['mountpoint'].startswith('/'):
        common.conflict()
    for name in ('mount_options', 'super_options'):
        options = value[name]
        if (not isinstance(options, list) or not options or
                any(not isinstance(item, str) for item in options) or
                _options(','.join(options)) != options or options[0] not in ('ro', 'rw') or
                any(item in ('ro', 'rw') for item in options[1:])):
            common.conflict()
    if not set(value['mount_options'][1:]) <= _MOUNT_FLAGS:
        common.conflict()
    propagation = value['propagation']
    if not isinstance(propagation, list) or len(propagation) > 4:
        common.conflict()
    seen = set()
    for field in propagation:
        if not isinstance(field, str):
            common.conflict()
        name, separator, number = field.partition(':')
        if name in seen:
            common.conflict()
        seen.add(name)
        if name == 'unbindable':
            if separator:
                common.conflict()
        elif (name not in ('shared', 'master', 'propagate_from') or not separator or
                not re.fullmatch(r'[1-9][0-9]{0,9}', number) or int(number) >= 2**31):
            common.conflict()


def parse(text, mountpoint):
    if (not isinstance(text, str) or len(text.encode('utf-8')) > 8 * 1024 * 1024 or
            not isinstance(mountpoint, str) or not mountpoint.startswith('/') or '\0' in text):
        common.conflict()
    found = []
    for line in text.splitlines():
        left, separator, right = line.partition(' - ')
        fields, filesystem = left.split(' '), right.split(' ')
        if not separator or len(fields) < 6 or len(filesystem) != 3:
            common.conflict()
        target = _decode(fields[4])
        if target != mountpoint:
            continue
        if (not fields[0].isdigit() or not fields[1].isdigit() or
                not re.fullmatch(r'[0-9]+:[0-9]+', fields[2])):
            common.conflict()
        value = dict(version=1, id=int(fields[0]), parent=int(fields[1]),
            device=[int(part) for part in fields[2].split(':')],
            root=_decode(fields[3]), mountpoint=target,
            mount_options=_options(fields[5]), propagation=fields[6:],
            fstype=filesystem[0], source=_decode(filesystem[1]),
            super_options=_options(filesystem[2]))
        validate(value)
        found.append(value)
    if len(found) > 1:
        common.conflict()
    return found[0] if found else None


def validate_witness(value):
    common.exact(value, ('version', 'boot_id', 'namespace', 'directory', 'mount'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    common.uuid(value['boot_id'])
    validate(value['mount'])
    common.exact(value['namespace'], ('dev', 'ino'))
    if any(type(number) is not int or not 0 < number < 2**64
           for number in value['namespace'].values()):
        common.conflict()
    directory = value['directory']
    common.exact(directory, ('device', 'ino', 'mode', 'uid', 'gid', 'mount_unique_id'))
    if directory['device'] != value['mount']['device']:
        common.conflict()
    for name in ('ino', 'mode', 'uid', 'gid', 'mount_unique_id'):
        if type(directory[name]) is not int or not 0 <= directory[name] < 2**64:
            common.conflict()
    if (not directory['ino'] or directory['mode'] & 0o170000 != 0o040000 or
            directory['mode'] > 0xffff or directory['uid'] >= 2**32 or
            directory['gid'] >= 2**32 or directory['mount_unique_id'] <= 2**32):
        common.conflict()


def bind(witness, default_congestion_kb):
    """Keep literal evidence and its one source-qualified dynamic default.

    Linux6.8 stores congestion once but omits it from show_options according to
    the current RAM-derived default. Debugfs can change the stored u32, so an
    unchanged mount generation never authorizes ignoring an effective change.
    """
    import copy
    validate_witness(witness)
    if type(default_congestion_kb) is not int or not 0 <= default_congestion_kb <= 262144:
        common.conflict()
    effective = default_congestion_kb
    for option in witness['mount']['super_options']:
        if option.partition('=')[0] == 'write_congestion_kb':
            text = option.partition('=')[2]
            if not re.fullmatch(r'0|[1-9][0-9]{0,9}', text) or int(text) >= 2**32:
                common.conflict()
            effective = int(text)
            if effective == default_congestion_kb:
                common.conflict()
    return dict(version=1, witness=copy.deepcopy(witness),
                default_congestion_kb=default_congestion_kb,
                effective_congestion_kb=effective)


def validate_binding(value):
    common.exact(value, ('version', 'witness', 'default_congestion_kb', 'effective_congestion_kb'))
    if (type(value['version']) is not int or type(value['effective_congestion_kb']) is not int or
            value != bind(value['witness'], value['default_congestion_kb'])):
        common.conflict()


def same(left, right):
    import copy
    validate_binding(left)
    validate_binding(right)
    if left['effective_congestion_kb'] != right['effective_congestion_kb']:
        return False
    values = []
    for item in (left, right):
        value = copy.deepcopy(item['witness'])
        value['mount']['super_options'] = [option for option in value['mount']['super_options']
            if option.partition('=')[0] != 'write_congestion_kb']
        values.append(value)
    return values[0] == values[1]


def same_resource(left, right):
    """Cross-lifecycle resource identity, not current-operation equality.

    Exported root inode ownership and permission bits can change normally.
    Keep literal observations; only this comparison ignores those three mutable
    fields. Premount/created directories and sealed current operations stay exact.
    """
    import copy
    validate_binding(left)
    validate_binding(right)
    values = []
    for item in (left, right):
        value = copy.deepcopy(item)
        directory = value['witness']['directory']
        directory.update(uid=0, gid=0, mode=directory['mode'] & 0o170000)
        values.append(value)
    return same(*values)


def validate_epoch(value):
    common.exact(value, ('boot_id', 'namespace'))
    common.uuid(value['boot_id'])
    common.exact(value['namespace'], ('dev', 'ino'))
    if any(type(number) is not int or not 0 < number < 2**64 for number in value['namespace'].values()):
        common.conflict()
