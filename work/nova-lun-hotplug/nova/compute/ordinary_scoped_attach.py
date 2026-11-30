# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Potential use and discovery evidence under the original typed attach grant.

Neither a projection nor a CI hash is native authority. The fixed publisher and
live original NativeControl owner establish those separate relations.
"""
import copy
import re

from oslo_versionedobjects import fields

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_legacy as legacy

KINDS = ('volume_attach', 'volume_attach_legacy')
MARKER = 'ordinary_incoming'
CHECKPOINT = 'connector_selected'
PROTOCOLS = ('nvmeof', 'iscsi', 'fibre_channel', 'nfs')


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        common.conflict()


def marker(value):
    common.exact(value, ('version', 'source_cell_uuid', 'binding_sha256'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    common.uuid(value['source_cell_uuid'])
    _hash(value['binding_sha256'])


def marked(record):
    if record['kind'] not in KINDS:
        return False
    state = record['phases'].get(common.attach_phase(record))
    present = state is not None and MARKER in state['intent']['arguments']
    if (not present and state is not None and
            CHECKPOINT in state.get('local_receipts', {})):
        # This checkpoint exists only in the marked contract. Losing its
        # marker cannot turn a pending producer into an old unmarked record.
        common.conflict()
    return present


def state(record):
    if not marked(record):
        common.conflict()
    phase = common.attach_phase(record)
    if not common.verified_attach(record, phase):
        common.conflict()
    value = record['phases'][phase]
    common.exact(value, ('state', 'intent', 'hash', 'grant') +
                 (('local_receipts',) if 'local_receipts' in value else ()))
    envelope = value['intent']
    common.exact(envelope, ('version', 'kind', 'token_id', 'request_hash',
        'phase', 'topology_revision', 'predecessors', 'arguments'))
    if (type(envelope['version']) is not int or envelope['version'] != 1 or
            envelope['kind'] != record['kind'] or envelope['token_id'] != record['id'] or
            envelope['request_hash'] != record['request_hash'] or
            record['request_hash'] != common.digest(record['request']) or
            envelope['phase'] != phase or
            value['hash'] != common.digest(envelope) or
            value['state'] not in ('NOT_SENT', 'DISPATCHED', 'UNKNOWN', 'CONFIRMED')):
        common.conflict()
    common.validate_intent(record, phase, envelope['arguments'])
    baseline = envelope['arguments']['baseline']
    revision = envelope['topology_revision']
    if (baseline['topology_revision'] != revision or
            type(baseline['topology_revision']) is not type(revision)):
        common.conflict()
    if revision is None:
        if baseline['topology_hash'] is not None:
            common.conflict()
    else:
        if type(revision) is not int or revision < 1:
            common.conflict()
        _hash(baseline['topology_hash'])
    marker(envelope['arguments'][MARKER])
    predecessors = common.phase(record['kind'], phase)[2]
    if envelope['predecessors'] != {name: record['phase_results'][name]['output_hash']
                                   for name in predecessors}:
        common.conflict()
    grant = value['grant']
    if value['state'] == 'NOT_SENT':
        if grant is not None or value.get('local_receipts'):
            common.conflict()
    else:
        legacy.validate_grant(record, grant, phase, value['hash'])
        history = _history(record, value)
        tail = common.local_chain(history, grant)
        if value['state'] == 'CONFIRMED':
            receipt = record['phase_results'].get(phase)
            common.exact(receipt, ('phase', 'seal_hash', 'grant', 'dispatch_revision',
                'owner_generation', 'output_hash', 'output', 'local_receipt_hash'))
            if (tail is None or tail['checkpoint'] != 'bdm_connected' or
                    receipt['phase'] != phase or receipt['grant'] != grant or
                    receipt['dispatch_revision'] != grant['revision'] or
                    receipt['owner_generation'] != grant['owner_generation'] or
                    receipt['local_receipt_hash'] != tail['hash']):
                common.conflict()
            common.validate_attach_result(history, common.output(record, phase))
    return value


def _history(record, value):
    # Invalidation can append several revisions without changing DISPATCHED.
    # Validate the immutable fixed receipt tail independently in that historical
    # read. This view is never used by _grant/current or a mutation writer.
    if record['status'] == 'open' and value['state'] != 'UNKNOWN':
        return record
    grant = value['grant']
    revision = grant['revision']
    receipts = value.get('local_receipts', {})
    for name in (CHECKPOINT, 'device_metadata_updated', 'bdm_connected'):
        if name in receipts:
            receipt = receipts[name]
            if not isinstance(receipt, dict):
                common.conflict()
            revision = receipt.get('committed_revision')
    if type(revision) is not int or not grant['revision'] <= revision <= record['revision']:
        common.conflict()
    revision += value['state'] == 'CONFIRMED'
    if revision > record['revision']:
        common.conflict()
    return dict(record, revision=revision)


def validate_selected(record, output):
    common.exact(output, ('version', 'bdm_uuid', 'volume_id', 'attachment_id',
        'protocol', 'connection_info_hash', 'stable_ci_hash'))
    args = record['phases'][common.attach_phase(record)]['intent']['arguments']
    if (type(output['version']) is not int or output['version'] != 1 or
            output['protocol'] not in PROTOCOLS or any(output[key] != args[key]
                for key in ('bdm_uuid', 'volume_id', 'attachment_id'))):
        common.conflict()
    _hash(output['connection_info_hash']); _hash(output['stable_ci_hash'])


def selected_output(record, connection_info):
    common.validate_connected(connection_info, None)
    protocol = connection_info.get('driver_volume_type')
    args = record['phases'][common.attach_phase(record)]['intent']['arguments']
    if (protocol not in PROTOCOLS or not isinstance(connection_info.get('data'), dict) or
            legacy.volume_id(connection_info) != args['volume_id']):
        common.conflict()
    stable = copy.deepcopy(connection_info)
    stable['data'].pop('device_path', None)
    if protocol == 'fibre_channel':
        stable['data'].pop('multipath_id', None)
    output = dict(version=1, **{key: args[key] for key in
        ('bdm_uuid', 'volume_id', 'attachment_id')}, protocol=protocol,
        connection_info_hash=common.digest(connection_info), stable_ci_hash=common.digest(stable))
    validate_selected(record, output)
    return output


def mount_projection(value):
    common.exact(value, ('version', 'kind', 'operation_id', 'host', 'instance_uuid',
        'owner_generation', 'phase', 'plan_sha256', 'state', 'grant', 'potential_host_mount'))
    if (type(value['version']) is not int or value['version'] != 3 or value['kind'] not in KINDS or
            value['phase'] != common.attach_phase(value) or value['potential_host_mount'] is not True or
            type(value['owner_generation']) is not int or value['owner_generation'] < 1 or
            value['state'] not in ('NOT_SENT', 'DISPATCHED', 'UNKNOWN', 'CONFIRMED')):
        common.conflict()
    common.uuid(value['operation_id']); common.uuid(value['instance_uuid']); common.identity(value['host'])
    _hash(value['plan_sha256'])
    if value['state'] == 'NOT_SENT':
        if value['grant'] is not None: common.conflict()
    else:
        grant = value['grant']
        if not isinstance(grant, dict): common.conflict()
        legacy.validate_grant(dict(id=value['operation_id'], owner_generation=value['owner_generation'],
            revision=grant.get('revision', 0)), grant, value['phase'], value['plan_sha256'])


def pending_mounts(record):
    if not marked(record):
        return []
    value = state(record)
    selection = value.get('local_receipts', {}).get(CHECKPOINT)
    # These qualified block continuations cannot create a filesystem mount.
    # A future protocol must not inherit this exclusion merely by being new.
    if selection is not None and selection['output']['protocol'] in ('nvmeof', 'iscsi', 'fibre_channel'):
        return []
    if record['status'] == 'succeeded':
        # A completed NFS user replaces potential mount authority. The exact
        # terminal history is still checked; a status string cannot release it.
        if (pending(record) or selection is None or selection['output']['protocol'] != 'nfs' or
                'ordinary_nfs_mount' not in common.output(record, common.attach_phase(record))):
            common.conflict()
        return []
    result = dict(version=3, kind=record['kind'], operation_id=record['id'],
        host=record['admitted_host'], instance_uuid=record['instance_uuid'],
        owner_generation=record['owner_generation'], phase=common.attach_phase(record),
        plan_sha256=value['hash'], state=value['state'], grant=copy.deepcopy(value['grant']),
        potential_host_mount=True)
    mount_projection(result)
    return [result]


def pending(record):
    if not marked(record):
        return []
    value = state(record)
    selection = value.get('local_receipts', {}).get(CHECKPOINT)
    if record['status'] == 'succeeded' and record['closed_at'] is not None:
        if value['state'] != 'CONFIRMED':
            common.conflict()
        completion = record['phase_results'].get('completion')
        common.exact(completion, ('outcome', 'value', 'expected_revision', 'owner'))
        expected = dict(outcome='succeeded', value=common.output(record, common.attach_phase(record)),
            expected_revision=record['revision'] - 1, owner=dict(role=record['owner_role'],
                id=record['owner_id'], generation=record['owner_generation'], host=record['owner_host']))
        if completion != expected or _history(record, value)['revision'] != record['revision'] - 1:
            common.conflict()
        return []
    # Authenticated discovery is monotonic even after a later ordinary failure.
    # A lost own ACK remains a separate exact local exclusion until settled.
    if selection is not None and selection['output']['protocol'] != 'nvmeof':
        return []
    result = dict(version=6, kind=record['kind'], operation_id=record['id'],
        host=record['admitted_host'], instance_uuid=record['instance_uuid'],
        slot=common.attach_phase(record), owner_generation=record['owner_generation'],
        plan_sha256=value['hash'], keys=sorted([['all_host', '*'], ['md_parent', '/dev/md'],
            ['volume', value['intent']['arguments']['volume_id']]]),
        grants=[] if value['grant'] is None else [copy.deepcopy(value['grant'])])
    projection(result)
    return [result]


def projection(value):
    from nova.compute import ordinary_md_reservations
    common.exact(value, ('version', 'kind', 'operation_id', 'host', 'instance_uuid',
        'slot', 'owner_generation', 'plan_sha256', 'keys', 'grants'))
    if (type(value['version']) is not int or value['version'] != 6 or value['kind'] not in KINDS or
            value['slot'] != common.attach_phase(value) or
            type(value['owner_generation']) is not int or value['owner_generation'] < 1 or
            not isinstance(value['grants'], list) or len(value['grants']) > 1):
        common.conflict()
    common.uuid(value['operation_id']); common.uuid(value['instance_uuid']); common.identity(value['host'])
    _hash(value['plan_sha256'])
    ordinary_md_reservations.validate_keys(value['keys'], True)
    keys = set(map(tuple, value['keys']))
    if (len(value['keys']) != 3 or len(keys) != 3 or
            not {('all_host', '*'), ('md_parent', '/dev/md')} <= keys or
            len([key for key in keys if key[0] == 'volume']) != 1):
        common.conflict()
    for grant in value['grants']:
        legacy.validate_grant(dict(id=value['operation_id'], owner_generation=value['owner_generation'],
            revision=grant.get('revision', 0)), grant, value['slot'], value['plan_sha256'])


def realized(record, discovery, connection_info):
    value = state(record)
    receipt = value.get('local_receipts', {}).get(CHECKPOINT)
    if receipt is None or receipt['output'] != selected_output(record, discovery):
        common.conflict()
    final = selected_output(record, connection_info)
    if (final['protocol'] != receipt['output']['protocol'] or
            final['stable_ci_hash'] != receipt['output']['stable_ci_hash']):
        common.conflict()
    return final


def finished_reply(before, saved):
    """Validate the exact finish response after this owner's confirmation."""
    value = state(before)
    if (value['state'] != 'CONFIRMED' or before['status'] != 'open' or
            before['closed_at'] is not None or not isinstance(saved, dict) or
            set(saved) != set(before) or saved['status'] != 'succeeded' or
            saved['revision'] != before['revision'] + 1 or
            type(saved['revision']) is not int or saved['closed_at'] is None):
        common.conflict()
    if pending(saved):
        common.conflict()
    try:
        for key in ('updated_at', 'closed_at'):
            fields.DateTimeField().coerce(None, key, saved[key])
    except (TypeError, ValueError):
        common.conflict()
    comparable = copy.deepcopy(saved)
    del comparable['phase_results']['completion']
    for key in ('revision', 'status', 'closed_at', 'updated_at'):
        comparable[key] = copy.deepcopy(before[key])
    if owner_record(comparable, before) != before:
        common.conflict()
    return copy.deepcopy(saved)


