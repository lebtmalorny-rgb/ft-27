# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Exclusion for fixed legacy calls; never source identity or execution API."""
import copy
import re

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_consumer as consumer

KIND = 'ordinary_nvme_legacy'
ACTIONS = ('connect', 'disconnect', 'extend')


def volume_id(ci):
    data = ci.get('data') if isinstance(ci, dict) else None
    volume = data.get('volume_id') if isinstance(data, dict) else None
    volume = volume or (ci.get('serial') if isinstance(ci, dict) else None)
    try:
        common.uuid(volume)
    except Exception:
        volume = None
    return volume


def request(action, instance_uuid, project_id, cell_uuid, ci, arguments):
    volume = volume_id(ci)
    value = dict(version=1, action=action, source_cell_uuid=cell_uuid,
        consumer=dict(instance_uuid=instance_uuid, project_id=project_id, volume_id=volume),
        footprint=dict(version=1, keys=[list(key) for key in sorted(
            consumer.resource_keys(ci, volume) | {('md_parent', '/dev/md')})]),
        arguments=copy.deepcopy(arguments))
    validate_request(value)
    return value


def validate_request(value):
    from nova.compute import ordinary_md_reservations
    common.exact(value, ('version', 'action', 'source_cell_uuid', 'consumer', 'footprint', 'arguments'))
    if type(value['version']) is not int or value['version'] != 1 or value['action'] not in ACTIONS:
        common.conflict()
    common.uuid(value['source_cell_uuid'])
    common.exact(value['consumer'], ('instance_uuid', 'project_id', 'volume_id'))
    common.uuid(value['consumer']['instance_uuid']); common.identity(value['consumer']['project_id'])
    volume = value['consumer']['volume_id']
    if volume is not None: common.uuid(volume)
    common.exact(value['footprint'], ('version', 'keys'))
    if type(value['footprint']['version']) is not int or value['footprint']['version'] != 1:
        common.conflict()
    keys = value['footprint']['keys']
    ordinary_md_reservations.validate_keys(keys, True)
    if volume is None and ['all_host', '*'] not in keys or volume is not None and ['volume', volume] not in keys:
        common.conflict()
    arguments = value['arguments']
    fields = {'connect': (), 'disconnect': ('force', 'destroy_secrets'), 'extend': ('requested_bytes',)}
    if value['action'] == 'connect' and isinstance(arguments, dict) and 'initialization' in arguments:
        common.exact(arguments, ('initialization',))
        initial = arguments['initialization']
        common.exact(initial, ('version', 'origin', 'volume_id'))
        if (type(initial['version']) is not int or initial['version'] != 1 or
                initial['origin'] not in ('initial_build', 'attach') or
                volume is None or initial['volume_id'] != volume):
            common.conflict()
    elif value['action'] == 'extend' and isinstance(arguments, dict) and 'frontend' in arguments:
        from nova.compute import ordinary_nvme_swap
        common.exact(arguments, ('requested_bytes', 'frontend'))
        ordinary_nvme_swap.frontend_reference(arguments['frontend'])
        front = arguments['frontend']['frontend']
        if front['instance_uuid'] != value['consumer']['instance_uuid'] or front['volume_id'] != volume:
            common.conflict()
    else:
        common.exact(arguments, fields[value['action']])
    if value['action'] == 'disconnect' and any(type(v) is not bool for v in arguments.values()):
        common.conflict()
    if value['action'] == 'extend' and (type(arguments['requested_bytes']) is not int or not 0 < arguments['requested_bytes'] < 2 ** 64):
        common.conflict()


