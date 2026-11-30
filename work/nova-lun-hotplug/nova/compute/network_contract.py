# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Exact ordinary network intent and retained helper receipts."""
import copy
import ipaddress
import re

from nova.compute import device_mutation_contract as common


KINDS = ('interface_attach', 'interface_detach', 'fixed_ip_add',
         'fixed_ip_remove', 'network_vif_deleted')
DETACH_KINDS = ('interface_detach', 'network_vif_deleted')
INTERFACES = ('interface_attach',) + DETACH_KINDS


def phase(kind):
    if kind not in KINDS:
        common.conflict()
    return 'compute_' + kind


def address(value):
    try:
        return str(ipaddress.ip_address(value))
    except (TypeError, ValueError):
        common.conflict()


def request(kind, value):
    if kind == 'network_vif_deleted':
        from nova.compute import pvs_events
        return pvs_events.validate_request(kind, value)
    keys = {
        'interface_attach': ('network_id', 'port_id', 'requested_ip', 'tag'),
        'interface_detach': ('port_id',),
        'fixed_ip_add': ('network_id',),
        'fixed_ip_remove': ('address',),
    }[kind]
    common.exact(value, ('version',) + keys)
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    for key in ('network_id', 'port_id'):
        if key in value:
            if kind == 'interface_attach' and value[key] is None:
                continue
            common.uuid(value[key])
    if kind == 'interface_attach':
        if value['requested_ip'] is not None:
            address(value['requested_ip'])
        if value['tag'] is not None:
            common.identity(value['tag'])
    if (kind == 'fixed_ip_remove' and
            value['address'] != address(value['address'])):
        common.conflict()
    common.canonical(value)


def handoff(record, role, step):
    if (record['owner_role'] != 'api' or role != 'compute' or
            step != record['kind'] or record['phases']):
        common.conflict()


def port(value):
    result = dict(id=value['id'], network_id=value['network_id'],
        mac=value['mac_address'], vnic_type=value.get('binding:vnic_type',
            'normal'), host=value.get('binding:host_id') or '',
        allocation=(value.get('binding:profile') or {}).get('allocation'),
        profile=copy.deepcopy(value.get('binding:profile') or {}),
        resource_request=copy.deepcopy(value.get('resource_request') or {}),
        device_id=value.get('device_id'),
        fixed_ips=copy.deepcopy(value.get('fixed_ips', [])))
    validate_port(result)
    return result


def validate_port(value):
    common.exact(value, ('id', 'network_id', 'mac', 'vnic_type', 'host',
                        'allocation', 'device_id', 'fixed_ips', 'profile',
                        'resource_request'))
    common.uuid(value['id'])
    common.uuid(value['network_id'])
    if not isinstance(value['mac'], str) or not re.fullmatch(
            '[0-9a-f]{2}(:[0-9a-f]{2}){5}', value['mac']):
        common.conflict()
    common.identity(value['vnic_type'])
    if not isinstance(value['host'], str):
        common.conflict()
    if value['device_id'] not in ('', None):
        common.uuid(value['device_id'])
    profile = value['profile']
    if (not isinstance(profile, dict) or set(profile) - {
            'allocation', 'pci_slot', 'pci_vendor_info', 'physical_network',
            'trusted', 'card_serial_number', 'vf_num', 'pf_mac_address',
            'device_mac_address', 'capabilities'} or
            profile.get('allocation') != value['allocation']):
        common.conflict()
    if not isinstance(value['resource_request'], dict):
        common.conflict()
    if not isinstance(value['fixed_ips'], list):
        common.conflict()
    for ip in value['fixed_ips']:
        common.exact(ip, ('subnet_id', 'ip_address'))
        common.uuid(ip['subnet_id'])
        address(ip['ip_address'])
    common.canonical(value)


def cache_target(cache, port_id):
    if not isinstance(cache, list) or len(common.canonical(cache)) > 262144:
        common.conflict()
    matches = [v for v in cache if v.get('id') == port_id]
    if len(matches) > 1:
        common.conflict()
    return copy.deepcopy(matches[0]) if matches else None


