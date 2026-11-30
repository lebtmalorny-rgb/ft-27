# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed storage contracts added alongside, without reinterpreting attach2."""
import copy
import re

from oslo_serialization import jsonutils

from nova.compute import device_mutation_contract as contract


BDM_FIELDS = ('uuid', 'instance_uuid', 'volume_id', 'attachment_id',
    'device_name', 'disk_bus', 'device_type', 'source_type',
        'destination_type',
    'connection_info', 'volume_size', 'delete_on_termination', 'tag',
    'boot_index', 'guest_format', 'snapshot_id')
OFFLOADED = ('volume_attach_offloaded', 'volume_detach_offloaded',
             'volume_attach_legacy_offloaded')


def bdm_binding(bdm):
    result = {key: getattr(bdm, key) for key in BDM_FIELDS}
    ci = result['connection_info']
    result['connection_info'] = jsonutils.loads(ci) if ci is not None else None
    return result


def validate_binding(value, allow_lun=False):
    contract.exact(value, BDM_FIELDS)
    for key in ('uuid', 'instance_uuid', 'volume_id'):
        contract.uuid(value[key])
    if value['attachment_id'] is not None:
        contract.uuid(value['attachment_id'])
    types = (None, 'disk', 'cdrom', 'lun') if allow_lun else (
        None, 'disk', 'cdrom')
    if (value['device_type'] not in types or
            value['source_type'] != 'volume' or
            value['destination_type'] != 'volume' or
            type(value['delete_on_termination']) is not bool):
        contract.conflict()
    contract.validate_connected(value['connection_info'], value['volume_size'],
                                allow_empty=True)


def request(kind, value):
    if kind in ('volume_attach_legacy', 'volume_attach_legacy_offloaded'):
        contract.exact(value, ('version', 'volume_id',
                       'binding', 'attachment_mode'))
        validate_binding(value['binding'])
        if (type(value['version']) is not int or value['version'] != 1 or
                value['volume_id'] != value['binding']['volume_id'] or
                value['attachment_mode'] != 'legacy' or
                value['binding']['attachment_id'] is not None):
            contract.conflict()
        name = value['binding']['device_name']
        if kind == 'volume_attach_legacy_offloaded':
            if name is not None:
                contract.conflict()
        elif not isinstance(name, str) or not name.startswith('/dev/'):
            contract.conflict()
        return
    if kind == 'volume_attach_offloaded':
        alias = dict(value, version=2)
        contract.request('volume_attach', alias)
        if (value['version'] != 1 or type(value['version']) is not int or
                value['multiattach'] or value['tag'] is not None):
            contract.conflict()
        return
    if kind not in ('volume_detach', 'volume_detach_offloaded'):
        contract.conflict()
    contract.exact(value, ('version', 'volume_id', 'binding',
                            'detach_attachment_id', 'attachment_mode'))
    if type(value['version']) is not int or value['version'] != 1:
        contract.conflict()
    validate_binding(value['binding'])
    if value['attachment_mode'] != (
            'attachment' if value['binding']['attachment_id'] else 'legacy'):
        contract.conflict()
    if value['volume_id'] != value['binding']['volume_id']:
        contract.conflict()
    if value['detach_attachment_id'] is not None:
        contract.uuid(value['detach_attachment_id'])


def identities(record):
    binding = record['request']['binding']
    return dict(volume_id=binding['volume_id'], bdm_uuid=binding['uuid'],
                attachment_id=binding['attachment_id'])


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        contract.conflict()


def _hashes(value, scopes):
    contract.exact(value, scopes)
    for digest in value.values():
        _hash(digest)


