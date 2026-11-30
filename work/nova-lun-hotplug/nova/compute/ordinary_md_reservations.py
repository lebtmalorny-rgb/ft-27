# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite MD resource exclusions derived from immutable plans and own receipts.

A projection is never a dispatch grant. All peers publish/check under the short
Service-first current-read barrier; local unknown confirmations also retain the
exact dispatch grant until owner-thread settlement.
"""
import copy
import re
import stat

from oslo_serialization import jsonutils

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md as md
from nova.compute import ordinary_md_restore as flow
from nova.compute import volume_secret_contract

MD_KINDS = ('lifecycle_start', 'lifecycle_reboot_hard')
KINDS = MD_KINDS + ('startup_startup', 'startup_resume', 'ordinary_nvme_legacy', 'ordinary_nvme_swap', 'ordinary_nvme_attach', 'volume_attach', 'volume_attach_legacy', 'volume_detach')


def plans(record):
    if record['kind'] not in MD_KINDS:
        return []
    values = record['action_receipts'].get('start', {}).get('volumes', [])
    if not isinstance(values, list) or len(values) > 4096:
        common.conflict()
    result = [value['md_plan'] for value in values if value.get('md_plan') is not None]
    if result and record['flow_version'] != 2:
        common.conflict()
    for value in result:
        flow.plan(record, value)
    if len({value['bdm_uuid'] for value in result}) != len(result):
        common.conflict()
    return result


def projection(record, value):
    flow.plan(record, value)
    setup, evidence = value['setup'], value['evidence']
    classified = setup['classified'] if setup is not None else None
    ordered = flow.steps(record, value)
    results, grants = {}, []
    for phase, intent in ordered:
        checker = None if 'request' in intent else flow._alias_result
        result = flow._confirmed(record, phase, intent, checker)
        if result is not None:
            results[phase.split(':')[0] + (':' + str(intent['index'])
                if intent.get('index') is not None else '')] = result
        state = record['phases'].get(phase)
        if state is not None and state['state'] in ('DISPATCHED', 'UNKNOWN'):
            grants.append(copy.deepcopy(state['grant']))
    if setup is not None:
        if classified is None:
            classified = results.get('ordinary_md_classify')
        targets = setup['targets']
    else:
        targets = [{key: item[key] for key in ('nqn', 'host_nqn', 'namespace', 'portals')}
                   for item in evidence['namespaces']]
    keys = md.resource_keys(value['binding']['connection_info'], value['alias']['name'],
                            targets, classified)
    if setup is not None:
        for item in setup.get('initial_namespaces', []):
            if item is not None:
                keys.add(('block', '%s:%s' % (item['block']['major'], item['block']['minor'])))
    if evidence is not None:
        keys.add(('array_uuid', evidence['array']['array_uuid']))
        for block in [evidence['block']] + [item['block'] for item in evidence['namespaces']]:
            keys.add(('block', '%s:%s' % (block['major'], block['minor'])))
    allocated = results.get('ordinary_md_allocate')
    if allocated is not None:
        block = allocated['prefix']['block']
        keys.add(('block', '%s:%s' % (block['major'], block['minor'])))
    directory = results.get('ordinary_md_directory')
    parent = (directory['observation']['directory'] if directory is not None else
              value['alias']['before']['directory'])
    parent_pending = parent is None
    return dict(version=1, operation_id=record['id'], host=record['admitted_host'],
        instance_uuid=record['instance_uuid'], bdm_uuid=value['bdm_uuid'],
        owner_generation=record['owner_generation'], plan_sha256=common.digest(value),
        keys=[list(key) for key in sorted(keys)], parent=copy.deepcopy(parent),
        parent_pending=parent_pending, context=copy.deepcopy(value['alias']['before']['context']),
        grants=grants)


def pending(record):
    if record['kind'] == 'volume_detach':
        from nova.compute import ordinary_detach_connector
        return ordinary_detach_connector.pending(record)
    if record['kind'] in ('volume_attach', 'volume_attach_legacy'):
        from nova.compute import ordinary_scoped_attach
        return ordinary_scoped_attach.pending(record)
    if record['kind'] == 'ordinary_nvme_attach':
        from nova.compute import ordinary_nvme_attach
        return ordinary_nvme_attach.pending(record)
    if record['kind'] == 'ordinary_nvme_swap':
        from nova.compute import ordinary_nvme_swap
        return ordinary_nvme_swap.pending(record)
    if record['kind'] == 'ordinary_nvme_legacy':
        from nova.compute import ordinary_nvme_legacy
        return ordinary_nvme_legacy.pending(record)
    if record['kind'] in ('startup_startup', 'startup_resume'):
        from nova.compute import ordinary_nvme_consumer
        return ordinary_nvme_consumer.pending(record)
    values = plans(record)
    if not values or volume_secret_contract.no_effect_cancelled(record):
        return []
    result = [projection(record, value) for value in values]
    if (record['status'] == 'succeeded' and record['closed_at'] is not None and
            all(state['state'] == 'CONFIRMED' for state in record['phases'].values())):
        completion = record['action_receipts'].get('ordinary_completion')
        if completion is not None:
            common.exact(completion, ('version', 'phases_sha256'))
            if (type(completion['version']) is not int or completion['version'] != 1 or
                    completion['phases_sha256'] != common.digest(record['phase_results'])):
                common.conflict()
            for value in values:
                phase, intent = flow.steps(record, value)[-1]
                if flow._confirmed(record, phase, intent, flow._alias_result) is None:
                    common.conflict()
            return []
    return result


def key_overlap(left, right):
    left, right = set(map(tuple, left)), set(map(tuple, right))
    return bool(left & right or ('all_host', '*') in left or ('all_host', '*') in right)


def overlap(left, right):
    """Different names still conflict with an uninitialized shared parent."""
    if (left.get('version') in (2, 3, 4, 5, 6) and ['md_parent', '/dev/md'] in left['keys'] or
            right.get('version') in (2, 3, 4, 5, 6) and ['md_parent', '/dev/md'] in right['keys']):
        return True
    if key_overlap(left['keys'], right['keys']):
        return True
    if left.get('version') in (2, 3, 4, 5, 6) or right.get('version') in (2, 3, 4, 5, 6):
        return False
    if left['parent_pending'] or right['parent_pending']:
        return True
    return left['context'] != right['context'] or left['parent'] != right['parent']


def validate(value):
    if value.get('version') == 7:
        from nova.compute import ordinary_detach_connector
        return ordinary_detach_connector.projection(value)
    if value.get('version') == 6:
        from nova.compute import ordinary_scoped_attach
        return ordinary_scoped_attach.projection(value)
    if value.get('version') == 5:
        from nova.compute import ordinary_nvme_attach
        return ordinary_nvme_attach.projection(value)
    if value.get('version') == 4:
        from nova.compute import ordinary_nvme_swap
        return ordinary_nvme_swap.projection(value)
    if value.get('version') == 3:
        from nova.compute import ordinary_nvme_legacy
        return ordinary_nvme_legacy.projection(value)
    from nova.compute import ordinary_md_alias
    legacy = value.get('version') == 2
    common.exact(value, ('version', 'operation_id', 'host', 'instance_uuid', 'bdm_uuid',
        'owner_generation', 'plan_sha256', 'keys', 'grants') +
        (('kind',) if legacy else ('parent', 'parent_pending', 'context')))
    if type(value['version']) is not int or value['version'] not in (1, 2) or legacy and value['kind'] != 'legacy_resume':
        common.conflict()
    for key in ('operation_id', 'instance_uuid', 'bdm_uuid'):
        common.uuid(value[key])
    common.identity(value['host'])
    if (type(value['owner_generation']) is not int or value['owner_generation'] < 0 or
            not isinstance(value['plan_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', value['plan_sha256'])):
        common.conflict()
    if not legacy:
        if type(value['parent_pending']) is not bool or value['parent_pending'] != (value['parent'] is None):
            common.conflict()
        if value['parent'] is not None:
            ordinary_md_alias._node(value['parent'], stat.S_IFDIR)
        common.exact(value['context'], ('boot_id', 'namespace'))
        common.uuid(value['context']['boot_id'])
        common.exact(value['context']['namespace'], ('dev', 'ino'))
        if any(type(number) is not int or not 0 < number < 2 ** 64
               for number in value['context']['namespace'].values()):
            common.conflict()
    validate_keys(value['keys'], legacy)
    if not isinstance(value['grants'], list) or len(value['grants']) > 1926:
        common.conflict()
    seen = set()
    for grant in value['grants']:
        common.exact(grant, ('id', 'token_id', 'phase', 'seal_hash', 'revision', 'owner_generation'))
        common.uuid(grant['id'])
        if (grant['id'] in seen or grant['token_id'] != value['operation_id'] or
                grant['owner_generation'] != value['owner_generation'] or
                type(grant['revision']) is not int or grant['revision'] < 1 or
                not isinstance(grant['seal_hash'], str) or not re.fullmatch('[0-9a-f]{64}', grant['seal_hash']) or
                not isinstance(grant['phase'], str) or not re.fullmatch(
                    (r'resume' if legacy else r'ordinary_md_(?:classify|allocate|metadata|member|start|directory|alias):' +
                    re.escape(value['bdm_uuid']) + r'(?::(?:0|[1-9][0-9]{0,3}))?'), grant['phase'])):
            common.conflict()
        seen.add(grant['id'])


def validate_keys(keys, potential_parent=False):
    if not isinstance(keys, list) or not 1 <= len(keys) <= 4 * 1920 + 8:
        common.conflict()
    for key in keys:
        if (not isinstance(key, list) or len(key) != 2 or
                any(not isinstance(part, str) for part in key) or not 1 <= len(key[1]) <= 2048):
            common.conflict()
        kind, text = key
        if kind == 'volume':
            common.uuid(text)
        elif kind == 'nqn':
            if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,255}', text): common.conflict()
        elif kind == 'all_host':
            if text != '*': common.conflict()
        elif kind == 'md_parent':
            if not potential_parent or text != '/dev/md': common.conflict()
        elif kind == 'array_uuid':
            if not re.fullmatch('[0-9a-f]{32}', text): common.conflict()
        elif kind == 'name':
            if not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', text): common.conflict()
        elif kind == 'alias':
            if not re.fullmatch(r'/dev/md/[A-Za-z0-9_.:-]{1,128}', text) or text.rsplit('/', 1)[1] in ('.', '..'):
                common.conflict()
        elif kind == 'block':
            if not re.fullmatch(r'(?:0|[1-9][0-9]{0,9}):(?:0|[1-9][0-9]{0,9})', text) or any(
                    int(number) >= 2 ** 32 for number in text.split(':')):
                common.conflict()
        elif kind == 'namespace':
            try:
                selected = jsonutils.loads(text)
            except (TypeError, ValueError):
                common.conflict()
            common.exact(selected, ('nqn', 'namespace'))
            common.identity(selected['nqn'])
            common.exact(selected['namespace'], ('field', 'value'))
            field, identifier = selected['namespace']['field'], selected['namespace']['value']
            if field == 'uuid': common.uuid(identifier)
            elif field == 'nguid':
                if not isinstance(identifier, str) or not re.fullmatch('[0-9a-fA-F]{32}', identifier): common.uuid(identifier)
            elif field == 'nsid':
                if not isinstance(identifier, str) or not re.fullmatch('[1-9][0-9]{0,9}', identifier) or int(identifier) >= 2 ** 32:
                    common.conflict()
            else: common.conflict()
            if common.canonical(selected) != text: common.conflict()
        else:
            common.conflict()
    if potential_parent and ['md_parent', '/dev/md'] not in keys:
        common.conflict()
    if keys != [list(key) for key in sorted(set(map(tuple, keys)))]:
        common.conflict()
