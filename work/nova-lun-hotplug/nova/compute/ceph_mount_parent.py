# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Restricted containing-mount evidence for fresh normal Ceph attachment.

Foreign filesystem source/superblock options are deliberately not a contract.
Only attachment, directory association and propagation are represented here.
"""
import re

from nova.compute import ceph_directory_contract as directory
from nova.compute import ceph_mount_state as state
from nova.compute import device_mutation_contract as common


def validate_mount(value):
    common.exact(value, ('version', 'id', 'parent', 'device', 'root', 'mountpoint',
                         'mount_options', 'propagation', 'fstype'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    for key in ('id', 'parent'):
        if type(value[key]) is not int or not 0 < value[key] < 2**31:
            common.conflict()
    device = value['device']
    if (not isinstance(device, list) or len(device) != 2 or
            any(type(item) is not int for item in device) or
            not 0 <= device[0] < 4096 or not 0 <= device[1] < 2**20):
        common.conflict()
    for key in ('root', 'mountpoint'):
        directory.path(value[key])
    if not isinstance(value['fstype'], str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,64}', value['fstype']):
        common.conflict()
    flags = value['mount_options']
    if (not isinstance(flags, list) or not flags or flags[0] not in ('ro', 'rw') or
            any(not isinstance(item, str) for item in flags) or
            len(flags) != len(set(flags)) or not set(flags[1:]) <= state._MOUNT_FLAGS):
        common.conflict()
    tags = value['propagation']
    if not isinstance(tags, list) or len(tags) > 4:
        common.conflict()
    names = set()
    for tag in tags:
        if not isinstance(tag, str):
            common.conflict()
        name, separator, number = tag.partition(':')
        if name in names:
            common.conflict()
        names.add(name)
        if name == 'unbindable':
            if separator:
                common.conflict()
        elif (name not in ('shared', 'master', 'propagate_from') or not separator or
                not re.fullmatch('[1-9][0-9]{0,9}', number) or int(number) >= 2**31):
            common.conflict()


def parse(text, ordinary_id):
    if (not isinstance(text, str) or len(text.encode('utf-8')) > 8 * 1024 * 1024 or
            '\0' in text or type(ordinary_id) is not int or not 0 < ordinary_id < 2**31):
        common.conflict()
    found = []
    for line in text.splitlines():
        left, separator, right = line.partition(' - ')
        fields = left.split(' ')
        if not separator or len(fields) < 6 or not fields[0].isdigit():
            common.conflict()
        if int(fields[0]) != ordinary_id:
            continue
        if (not fields[1].isdigit() or not re.fullmatch('[0-9]+:[0-9]+', fields[2]) or
                ' ' not in right):
            common.conflict()
        value = dict(version=1, id=int(fields[0]), parent=int(fields[1]),
            device=[int(item) for item in fields[2].split(':')],
            root=state._decode(fields[3]), mountpoint=state._decode(fields[4]),
            mount_options=fields[5].split(','), propagation=fields[6:],
            fstype=right.partition(' ')[0])
        validate_mount(value)
        found.append(value)
    if len(found) != 1:
        common.conflict()
    return found[0]


def validate(value):
    common.exact(value, ('version', 'boot_id', 'namespace', 'mount_unique_id', 'mount'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    common.uuid(value['boot_id'])
    common.exact(value['namespace'], ('dev', 'ino'))
    if any(type(number) is not int or not 0 < number < 2**64 for number in value['namespace'].values()):
        common.conflict()
    if type(value['mount_unique_id']) is not int or not 2**32 < value['mount_unique_id'] < 2**64:
        common.conflict()
    validate_mount(value['mount'])


def bind(value, context, node):
    validate(value)
    directory.context(context)
    common.exact(node, ('path', 'identity'))
    directory.path(node['path'])
    directory.identity(node['identity'])
    point = value['mount']['mountpoint']
    if (context['boot_id'] != value['boot_id'] or context['namespace'] != value['namespace'] or
            node['identity']['mount_unique_id'] != value['mount_unique_id'] or
            node['identity']['device'] != value['mount']['device'] or
            (point != '/' and node['path'] != point and not node['path'].startswith(point + '/'))):
        common.conflict()


def require_leaf(text, ordinary_id):
    """No known child mount may be removed by normal shrink_submounts."""
    if (not isinstance(text, str) or len(text.encode('utf-8')) > 8 * 1024 * 1024 or
            '\0' in text or type(ordinary_id) is not int or not 0 < ordinary_id < 2**31):
        common.conflict()
    ids, parents = set(), []
    for line in text.splitlines():
        fields = line.split(' ', 2)
        if len(fields) != 3 or any(not re.fullmatch('[1-9][0-9]{0,9}', item) for item in fields[:2]):
            common.conflict()
        current, parent = map(int, fields[:2])
        if max(current, parent) >= 2**31 or current in ids:
            common.conflict()
        ids.add(current)
        parents.append(parent)
    if ordinary_id not in ids or ordinary_id in parents:
        common.conflict()
