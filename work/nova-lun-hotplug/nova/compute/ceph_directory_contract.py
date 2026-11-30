# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite immutable Ceph directory recipe and confirmed component realization."""
import copy
import os
import re

from nova.compute import device_mutation_contract as common
from nova import utils


def identity(value):
    common.exact(value, ('device', 'ino', 'mode', 'uid', 'gid', 'mount_unique_id'))
    if (not isinstance(value['device'], list) or len(value['device']) != 2 or
            any(type(item) is not int for item in value['device']) or
            not 0 <= value['device'][0] < 4096 or not 0 <= value['device'][1] < 2**20):
        common.conflict()
    for key in ('ino', 'mode', 'uid', 'gid', 'mount_unique_id'):
        if type(value[key]) is not int or not 0 <= value[key] < 2**64:
            common.conflict()
    if (not value['ino'] or value['mode'] & 0o170000 != 0o040000 or
            value['mode'] > 0xffff or value['uid'] >= 2**32 or
            value['gid'] >= 2**32 or value['mount_unique_id'] <= 2**32):
        common.conflict()


def path(value):
    if (not isinstance(value, str) or not value.startswith('/') or
            value.startswith('//') or '\0' in value or os.path.normpath(value) != value or
            len(value.encode('utf-8')) >= 4096):
        common.conflict()
    return value


def context(value):
    common.exact(value, ('boot_id', 'namespace', 'credentials'))
    common.uuid(value['boot_id'])
    common.exact(value['namespace'], ('dev', 'ino'))
    if any(type(number) is not int or not 0 < number < 2**64 for number in value['namespace'].values()):
        common.conflict()
    creds = value['credentials']
    common.exact(creds, ('uid', 'gid', 'groups', 'umask', 'cap_effective', 'no_new_privs'))
    for name in ('uid', 'gid', 'groups'):
        values = creds[name]
        if (not isinstance(values, list) or
                (len(values) != 4 if name != 'groups' else len(values) > 65536) or
                any(type(number) is not int or not 0 <= number < 2**32 for number in values)):
            common.conflict()
    if creds['groups'] != sorted(set(creds['groups'])):
        common.conflict()
    if (type(creds['umask']) is not int or not 0 <= creds['umask'] <= 0o777 or
            not isinstance(creds['cap_effective'], str) or not re.fullmatch('[0-9a-f]{16}', creds['cap_effective']) or
            type(creds['no_new_privs']) is not int or creds['no_new_privs'] not in (0, 1)):
        common.conflict()


def paths(target):
    path(target)
    parts = target.split('/')[1:]
    if len(parts) > 128:
        common.conflict()
    return ['/'] + ['/' + '/'.join(parts[:index]) for index in range(1, len(parts) + 1)]


def validate(value):
    common.exact(value, ('version', 'base', 'path', 'export', 'context', 'existing', 'missing'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    path(value['base'])
    common.identity(value['export'])
    if value['path'] != os.path.join(value['base'], utils.get_hash_str(value['export'])):
        common.conflict()
    context(value['context'])
    if (not isinstance(value['existing'], list) or not value['existing'] or
            not isinstance(value['missing'], list)):
        common.conflict()
    for node in value['existing']:
        common.exact(node, ('path', 'identity'))
        path(node['path'])
        identity(node['identity'])
    if [node['path'] for node in value['existing']] + value['missing'] != paths(value['path']):
        common.conflict()


def result(recipe, index, value):
    validate(recipe)
    common.exact(value, ('recipe_sha256', 'index', 'context', 'node'))
    common.exact(value['node'], ('path', 'identity'))
    identity(value['node']['identity'])
    if (type(index) is not int or not 0 <= index < len(recipe['missing']) or
            type(value['index']) is not int or value['index'] != index or
            value['recipe_sha256'] != common.digest(recipe) or value['context'] != recipe['context'] or
            value['node']['path'] != recipe['missing'][index] or
            any(value['node']['identity'][key] != recipe['existing'][-1]['identity'][key]
                for key in ('device', 'mount_unique_id'))):
        common.conflict()


def creation(recipe, index, confirmed):
    validate(recipe)
    if (type(index) is not int or not 0 <= index < len(recipe['missing']) or
            not isinstance(confirmed, list) or len(confirmed) != index):
        common.conflict()
    for position, output in enumerate(confirmed):
        result(recipe, position, output)
    parents = recipe['existing'] + [output['node'] for output in confirmed]
    return dict(version=1, recipe=copy.deepcopy(recipe), index=index,
                parents=copy.deepcopy(parents), component=os.path.basename(recipe['missing'][index]),
                mode=0o777)


def validate_creation(value):
    common.exact(value, ('version', 'recipe', 'index', 'parents', 'component', 'mode'))
    recipe, index = value['recipe'], value['index']
    validate(recipe)
    if (type(value['version']) is not int or value['version'] != 1 or
            type(index) is not int or not 0 <= index < len(recipe['missing']) or
            type(value['mode']) is not int or value['mode'] != 0o777 or
            value['component'] != os.path.basename(recipe['missing'][index]) or
            not isinstance(value['parents'], list) or
            len(value['parents']) != len(recipe['existing']) + index or
            value['parents'][:len(recipe['existing'])] != recipe['existing']):
        common.conflict()
    for node in value['parents']:
        common.exact(node, ('path', 'identity'))
        identity(node['identity'])
    if [node['path'] for node in value['parents']] != paths(recipe['missing'][index])[:-1]:
        common.conflict()


def ready(recipe, confirmed):
    validate(recipe)
    if not isinstance(confirmed, list) or len(confirmed) != len(recipe['missing']):
        common.conflict()
    for index, output in enumerate(confirmed):
        result(recipe, index, output)
    node = confirmed[-1]['node'] if confirmed else recipe['existing'][-1]
    return dict(recipe_sha256=common.digest(recipe), context=copy.deepcopy(recipe['context']),
                node=copy.deepcopy(node), nodes=copy.deepcopy(recipe['existing'] +
                    [value['node'] for value in confirmed]))


def validate_ready(recipe, value):
    validate(recipe)
    common.exact(value, ('recipe_sha256', 'context', 'node', 'nodes'))
    nodes = value['nodes']
    if (value['recipe_sha256'] != common.digest(recipe) or value['context'] != recipe['context'] or
            not isinstance(nodes, list) or len(nodes) != len(paths(recipe['path'])) or
            nodes[:len(recipe['existing'])] != recipe['existing'] or not nodes or
            value['node'] != nodes[-1]):
        common.conflict()
    for node in nodes:
        common.exact(node, ('path', 'identity'))
        identity(node['identity'])
    if [node['path'] for node in nodes] != paths(recipe['path']):
        common.conflict()
