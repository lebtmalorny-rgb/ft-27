# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite /dev/md alias identity; no path-existence adoption or replacement."""
import re
import stat

from nova.compute import device_mutation_contract as common


def _node(value, kind):
    common.exact(value, ('device', 'ino', 'mode', 'uid', 'gid', 'mount_unique_id'))
    if (not isinstance(value['device'], list) or len(value['device']) != 2 or
            any(type(number) is not int for number in value['device']) or
            not 0 <= value['device'][0] < 4096 or not 0 <= value['device'][1] < 2 ** 20):
        common.conflict()
    if any(type(value[key]) is not int or not 0 <= value[key] < 2 ** 64
           for key in ('ino', 'mode', 'uid', 'gid', 'mount_unique_id')):
        common.conflict()
    if (not value['ino'] or value['mode'] > 0xffff or stat.S_IFMT(value['mode']) != kind or
            value['uid'] >= 2 ** 32 or value['gid'] >= 2 ** 32 or value['mount_unique_id'] <= 2 ** 32):
        common.conflict()


def observation(value, name):
    common.exact(value, ('version', 'context', 'base', 'directory', 'link', 'credentials'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    common.exact(value['context'], ('boot_id', 'namespace'))
    common.uuid(value['context']['boot_id'])
    common.exact(value['context']['namespace'], ('dev', 'ino'))
    if any(type(number) is not int or not 0 < number < 2 ** 64
           for number in value['context']['namespace'].values()):
        common.conflict()
    _node(value['base'], stat.S_IFDIR)
    directory = value['directory']
    if directory is None:
        credentials = value['credentials']
        common.exact(credentials, ('uid', 'gid', 'umask'))
        if (value['link'] is not None or value['base']['uid'] != 0 or
                value['base']['gid'] != 0 or value['base']['mode'] & stat.S_ISGID or
                any(not isinstance(credentials[key], list) or len(credentials[key]) != 4 or
                    any(type(number) is not int or not 0 <= number < 2 ** 32 for number in credentials[key]) or
                    credentials[key][1] != 0 or credentials[key][3] != 0 for key in ('uid', 'gid')) or
                type(credentials['umask']) is not int or not 0 <= credentials['umask'] <= 0o777 or
                0o755 & ~credentials['umask'] != 0o755):
            common.conflict()
    else:
        _node(directory, stat.S_IFDIR)
        if value['credentials'] is not None:
            common.conflict()
    link = value['link']
    if link is not None:
        common.exact(link, ('identity', 'target'))
        _node(link['identity'], stat.S_IFLNK)
        if (link['target'] not in ('../' + name, '/dev/' + name) or
                any(link['identity'][key] != directory[key] for key in ('device', 'mount_unique_id'))):
            common.conflict()


def validate(value):
    common.exact(value, ('version', 'name', 'alias', 'before'))
    if (type(value['version']) is not int or value['version'] != 1 or
            not isinstance(value['name'], str) or not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', value['name']) or
            not isinstance(value['alias'], str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', value['alias']) or
            value['alias'] in ('.', '..')):
        common.conflict()
    observation(value['before'], value['name'])


def _same_parent(before, after):
    if any(before[key] != after[key] for key in ('context', 'base')):
        common.conflict()


def _created_directory(before, after):
    directory = after['directory']
    if (directory is None or directory['mode'] != stat.S_IFDIR | 0o755 or
            directory['uid'] != 0 or directory['gid'] != 0 or
            any(directory[key] != before['base'][key] for key in ('device', 'mount_unique_id'))):
        common.conflict()


def realization(plan, ready, started=False):
    validate(plan)
    observation(ready, plan['name'])
    before = plan['before']
    _same_parent(before, ready)
    if not started:
        if before != ready:
            common.conflict()
        return
    if before['directory'] is None and ready['directory'] is not None:
        _created_directory(before, ready)
    elif before['directory'] != ready['directory']:
        common.conflict()
    if before['link'] is not None and before['link'] != ready['link']:
        common.conflict()
    if ready['directory'] is None and ready != before:
        common.conflict()


def directory_result(plan, ready, value):
    validate(plan); observation(ready, plan['name'])
    common.exact(value, ('outcome', 'observation'))
    after = value['observation']
    observation(after, plan['name'])
    _same_parent(ready, after)
    if ready['directory'] is not None:
        if value['outcome'] != 'retained' or after != ready:
            common.conflict()
    elif value['outcome'] != 'created' or after['link'] is not None:
        common.conflict()
    else:
        _created_directory(ready, after)


def alias_result(plan, ready, value):
    validate(plan); observation(ready, plan['name'])
    common.exact(value, ('outcome', 'observation'))
    after = value['observation']
    observation(after, plan['name'])
    _same_parent(ready, after)
    if ready['directory'] is None or ready['directory'] != after['directory']:
        common.conflict()
    if ready['link'] is not None:
        if value['outcome'] != 'retained' or after != ready:
            common.conflict()
    else:
        link = after['link']
        if (value['outcome'] != 'created' or link is None or link['target'] != '../' + plan['name'] or
                link['identity']['mode'] != stat.S_IFLNK | 0o777 or link['identity']['uid'] != 0 or
                link['identity']['gid'] != (ready['directory']['gid']
                    if ready['directory']['mode'] & stat.S_ISGID else 0)):
            common.conflict()
