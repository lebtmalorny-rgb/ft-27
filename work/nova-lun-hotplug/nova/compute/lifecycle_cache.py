# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Immutable disk-cache slots and finite lifecycle probe results."""
import copy
import errno
import posixpath

from lxml import etree

from nova.compute import device_mutation_contract as common

PHASES = ('guest_cache_create', 'guest_cache_write', 'guest_cache_close',
          'guest_cache_unlink')
UNSUPPORTED = sorted({errno.EINVAL, errno.EOPNOTSUPP, errno.ENOTSUP})


def filename(record, owner):
    return '.nova-cache-%s-%s' % (record['id'], owner['generation'])


def identity(value):
    common.exact(value, ('dev', 'ino'))
    if any(type(v) is not int or v < 0 for v in value.values()):
        common.conflict()


def validate(value, record, disks):
    from nova.compute import device_mutation
    common.exact(value, ('version', 'captured', 'policy', 'slots', 'probe'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['captured'] not in (None, 'none', 'writeback') or
            not isinstance(value['policy'], dict) or
            not isinstance(value['slots'], list)):
        common.conflict()
    names = set()
    for slot in value['slots']:
        common.exact(slot, ('name', 'target', 'source_sha256', 'io'))
        if slot['name'] in names or slot['name'] not in disks:
            common.conflict()
        names.add(slot['name'])
        root = etree.fromstring(disks[slot['name']].encode())
        if (value['captured'] is not None or root.get('type') in value['policy']
                or root.find('shareable') is not None or
                root.find('target').get('dev') != slot['target'] or
                common.digest(etree.tostring(root.find('source'),
                    method='c14n').decode()) != slot['source_sha256'] or
                root.find('driver').get('cache') != 'none' or
                root.find('driver').get('io') != slot['io']):
            common.conflict()
    probe = value['probe']
    if not names:
        if probe is not None:
            common.conflict()
        return
    common.exact(probe, ('version', 'operation_id', 'owner', 'root', 'root_id',
                         'name', 'alignment', 'unsupported'))
    if (probe['version'] != 1 or type(probe['version']) is not int or
            probe['operation_id'] != record['id'] or
            probe['owner'] != device_mutation.owner(record) or
            probe['name'] != filename(record, probe['owner']) or
            not posixpath.isabs(probe['root']) or
            posixpath.normpath(probe['root']) != probe['root'] or
            probe['alignment'] != 4096 or type(probe['alignment']) is not int or
            probe['unsupported'] != UNSUPPORTED):
        common.conflict()
    identity(probe['root_id'])


def phases(value):
    return PHASES if value['probe'] is not None else ()


def result(record, phase, intent, value):
    if phase == 'guest_cache_create':
        common.exact(value, ('file', 'root_id', 'name'))
        identity(value['file'])
        if value['root_id'] != intent['root_id'] or value['name'] != intent['name']:
            common.conflict()
        return
    created = common.output(record, 'guest_cache_create')
    if phase == 'guest_cache_write':
        common.exact(value, ('file', 'supported', 'stage', 'errno', 'written'))
        if (value['file'] != created['file'] or
                type(value['supported']) is not bool or
                value['stage'] not in ('open', 'write')):
            common.conflict()
        if value['supported']:
            if value['stage'] != 'write' or value['errno'] is not None or (
                    type(value['written']) is not int or
                    value['written'] != intent['alignment']):
                common.conflict()
        elif (type(value['errno']) is not int or
                value['errno'] not in intent['unsupported'] or
                value['written'] is not None):
            common.conflict()
    elif phase in ('guest_cache_close', 'guest_cache_unlink'):
        common.output(record, 'guest_cache_write')
        if value != dict(file=created['file'],
                         **{('closed' if phase == 'guest_cache_close'
                             else 'removed'): True}):
            common.conflict()
    else:
        common.conflict()


def realize(xml, value, record):
    if not value['slots'] or 'guest_cache_write' not in record['phase_results']:
        return xml
    resolved = common.output(record, 'guest_cache_write')
    cache = 'none' if resolved['supported'] else 'writeback'
    root = etree.fromstring(xml.encode())
    nodes = [root] if root.tag == 'disk' else root.findall('./devices/disk')
    for slot in value['slots']:
        found = [node for node in nodes
                 if node.find('target').get('dev') == slot['target']]
        if not found:
            if root.tag == 'disk':
                continue
            common.conflict()
        if len(found) != 1:
            common.conflict()
        node = found[0]
        if common.digest(etree.tostring(node.find('source'),
                method='c14n').decode()) != slot['source_sha256']:
            common.conflict()
        driver = node.find('driver')
        if driver.get('cache') != 'none' or driver.get('io') != slot['io']:
            common.conflict()
        driver.set('cache', cache)
        if slot['io'] == 'native' and cache == 'writeback':
            driver.set('io', 'threads')
    return etree.tostring(root, encoding='unicode')
