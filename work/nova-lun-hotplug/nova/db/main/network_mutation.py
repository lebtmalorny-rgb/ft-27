# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Purpose-specific network writes under the existing admission barrier."""
import copy

from oslo_serialization import jsonutils
from oslo_utils import timeutils

from nova.compute import device_mutation_contract as common
from nova.compute import network_contract as contract
from nova.db.main import api as db
from nova.db.main import device_mutation as mutation
from nova.db.main import models
from nova import objects


def _cache(context, instance_uuid):
    row = context.session.query(models.InstanceInfoCache).filter_by(
        instance_uuid=instance_uuid, deleted=0).populate_existing().one()
    return row, jsonutils.loads(row.network_info or '[]')


def check_baseline(topology, instance, baseline):
    descriptor = copy.deepcopy(baseline)
    descriptor['snapshot'].pop('network_targets', None)
    mutation._check_baseline(topology, instance, descriptor)


def claim_ports(context, record, intent):
    """Reserve resolved candidate identities before any network send.

    Multiple definite-rejection candidates remain inside the single helper;
    no per-candidate dispatch/replay protocol is introduced.
    """
    selected = {p['id'] for p in intent['ports']}
    if record['request'].get('port_id'):
        selected.add(record['request']['port_id'])
    for other in mutation._open(context, record['instance_uuid']):
        if other.id == record['id']:
            continue
        value = mutation._dict(other)
        # Pending API requests have no authority to send yet. The first seal
        # wins under the instance barrier; counting unsealed requests would
        # make two pending callers permanently block one another.
        taken = set()
        for state in value['phases'].values():
            taken.update(p['id'] for p in state['intent']['arguments'].get(
                'ports', []))
        if selected.intersection(taken):
            common.conflict()


@db.pick_context_manager_writer
def write_network_cache(context, token_id, *, expected_revision, owner, grant,
                        change, target):
    snapshot = mutation._dict(mutation._row(context, token_id))
    current = snapshot['revision']
    _check_revision(snapshot, expected_revision, grant, 'cache_updated')
    row, topology, instance = mutation._locked(context, token_id, current,
                                              owner=owner)
    record = mutation._dict(row)
    phase, state = mutation._grant(record, grant)
    if record['kind'] not in (
        'fixed_ip_add',
        'fixed_ip_remove',
        'interface_attach',
        'interface_detach',
            'network_vif_deleted'):
        common.conflict()
    args = state['intent']['arguments']
    check_baseline(topology, instance, args['baseline'])
    output = contract.cache_output(record, change, target)
    cache, actual = _cache(context, instance.uuid)
    port_id = output['port_id']
    actual_target = contract.cache_target(actual, port_id)
    previous = state.get('local_receipts', {}).get('cache_updated')
    if previous:
        if (previous['output'] != output or
                common.digest(actual_target) != output['after_hash']):
            common.conflict()
        return record
    if (expected_revision != current or
            common.digest(actual_target) != output['before_hash']):
        common.conflict()
    if record['kind'] == 'interface_attach' and state.get(
            'local_receipts', {}).get('vif_created', {}).get('output', {}).get(
                'attachment') != change:
        common.conflict()
    if record['kind'] in contract.DETACH_KINDS and state.get(
            'local_receipts', {}).get('vif_deleted', {}).get('output', {}).get(
                'attachment') != change:
        common.conflict()
    # Merge only this port into the current cache. Another unmanaged operation
    # may have committed its independent port after the sealed preimage.
    updated = [
        vif for vif in actual if vif['id'] != port_id]
    if target is not None:
        updated.append(target)
    cache.network_info = common.canonical(updated)
    instance.updated_at = timeutils.utcnow()
    context.session.flush()
    receipt = dict(checkpoint='cache_updated', token_id=token_id, phase=phase,
        seal_hash=state['hash'], grant=grant,
        owner_generation=grant['owner_generation'],
        input_hash=common.digest(output), output_hash=common.digest(output),
        output=output, before_revision=current, committed_revision=current + 1)
    receipt['hash'] = common.digest(receipt)
    state.setdefault('local_receipts', {})['cache_updated'] = receipt
    return mutation._cas(context, row, {'phases': record['phases']})