def validate_intent(record, name, value):
    if name != phase(record['kind']):
        common.conflict()
    common.exact(value, ('host', 'node', 'baseline', 'cache_before', 'ports'))
    if value['host'] != record['admitted_host']:
        common.conflict()
    common.identity(value['node'])
    baseline = value['baseline']
    common.exact(baseline, ('version', 'instance_uuid', 'topology_revision',
                           'topology_hash', 'scopes', 'snapshot'))
    if (baseline['version'] != 1 or
            baseline['instance_uuid'] != record['instance_uuid'] or
            baseline['scopes'] not in (['config'], ['live', 'config'])):
        common.conflict()
    cache_target(value['cache_before'], '')
    if (record['kind'] == 'interface_attach' and
            record['request']['port_id'] and
            cache_target(value['cache_before'],
                record['request']['port_id']) is not None):
        common.conflict()
    if not isinstance(value['ports'], list):
        common.conflict()
    ids = []
    for item in value['ports']:
        validate_port(item)
        if (item['id'] in ids or
            (item['device_id'] != record['instance_uuid'] and
                record['kind'] != 'interface_attach')):
            common.conflict()
        ids.append(item['id'])
    if record['kind'] == 'network_vif_deleted':
        binding = record['request']['binding']
        if (
            not binding or
            binding['port'] is None or
            value['ports'] != [binding['port']] or
            cache_target(value['cache_before'], record['request']['tag']) !=
            binding['cache']
        ):
            common.conflict()
    common.canonical(value)


def resource_allocation(port, mappings=None):
    """Exact Neutron request quantities resolved to the selected providers."""
    request = port['resource_request']
    if not request:
        return None
    extended = 'request_groups' in request
    groups = request['request_groups'] if extended else [
        dict(request, id=port['id'])]
    if not isinstance(groups, list) or not groups:
        common.conflict()
    allocation, resolved = {}, {}
    for group in groups:
        group_id = group['id']
        common.identity(group_id)
        if mappings is not None:
            providers = mappings.get(group_id)
            if not isinstance(providers, list) or len(providers) != 1:
                common.conflict()
            provider = providers[0]
        else:
            provider = (port['allocation'].get(group_id) if extended else
                        port['allocation'])
        common.uuid(provider)
        resolved[group_id] = [provider]
        resources = group.get('resources')
        if not isinstance(resources, dict) or not resources:
            common.conflict()
        target = allocation.setdefault(provider,
            {'resources': {}})['resources']
        for rc, quantity in resources.items():
            common.identity(rc)
            if type(quantity) is not int or quantity <= 0:
                common.conflict()
            target[rc] = target.get(rc, 0) + quantity
    return dict(allocations=allocation, mappings=resolved)


def allocation_delta(before, resources, adding):
    after = copy.deepcopy(before)
    for provider, values in resources.items():
        common.uuid(provider)
        common.exact(values, ('resources',))
        current = after['allocations'].setdefault(provider, {'resources': {}})
        for rc, quantity in values['resources'].items():
            if type(quantity) is not int or quantity <= 0:
                common.conflict()
            new = current['resources'].get(rc,
                0) + quantity * (1 if adding else -1)
            if new < 0:
                common.conflict()
            if new:
                current['resources'][rc] = new
            else:
                current['resources'].pop(rc, None)
        if not current['resources']:
            del after['allocations'][provider]
    return after


PCI_IDENTITY = ('id', 'uuid', 'compute_node_id', 'address', 'vendor_id',
                'product_id', 'dev_type', 'parent_addr')
PCI_STATE = ('status', 'instance_uuid', 'request_id')


def pci_identity(device):
    return {key: getattr(device, key) for key in PCI_IDENTITY}


def pci_state(device):
    return dict(identity=pci_identity(device),
                **{key: getattr(device, key) for key in PCI_STATE})