def validate(record):
    value = record['request']
    validate_request(value)
    if (record['kind'] != KIND or type(record['flow_version']) is not int or record['flow_version'] != 1 or
            record['request_hash'] != common.digest(value) or
            value['consumer']['instance_uuid'] != record['instance_uuid'] or
            value['consumer']['project_id'] != record['project_id']):
        common.conflict()
    common.uuid(record['id']); common.identity(record['admitted_host']); common.uuid(record['owner_id'])
    if record['owner_role'] != 'compute' or record['owner_host'] != record['admitted_host'] or type(record['owner_generation']) is not int or record['owner_generation'] != 1:
        common.conflict()
    correlation = record['action_receipts']['legacy_nvme']
    common.exact(correlation, ('version', 'kind', 'instance_state', 'current_host', 'bdm_uuid', 'attachment_id', 'mode'))
    if (type(correlation['version']) is not int or correlation['version'] != 1 or correlation['kind'] != 'legacy_call' or
            correlation['instance_state'] not in ('current', 'deleted', 'absent') or
            correlation['mode'] not in ('current_public_match', 'call_only') or
            type(record['admission_generation']) is not int or record['admission_generation'] < 0):
        common.conflict()
    for key in ('bdm_uuid', 'attachment_id'):
        if correlation[key] is not None: common.uuid(correlation[key])
    if correlation['current_host'] is not None: common.identity(correlation['current_host'])
    if correlation['instance_state'] == 'current' and record['admission_generation'] < 1:
        common.conflict()
    if correlation['instance_state'] != 'current' and (record['admission_generation'] != 0 or correlation['mode'] != 'call_only'):
        common.conflict()
    if correlation['instance_state'] == 'absent' and any(correlation[k] is not None for k in ('current_host', 'bdm_uuid', 'attachment_id')):
        common.conflict()
    if correlation['mode'] == 'current_public_match' and (correlation['current_host'] != record['admitted_host'] or correlation['bdm_uuid'] is None):
        common.conflict()
    return correlation


def intent(record):
    correlation = validate(record)
    return dict(version=1, action=record['request']['action'], request=copy.deepcopy(record['request']),
                correlation=copy.deepcopy(correlation))


def state(record):
    envelope = intent(record)
    phase = 'legacy_nvme_' + record['request']['action']
    if set(record['phases']) != {phase}:
        common.conflict()
    value = record['phases'][phase]
    common.exact(value, ('state', 'intent', 'hash', 'grant'))
    if value['state'] not in ('DISPATCHED', 'UNKNOWN', 'CONFIRMED') or value['intent'] != envelope or value['hash'] != common.digest(envelope):
        common.conflict()
    grant = value['grant']
    validate_grant(record, grant, phase, value['hash'])
    if value['state'] == 'CONFIRMED':
        output = common.output(record, phase)
        common.exact(output, ('version', 'completed', 'action'))
        if type(output['version']) is not int or output['completed'] is not True or output != dict(version=1, completed=True, action=record['request']['action']):
            common.conflict()
        result = record['phase_results'][phase]
        if result['grant'] != grant or result['dispatch_revision'] != grant['revision'] or result['owner_generation'] != grant['owner_generation']:
            common.conflict()
    return value['state'], grant


def validate_grant(record, grant, phase, seal):
    common.exact(grant, ('id', 'token_id', 'phase', 'seal_hash', 'revision', 'owner_generation'))
    common.uuid(grant['id'])
    if (grant['token_id'] != record['id'] or grant['phase'] != phase or grant['seal_hash'] != seal or
            type(grant['owner_generation']) is not int or grant['owner_generation'] != record['owner_generation'] or
            type(grant['revision']) is not int or not 1 <= grant['revision'] <= record['revision']):
        common.conflict()


def pending(record):
    correlation = validate(record)
    status, grant = state(record)
    if status == 'CONFIRMED': return []
    keys = set(map(tuple, record['request']['footprint']['keys']))
    if correlation['mode'] == 'call_only': keys.add(('all_host', '*'))
    result = dict(version=3, kind=KIND, operation_id=record['id'], host=record['admitted_host'],
        instance_uuid=record['instance_uuid'], slot='consumer', owner_generation=record['owner_generation'],
        plan_sha256=common.digest(intent(record)), keys=[list(key) for key in sorted(keys)], grants=[copy.deepcopy(grant)])
    projection(result)
    return [result]


def projection(value):
    from nova.compute import ordinary_md_reservations
    common.exact(value, ('version', 'kind', 'operation_id', 'host', 'instance_uuid', 'slot',
                         'owner_generation', 'plan_sha256', 'keys', 'grants'))
    if type(value['version']) is not int or value['version'] != 3 or value['kind'] != KIND or value['slot'] != 'consumer':
        common.conflict()
    common.uuid(value['operation_id']); common.uuid(value['instance_uuid']); common.identity(value['host'])
    if (type(value['owner_generation']) is not int or value['owner_generation'] != 1 or
            not isinstance(value['plan_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', value['plan_sha256']) or
            not isinstance(value['grants'], list) or len(value['grants']) != 1):
        common.conflict()
    ordinary_md_reservations.validate_keys(value['keys'], True)
    grant = value['grants'][0]
    if grant.get('phase') not in ['legacy_nvme_' + a for a in ACTIONS]: common.conflict()
    validate_grant(dict(id=value['operation_id'], owner_generation=value['owner_generation'], revision=grant.get('revision', 0)),
                   grant, grant['phase'], value['plan_sha256'])