def check_completion(context, record, topology, instance, result):
    name = contract.phase(record['kind'])
    contract.validate_result(record, name, result)
    args = record['phases'][name]['intent']['arguments']
    check_baseline(topology, instance, args['baseline'])
    receipt = record['phases'][name]['local_receipts']['cache_updated']
    unused, actual = _cache(context, instance.uuid)
    if common.digest(contract.cache_target(actual, receipt['output'][
            'port_id'])) != receipt['output']['after_hash']:
        common.conflict()
    if record['kind'] == 'interface_attach':
        state = record['phases'][name]
        attachment = result['change']
        vif_receipt = state['local_receipts']['vif_created']['output']
        vif = context.session.query(models.VirtualInterface).filter_by(
            id=vif_receipt['vif_id'], uuid=attachment['port']['id'],
            instance_uuid=instance.uuid, deleted=0).one()
        if (vif.address != '%s/%s' % (attachment['port']['mac'], vif.uuid) or
                vif.tag != attachment['tag']):
            common.conflict()
        unused, metadata = mutation._stored_metadata(context, instance.uuid)
        actual_hash = common.digest(contract.metadata_target(
            metadata, attachment['port']['mac']))
        if actual_hash != state['local_receipts']['metadata_updated'][
                'output']['after_hash']:
            common.conflict()
    elif record['kind'] in contract.DETACH_KINDS:
        state = record['phases'][name]
        released = state['local_receipts']['vif_deleted']['output']
        if context.session.query(models.VirtualInterface).filter_by(
                uuid=released['port_id'], deleted=0).first() is not None:
            common.conflict()
        unused, metadata = mutation._stored_metadata(context, instance.uuid)
        if contract.metadata_target(metadata, result['change']['port']['mac']):
            common.conflict()
    if record['kind'] in (
        'interface_attach',
        'interface_detach',
            'network_vif_deleted'):
        pci = result['change']['pci']
        if pci is not None:
            detaching = record['kind'] in contract.DETACH_KINDS
            checkpoint = 'pci_freed' if detaching else 'pci_allocated'
            output = state['local_receipts'][checkpoint]['output']
            rows = _pci_rows(context, instance, pci)
            selected = next(r for r in rows if r.id == pci['device']['id'])
            expected = [d for d in output['after']
                        if d['identity']['id'] == selected.id]
            unused, requests = _pci_requests(context, instance.uuid)
            matches = [r for r in requests if r['request_id'] ==
                       pci['request']['request_id'] or r.get('requester_id') ==
                       pci['request']['requester_id']]
            if (expected != [contract.pci_state(selected)] or
                    matches != ([] if detaching else [pci['request']])):
                common.conflict()


def _check_revision(record, expected_revision, grant, checkpoint):
    if type(expected_revision) is not int or not isinstance(grant, dict):
        common.conflict()
    previous = record['phases'].get(grant.get('phase'), {}).get(
        'local_receipts', {}).get(checkpoint, {})
    required = previous['before_revision'] if previous else record['revision']
    if expected_revision != required:
        common.conflict()


def _write_state(context, token_id, expected_revision, owner, grant,
    checkpoint):
    snapshot = mutation._dict(mutation._row(context, token_id))
    current = snapshot['revision']
    _check_revision(snapshot, expected_revision, grant, checkpoint)
    row, topology, instance = mutation._locked(context, token_id, current,
                                              owner=owner)
    record = mutation._dict(row)
    phase, state = mutation._grant(record, grant)
    if record['kind'] not in (
        'interface_attach',
        'interface_detach',
            'network_vif_deleted'):
        common.conflict()
    check_baseline(topology, instance,
        state['intent']['arguments']['baseline'])
    return row, record, phase, state, instance


def _receipt(context, row, record, phase, state, grant, name, output):
    receipt = dict(checkpoint=name, token_id=record['id'], phase=phase,
        seal_hash=state['hash'], grant=grant,
        owner_generation=grant['owner_generation'],
        input_hash=common.digest(output), output_hash=common.digest(output),
        output=output, before_revision=record['revision'],
        committed_revision=record['revision'] + 1)
    receipt['hash'] = common.digest(receipt)
    state.setdefault('local_receipts', {})[name] = receipt
    context.session.flush()
    return mutation._cas(context, row, {'phases': record['phases']})