def validate_pci(record, pci, port=None):
    if port is None:
        ports = record['phases'][phase(record['kind'])][
            'intent']['arguments']['ports']
        if len(ports) != 1:
            common.conflict()
        port = ports[0]
        bound = False
    else:
        bound = True
    if pci is None:
        if (port['vnic_type'] in ('direct', 'direct-physical', 'macvtap') or
                port['profile'].get('pci_slot')):
            common.conflict()
        return
    common.exact(pci, ('device', 'request'))
    identity, request = pci['device'], pci['request']
    common.exact(identity, PCI_IDENTITY)
    for key in ('id', 'compute_node_id'):
        if type(identity[key]) is not int or identity[key] <= 0:
            common.conflict()
    common.uuid(identity['uuid'])
    if not isinstance(identity['address'], str) or not re.fullmatch(
            r'[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]',
                identity['address']):
        common.conflict()
    common.exact(request, ('count', 'spec', 'alias_name', 'is_new',
                           'numa_policy', 'request_id', 'requester_id'))
    common.uuid(request['request_id'])
    if (request['count'] != 1 or type(request['count']) is not int or
            request['requester_id'] != port['id'] or
            request['alias_name'] is not None or
            request['is_new'] is not False or
            not isinstance(request['spec'], list) or not request['spec'] or
            port['vnic_type'] not in ('direct', 'direct-physical',
                'macvtap') or
            identity['dev_type'] != ('type-PF' if port['vnic_type'] ==
                                    'direct-physical' else 'type-VF')):
        common.conflict()
    if bound and (port['profile'].get('pci_slot') != identity['address'] or
            port['profile'].get('pci_vendor_info') != '%s:%s' % (
                identity['vendor_id'], identity['product_id'])):
        common.conflict()
    common.canonical(pci)


def validate_ip_payload(record, before, payload, subnet_id):
    validate_port(before)
    args = record['phases'][phase(record['kind'])]['intent']['arguments']
    if (before not in args['ports'] or
            before['device_id'] != record['instance_uuid']):
        common.conflict()
    request = record['request']
    if record['kind'] == 'fixed_ip_add':
        common.uuid(subnet_id)
        if (before['network_id'] != request['network_id'] or
                payload != before['fixed_ips'] + [{'subnet_id': subnet_id}]):
            common.conflict()
    elif record['kind'] == 'fixed_ip_remove':
        expected = [ip for ip in before['fixed_ips']
                    if address(ip['ip_address']) != request['address']]
        if (subnet_id is not None or expected == before['fixed_ips'] or
                payload != expected):
            common.conflict()
    else:
        common.conflict()


def validate_ip_change(record, change):
    common.exact(change, ('before', 'after', 'payload', 'subnet_id'))
    before, after = change['before'], change['after']
    validate_ip_payload(record, before, change['payload'], change['subnet_id'])
    validate_port(after)
    if any(before[k] != after[k] for k in before if k != 'fixed_ips'):
        common.conflict()
    if record['kind'] == 'fixed_ip_add':
        remaining = copy.deepcopy(after['fixed_ips'])
        for ip in before['fixed_ips']:
            if ip not in remaining:
                common.conflict()
            remaining.remove(ip)
        if (len(remaining) != 1 or
                remaining[0]['subnet_id'] != change['subnet_id']):
            common.conflict()
    elif record['kind'] == 'fixed_ip_remove':
        if after['fixed_ips'] != change['payload']:
            common.conflict()


def cache_output(record, change, after):
    attaching = record['kind'] == 'interface_attach'
    detaching = record['kind'] in DETACH_KINDS
    if attaching or detaching:
        validate_attachment(record, change)
        port = change['port']
    else:
        validate_ip_change(record, change)
        port = change['after']
    args = record['phases'][phase(record['kind'])]['intent']['arguments']
    before = cache_target(args['cache_before'], port['id'])
    if detaching:
        if after is not None or before is None:
            common.conflict()
        return dict(port_id=port['id'], before_hash=common.digest(before),
            after_hash=common.digest(None), change_hash=common.digest(change))
    if (not attaching and before is None) or after is None:
        common.conflict()
    if attaching and before is not None:
        common.conflict()
    if (after.get('id') != port['id'] or after.get('address') != port['mac'] or
            (after.get('network') or {}).get('id') != port['network_id'] or
            after.get('vnic_type') != port['vnic_type'] or
            (after.get('profile') or {}) != port['profile']):
        common.conflict()
    if (type(after.get('preserve_on_delete')) is not bool or
            after['preserve_on_delete'] != (change['preexisting'] if attaching
                else before.get('preserve_on_delete'))):
        common.conflict()
    ips = [address(ip['address']) for subnet in after['network']['subnets']
           for ip in subnet.get('ips', [])]
    if sorted(ips) != sorted(address(ip['ip_address'])
                             for ip in port['fixed_ips']):
        common.conflict()
    return dict(port_id=port['id'], before_hash=common.digest(before),
        after_hash=common.digest(after), change_hash=common.digest(change))


