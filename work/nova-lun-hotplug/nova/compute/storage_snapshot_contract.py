# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed existing-attachment PVS remotefs snapshot contracts."""

import os

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_contract
from nova import exception

KINDS = ('volume_snapshot_create', 'volume_snapshot_delete')


def filename(value, nullable=False):
    if nullable and value is None:
        return
    if (
        not isinstance(value, str) or
        not value or
        value in ('.', '..') or
        os.path.basename(value) != value or
        '\\' in value or
        '\x00' in value
    ):
        contract.conflict()


def connection_path(ci):
    from nova.virt.libvirt.volume import nfs

    contract.validate_connected(ci, None)
    data = ci.get('data', {})
    if (
        ci.get('driver_volume_type') != 'nfs' or
        data.get('format') != 'qcow2' or
        not isinstance(data.get('export'), str) or
        not data['export']
    ):
        raise exception.DeviceMutationUnsupported()
    filename(data.get('name'))
    helper = object.__new__(nfs.LibvirtNFSVolumeDriver)
    path = helper._get_device_path(ci)
    if data.get('device_path', path) != path or not os.path.isabs(path):
        contract.conflict()
    return path


def request(kind, value):
    contract.exact(
        value, ('version', 'volume_id', 'snapshot_id', 'binding', 'operation')
    )
    if (
        kind not in KINDS or
        type(value['version']) is not int or
        value['version'] != 1
    ):
        contract.conflict()
    contract.uuid(value['snapshot_id'])
    storage_contract.validate_binding(value['binding'])
    if value['volume_id'] != value['binding']['volume_id']:
        contract.conflict()
    connection_path(value['binding']['connection_info'])
    operation = value['operation']
    if kind == 'volume_snapshot_create':
        contract.exact(
            operation,
            ('type', 'snapshot_id', 'new_file') +
            (('id',) if 'id' in operation else ()),
        )
        if 'id' in operation:
            contract.identity(operation['id'])
        if operation['snapshot_id'] != value['snapshot_id']:
            contract.conflict()
        filename(operation['new_file'])
    else:
        contract.exact(
            operation, ('type', 'file_to_merge', 'merge_target_file')
        )
        filename(operation['file_to_merge'], nullable=True)
        filename(operation['merge_target_file'], nullable=True)
        if (
            operation['merge_target_file'] is not None and
            operation['file_to_merge'] is None
        ):
            contract.conflict()
    if operation['type'] != 'qcow2':
        raise exception.DeviceMutationUnsupported()


def phase(record):
    return 'compute_' + record['kind'].removeprefix('volume_')


def validate_intent(record, name, value):
    if name != phase(record):
        contract.conflict()
    contract.exact(value, ('binding', 'baseline'))
    if value['binding'] != record['request']['binding']:
        contract.conflict()
    baseline = value['baseline']
    target_mode = baseline.get('proof_mode') == 'target_v1'
    contract.exact(
        baseline,
        ('before', 'frontend_hashes', 'chain', 'after_chain', 'proof_mode') +
        (('target_frontend_hashes',) if target_mode else ()),
    )
    if target_mode:
        if (
            baseline['before']['snapshot']
            .get('ordinary', {})
            .get('proof_mode') !=
            'target_v1'
        ):
            contract.conflict()
        storage_contract._hashes(
            baseline['target_frontend_hashes'], baseline['before']['scopes']
        )
    elif baseline['proof_mode'] != 'managed_full_v1':
        contract.conflict()
    storage_contract._baseline(record, baseline['before'], removal=True)
    storage_contract._hashes(
        baseline['frontend_hashes'], baseline['before']['scopes']
    )
    from nova.virt.libvirt import storage_snapshot as native

    for chain in (baseline['chain'], baseline['after_chain']):
        if not isinstance(chain, list) or not 1 <= len(chain) <= 32:
            contract.conflict()
        for node in chain:
            contract.exact(node, ('path', 'format'))
            if (
                not isinstance(node['path'], str) or
                not os.path.isabs(node['path']) or
                os.path.normpath(node['path']) != node['path'] or
                node['format'] not in ('raw', 'qcow2')
            ):
                contract.conflict()
    if baseline['chain'][0]['path'] != connection_path(
        value['binding']['connection_info']
    ) or baseline['after_chain'] != native.expected_chain(
        baseline['chain'], record['request']['operation'], record['kind']
    ):
        contract.conflict()


