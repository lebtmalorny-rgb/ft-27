# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Conservative public keys for actual ordinary NVMe writer consumers.

No connector construction, filesystem lookup or metadata discovery belongs here.
These keys exclude work; they never authorize a write or prove array identity.
"""
import re
import uuid

from nova.compute import device_mutation_contract as common

MAX_TARGETS = 1920


def _path(result, value):
    if not isinstance(value, str):
        result.add(('all_host', '*'))
    elif re.fullmatch(r'/dev/md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', value):
        result.add(('name', value[5:]))
    elif re.fullmatch(r'/dev/md/[A-Za-z0-9_.:-]{1,128}', value) and value.rsplit('/', 1)[1] not in ('.', '..'):
        result.add(('alias', value))
    elif not re.fullmatch(r'/dev/nvme[0-9]+(?:c[0-9]+)?n[1-9][0-9]*', value):
        result.add(('all_host', '*'))


def _target(result, data, legacy=False):
    if not isinstance(data, dict):
        result.add(('all_host', '*'))
        return
    nqn = data.get('target_nqn', data.get('nqn'))
    if not isinstance(nqn, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,255}', nqn):
        result.add(('all_host', '*'))
        return
    # A LIVE controller rescan can affect all its namespaces.
    result.add(('nqn', nqn))
    try:
        if not legacy and data.get('vol_uuid'):
            namespace = dict(field='uuid', value=str(uuid.UUID(data['vol_uuid'])))
        elif data.get('volume_nguid'):
            namespace = dict(field='nguid', value=str(uuid.UUID(data['volume_nguid'])))
        elif data.get('ns_id'):
            identifier = data['ns_id']
            if isinstance(identifier, bool) or not re.fullmatch(r'[1-9][0-9]{0,9}', str(identifier)) or int(identifier) >= 2 ** 32:
                return
            namespace = dict(field='nsid', value=str(identifier))
        else:
            return
    except (ValueError, TypeError, AttributeError):
        return  # Known NQN is still a conservative controller-wide exclusion.
    result.add(('namespace', common.canonical(dict(nqn=nqn, namespace=namespace))))


def keys(binding, device_info=None):
    common.uuid(binding['uuid'])
    common.uuid(binding['volume_id'])
    return resource_keys(binding['connection_info'], binding['volume_id'], device_info)


def resource_keys(ci, volume_id, device_info=None):
    if volume_id is not None:
        common.uuid(volume_id)
    result = {('volume', volume_id)} if volume_id is not None else {('all_host', '*')}
    if not isinstance(ci, dict) or not isinstance(ci.get('driver_volume_type'), str) or not ci['driver_volume_type']:
        return result | {('all_host', '*')}
    if ci['driver_volume_type'] != 'nvmeof':
        common.conflict()
    data = ci.get('data')
    if not isinstance(data, dict):
        return result | {('all_host', '*')}
    replicas = data.get('volume_replicas')
    if replicas is not None:
        if not isinstance(replicas, list) or not 1 <= len(replicas) <= MAX_TARGETS:
            result.add(('all_host', '*'))
        else:
            for replica in replicas:
                _target(result, replica)
        if 'alias' in data:
            _path(result, '/dev/md/' + data['alias'] if isinstance(data['alias'], str) else None)
    else:
        _target(result, data, legacy='target_nqn' not in data)
    if 'device_path' in data:
        _path(result, data['device_path'])
    if device_info is not None:
        if not isinstance(device_info, dict):
            result.add(('all_host', '*'))
        elif 'path' in device_info:
            _path(result, device_info['path'])
    return result


def selected(record):
    request = record['request']
    if (record['kind'] not in ('startup_startup', 'startup_resume') or
            request['action'] not in ('startup', 'resume') or request['topology'] is not None):
        return []
    bindings = request['bindings']
    if not isinstance(bindings, list) or len(bindings) > 4096:
        common.conflict()
    values = []
    for binding in bindings:
        ci = binding['connection_info']
        protocol = ci.get('driver_volume_type') if isinstance(ci, dict) else None
        if protocol == 'nvmeof' or not isinstance(protocol, str) or not protocol:
            values.append(binding)
    if len({binding['uuid'] for binding in values}) != len(values):
        common.conflict()
    for binding in values:
        keys(binding)
    return sorted(values, key=lambda binding: binding['uuid'])


def template(record):
    return dict(version=1, bindings=selected(record))


def prepared(record):
    receipts = record['action_receipts']
    value = receipts.get('md_consumers')
    if value is None:
        return None
    common.exact(value, ('version', 'bindings'))
    if type(value['version']) is not int or value != template(record):
        common.conflict()
    cell = receipts.get('md_cell')
    common.uuid(cell)
    if any(other is not None and other != cell for other in
           (record['request'].get('source_cell_uuid'), receipts.get('share_cell'))):
        common.conflict()
    return value


def resume_state(record):
    state = record['phases'].get('resume')
    if state is None:
        return None, None
    envelope = dict(action=record['request']['action'], phase='resume', arguments={},
                    binding=record['request']['binding'])
    if (state['state'] not in ('DISPATCHED', 'UNKNOWN', 'CONFIRMED') or
            state['intent'] != envelope or state['hash'] != common.digest(envelope)):
        common.conflict()
    grant = state['grant']
    common.exact(grant, ('id', 'token_id', 'phase', 'seal_hash', 'revision', 'owner_generation'))
    common.uuid(grant['id'])
    if (grant['token_id'] != record['id'] or grant['phase'] != 'resume' or
            grant['seal_hash'] != state['hash'] or grant['owner_generation'] != record['owner_generation'] or
            type(grant['revision']) is not int or not 1 <= grant['revision'] <= record['revision']):
        common.conflict()
    if state['state'] == 'CONFIRMED':
        output = common.output(record, 'resume')
        receipt = record['phase_results']['resume']
        common.exact(output, ('completed',))
        if (output['completed'] is not True or receipt['grant'] != grant or
                receipt['dispatch_revision'] != grant['revision'] or
                receipt['owner_generation'] != grant['owner_generation']):
            common.conflict()
    return state['state'], grant


def pending(record):
    import copy
    from nova.compute import volume_secret_contract
    values = selected(record)
    plan = prepared(record)
    if not values:
        return []
    state, grant = resume_state(record)
    if state == 'CONFIRMED':
        return []
    if state is None and (plan is None or volume_secret_contract.no_effect_cancelled(record)):
        return []
    result = []
    for binding in values:
        # The accepted legacy boundary may create /dev/md even for a different
        # alias/NQN. This is potential-effect exclusion, never parent identity.
        resources = keys(binding) | {('md_parent', '/dev/md')}
        result.append(dict(version=2, kind='legacy_resume', operation_id=record['id'],
            host=record['admitted_host'], instance_uuid=record['instance_uuid'],
            bdm_uuid=binding['uuid'], owner_generation=record['owner_generation'],
            plan_sha256=common.digest(dict(binding=binding, plan=plan)),
            keys=[list(key) for key in sorted(resources)],
            grants=[] if grant is None else [copy.deepcopy(grant)]))
    return result