def local_chain(record, grant):
    state = record['phases'][grant['phase']]
    receipts = state.get('local_receipts', {})
    allowed = (('pci_claimed', 'vif_created', 'cache_updated',
        'metadata_updated',
                'pci_allocated')
               if record['kind'] == 'interface_attach' else
               (('vif_deleted', 'cache_updated',
                   'pci_freed') if record['kind'] in
                DETACH_KINDS else ('cache_updated',)))
    if set(receipts) - set(allowed):
        common.conflict()
    cursor = grant['revision']
    last = None
    for name in allowed:
        if name not in receipts:
            continue
        last = receipts[name]
        common.exact(last, ('checkpoint', 'token_id', 'phase', 'seal_hash',
            'grant', 'owner_generation', 'input_hash', 'output_hash', 'output',
            'before_revision', 'committed_revision', 'hash'))
        expected = dict(checkpoint=name, token_id=record['id'],
            phase=grant['phase'], seal_hash=state['hash'], grant=grant,
            owner_generation=grant['owner_generation'], before_revision=cursor,
            committed_revision=cursor + 1)
        if (any(last[k] != value for k, value in expected.items()) or
                last['hash'] != common.digest({k: v for k, v in last.items()
                                              if k != 'hash'}) or
                last['input_hash'] != common.digest(last['output']) or
                last['output_hash'] != common.digest(last['output'])):
            common.conflict()
        keys = dict(vif_created=('port_id', 'vif_id', 'attachment'),
            vif_deleted=('port_id', 'vif_id', 'attachment', 'metadata_hash'),
            cache_updated=('port_id', 'before_hash', 'after_hash',
                'change_hash'),
            metadata_updated=('port_id', 'before_hash',
                'after_hash')).get(name)
        if name.startswith('pci_'):
            keys = ('port_id', 'pci', 'stage', 'before', 'after')
        common.exact(last['output'], keys)
        common.uuid(last['output']['port_id'])
        cursor += 1
    if cursor != record['revision'] - (state['state'] == 'CONFIRMED'):
        common.conflict()
    return last


def validate_result(record, name, result):
    if record['kind'] in INTERFACES:
        return validate_attach_result(record, result)
    if name != phase(record['kind']):
        common.conflict()

    common.exact(result, ('change', 'cache_receipt_hash', 'verification'))
    validate_ip_change(record, result['change'])
    state = record['phases'][name]
    receipt = local_chain(record, state['grant'])
    if (receipt is None or receipt['hash'] != result['cache_receipt_hash'] or
            receipt['output']['change_hash'] != common.digest(result[
                'change']) or
            receipt['output']['port_id'] !=
            result['change']['after']['id']):
        common.conflict()
    verification = result['verification']
    common.exact(verification, ('kind', 'baseline_hash', 'result_hash',
        'scopes'))
    baseline = state['intent']['arguments']['baseline']
    if (verification['kind'] != 'network_no_change' or
            verification['baseline_hash'] != common.digest(baseline) or
            verification['result_hash'] != common.digest(baseline[
                'snapshot']) or
            verification['scopes'] != baseline['scopes']):
        common.conflict()