def terminal(record):
    result = dict(
        snapshot_id=record['request']['snapshot_id'],
        volume_id=record['request']['volume_id'],
    )
    if record['kind'] == 'volume_snapshot_create':
        result.update(status='available', progress='100%')
    else:
        result['absent'] = True
    return result


def job(record):
    args = record['phases'][phase(record)]['intent']['arguments']
    if record['kind'] == 'volume_snapshot_create':
        kind = 'snapshot'
    elif 'live' not in args['baseline']['before']['scopes']:
        kind = 'offline_rebase'
    elif record['request']['operation']['merge_target_file'] is None:
        kind = 'pull'
    else:
        kind = 'commit'
    return dict(kind=kind, completed=True)


def validate_result(record, name, value):
    if name != phase(record):
        contract.conflict()
    contract.exact(
        value,
        (
            'volume_id',
            'snapshot_id',
            'bdm_uuid',
            'attachment_id',
            'operation_hash',
            'connection_info_hash',
            'verification',
            'terminal',
            'job',
        ),
    )
    request = record['request']
    if (
        value['volume_id'] != request['volume_id'] or
        value['snapshot_id'] != request['snapshot_id'] or
        value['bdm_uuid'] != request['binding']['uuid'] or
        value['attachment_id'] != request['binding']['attachment_id'] or
        value['operation_hash'] != contract.digest(request['operation']) or
        contract.canonical(value['terminal']) !=
        contract.canonical(terminal(record)) or
        contract.canonical(value['job']) != contract.canonical(job(record))
    ):
        contract.conflict()
    storage_contract._hash(value['connection_info_hash'])
    baseline = record['phases'][name]['intent']['arguments']['baseline']
    before = baseline['before']
    target = 'disk:' + request['binding']['device_name'][5:]
    expected = dict(
        kind='snapshot_backing',
        baseline_hash=contract.digest(baseline),
        scopes=before['scopes'],
        before_chain_hash=contract.digest(baseline['chain']),
        after_chain_hash=contract.digest(baseline['after_chain']),
        descriptor=before['snapshot']['devices'][target],
    )
    if value['verification'] != expected:
        contract.conflict()


def result(record, ci, verification, remote, native_job):
    request = record['request']
    old = request['binding']['connection_info']
    baseline = record['phases'][phase(record)]['intent']['arguments'][
        'baseline'
    ]
    if (
        connection_path(ci) != baseline['after_chain'][0]['path'] or
        ci.get('serial') != request['volume_id'] or
        ci['data']['export'] != old['data']['export'] or
        ci.get('multiattach', False) != old.get('multiattach', False) or
        (
            old['data'].get('multipath_id') is not None and
            ci['data'].get('multipath_id') != old['data']['multipath_id']
        )
    ):
        contract.conflict()
    value = dict(
        volume_id=request['volume_id'],
        snapshot_id=request['snapshot_id'],
        bdm_uuid=request['binding']['uuid'],
        attachment_id=request['binding']['attachment_id'],
        operation_hash=contract.digest(request['operation']),
        connection_info_hash=contract.digest(ci),
        verification=verification,
        terminal=remote,
        job=native_job,
    )
    validate_result(record, phase(record), value)
    return value


def local_chain(record, grant):
    state = record['phases'][grant['phase']]
    receipts = state.get('local_receipts', {})
    contract.exact(receipts, ('snapshot_connection_refreshed',))
    receipt = receipts['snapshot_connection_refreshed']
    contract.exact(
        receipt,
        (
            'checkpoint',
            'token_id',
            'phase',
            'seal_hash',
            'grant',
            'owner_generation',
            'input_hash',
            'output_hash',
            'output',
            'before_revision',
            'committed_revision',
            'hash',
        ),
    )
    value = receipt['output']
    validate_result(record, phase(record), value)
    expected = dict(
        checkpoint='snapshot_connection_refreshed',
        token_id=record['id'],
        phase=phase(record),
        seal_hash=state['hash'],
        grant=grant,
        owner_generation=grant['owner_generation'],
        before_revision=grant['revision'],
        committed_revision=grant['revision'] + 1,
        input_hash=contract.digest(value),
        output_hash=contract.digest(value),
    )
    if (
        {k: receipt[k] for k in expected} != expected or
        record['revision'] - (state['state'] == 'CONFIRMED') !=
        receipt['committed_revision'] or
        receipt['hash'] !=
        contract.digest({k: v for k, v in receipt.items() if k != 'hash'})
    ):
        contract.conflict()
    return receipt