@db.pick_context_manager_writer
def write_network_vif(context, token_id, *, expected_revision, owner, grant,
                      attachment):
    row, record, phase, state, instance = _write_state(context, token_id,
        expected_revision, owner, grant, 'vif_created')
    contract.validate_attachment(record, attachment)
    if record['kind'] != 'interface_attach':
        common.conflict()
    port_id = attachment['port']['id']
    address = '%s/%s' % (attachment['port']['mac'], port_id)
    vif = context.session.query(models.VirtualInterface).filter_by(
        uuid=port_id, deleted=0).populate_existing().first()
    previous = state.get('local_receipts', {}).get('vif_created')
    if previous:
        if (previous['output']['attachment'] != attachment or vif is None or
                vif.id != previous['output']['vif_id'] or
                vif.instance_uuid != instance.uuid or vif.address != address or
                vif.tag != attachment['tag']):
            common.conflict()
        return record
    required = {'pci_claimed'} if attachment['pci'] is not None else set()
    if (vif is not None or set(state.get('local_receipts', {})) != required or
            expected_revision != record['revision']):
        common.conflict()
    if (required and state['local_receipts']['pci_claimed'][
            'output']['pci'] != attachment['pci']):
        common.conflict()
    vif = models.VirtualInterface(uuid=port_id, address=address,
        instance_uuid=instance.uuid, tag=attachment['tag'])
    context.session.add(vif)
    context.session.flush()
    return _receipt(context, row, record, phase, state, grant, 'vif_created',
        dict(port_id=port_id, vif_id=vif.id, attachment=attachment))


@db.pick_context_manager_writer
def write_network_metadata(context, token_id, *, expected_revision, owner,
                           grant, before, after):
    row, record, phase, state, instance = _write_state(context, token_id,
        expected_revision, owner, grant, 'metadata_updated')
    receipts = state.get('local_receipts', {})
    if 'vif_created' not in receipts or 'cache_updated' not in receipts:
        common.conflict()
    attachment = receipts['vif_created']['output']['attachment']
    if not isinstance(before, str) or not isinstance(after, str):
        common.conflict()
    before, after = (common.metadata_value(jsonutils.loads(v))
                     for v in (before, after))
    extra, actual = mutation._stored_metadata(context, instance.uuid)
    mac = attachment['port']['mac']
    output = dict(port_id=attachment['port']['id'],
        before_hash=common.digest(contract.metadata_target(before, mac)),
        after_hash=common.digest(contract.metadata_target(after, mac)))
    previous = receipts.get('metadata_updated')
    if previous:
        if (previous['output'] != output or
                common.digest(contract.metadata_target(actual, mac)) !=
                output['after_hash']):
            common.conflict()
        return record
    if expected_revision != record['revision']:
        common.conflict()
    merged = contract.merge_metadata(actual, before, after, attachment)
    extra.device_metadata = common.canonical(merged) if merged else None
    return _receipt(context, row, record, phase, state, grant,
                     'metadata_updated', output)


@db.pick_context_manager_writer
def delete_network_vif(context, token_id, *, expected_revision, owner, grant,
                       attachment, verification):
    row, record, phase, state, instance = _write_state(context, token_id,
        expected_revision, owner, grant, 'vif_deleted')
    if record['kind'] not in contract.DETACH_KINDS:
        common.conflict()
    contract.validate_attachment(record, attachment)
    # Bind the complete exact selected target proof before any local release.
    contract.validate_native_proof(record, attachment, verification)
    vif = context.session.query(models.VirtualInterface).filter_by(
        uuid=attachment['port']['id'], instance_uuid=instance.uuid,
        deleted=0).populate_existing().first()
    previous = state.get('local_receipts', {}).get('vif_deleted')
    extra, actual = mutation._stored_metadata(context, instance.uuid)
    selected = contract.metadata_target(actual, attachment['port']['mac'])
    if previous:
        if (vif is not None or selected or
                previous['output']['attachment'] != attachment):
            common.conflict()
        return record
    if (vif is None or vif.tag != attachment['tag'] or
            vif.address != '%s/%s' % (attachment['port']['mac'], vif.uuid) or
            expected_revision != record['revision'] or
            state.get('local_receipts')):
        common.conflict()
    merged = copy.deepcopy(actual)
    if merged is not None:
        merged['nova_object.data']['devices'] = [
            d for d in common.metadata_devices(actual) if d not in selected]
    extra.device_metadata = common.canonical(merged) if merged else None
    output = dict(port_id=vif.uuid, vif_id=vif.id, attachment=attachment,
                  metadata_hash=common.digest([]))
    vif.soft_delete(context.session)
    return _receipt(context, row, record, phase, state, grant,
        'vif_deleted', output)


def _pci_rows(context, instance, pci):
    device = pci['device']
    node = context.session.query(models.ComputeNode).filter_by(
        id=device['compute_node_id'], deleted=0).one()
    if node.host != instance.host or node.hypervisor_hostname != instance.node:
        common.conflict()
    rows = context.session.query(models.PciDevice).filter_by(
        compute_node_id=node.id, deleted=0).populate_existing().all()
    selected = [r for r in rows if r.id == device['id']]
    if len(selected) != 1 or contract.pci_identity(selected[0]) != device:
        common.conflict()
    target = selected[0]
    return [r for r in rows if r.id == target.id or
        r.address == target.parent_addr or r.parent_addr == target.address or
        (target.parent_addr is not None and
         r.parent_addr == target.parent_addr)]


