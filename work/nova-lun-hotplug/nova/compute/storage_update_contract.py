# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed attachment-attribute and volume-replacement contracts."""

import copy

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_contract


def request(kind, value):
    keys = ('version', 'volume_id', 'binding', 'attributes')
    contract.exact(
        value, keys + (('new_volume_id',) if kind == 'volume_swap' else ())
    )
    storage_contract.validate_binding(
        value['binding'], allow_lun=kind == 'volume_attributes'
    )
    if kind == 'volume_swap':
        contract.uuid(value['new_volume_id'])
        if value['new_volume_id'] == value['volume_id']:
            contract.conflict()
    if (
        type(value['version']) is not int or
        value['version'] != 1 or
        value['volume_id'] != value['binding']['volume_id']
    ):
        contract.conflict()
    attributes = value['attributes']
    if (
        not isinstance(attributes, dict) or
        set(attributes) - {'delete_on_termination'} or
        any(type(v) is not bool for v in attributes.values()) or
        (
            value['binding']['device_type'] == 'lun' and
            attributes.get('delete_on_termination')
        )
    ):
        contract.conflict()


def after_attributes(record):
    binding = copy.deepcopy(record['request']['binding'])
    binding.update(record['request']['attributes'])
    return binding


def attributes_result(record):
    binding = record['request']['binding']
    return dict(
        bdm_uuid=binding['uuid'],
        volume_id=binding['volume_id'],
        before_hash=contract.digest(binding),
        after_hash=contract.digest(after_attributes(record)),
    )


def validate_intent(record, phase, value):
    if phase == 'compute_volume_swap' and record['kind'] == 'volume_swap':
        contract.exact(value, ('binding', 'baseline', 'prepared'))
        if value['binding'] != after_attributes(record) or value[
            'prepared'
        ] != contract.output(record, 'prepare_swap'):
            contract.conflict()
        baseline = value['baseline']
        target_mode = baseline.get('proof_mode') == 'target_v1'
        contract.exact(baseline, ('before', 'source_free_hashes') +
                       (('proof_mode', 'target_source_free_hashes')
                        if target_mode else ()))
        if target_mode:
            if baseline['before']['snapshot'].get('ordinary', {}).get(
                    'proof_mode') != 'target_v1':
                contract.conflict()
            storage_contract._hashes(baseline['target_source_free_hashes'],
                                      baseline['before']['scopes'])
        storage_contract._baseline(record, baseline['before'], removal=True)
        storage_contract._hashes(
            baseline['source_free_hashes'], baseline['before']['scopes']
        )
        return
    if phase == 'prepare_swap' and record['kind'] == 'volume_swap':
        contract.exact(
            value,
            (
                'binding',
                'old_size',
                'new_size',
                'is_migration',
                'new_multiattach',
            ),
        )
        if (
            value['binding'] != after_attributes(record) or
            type(value['old_size']) is not int or
            value['old_size'] < 0 or
            type(value['new_size']) is not int or
            value['new_size'] < value['old_size'] or
            type(value['is_migration']) is not bool or
            type(value['new_multiattach']) is not bool
        ):
            contract.conflict()
        return
    if phase != 'attributes' or value != dict(
        binding=record['request']['binding'],
        attributes=record['request']['attributes'],
    ):
        contract.conflict()