def owner_record(value, before):
    # Fixed classmethod endpoints return DB timestamps as well as the original
    # OVO fields. Timestamps never substitute for a durable authority field.
    if not isinstance(value, dict) or set(value) not in (set(before), set(before) | {'created_at', 'updated_at'}):
        common.conflict()
    result = {key: copy.deepcopy(value[key]) for key in before}
    # Match the original OVO DateTimeField projection (UTC-aware), including
    # fixed classmethod replies decoded from their JSON timestamp strings.
    for key in ('created_at', 'updated_at'):
        if key in result:
            try:
                field = fields.DateTimeField(nullable=True)
                result[key] = field.coerce(None, key, result[key])
                previous = field.coerce(None, key, before[key])
                # The original dispatched OVO wire serializes these two
                # informational timestamps at second precision. Preserve that
                # exact existing projection, never drop an authority field.
                if field.to_primitive(None, key, result[key]) != field.to_primitive(None, key, previous):
                    common.conflict()
                result[key] = copy.deepcopy(before[key])
            except (TypeError, ValueError):
                common.conflict()
    return result


def selected_reply(before, saved, connection_info):
    """Exact single-write transition; updated_at may advance across seconds."""
    if not isinstance(saved, dict) or set(saved) not in (set(before), set(before) | {'created_at', 'updated_at'}):
        common.conflict()
    saved = copy.deepcopy(saved)
    value = state(saved)
    phase = common.attach_phase(saved)
    receipt = value.get('local_receipts', {}).get(CHECKPOINT)
    expected = selected_output(before, connection_info)
    if (saved['revision'] != before['revision'] + 1 or value['state'] != 'DISPATCHED' or
            set(value.get('local_receipts', {})) != {CHECKPOINT} or receipt['output'] != expected or
            before['phases'][phase].get('local_receipts')):
        common.conflict()
    comparable = copy.deepcopy(saved)
    comparable['revision'] = before['revision']
    del comparable['phases'][phase]['local_receipts']
    try:
        updated = fields.DateTimeField().coerce(None, 'updated_at', saved['updated_at'])
    except (KeyError, TypeError, ValueError):
        common.conflict()
    comparable['updated_at'] = before['updated_at']
    if owner_record(comparable, before) != before:
        common.conflict()
    result = owner_record(comparable, before)
    result.update(revision=saved['revision'], phases=saved['phases'], updated_at=updated)
    return result