def validate_attachment(record, value):
    common.exact(value, ('port', 'preexisting', 'tag', 'resources', 'pci'))
    validate_port(value['port'])
    request = record['request']
    if record['kind'] in DETACH_KINDS:
        args = record['phases'][phase(record['kind'])]['intent']['arguments']
        vif = cache_target(args['cache_before'], request['port_id'])
        if (value['port'] not in args['ports'] or
                value['port']['id'] != request['port_id'] or vif is None or
                type(value['preexisting']) is not bool or
                value['preexisting'] != bool(vif.get('preserve_on_delete')) or
                value['resources'] != resource_allocation(value['port'])):
            common.conflict()
        validate_pci(record, value['pci'], value['port'])
        return
    if (record['kind'] != 'interface_attach' or
            type(value['preexisting']) is not bool or
            value['preexisting'] != bool(request['port_id']) or
            (request['port_id'] is not None and
             value['port']['id'] != request['port_id']) or
            (request['network_id'] is not None and
             value['port']['network_id'] != request['network_id']) or
            value['port']['device_id'] != record['instance_uuid'] or
            value['port']['host'] != record['admitted_host'] or
            value['tag'] != request['tag']):
        common.conflict()
    if request['requested_ip'] is not None and address(
            request['requested_ip']) not in [address(ip['ip_address'])
                for ip in value['port']['fixed_ips']]:
        common.conflict()
    # Extended alongside the actual PCI/Placement consumers, never inferred
    # from a boolean 'attached' return.
    if value['resources'] != resource_allocation(value['port']):
        common.conflict()
    validate_pci(record, value['pci'], value['port'])


def validate_placement(record, resources, proof):
    if resources is None:
        if proof is not None:
            common.conflict()
        return
    common.exact(proof, ('consumer', 'before', 'after', 'adding'))
    if (proof['consumer'] != record['instance_uuid'] or
            type(proof['adding']) is not bool or
            proof['adding'] != (record['kind'] == 'interface_attach')):
        common.conflict()
    before = proof['before']
    common.exact(before, ('allocations', 'consumer_generation', 'project_id',
                           'user_id'))
    if (before['project_id'] != record['project_id'] or
            (before['consumer_generation'] is not None and
             (type(before['consumer_generation']) is not int or
              before['consumer_generation'] < 0))):
        common.conflict()
    common.identity(before['user_id'])
    if not isinstance(before['allocations'], dict):
        common.conflict()
    for provider, allocation in before['allocations'].items():
        common.uuid(provider)
        if set(allocation) not in ({'resources'}, {'resources', 'generation'}):
            common.conflict()
        if 'generation' in allocation and (
                type(allocation['generation']) is not int or
                allocation['generation'] < 0):
            common.conflict()
        for resource, amount in allocation['resources'].items():
            common.identity(resource)
            if type(amount) is not int or amount <= 0:
                common.conflict()
    if proof['after'] != allocation_delta(before, resources['allocations'],
                                          proof['adding']):
        common.conflict()
    common.canonical(proof)


def metadata_target(value, mac):
    entries = [d for d in common.metadata_devices(value)
        if d.get('nova_object.name') == 'NetworkInterfaceMetadata' and
        d.get('nova_object.data', {}).get('mac') == mac]
    if len(entries) > 1:
        common.conflict()
    return entries


def merge_metadata(actual, before, after, attachment):
    mac = attachment['port']['mac']
    old, new = metadata_target(before, mac), metadata_target(after, mac)
    if metadata_target(actual, mac) != old or old:
        common.conflict()
    if attachment['tag'] and (len(new) != 1 or
            new[0]['nova_object.data'].get('tags') != [attachment['tag']]):
        common.conflict()
    for entry in new:
        common.exact(entry, ('nova_object.name', 'nova_object.namespace',
                            'nova_object.version', 'nova_object.data'))
        if (entry['nova_object.namespace'] != 'nova' or
                entry['nova_object.version'] != '1.2' or
                set(entry['nova_object.data']) - {
                    'mac', 'bus', 'tags', 'vlan', 'vf_trusted'}):
            common.conflict()
    merged = copy.deepcopy(actual if actual is not None else after)
    if merged is not None:
        merged['nova_object.data']['devices'] = [
            copy.deepcopy(d) for d in common.metadata_devices(actual)
            if d not in old] + copy.deepcopy(new)
    return merged