def _pci_requests(context, instance_uuid):
    extra = context.session.query(models.InstanceExtra).filter_by(
        instance_uuid=instance_uuid, deleted=0).populate_existing().one()
    return extra, jsonutils.loads(extra.pci_requests or '[]')


@db.pick_context_manager_writer
def write_network_pci(context, token_id, *, expected_revision, owner, grant,
                      stage, pci, before, after):
    from nova.pci import manager as pci_manager
    if stage not in ('claimed', 'allocated', 'freed'):
        common.conflict()
    row, record, phase, state, instance = _write_state(context, token_id,
        expected_revision, owner, grant, 'pci_' + stage)
    contract.validate_pci(record, pci)
    if stage not in ('claimed', 'allocated', 'freed') or (
            (stage == 'freed') != (record['kind'] in contract.DETACH_KINDS)):
        common.conflict()
    checkpoint = 'pci_' + stage
    output = dict(port_id=pci['request']['requester_id'], pci=pci, stage=stage,
                  before=before, after=after)
    receipts = state.get('local_receipts', {})
    rows = _pci_rows(context, instance, pci)
    selected = next(r for r in rows if r.id == pci['device']['id'])
    extra, requests = _pci_requests(context, instance.uuid)
    request_id = pci['request']['request_id']
    matches = [r for r in requests if r['request_id'] == request_id]
    previous = receipts.get(checkpoint)
    if previous:
        selected_after = [
            d for d in after if d['identity']['id'] == selected.id]
        if (previous['output'] != output or
                selected_after != [contract.pci_state(selected)] or
                matches != ([] if stage == 'freed' else [pci['request']])):
            common.conflict()
        return record
    expected_receipts = ({'pci_claimed', 'vif_created', 'cache_updated',
                          'metadata_updated'} if stage == 'allocated' else
                         ({'vif_deleted', 'cache_updated'} if stage == 'freed'
                          else set()))
    if (set(receipts) != expected_receipts or
            expected_revision != record['revision'] or
            matches != ([] if stage == 'claimed' else [pci['request']])):
        common.conflict()
    if stage == 'claimed' and any(r.get('requester_id') ==
            pci['request']['requester_id'] for r in requests):
        common.conflict()
    if stage != 'claimed':
        source = receipts[
            'vif_deleted' if stage == 'freed' else 'vif_created'][
                'output']['attachment']['pci']
        if source != pci:
            common.conflict()
    # Reuse the existing pure PciDevice transitions on detached objects.
    # Only changed status/owner/request fields are written, never a tracker's
    # unrelated dirty fields or a caller-provided generic update dictionary.
    clones = []
    for item in rows:
        values = {key: getattr(item, key) for key in objects.PciDevice.fields
                  if hasattr(item, key) and key != 'extra_info'}
        values['extra_info'] = jsonutils.loads(item.extra_info or '{}')
        clones.append(objects.PciDevice(**values))
    pci_manager.PciDevTracker._build_device_tree(clones)
    target = next(d for d in clones if d.id == selected.id)
    if stage == 'claimed':
        if target.request_id is not None or target.instance_uuid is not None:
            common.conflict()
        target.request_id = request_id
        target.claim(instance.uuid)
    elif stage == 'allocated':
        if target.request_id != request_id or target.status != 'claimed':
            common.conflict()
        target.allocate(objects.Instance(uuid=instance.uuid,
            pci_devices=objects.PciDeviceList(objects=[])))
    else:
        if (target.request_id != request_id or target.status != 'allocated' or
                target.instance_uuid != instance.uuid):
            common.conflict()
        target.free()
    old = {d.id: contract.pci_state(d) for d in rows}
    new = {d.id: contract.pci_state(d) for d in clones}
    changed = sorted(key for key in old if old[key] != new[key])
    if (before != [old[key] for key in changed] or
            after != [new[key] for key in changed] or
            selected.id not in changed):
        common.conflict()
    for item in rows:
        if item.id in changed:
            for key in contract.PCI_STATE:
                setattr(item, key, new[item.id][key])
    if stage == 'claimed':
        requests.append(pci['request'])
    elif stage == 'freed':
        requests.remove(pci['request'])
    extra.pci_requests = common.canonical(requests)
    return _receipt(context, row, record, phase, state, grant, checkpoint,
        output)