def _baseline(record, value, removal=False):
    contract.exact(value, ('version', 'instance_uuid', 'topology_revision',
                           'topology_hash', 'scopes', 'snapshot'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['instance_uuid'] != record['instance_uuid'] or
            value['scopes'] not in (['config'], ['live', 'config'])):
        contract.conflict()
    revision = value['topology_revision']
    if revision is None:
        if value['topology_hash'] is not None:
            contract.conflict()
    else:
        if type(revision) is not int or revision < 0:
            contract.conflict()
        _hash(value['topology_hash'])
    snapshot = value['snapshot']
    if not isinstance(snapshot, dict):
        contract.conflict()
    keys = ('machine', 'devices', 'pci_controllers', 'usb_controllers')
    unmanaged = 'ordinary' in snapshot
    contract.exact(snapshot, keys +
        (('ordinary',) if unmanaged else ('scope_hashes',)) +
        (('removal',) if removal else ()))
    if (not isinstance(snapshot['machine'], dict) or
            snapshot['machine'].get('uuid') != record['instance_uuid'] or
            not isinstance(snapshot['devices'], dict) or
            not isinstance(snapshot['pci_controllers'], list) or
            not isinstance(snapshot['usb_controllers'], list)):
        contract.conflict()
    if unmanaged:
        ordinary = snapshot['ordinary']
        target_mode = ordinary.get('proof_mode') == 'target_v1'
        contract.exact(ordinary, ('scope_hashes', 'disk_targets') +
                       (('proof_mode', 'domain_hashes', 'target_hashes')
                        if target_mode else ()))
        if target_mode:
            _hashes(ordinary['domain_hashes'], value['scopes'])
            if not isinstance(ordinary['target_hashes'], dict):
                contract.conflict()
            expected_targets = ({
                record['request']['binding']['device_name'][5:]}
                if removal else set())
            if set(ordinary['target_hashes']) != expected_targets:
                contract.conflict()
            for hashes in ordinary['target_hashes'].values():
                _hashes(hashes, value['scopes'])
        targets = ordinary['disk_targets']
        if (revision is not None or not isinstance(targets, list) or
                any(not isinstance(t, str) or not t for t in targets) or
                len(set(targets)) != len(targets)):
            contract.conflict()
        _hashes(ordinary['scope_hashes'], value['scopes'])
    else:
        _hashes(snapshot['scope_hashes'], value['scopes'])
    if removal:
        proof = snapshot['removal']
        contract.exact(proof, ('binding', 'scope_hashes', 'source_hash',
                               'readonly') + (('frontend',) if 'frontend' in proof else ()))
        _hashes(proof['scope_hashes'], value['scopes'])
        _hash(proof['source_hash'])
        if type(proof['readonly']) is not bool:
            contract.conflict()
        binding = record['request']['binding']
        expected = {k: binding[k] for k in ('volume_id', 'attachment_id',
            'device_name', 'device_type', 'disk_bus')}
        expected.update(bdm_uuid=binding['uuid'],
            connection_info_hash=contract.digest(binding['connection_info']))
        if proof['binding'] != expected:
            contract.conflict()
        name = binding['device_name']
        if not isinstance(name, str) or not name.startswith('/dev/'):
            contract.conflict()
        target = 'disk:' + name[5:]
        if target not in snapshot['devices']:
            contract.conflict()
        # Reuse the exact descriptor/address validator against the remainder.
        from nova.virt.libvirt import device_mutation as descriptors
        before = copy.deepcopy(value)
        delta = before['snapshot']['devices'].pop(target)
        descriptors.validate_delta(before, delta)


def validate_intent(record, phase, value):
    if record['kind'] == 'volume_attach_legacy':
        if phase != 'compute_volume_attach_legacy':
            contract.conflict()
        contract.exact(value, ('volume_id', 'bdm_uuid', 'attachment_id',
                               'baseline', 'bdm_before') +
                       (('ordinary_incoming',) if 'ordinary_incoming' in value else ()))
        if 'ordinary_incoming' in value:
            from nova.compute import ordinary_scoped_attach
            ordinary_scoped_attach.marker(value['ordinary_incoming'])
        binding = record['request']['binding']
        if ({key: value[key] for key in identities(record)} != identities(
            record) or
                value['bdm_before'] != {key: binding[key] for key in
                                            ('connection_info',
                                                'volume_size')}):
            contract.conflict()
        _baseline(record, value['baseline'])
        return
    if record['kind'] in OFFLOADED:
        return _offloaded_intent(record, phase, value)
    if phase == 'begin_detaching':
        if value != identities(record):
            contract.conflict()
        return
    if phase != 'compute_volume_detach':
        contract.conflict()
    plain = 'ordinary_plain_crypto' in value
    nfs = 'ordinary_nfs_mount' in value
    frontend = 'frontend' in value
    selector = 'frontend_metadata' in value
    contract.exact(value, ('binding', 'baseline', 'metadata_before') +
                   (('ordinary_plain_crypto',) if plain else ()) +
                   (('ordinary_nfs_mount',) if nfs else ()) +
                   (('frontend',) if frontend else ()) +
                   (('frontend_metadata',) if selector else ()))
    _baseline(record, value['baseline'], removal=True)
    if (value['binding'] != record['request']['binding'] or
            not isinstance(value['metadata_before'], str)):
        contract.conflict()
    metadata = contract.metadata_value(jsonutils.loads(value['metadata_before']))
    contract.metadata_devices(metadata)
    proof = value['baseline']['snapshot']['removal']
    if frontend:
        from nova.compute import ordinary_nvme_swap
        from nova.compute import ordinary_frontend_metadata
        reference = value['frontend']
        ordinary_nvme_swap.frontend_reference(reference)
        if (value['baseline']['topology_revision'] is not None or
                proof.get('frontend') != reference or
                not ordinary_nvme_swap.matches_frontend(reference['frontend'], value['binding']) or
                selector != bool(value['binding']['tag'])):
            contract.conflict()
        if selector:
            selected = value['frontend_metadata']
            ordinary_frontend_metadata.bind_baseline(selected, value['baseline'], value['binding']['device_name'], binding=value['binding'])
            if selected['tag'] != value['binding']['tag']:
                contract.conflict()
            ordinary_frontend_metadata.entries(metadata, selected, required=True)
    elif selector or 'frontend' in proof:
        contract.conflict()
    if plain:
        from nova.compute import ordinary_crypt
        ordinary_crypt.plain_removal(value['ordinary_plain_crypto'], record,
                                     value['baseline'])
    if nfs:
        from nova.compute import ordinary_power_contract
        ordinary_power_contract.nfs_removal(record, value['ordinary_nfs_mount'])
        if value['ordinary_nfs_mount']['version'] == 2:
            if not frontend or value['ordinary_nfs_mount']['selected_swap']['serial'] != value['frontend']['frontend']['serial']:
                contract.conflict()
        elif value['ordinary_nfs_mount']['version'] == 3 and frontend:
            contract.conflict()


def validate_result(record, phase, value):
    if record['kind'] == 'volume_attach_legacy':
        if phase != 'compute_volume_attach_legacy':
            contract.conflict()
        return contract.validate_attach_result(record, value)
    if record['kind'] in OFFLOADED:
        if phase != offloaded_phase(record['kind']):
            alias = dict(record, kind='volume_attach', flow_version=2)
            return contract.validate_result(alias, phase, value)
        if value != offloaded_result(record, phase):
            contract.conflict()
        return
    if phase == 'begin_detaching':
        if value != dict(identities(record), begun=True):
            contract.conflict()
        return
    if phase != 'compute_volume_detach':
        contract.conflict()
    nfs = record['phases'][phase]['intent']['arguments'].get('ordinary_nfs_mount')
    contract.exact(value, ('volume_id', 'bdm_uuid', 'attachment_id',
                           'detached', 'verification') + (('ordinary_nfs_mount',) if nfs is not None else ()))
    if nfs is not None:
        from nova.compute import ordinary_power_contract
        ordinary_power_contract.nfs_removal_result(nfs, value['ordinary_nfs_mount'])
    if ({key: value[key] for key in identities(record)} != identities(
        record) or
            value['detached'] is not True):
        contract.conflict()
    baseline = record['phases'][phase]['intent']['arguments']['baseline']
    proof = baseline['snapshot']['removal']
    after = copy.deepcopy(baseline['snapshot'])
    target = 'disk:' + proof['binding']['device_name'][5:]
    delta = after['devices'].pop(target)
    expected = dict(kind='disk_detach', baseline_hash=contract.digest(
        baseline),
        result_hash=contract.digest(after), delta=delta, binding=proof[
            'binding'],
        scopes=baseline['scopes'], source_hash=proof['source_hash'],
        readonly=proof['readonly'])
    if value['verification'] != expected:
        contract.conflict()


def handoff(record, role, step):
    if (record['owner_role'] != 'api' or role != 'compute' or
        step != 'detach' or
            'compute_volume_detach' in record['phases']):
        contract.conflict()
    contract.output(record, 'begin_detaching')


def local_chain(record, grant):
    state = record['phases'][grant['phase']]
    receipts = state.get('local_receipts', {})
    contract.exact(receipts, ('storage_detached',))
    receipt = receipts['storage_detached']
    contract.exact(receipt, ('checkpoint', 'token_id', 'phase', 'seal_hash',
        'grant', 'owner_generation', 'input_hash', 'output_hash', 'output',
        'before_revision', 'committed_revision', 'hash'))
    output = receipt['output']
    keys = ('volume_id', 'bdm_uuid', 'attachment_id', 'binding_hash')
    args = state['intent']['arguments']
    selected = args.get('frontend_metadata')
    if selected is not None or contract.target_metadata(args):
        keys += ('metadata_mode', 'target_before_hash', 'target_after_hash')
        mode = 'disk_frontend_v1' if selected is not None else 'disk_target_v1'
        if output.get('metadata_mode') != mode:
            contract.conflict()
    else:
        keys += ('metadata_after_hash',)
    contract.exact(output, keys)
    expected = dict(checkpoint='storage_detached', token_id=record['id'],
        phase='compute_volume_detach', seal_hash=state['hash'], grant=grant,
        owner_generation=grant['owner_generation'],
        before_revision=grant['revision'], committed_revision=grant[
            'revision'] + 1,
        input_hash=contract.digest(output), output_hash=contract.digest(
            output))
    if ({k: receipt[k] for k in expected} != expected or
            record['revision'] - (state['state'] == 'CONFIRMED') !=
            receipt['committed_revision'] or
            receipt['hash'] != contract.digest({k: v for k,
                v in receipt.items()
                                               if k != 'hash'}) or
            {k: output[k] for k in identities(record)} != identities(record) or
            output['binding_hash'] != contract.digest(record['request'][
                'binding'])):
        contract.conflict()
    return receipt


def detached_metadata(before, after, binding):
    old = contract.metadata_devices(before)
    new = contract.metadata_devices(after)
    expected = old
    if binding['tag']:
        expected = [d for d in old if not (
            d.get('nova_object.name') == 'DiskMetadata' and
            d.get('nova_object.data', {}).get('serial') == binding[
                'volume_id'])]
        if len(old) - len(expected) > 1:
            contract.conflict()
    if new != expected:
        contract.conflict()


def removed_metadata(before, binding):
    after = copy.deepcopy(before)
    if after is not None and binding['tag']:
        devices = contract.metadata_devices(before)
        after['nova_object.data']['devices'] = [d for d in devices if not (
            d.get('nova_object.name') == 'DiskMetadata' and
            d.get('nova_object.data', {}).get('serial') == binding[
                'volume_id'])]
    detached_metadata(before, after, binding)
    return after


def _offloaded_intent(record, phase, value):
    if record['kind'] == 'volume_attach_legacy_offloaded':
        if phase != 'offloaded_legacy_attach':
            contract.conflict()
        contract.exact(value, ('binding', 'no_domain'))
        if value['binding'] != record['request']['binding']:
            contract.conflict()
    elif record['kind'] == 'volume_attach_offloaded':
        if phase == 'reserve_bdm':
            contract.exact(value, ('bdm_uuid', 'device_name'))
            contract.uuid(value['bdm_uuid'])
            if value['device_name'] is not None:
                contract.conflict()
            return
        if phase in ('attachment_create', 'bind_attachment'):
            return contract.validate_intent(
                dict(record, kind='volume_attach', flow_version=2), phase,
                value)
        if phase != 'offloaded_attach':
            contract.conflict()
        contract.exact(value, ('binding', 'no_domain'))
        ids = contract.output(record, 'bind_attachment')
        if ({'volume_id': value['binding']['volume_id'],
             'bdm_uuid': value['binding']['uuid'],
             'attachment_id': value['binding']['attachment_id']} != ids or
                value['binding']['device_name'] is not None or
                value['binding']['connection_info'] is not None):
            contract.conflict()
    else:
        if phase != 'offloaded_detach':
            contract.conflict()
        keys = ('binding', 'no_domain', 'metadata_before')
        if 'metadata_mode' in value:
            keys += ('metadata_mode',)
            if value['metadata_mode'] != 'disk_target_v1':
                contract.conflict()
        contract.exact(value, keys)
        if value['binding'] != record['request']['binding']:
            contract.conflict()
        if not isinstance(value['metadata_before'], str):
            contract.conflict()
        contract.metadata_devices(contract.metadata_value(
            jsonutils.loads(value['metadata_before'])))
    validate_binding(value['binding'])
    if (value['no_domain'] is not True or
            value['binding']['instance_uuid'] != record['instance_uuid']):
        contract.conflict()


def offloaded_phase(kind):
    return {'volume_attach_offloaded': 'offloaded_attach',
            'volume_detach_offloaded': 'offloaded_detach',
            'volume_attach_legacy_offloaded': 'offloaded_legacy_attach'}[kind]


def offloaded_result(record, phase):
    args = record['phases'][phase]['intent']['arguments']
    binding = args['binding']
    result = dict(volume_id=binding['volume_id'], bdm_uuid=binding['uuid'],
        attachment_id=binding['attachment_id'], no_domain=True,
        binding_hash=contract.digest(binding))
    if phase in ('offloaded_attach', 'offloaded_legacy_attach'):
        result['attached'] = True
    else:
        before = contract.metadata_value(
            jsonutils.loads(args['metadata_before']))
        after = removed_metadata(before, binding)
        result['detached'] = True
        if args.get('metadata_mode') == 'disk_target_v1':
            if record['phases'][phase]['intent'][
                    'topology_revision'] is not None:
                contract.conflict()
            result.update(contract.target_metadata_output(
                before, after, binding['volume_id']))
        else:
            result['metadata_after_hash'] = contract.digest(after)
    return result


def connection_mapping(connection_info):
    """Transport authorization for ordinary storage, without LUN policy.

    Encryption, readonly and multiattach are independently qualified ordinary
    semantics. Do not pass their device path to the whole-LUN inspector.
    """
    from nova.virt.libvirt import lun_hotplug

    transport = copy.deepcopy(connection_info)
    for source in (transport, transport.get('data', {})):
        for key in ('encrypted', 'encryption', 'multiattach', 'reservations',
                    'pr', 'encryption_key_id'):
            source.pop(key, None)
    return lun_hotplug.connection_identity(transport)


def regeneration_intent(topology, binding, intent, instance_uuid):
    from nova.virt.libvirt import lun_hotplug as native

    if topology is None or binding is None:
        contract.conflict()
    allocation = topology['allocations'].get(binding['volume_id'])
    if allocation:
        if (not allocation.get('wwid') or
                allocation['bdm_uuid'] != binding['uuid'] or
                binding['device_type'] != 'lun' or
                binding['disk_bus'] != 'scsi' or
                binding['delete_on_termination']):
            contract.conflict()
    elif binding['device_type'] not in (None, 'disk', 'cdrom'):
        contract.conflict()
    contract.exact(intent, (
        'version', 'action', 'instance_uuid', 'bdm_uuid', 'attachment_id',
        'volume_id', 'connection_sha256', 'connection_identity',
        'provenance') + (
            () if allocation else ('encryption',)))
    mapping = native.connection_identity if allocation else connection_mapping
    if (type(intent['version']) is not int or intent['version'] != 2 or
            intent['action'] != 'connect' or
            intent['instance_uuid'] != instance_uuid or
            intent['bdm_uuid'] != binding['uuid'] or
            intent['attachment_id'] != binding['attachment_id'] or
            intent['volume_id'] != binding['volume_id'] or
            intent['connection_sha256'] != native._hash(
                binding['connection_info']) or
            intent['connection_identity'] !=
            mapping(binding['connection_info']) or
            (not allocation and not isinstance(intent['encryption'], dict))):
        contract.conflict()


def regeneration_result(topology, binding, intent, result):
    from nova.virt.libvirt import lun_hotplug as native

    allocation = topology['allocations'].get(binding['volume_id'])
    contract.exact(result, ('connection_info',) + (
        ('identity',) if allocation else ()))
    ci = result['connection_info']
    if allocation:
        identity = native._safe_identity(result['identity'])
        if (identity['wwid'] != allocation['wwid'] or
                native.connection_identity(ci) !=
                intent['connection_identity'] or
                identity['connection_ref'] != dict(
                    bdm_uuid=binding['uuid'], volume_id=binding['volume_id'],
                    connection_sha256=native._hash(ci))):
            contract.conflict()
    elif connection_mapping(ci) != intent['connection_identity']:
        contract.conflict()
    before, after = copy.deepcopy(
    binding['connection_info']), copy.deepcopy(ci)
    path = after.get('data', {}).get('device_path')
    if not isinstance(path, str) or not path.startswith('/dev/'):
        contract.conflict()
    for value in (before, after):
        for key in ('device_path', 'multipath_id'):
            value.get('data', {}).pop(key, None)
    if before != after:
        contract.conflict()
    return ci


def connector_evidence(connector, host):
    """Fixed secret-free projection of actual local/Cinder connector data."""
    import ipaddress

    if (not isinstance(connector, dict) or connector.get('host') != host or
            not isinstance(host, str) or not host):
        contract.conflict()
    try:
        ip = str(ipaddress.ip_address(connector['ip']))
    except (KeyError, ValueError, TypeError):
        contract.conflict()
    iscsi = None
    initiator = connector.get('initiator')
    if initiator is not None:
        if (not isinstance(initiator, str) or not initiator or
                len(initiator) > 255 or initiator.strip() != initiator):
            contract.conflict()
        iscsi = {'initiator': initiator}
    fc = None
    if (connector.get('wwpns') is not None or
            connector.get('wwnns') is not None):
        fc = {}
        for key in ('wwpns', 'wwnns'):
            values = connector.get(key)
            if not isinstance(values, (list, tuple)) or not values:
                contract.conflict()
            normalized = []
            for value in values:
                if not isinstance(value, str):
                    contract.conflict()
                value = value.lower().removeprefix('0x')
                if not re.fullmatch('[0-9a-f]{16}', value):
                    contract.conflict()
                normalized.append(value)
            fc[key] = sorted(set(normalized))
    if iscsi is None and fc is None:
        contract.conflict()
    return dict(version=1, host=host, ip=ip, iscsi=iscsi, fibre_channel=fc)


def validate_connector_evidence(evidence, host):
    contract.exact(evidence, (
        'version', 'host', 'ip', 'iscsi', 'fibre_channel'))
    if type(evidence['version']) is not int or evidence['version'] != 1:
        contract.conflict()
    raw = dict(host=evidence['host'], ip=evidence['ip'])
    for family, keys in (('iscsi', ('initiator',)),
                         ('fibre_channel', ('wwpns', 'wwnns'))):
        if evidence[family] is not None:
            contract.exact(evidence[family], keys)
            raw.update(evidence[family])
    if connector_evidence(raw, host) != evidence:
        contract.conflict()


def connector_identity(binding, evidence, host):
    validate_connector_evidence(evidence, host)
    protocol = connection_mapping(binding['connection_info'])['protocol']
    if (protocol not in ('iscsi', 'fibre_channel') or
            evidence[protocol] is None):
        contract.conflict()
    return dict(protocol=protocol, host=host, ip=evidence['ip'],
                initiators=copy.deepcopy(evidence[protocol]))


def validate_provenance(binding, owner, host, provenance):
    contract.exact(provenance, (
        'version', 'instance_uuid', 'bdm_uuid', 'volume_id', 'binding_sha256',
        'binding_attachment_id', 'attachment_id', 'owner', 'connector'))
    contract.uuid(provenance['attachment_id'])
    if (type(provenance['version']) is not int or provenance['version'] != 1 or
            provenance['instance_uuid'] != binding['instance_uuid'] or
            provenance['bdm_uuid'] != binding['uuid'] or
            provenance['volume_id'] != binding['volume_id'] or
            provenance['binding_sha256'] != contract.digest(binding) or
            provenance['binding_attachment_id'] != binding['attachment_id'] or
            (binding['attachment_id'] is not None and
             provenance['attachment_id'] != binding['attachment_id']) or
            provenance['owner'] != owner):
        contract.conflict()
    connector = provenance['connector']
    contract.exact(connector, ('protocol', 'host', 'ip', 'initiators'))
    protocol = connection_mapping(binding['connection_info'])['protocol']
    if connector['protocol'] != protocol:
        contract.conflict()
    evidence = dict(version=1, host=connector['host'], ip=connector['ip'],
                    iscsi=None, fibre_channel=None)
    evidence[protocol] = connector['initiators']
    if connector_identity(binding, evidence, host) != connector:
        contract.conflict()