def validate_attach_result(record, result):
    common.exact(result, ('change', 'cache_receipt_hash',
                          'metadata_receipt_hash', 'verification', 'vif',
                          'placement', 'pci_receipt_hash'))
    validate_attachment(record, result['change'])
    validate_placement(record, result['change']['resources'],
        result['placement'])
    phase_name = phase(record['kind'])
    state = record['phases'][phase_name]
    local_chain(record, state['grant'])
    receipts = state.get('local_receipts', {})
    detaching = record['kind'] in DETACH_KINDS
    expected = ({'vif_deleted', 'cache_updated'} if detaching else
                {'vif_created', 'cache_updated', 'metadata_updated'})
    pci = result['change']['pci']
    final_pci = 'pci_freed' if detaching else 'pci_allocated'
    if pci is not None:
        expected.add(final_pci)
        if not detaching:
            expected.add('pci_claimed')
    if set(receipts) != expected:
        common.conflict()
    vif_receipt = receipts['vif_deleted' if detaching else 'vif_created']
    metadata_receipt = (vif_receipt if detaching else
                        receipts['metadata_updated'])
    if pci is not None:
        if (receipts[final_pci]['hash'] != result['pci_receipt_hash'] or
                receipts[final_pci]['output']['pci'] != pci):
            common.conflict()
    elif result['pci_receipt_hash'] is not None:
        common.conflict()
    if (vif_receipt['output']['attachment'] != result['change'] or
            receipts['cache_updated']['hash'] !=
            result['cache_receipt_hash'] or
            receipts['cache_updated']['output']['after_hash'] !=
            common.digest(result['vif']) or
            metadata_receipt['hash'] != result['metadata_receipt_hash']):
        common.conflict()
    validate_native_proof(record, result['change'], result['verification'])


def validate_native_proof(record, attachment, proof):
    from nova.virt.libvirt import device_mutation as descriptors
    state = record['phases'][phase(record['kind'])]
    baseline = state['intent']['arguments']['baseline']
    common.exact(proof, ('kind', 'baseline_hash', 'result_hash', 'binding',
                        'delta', 'scopes', 'config_hash'))
    port = attachment['port']
    if (proof['kind'] != ('interface_detach' if record['kind'] in
                DETACH_KINDS else record['kind']) or
            proof['binding'] != dict(port_id=port['id'], mac=port['mac']) or
            proof['baseline_hash'] != common.digest(baseline) or
            proof['scopes'] != baseline['scopes']):
        common.conflict()
    for key in ('result_hash', 'config_hash'):
        if (not isinstance(proof[key], str) or
                not re.fullmatch('[0-9a-f]{64}', proof[key])):
            common.conflict()
    identity = proof['delta'].get('identity')
    if identity != 'interface:' + port['mac']:
        pci = attachment['pci']
        if pci is None:
            common.conflict()
        parts = re.split('[:.]', pci['device']['address'])
        if identity != 'hostdev:pci:' + ':'.join(
                str(int(v, 16)) for v in parts):
            common.conflict()
    detaching = record['kind'] in DETACH_KINDS
    if detaching:
        after = copy.deepcopy(baseline['snapshot'])
        targets = (after['network_targets']
                   if baseline['topology_revision'] is not None else
                   after['ordinary']['network_targets'])
        for scope in baseline['scopes']:
            selected = targets[scope].get(identity)
            if (selected is None or selected['delta'] != proof['delta'] or
                    selected['config_hash'] != proof['config_hash']):
                common.conflict()
        if baseline['topology_revision'] is not None:
            if (after['devices'].get(proof['delta']['identity']) !=
                    proof['delta']):
                common.conflict()
        after['devices'].pop(proof['delta']['identity'], None)
    elif baseline['topology_revision'] is not None:
        descriptors.validate_delta(baseline, proof['delta'])
        after = copy.deepcopy(baseline['snapshot'])
        after['devices'][proof['delta']['identity']] = proof['delta']
    else:
        descriptors.validate_delta(baseline, proof['delta'])
        after = copy.deepcopy(baseline['snapshot'])
        after['devices'][proof['delta']['identity']] = proof['delta']
    if proof['result_hash'] != common.digest(after):
        common.conflict()
