# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Public potential exclusion for one fixed explicit incoming attachment."""
import copy
import re

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_legacy as legacy
from nova.compute.ordinary_nvme_swap import PROTOCOLS

KIND = 'ordinary_nvme_attach'
PHASE = 'legacy_nvme_attach'
STAGED = 'ordinary_attach_bdm'


def validate_request(value):
    common.exact(value, ('version', 'action', 'source_cell_uuid', 'consumer', 'footprint', 'arguments'))
    if type(value['version']) is not int or value['version'] != 1 or value['action'] != 'attach':
        common.conflict()
    common.uuid(value['source_cell_uuid'])
    selected = value['consumer']
    common.exact(selected, ('instance_uuid', 'project_id', 'bdm_uuid', 'volume_id', 'attachment_id'))
    for key in ('instance_uuid', 'bdm_uuid', 'volume_id'):
        common.uuid(selected[key])
    common.identity(selected['project_id'])
    if selected['attachment_id'] is not None:
        common.uuid(selected['attachment_id'])
    footprint = value['footprint']
    common.exact(footprint, ('version', 'keys'))
    expected = sorted([['all_host', '*'], ['md_parent', '/dev/md'], ['volume', selected['volume_id']]])
    if type(footprint['version']) is not int or footprint['version'] != 1 or footprint['keys'] != expected:
        common.conflict()
    args = value['arguments']
    common.exact(args, ('mountpoint', 'disk_bus', 'device_type', 'tag', 'origin'))
    if (args['origin'] != 'attach' or not isinstance(args['mountpoint'], str) or
            not re.fullmatch(r'/dev/[A-Za-z0-9_.-]{1,128}', args['mountpoint']) or
            args['mountpoint'].rsplit('/', 1)[1] in ('.', '..') or
            args['disk_bus'] is not None and (not isinstance(args['disk_bus'], str) or
                not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', args['disk_bus'])) or
            args['device_type'] not in (None, 'disk', 'cdrom') or
            args['tag'] is not None and (not isinstance(args['tag'], str) or len(args['tag']) > 255)):
        common.conflict()


def validate(record):
    request = record['request']; validate_request(request)
    selected = request['consumer']
    if (record['kind'] != KIND or type(record['flow_version']) is not int or record['flow_version'] != 1 or
            record['request_hash'] != common.digest(request) or type(record['owner_generation']) is not int or record['owner_generation'] != 1 or
            record['instance_uuid'] != selected['instance_uuid'] or record['project_id'] != selected['project_id']):
        common.conflict()
    correlation = record['action_receipts'].get(KIND)
    common.exact(correlation, ('version', 'kind', 'bdm_uuid', 'volume_id', 'attachment_id'))
    if (type(correlation['version']) is not int or correlation['version'] != 1 or
            correlation['kind'] != 'incoming_bdm' or any(correlation[key] != selected[key]
                for key in ('bdm_uuid', 'volume_id', 'attachment_id'))):
        common.conflict()
    return correlation


def intent(record):
    return dict(version=1, action='attach', request=copy.deepcopy(record['request']),
                correlation=copy.deepcopy(validate(record)))


def staged(record):
    if STAGED not in record['action_receipts']:
        return None
    value = record['action_receipts'][STAGED]
    common.exact(value, ('version', 'grant', 'bdm_uuid', 'volume_id', 'attachment_id',
                         'mountpoint', 'volume_size', 'revision'))
    selected = record['request']['consumer']
    grant = record['phases'][PHASE]['grant']
    if (type(value['version']) is not int or value['version'] != 1 or value['grant'] != grant or
            any(value[key] != selected[key] for key in ('bdm_uuid', 'volume_id', 'attachment_id')) or
            value['mountpoint'] != record['request']['arguments']['mountpoint'] or
            type(value['revision']) is not int or not grant['revision'] < value['revision'] <= record['revision'] or
            value['volume_size'] is not None and (type(value['volume_size']) is not int or
                not 0 <= value['volume_size'] < 2 ** 34)):
        common.conflict()
    return value


def validate_output(record, output):
    common.exact(output, ('version', 'completed', 'disposition', 'protocol'))
    if (type(output['version']) is not int or output['version'] != 1 or
            output['completed'] is not True or output['protocol'] not in PROTOCOLS):
        common.conflict()
    saved = staged(record)
    if output['disposition'] == 'not_nvme':
        if output['protocol'] == 'nvmeof' or saved is not None:
            common.conflict()
    elif output['disposition'] == 'attached':
        if output['protocol'] != 'nvmeof' or saved is None:
            common.conflict()
    else:
        common.conflict()


def state(record):
    envelope = intent(record)
    if set(record['phases']) != {PHASE}:
        common.conflict()
    value = record['phases'][PHASE]
    common.exact(value, ('state', 'intent', 'hash', 'grant'))
    if (value['state'] not in ('DISPATCHED', 'UNKNOWN', 'CONFIRMED') or
            value['intent'] != envelope or value['hash'] != common.digest(envelope)):
        common.conflict()
    grant = value['grant']
    legacy.validate_grant(record, grant, PHASE, value['hash'])
    staged(record)
    if value['state'] == 'CONFIRMED':
        validate_output(record, common.output(record, PHASE))
        receipt = record['phase_results'][PHASE]
        if (receipt['grant'] != grant or receipt['dispatch_revision'] != grant['revision'] or
                receipt['owner_generation'] != grant['owner_generation']):
            common.conflict()
    return value['state'], grant


def pending(record):
    status, grant = state(record)
    if status == 'CONFIRMED':
        return []
    value = dict(version=5, kind=KIND, operation_id=record['id'], host=record['admitted_host'],
        instance_uuid=record['instance_uuid'], slot='attach', owner_generation=record['owner_generation'],
        plan_sha256=common.digest(intent(record)), keys=copy.deepcopy(record['request']['footprint']['keys']),
        grants=[copy.deepcopy(grant)])
    projection(value)
    return [value]


def projection(value):
    from nova.compute import ordinary_md_reservations
    common.exact(value, ('version', 'kind', 'operation_id', 'host', 'instance_uuid', 'slot',
                        'owner_generation', 'plan_sha256', 'keys', 'grants'))
    if (type(value['version']) is not int or value['version'] != 5 or value['kind'] != KIND or
            value['slot'] != 'attach' or type(value['owner_generation']) is not int or value['owner_generation'] != 1 or
            not isinstance(value['plan_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', value['plan_sha256']) or
            not isinstance(value['grants'], list) or len(value['grants']) != 1):
        common.conflict()
    common.uuid(value['operation_id']); common.uuid(value['instance_uuid']); common.identity(value['host'])
    ordinary_md_reservations.validate_keys(value['keys'], True)
    keys = set(map(tuple, value['keys']))
    if (len(keys) != 3 or not {('all_host', '*'), ('md_parent', '/dev/md')} <= keys or
            len([key for key in keys if key[0] == 'volume']) != 1):
        common.conflict()
    grant = value['grants'][0]
    legacy.validate_grant(dict(id=value['operation_id'], owner_generation=value['owner_generation'],
        revision=grant.get('revision', 0)), grant, PHASE, value['plan_sha256'])