def validate_result(record, phase, value):
    if phase == 'compute_volume_swap' and record['kind'] == 'volume_swap':
        contract.exact(
            value,
            (
                'bdm_uuid',
                'old_volume_id',
                'new_volume_id',
                'save_volume_id',
                'attachment_id',
                'connection_info_hash',
                'volume_size',
                'binding_hash',
                'verification',
            ),
        )
        args = record['phases'][phase]['intent']['arguments']
        prepared = args['prepared']
        before = args['baseline']['before']
        preparation = record['phases']['prepare_swap']['intent']['arguments']
        save_id = (
            prepared['old_volume_id']
            if preparation['is_migration']
            else prepared['new_volume_id']
        )
        size = (
            preparation['new_size']
            if preparation['new_size'] > preparation['old_size']
            else args['binding']['volume_size']
        )
        if (
            value['bdm_uuid'] != prepared['bdm_uuid'] or
            value['old_volume_id'] != prepared['old_volume_id'] or
            value['new_volume_id'] != prepared['new_volume_id'] or
            value['attachment_id'] != prepared['new_attachment_id'] or
            value['save_volume_id'] != save_id or
            value['volume_size'] != size
        ):
            contract.conflict()
        storage_contract._hash(value['connection_info_hash'])
        storage_contract._hash(value['binding_hash'])
        proof = value['verification']
        original = before['snapshot']['removal']
        target = 'disk:' + args['binding']['device_name'][5:]
        contract.exact(
            proof,
            (
                'kind',
                'baseline_hash',
                'descriptor',
                'scopes',
                'old_source_hash',
                'new_source_hash',
                'readonly',
            ),
        )
        if (
            proof['kind'] != 'disk_replace' or
            proof['baseline_hash'] != contract.digest(args['baseline']) or
            proof['descriptor'] != before['snapshot']['devices'][target] or
            proof['scopes'] != before['scopes'] or
            proof['old_source_hash'] != original['source_hash'] or
            type(proof['readonly']) is not bool or
            proof['readonly'] != original['readonly']
        ):
            contract.conflict()
        storage_contract._hash(proof['new_source_hash'])
        return
    if phase == 'prepare_swap' and record['kind'] == 'volume_swap':
        contract.exact(
            value,
            (
                'old_volume_id',
                'new_volume_id',
                'bdm_uuid',
                'new_attachment_id',
            ),
        )
        request = record['request']
        if (
            value['old_volume_id'] != request['volume_id'] or
            value['new_volume_id'] != request['new_volume_id'] or
            value['bdm_uuid'] != request['binding']['uuid']
        ):
            contract.conflict()
        if request['binding']['attachment_id'] is None:
            if value['new_attachment_id'] is not None:
                contract.conflict()
        else:
            contract.uuid(value['new_attachment_id'])
        return
    if phase != 'attributes' or value != attributes_result(record):
        contract.conflict()


def swapped_binding(
    record, connection_info, volume_size, save_volume_id, attachment_id
):
    binding = after_attributes(record)
    binding.update(
        connection_info=copy.deepcopy(connection_info),
        volume_size=volume_size,
        volume_id=save_volume_id,
        attachment_id=attachment_id,
        snapshot_id=None,
        source_type='volume',
        destination_type='volume',
    )
    return binding


def swap_result(
    record,
    connection_info,
    volume_size,
    save_volume_id,
    attachment_id,
    verification,
):
    contract.validate_connected(connection_info, volume_size)
    data = connection_info.get('data')
    if (
        not isinstance(data, dict) or
        connection_info.get('serial') != save_volume_id or
        connection_info.get('volume_id') != save_volume_id or
        data.get('volume_id') != save_volume_id or
        connection_info.get('driver_volume_type')
        not in ('iscsi', 'fibre_channel') or
        not isinstance(data.get('device_path'), str) or
        not data['device_path'].startswith('/dev/')
    ):
        contract.conflict()
    source = dict(
        type='block', attributes={'dev': data['device_path']}, children=[]
    )
    if verification.get('new_source_hash') != contract.digest(
        source
    ) or verification.get('readonly') != contract.disk_readonly(
        record['request']['binding']['device_type'], connection_info
    ):
        contract.conflict()
    result = dict(
        bdm_uuid=record['request']['binding']['uuid'],
        old_volume_id=record['request']['volume_id'],
        new_volume_id=record['request']['new_volume_id'],
        save_volume_id=save_volume_id,
        attachment_id=attachment_id,
        connection_info_hash=contract.digest(connection_info),
        volume_size=volume_size,
        verification=verification,
        binding_hash=contract.digest(
            swapped_binding(
                record,
                connection_info,
                volume_size,
                save_volume_id,
                attachment_id,
            )
        ),
    )
    validate_result(record, 'compute_volume_swap', result)
    return result


def local_chain(record, grant):
    state = record['phases'][grant['phase']]
    receipts = state.get('local_receipts', {})
    contract.exact(receipts, ('bdm_swapped',))
    receipt = receipts['bdm_swapped']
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
    output = receipt['output']
    validate_result(record, 'compute_volume_swap', output)
    expected = dict(
        checkpoint='bdm_swapped',
        token_id=record['id'],
        phase='compute_volume_swap',
        seal_hash=state['hash'],
        grant=grant,
        owner_generation=grant['owner_generation'],
        before_revision=grant['revision'],
        committed_revision=grant['revision'] + 1,
        input_hash=contract.digest(output),
        output_hash=contract.digest(output),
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
