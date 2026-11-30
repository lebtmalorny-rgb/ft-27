# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Public exclusion for the fixed ordinary manager swap lifetime.

The footprint precedes protocol discovery. It is not device identity, a public
storage execution grant, or permission to replay the existing swap operation.
"""
import copy
import re

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_legacy as legacy

KIND = 'ordinary_nvme_swap'
PHASE = 'legacy_nvme_swap'
# Actual registered Libvirt volume driver keys. Recognition permits only the
# non-NVMe continuation classification, not new support in an owned adapter.
PROTOCOLS = ('iscsi', 'iser', 'local', 'fake', 'rbd', 'nfs', 'smbfs',
             'fibre_channel', 'gpfs', 'quobyte', 'scaleio', 'vzstorage',
             'storpool', 'nvmeof', 'lightos', 'sbd', 'vsbd')


def validate_request(value):
    from nova.compute import ordinary_md_reservations
    common.exact(value, ('version', 'action', 'source_cell_uuid', 'consumer', 'footprint', 'arguments'))
    if type(value['version']) is not int or value['version'] != 1 or value['action'] != 'swap':
        common.conflict()
    common.uuid(value['source_cell_uuid'])
    selected = value['consumer']
    common.exact(selected, ('instance_uuid', 'project_id', 'old_volume_id', 'new_volume_id', 'bdm_uuid'))
    for key in ('instance_uuid', 'old_volume_id', 'new_volume_id', 'bdm_uuid'):
        common.uuid(selected[key])
    common.identity(selected['project_id'])
    if selected['old_volume_id'] == selected['new_volume_id']:
        common.conflict()
    footprint = value['footprint']
    common.exact(footprint, ('version', 'keys'))
    if type(footprint['version']) is not int or footprint['version'] != 1:
        common.conflict()
    ordinary_md_reservations.validate_keys(footprint['keys'], True)
    required = {('all_host', '*'), ('md_parent', '/dev/md'),
                ('volume', selected['old_volume_id']), ('volume', selected['new_volume_id'])}
    if not required <= set(map(tuple, footprint['keys'])):
        common.conflict()
    args = value['arguments']
    common.exact(args, ('mountpoint', 'new_attachment_id', 'resize_to', 'is_cinder_migration'))
    if (not isinstance(args['mountpoint'], str) or not re.fullmatch(r'/dev/[A-Za-z0-9_.-]{1,128}', args['mountpoint']) or
            args['mountpoint'].rsplit('/', 1)[1] in ('.', '..') or
            type(args['resize_to']) is not int or not 0 <= args['resize_to'] < 2 ** 34 or
            type(args['is_cinder_migration']) is not bool):
        common.conflict()
    if args['new_attachment_id'] is not None:
        common.uuid(args['new_attachment_id'])


def validate(record):
    request = record['request']
    validate_request(request)
    selected = request['consumer']
    if (record['kind'] != KIND or type(record['flow_version']) is not int or record['flow_version'] != 1 or
            record['request_hash'] != common.digest(request) or selected['instance_uuid'] != record['instance_uuid'] or
            selected['project_id'] != record['project_id'] or record['owner_role'] != 'compute' or
            record['owner_host'] != record['admitted_host'] or type(record['owner_generation']) is not int or
            record['owner_generation'] != 1 or type(record['admission_generation']) is not int or
            record['admission_generation'] < 1):
        common.conflict()
    common.uuid(record['id']); common.uuid(record['owner_id']); common.identity(record['admitted_host'])
    correlation = record['action_receipts']['ordinary_nvme_swap']
    metadata = correlation.get('version') == 2
    common.exact(correlation, ('version', 'kind', 'bdm_uuid', 'old_volume_id', 'old_attachment_id', 'old_protocol') +
                 (('metadata_refresh',) if metadata else ()))
    if (type(correlation['version']) is not int or correlation['version'] not in (1, 2) or
            correlation['kind'] != 'swap_call' or correlation['bdm_uuid'] != selected['bdm_uuid'] or
            correlation['old_volume_id'] != selected['old_volume_id'] or
            correlation['old_protocol'] is not None and correlation['old_protocol'] not in PROTOCOLS):
        common.conflict()
    if correlation['old_attachment_id'] is not None:
        common.uuid(correlation['old_attachment_id'])
    if metadata:
        from nova.compute import ordinary_swap_metadata
        ordinary_swap_metadata.validate(correlation['metadata_refresh'], selected['old_volume_id'])
    return correlation


def intent(record):
    correlation = validate(record)
    return dict(version=1, action='swap', request=copy.deepcopy(record['request']),
                correlation=copy.deepcopy(correlation))


def frontend(value):
    common.exact(value, ('version', 'instance_uuid', 'bdm_uuid', 'volume_id',
                         'attachment_id', 'target', 'serial'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    for key in ('instance_uuid', 'bdm_uuid', 'volume_id'):
        common.uuid(value[key])
    if value['attachment_id'] is not None:
        common.uuid(value['attachment_id'])
    if (not isinstance(value['target'], str) or
            not re.fullmatch(r'/dev/[A-Za-z0-9_.-]{1,128}', value['target']) or
            value['target'].rsplit('/', 1)[1] in ('.', '..')):
        common.conflict()
    serial = value['serial']
    if serial is not None and (not isinstance(serial, str) or not serial or
            not serial.isprintable() or len(serial.encode()) > 1024):
        common.conflict()


def frontend_reference(value):
    common.exact(value, ('operation_id', 'grant', 'frontend'))
    common.uuid(value['operation_id']); frontend(value['frontend'])
    grant = value['grant']
    common.exact(grant, ('id', 'token_id', 'phase', 'seal_hash', 'revision', 'owner_generation'))
    if not isinstance(grant['seal_hash'], str) or not re.fullmatch('[0-9a-f]{64}', grant['seal_hash']):
        common.conflict()
    legacy.validate_grant(dict(id=value['operation_id'], owner_generation=1,
        revision=grant['revision']), grant, PHASE, grant['seal_hash'])


def matches_frontend(value, binding):
    frontend(value)
    return all(value[key] == binding[other] for key, other in (
        ('instance_uuid', 'instance_uuid'), ('bdm_uuid', 'uuid'),
        ('volume_id', 'volume_id'), ('attachment_id', 'attachment_id'),
        ('target', 'device_name')))


def frontend_disk(reference, binding, xml):
    """Exact source/target frontend relation; physical authority is separate."""
    from lxml import etree
    frontend_reference(reference)
    value = reference['frontend']
    if not matches_frontend(value, binding) or xml is None:
        common.conflict()
    root = etree.fromstring(xml.encode())
    disks = root.findall('./devices/disk') if root.tag == 'domain' else [root]
    selected = [disk for disk in disks if disk.tag == 'disk' and
        disk.find('target') is not None and disk.find('target').get('dev') == value['target'][5:]]
    if (len(selected) != 1 or len(selected[0].findall('serial')) > 1 or
            selected[0].findtext('serial') != value['serial']):
        common.conflict()
    if value['serial'] is not None and [disk for disk in disks
            if disk.findtext('serial') == value['serial']] != selected:
        common.conflict()
    return selected[0]


def validate_output(record, output):
    v2 = isinstance(output, dict) and output.get('version') == 2
    v3 = isinstance(output, dict) and output.get('version') in (3, 4)
    v4 = isinstance(output, dict) and output.get('version') == 4
    common.exact(output, ('version', 'completed', 'disposition', 'old_protocol', 'new_protocol', 'save_volume_id') +
                 (('nfs', 'frontend') if v3 else ('nfs',) if v2 else ()) +
                 (('metadata_refresh',) if v4 else ()))
    if (type(output['version']) is not int or output['version'] not in (1, 2, 3, 4) or output['completed'] is not True or
            output['old_protocol'] not in PROTOCOLS or output['new_protocol'] not in PROTOCOLS or
            output['old_protocol'] != validate(record)['old_protocol']):
        common.conflict()
    candidate = validate(record).get('metadata_refresh')
    if (v4 and candidate is None or output['disposition'] == 'swapped' and
            candidate is not None and not v4):
        common.conflict()
    if v4:
        refresh = output['metadata_refresh']
        common.exact(refresh, ('version', 'before_hash', 'after_hash'))
        if (type(refresh['version']) is not int or refresh['version'] != 1 or
                refresh['before_hash'] != candidate['entry_hash'] or
                not isinstance(refresh['after_hash'], str) or
                not re.fullmatch('[0-9a-f]{64}', refresh['after_hash']) or
                record['request']['arguments']['is_cinder_migration'] and
                refresh['after_hash'] != refresh['before_hash']):
            common.conflict()
    protocols = (output['old_protocol'], output['new_protocol'])
    if output['disposition'] == 'not_nvme':
        if 'nvmeof' in protocols or output['save_volume_id'] is not None:
            common.conflict()
    elif output['disposition'] == 'swapped':
        selected = record['request']['consumer']
        expected = selected['old_volume_id'] if record['request']['arguments']['is_cinder_migration'] else selected['new_volume_id']
        if 'nvmeof' not in protocols or output['save_volume_id'] != expected:
            common.conflict()
    else:
        common.conflict()
    if v2 or v3 and output['nfs'] is not None:
        from nova.compute import ordinary_nfs_swap
        ordinary_nfs_swap.output(record, output)
    if v3:
        value = output['frontend']; frontend(value)
        selected, args = record['request']['consumer'], record['request']['arguments']
        attachment = args['new_attachment_id'] or validate(record)['old_attachment_id']
        if (output['disposition'] != 'swapped' or
                value['instance_uuid'] != record['instance_uuid'] or
                value['bdm_uuid'] != selected['bdm_uuid'] or
                value['volume_id'] != output['save_volume_id'] or
                value['attachment_id'] != attachment or value['target'] != args['mountpoint'] or
                ('nfs' in protocols) != (output['nfs'] is not None)):
            common.conflict()
        if output['nfs'] is not None and any(slot is not None and
                slot['reference']['serial'] != value['serial'] for slot in
                (output['nfs']['old'], output['nfs']['new'])):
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
    value = dict(version=4, kind=KIND, operation_id=record['id'], host=record['admitted_host'],
        instance_uuid=record['instance_uuid'], slot='swap', owner_generation=record['owner_generation'],
        plan_sha256=common.digest(intent(record)), keys=copy.deepcopy(record['request']['footprint']['keys']),
        grants=[copy.deepcopy(grant)])
    projection(value)
    return [value]


def projection(value):
    from nova.compute import ordinary_md_reservations
    common.exact(value, ('version', 'kind', 'operation_id', 'host', 'instance_uuid', 'slot',
                        'owner_generation', 'plan_sha256', 'keys', 'grants'))
    if (type(value['version']) is not int or value['version'] != 4 or value['kind'] != KIND or
            value['slot'] != 'swap' or type(value['owner_generation']) is not int or value['owner_generation'] != 1 or
            not isinstance(value['plan_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', value['plan_sha256']) or
            not isinstance(value['grants'], list) or len(value['grants']) != 1):
        common.conflict()
    common.uuid(value['operation_id']); common.uuid(value['instance_uuid']); common.identity(value['host'])
    ordinary_md_reservations.validate_keys(value['keys'], True)
    if not {('all_host', '*'), ('md_parent', '/dev/md')} <= set(map(tuple, value['keys'])):
        common.conflict()
    grant = value['grants'][0]
    legacy.validate_grant(dict(id=value['operation_id'], owner_generation=value['owner_generation'],
        revision=grant.get('revision', 0)), grant, PHASE, value['plan_sha256'])
