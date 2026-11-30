# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Host exclusion for the collector in an existing legacy NFS detach."""
import copy
import os
import re
import weakref

from eventlet import patcher

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_legacy as legacy
from nova.compute import storage_contract

PHASE = 'compute_volume_detach'
SERVICE_VERSION = 83


class _Dispatch:
    def __init__(self, scope):
        self.scope = weakref.ref(scope)
        self.pid, self.thread = os.getpid(), patcher.original('_thread').get_ident()
        self.grant, self.owner = scope.grant, copy.deepcopy(scope._owner)
        self.intent = copy.deepcopy(scope.snapshot['phases'][PHASE]['intent'])


def mint(scope):
    # Only the winning receiver calls this directly after its dispatch reply.
    if hasattr(scope, '_detach_connector_dispatch') or state(scope.snapshot)['state'] != 'DISPATCHED':
        common.conflict()
    scope._detach_connector_dispatch = _Dispatch(scope)


def owner(scope):
    from nova.compute.storage_mutation import _DetachInvocation
    proof = getattr(scope, '_detach_connector_dispatch', None)
    if (type(scope) is not _DetachInvocation or type(proof) is not _Dispatch or proof.scope() is not scope or
            proof.pid != os.getpid() or proof.thread != patcher.original('_thread').get_ident() or
            scope._incoming_pid != proof.pid or scope._owner_thread != proof.thread or
            proof.grant != scope._grant or proof.owner != scope._owner or
            proof.intent != scope._record['phases'][PHASE]['intent']):
        common.conflict()  # Before any inherited scope/registry lock.


def selected(record):
    if record['kind'] != 'volume_detach' or record['request'].get('attachment_mode') != 'legacy':
        return False
    value = record['phases'].get(PHASE)
    nfs = None if value is None else value['intent']['arguments'].get('ordinary_nfs_mount')
    return nfs is not None and nfs['version'] == 3


def state(record):
    if not selected(record):
        common.conflict()
    value = record['phases'][PHASE]
    envelope = value['intent']
    common.exact(envelope, ('version', 'kind', 'token_id', 'request_hash', 'phase',
                           'topology_revision', 'predecessors', 'arguments'))
    if (type(envelope['version']) is not int or envelope['version'] != 1 or
            envelope['kind'] != record['kind'] or envelope['token_id'] != record['id'] or
            envelope['phase'] != PHASE or
            envelope['request_hash'] != record['request_hash'] or
            record['request_hash'] != common.digest(record['request']) or
            value['hash'] != common.digest(envelope) or
            record['request']['binding']['attachment_id'] is not None or
            value['state'] not in ('NOT_SENT', 'DISPATCHED', 'UNKNOWN', 'CONFIRMED')):
        common.conflict()
    storage_contract.validate_intent(record, PHASE, envelope['arguments'])
    revision = envelope['topology_revision']
    baseline = envelope['arguments']['baseline']
    if (revision != baseline['topology_revision'] or
            type(revision) is not type(baseline['topology_revision']) or
            revision is not None and (type(revision) is not int or revision < 1)):
        common.conflict()
    if envelope['predecessors'] != {name: record['phase_results'][name]['output_hash']
                                   for name in common.phase(record['kind'], PHASE)[2]}:
        common.conflict()
    if value['state'] == 'NOT_SENT':
        if value['grant'] is not None or value.get('local_receipts'):
            common.conflict()
    else:
        legacy.validate_grant(record, value['grant'], PHASE, value['hash'])
    if value['state'] == 'CONFIRMED':
        receipt = record['phase_results'][PHASE]
        common.exact(receipt, ('phase', 'seal_hash', 'grant', 'dispatch_revision',
                              'owner_generation', 'output_hash', 'output', 'local_receipt_hash'))
        storage_contract.validate_result(record, PHASE, receipt['output'])
        history = copy.deepcopy(record)
        if record['status'] == 'succeeded' and record['closed_at'] is not None:
            completion = record['phase_results'].get('completion')
            if completion != dict(outcome='succeeded', value=receipt['output'],
                    expected_revision=record['revision'] - 1, owner=dict(role=record['owner_role'],
                    id=record['owner_id'], generation=record['owner_generation'], host=record['owner_host'])):
                common.conflict()
            history['revision'] -= 1
        tail = common.local_chain(history, value['grant'])
        if (tail is None or receipt != dict(phase=PHASE, seal_hash=value['hash'],
                grant=value['grant'], dispatch_revision=value['grant']['revision'],
                owner_generation=record['owner_generation'], output_hash=common.digest(receipt['output']),
                output=receipt['output'], local_receipt_hash=tail['hash'])):
            common.conflict()
    return value


def pending(record):
    if not selected(record):
        return []
    value = state(record)
    if value['state'] == 'CONFIRMED':
        return []
    result = dict(version=7, kind='volume_detach', operation_id=record['id'],
        host=record['admitted_host'], instance_uuid=record['instance_uuid'], slot=PHASE,
        owner_generation=record['owner_generation'], plan_sha256=value['hash'],
        keys=sorted([['all_host', '*'], ['md_parent', '/dev/md'], ['volume', record['request']['volume_id']]]),
        grants=[] if value['grant'] is None else [copy.deepcopy(value['grant'])])
    projection(result)
    return [result]


def projection(value):
    from nova.compute import ordinary_md_reservations
    common.exact(value, ('version', 'kind', 'operation_id', 'host', 'instance_uuid',
                        'slot', 'owner_generation', 'plan_sha256', 'keys', 'grants'))
    if (type(value['version']) is not int or value['version'] != 7 or value['kind'] != 'volume_detach' or
            value['slot'] != PHASE or type(value['owner_generation']) is not int or value['owner_generation'] < 1 or
            not isinstance(value['plan_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', value['plan_sha256']) or
            type(value['grants']) is not list or len(value['grants']) > 1):
        common.conflict()
    common.uuid(value['operation_id']); common.uuid(value['instance_uuid']); common.identity(value['host'])
    ordinary_md_reservations.validate_keys(value['keys'], True)
    keys = set(map(tuple, value['keys']))
    if (len(keys) != 3 or len(value['keys']) != 3 or
            not {('all_host', '*'), ('md_parent', '/dev/md')} <= keys or
            len([key for key in keys if key[0] == 'volume']) != 1):
        common.conflict()
    for grant in value['grants']:
        legacy.validate_grant(dict(id=value['operation_id'], owner_generation=value['owner_generation'],
            revision=grant.get('revision', 0)), grant, PHASE, value['plan_sha256'])
