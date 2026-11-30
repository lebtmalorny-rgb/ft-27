# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Pure ordinary frontend observations; no native sends or outcome inference.

Callers capture under their instance UUID lock and retain the baseline in the
helper seal. Source expectations come from a trusted storage adapter, never a
tenant claim or the target name. NIC support here is validation only.
"""
import copy
import re

from lxml import etree

from nova.compute import device_mutation_contract as contract
from nova import exception
from nova.virt.libvirt import lun_topology as lun

conflict = contract.conflict


def _serialized_address(element):
    """Canonical XML attributes, distinct from the comparison tuple key."""
    values = dict(lun._semantic_address(element))
    if values['type'] == 'usb':
        # _semantic_address represents the dotted endpoint as a tuple string.
        # Persist actual XML spelling so _address/_same_device can read it.
        values['port'] = '.'.join(str(n) for n in lun._address(element)[2])
    return values


def _ports(values):
    result = []
    for value in values:
        node = etree.fromstring(value.encode())
        for child in [node] + list(node):
            attributes = (_serialized_address(child)
                          if child.tag == 'address' else
                          lun._controller_attributes(child))
            child.attrib.clear()
            child.attrib.update(sorted(attributes.items()))
        result.append(etree.tostring(node, encoding='unicode'))
    return sorted(result)


def snapshot(xml):
    machine, devices, pci, usb = lun._snapshot(xml)
    for desc in devices.values():
        desc['address'] = _serialized_address(
            etree.Element('address', **desc['address']))
    return dict(machine=machine, devices=devices,
                pci_controllers=_ports(pci), usb_controllers=_ports(usb))


def topology_preimage(topology):
    return {k: copy.deepcopy(topology[k]) for k in (
        'machine', 'controllers', 'allocations', 'preserved_devices')}


def _observations(observations, scopes):
    if not isinstance(observations, dict) or set(observations) != set(scopes):
        conflict()
    snapshots = [snapshot(observations[k]) for k in scopes]
    if any(s != snapshots[0] for s in snapshots[1:]):
        conflict()
    return snapshots[0]


def capture(instance_uuid, observations, *, running, topology):
    if type(running) is not bool:
        conflict()
    scopes = ['live', 'config'] if running else ['config']
    current = _observations(observations, scopes)
    if current['machine']['uuid'] != instance_uuid:
        conflict()
    if topology is not None:
        machine = topology['machine']
        if (topology['instance_uuid'] != instance_uuid or not machine or
                {k: machine[k] for k in current['machine']} !=
                current['machine'] or
                _ports(machine['pci_controllers']) !=
                current['pci_controllers'] or
                _ports(machine['usb_controllers']) !=
                current['usb_controllers']):
            conflict()
        saved = {d['identity']: d for d in topology['preserved_devices']}
        if (len(saved) != len(topology['preserved_devices']) or
                not lun._same_devices(saved, current['devices'])):
            conflict()
        for controller in topology['controllers']:
            desc = saved.get('controller:scsi:%s' % controller['index'])
            address = dict(type='pci', **{
                k: str(v) for k, v in controller['pci_address'].items()})
            if (not desc or desc['alias'] != controller['alias'] or
                    desc['model'] != controller['model'] or
                    lun._semantic_address(etree.Element(
                        'address', **address)) !=
                    lun._semantic_address(etree.Element(
                        'address', **desc['address']))):
                conflict()
        for allocation in topology['allocations'].values():
            matching = [d for d in saved.values()
                        if d['alias'] == allocation['alias']]
            address = dict(type='drive', **{k: str(allocation[k]) for k in (
                'controller', 'bus', 'target', 'unit')})
            if (len(matching) != 1 or
                    matching[0]['shape'].get('device') != 'lun' or
                    matching[0]['shape'].get('target', {}).get('bus') !=
                    'scsi' or
                    lun._semantic_address(etree.Element(
                        'address', **address)) != lun._semantic_address(
                            etree.Element(
                                'address', **matching[0]['address']))):
                conflict()
    current['scope_hashes'] = {
        scope: _ordinary_hash(_ordinary_root(observations[scope]))
        for scope in scopes}
    return dict(version=1, instance_uuid=instance_uuid,
                topology_revision=topology['revision'] if topology else None,
                topology_hash=contract.digest(topology_preimage(topology))
                if topology else None, scopes=scopes, snapshot=current)


def _ordinary_root(xml):
    try:
        root = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
        if root.find('devices') is None or not root.findtext('uuid'):
            conflict()
        return root
    except (ValueError, TypeError, etree.XMLSyntaxError):
        conflict()


def _ordinary_hash(root):
    # Hash each scope independently: live XML can legitimately contain runtime
    # fields absent from persistent config. Neither XML nor sources enter the
    # durable result; all unchanged input is nevertheless compared exactly.
    root = copy.deepcopy(root)
    for address in root.findall('.//address'):
        try:
            address.attrib.update(_serialized_address(address))
        except exception.LunHotplugUnsupported:
            # An unrelated unmanaged device can use another address family.
            # Keep its exact bytes meaningful without applying LUN policy.
            pass
    return contract.digest(etree.tostring(root, method='c14n').decode())


def _domain_hash(root):
    return contract.digest(dict(uuid=root.findtext('uuid'),
        name=root.findtext('name'), attributes=dict(root.attrib),
        os=etree.tostring(root.find('os'), method='c14n').decode()
        if root.find('os') is not None else None))


def _target_mode(baseline):
    return baseline['snapshot'].get('ordinary', {}).get(
        'proof_mode') == 'target_v1'


def _target_hash(root, target):
    disks = [d for d in root.findall('./devices/disk')
             if d.find('target') is not None and
             d.find('target').get('dev') == target]
    if len(disks) != 1:
        conflict()
    return _ordinary_hash(disks[0])


def _check_domain(baseline, root, scope):
    if _domain_hash(root) != baseline['snapshot']['ordinary'][
            'domain_hashes'][scope]:
        conflict()


def capture_unmanaged(instance_uuid, observations, *, running):
    """Target-only proof without imposing the managed LUN machine/layout."""
    if type(running) is not bool:
        conflict()
    scopes = ['live', 'config'] if running else ['config']
    if not isinstance(observations, dict) or set(observations) != set(scopes):
        conflict()
    hashes, domains, targets = {}, {}, None
    for scope in scopes:
        root = _ordinary_root(observations[scope])
        if root.findtext('uuid') != instance_uuid:
            conflict()
        current = [d.find('target').get('dev')
                   for d in root.findall('./devices/disk')
                   if d.find('target') is not None]
        if len(current) != len(set(current)):
            conflict()
        if targets is not None and set(targets) != set(current):
            conflict()
        targets = sorted(current)
        hashes[scope] = _ordinary_hash(root)
        domains[scope] = _domain_hash(root)
    snap = dict(machine={'uuid': instance_uuid}, devices={},
        pci_controllers=[], usb_controllers=[],
        ordinary=dict(scope_hashes=hashes, disk_targets=targets,
                      proof_mode='target_v1', domain_hashes=domains,
                      target_hashes={}))
    return dict(version=1, instance_uuid=instance_uuid, topology_revision=None,
                topology_hash=None, scopes=scopes, snapshot=snap)


def _ordinary_addition(baseline, observations, target):
    if set(observations) != set(baseline['scopes']):
        conflict()
    ordinary = baseline['snapshot']['ordinary']
    if (baseline['topology_revision'] is not None or
            baseline['topology_hash'] is not None or
            target in ordinary['disk_targets']):
        conflict()
    delta = None
    for scope in baseline['scopes']:
        root = _ordinary_root(observations[scope])
        matches = [d for d in root.findall('./devices/disk')
                   if d.find('target') is not None and
                   d.find('target').get('dev') == target]
        if len(matches) != 1:
            conflict()
        disk = matches[0]
        address = disk.find('address')
        if address is None:
            conflict()
        occupied = lun._occupancy(disk, address)
        for dev in root.find('devices'):
            other = dev.find('address')
            if dev is disk or other is None:
                continue
            try:
                if lun._occupancy(dev, other) == occupied:
                    conflict()
            except exception.LunHotplugUnsupported:
                # An unrelated address family cannot occupy the new disk's
                # supported address. Same-family ambiguity must fail closed.
                if other.get('type') == address.get('type'):
                    conflict()
        alias = disk.find('alias')
        alias = alias.get('name') if alias is not None else None
        if alias and not alias.startswith('ua-'):
            alias = None
        current = dict(identity='disk:' + target,
            address=_serialized_address(address), model=disk.get('model'),
            alias=alias, shape=lun._shape(disk))
        if delta is not None and current != delta:
            conflict()
        delta = current
        root.find('devices').remove(disk)
        if _target_mode(baseline):
            _check_domain(baseline, root, scope)
        elif _ordinary_hash(root) != ordinary['scope_hashes'][scope]:
            conflict()
    after = copy.deepcopy(baseline['snapshot'])
    after['devices'][delta['identity']] = delta
    return after, delta


def _addition(baseline, observations, identity):
    before = baseline['snapshot']
    after = _observations(observations, baseline['scopes'])
    if (before['machine'] != after['machine'] or
            before['pci_controllers'] != after['pci_controllers'] or
            before['usb_controllers'] != after['usb_controllers'] or
            identity in before['devices'] or
            set(after['devices']) != set(before['devices']) | {identity} or
            any(not lun._same_device(d, after['devices'][k])
                for k, d in before['devices'].items())):
        conflict()
    if 'scope_hashes' in before:
        kind, value = identity.split(':', 1)
        tag, attribute = ('target', 'dev') if kind == 'disk' else (
            'mac', 'address')
        for scope in baseline['scopes']:
            root = _ordinary_root(observations[scope])
            matching = [d for d in root.findall('./devices/' + kind)
                        if d.find(tag) is not None and
                        d.find(tag).get(attribute) == value]
            if len(matching) != 1:
                conflict()
            root.find('devices').remove(matching[0])
            if _ordinary_hash(root) != before['scope_hashes'][scope]:
                conflict()
        after['scope_hashes'] = copy.deepcopy(before['scope_hashes'])
    return after, after['devices'][identity]


def _source(disk):
    source = disk.find('source')
    if source is None:
        conflict()
    return dict(type=disk.get('type'), attributes=dict(source.attrib),
                children=[dict(tag=c.tag, attributes=dict(c.attrib))
                          for c in source])


def disk_attach(baseline, observations, binding, expected_source, *,
                connection_info=None):
    return _disk_attach(baseline, observations, binding, expected_source,
                        connection_info, legacy=False)


def disk_attach_legacy(baseline, observations, binding, expected_source, *,
                       connection_info):
    return _disk_attach(baseline, observations, binding, expected_source,
                        connection_info, legacy=True)


def _disk_attach(baseline, observations, binding, expected_source,
                 connection_info, legacy):
    contract.exact(binding, ('bdm_uuid', 'volume_id', 'attachment_id',
                            'device_name', 'device_type', 'disk_bus',
                            'connection_info_hash'))
    for k in ('bdm_uuid', 'volume_id'):
        contract.uuid(binding[k])
    if legacy:
        if binding['attachment_id'] is not None:
            conflict()
    else:
        contract.uuid(binding['attachment_id'])
    if (not isinstance(binding['device_name'], str) or
            not binding['device_name'].startswith('/dev/') or
            binding['device_type'] not in (None, 'disk', 'cdrom') or
            not re.fullmatch('[0-9a-f]{64}', binding['connection_info_hash'])):
        conflict()
    target = binding['device_name'][5:]
    if 'ordinary' in baseline['snapshot']:
        after, delta = _ordinary_addition(baseline, observations, target)
    else:
        after, delta = _addition(baseline, observations, 'disk:' + target)
    readonly = binding['device_type'] == 'cdrom'
    if connection_info is not None:
        if contract.digest(connection_info) != binding['connection_info_hash']:
            conflict()
        readonly = contract.disk_readonly(binding['device_type'],
                                          connection_info)
    for xml in observations.values():
        root = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
        disks = [d for d in root.findall('./devices/disk')
                 if d.find('target') is not None and
                 d.find('target').get('dev') == target]
        if len(disks) != 1:
            conflict()
        disk = disks[0]
        if (disk.get('device') != (binding['device_type'] or 'disk') or
                (binding['disk_bus'] is not None and
                 disk.find('target').get('bus') != binding['disk_bus']) or
                (disk.find('readonly') is not None) != readonly):
            conflict()
        if expected_source['type'] in ('file', 'block'):
            # libvirt may assign a blockdev index in live XML. Validate its
            # domain-wide uniqueness while keeping the actual source exact.
            _indexed_file_block(root, disk, expected_source)
        elif _source(disk) != expected_source:
            conflict()
    if expected_source['type'] not in ('file', 'block', 'network'):
        conflict()
    return dict(kind='disk_attach_legacy' if legacy else 'disk_attach',
                baseline_hash=contract.digest(baseline),
                result_hash=contract.digest(after), delta=delta,
                binding=copy.deepcopy(binding), scopes=baseline['scopes'][:],
                source_hash=contract.digest(expected_source),
                readonly=readonly)


def capture_disk_detach(instance_uuid, observations, binding, expected_source,
                        *, running, topology, connection_info=None,
                        frontend=None):
    return _capture_disk_detach(instance_uuid, observations, binding,
        expected_source, running=running, topology=topology,
        connection_info=connection_info, frontend=frontend)


def capture_rbd_resize(instance_uuid, observations, binding, expected_source,
                       *, running, topology, connection_info):
    from nova.virt.libvirt import ordinary_rbd_resize
    relation = ordinary_rbd_resize.expected(connection_info, expected_source)
    return _capture_disk_detach(instance_uuid, observations, binding,
        expected_source, running=running, topology=topology,
        connection_info=connection_info, rbd_resize=relation)


def capture_file_block_resize(instance_uuid, observations, binding, expected_source,
                              *, running, topology, connection_info):
    from nova.compute import pvs_resize
    if (connection_info.get('driver_volume_type') not in ('nfs', 'iscsi', 'fibre_channel') or
            expected_source != pvs_resize.source(connection_info) or
            expected_source['type'] not in ('file', 'block') or expected_source['children']):
        conflict()
    return _capture_disk_detach(instance_uuid, observations, binding,
        expected_source, running=running, topology=topology,
        connection_info=connection_info, indexed_resize=copy.deepcopy(expected_source))


def capture_nfs_swap_detach(instance_uuid, observations, binding, expected_source,
                            *, running, topology, connection_info, frontend):
    from nova.compute import pvs_resize
    if (topology is not None or frontend is None or connection_info.get('driver_volume_type') != 'nfs' or
            expected_source != pvs_resize.source(connection_info)):
        conflict()
    return _capture_disk_detach(instance_uuid, observations, binding,
        expected_source, running=running, topology=topology, connection_info=connection_info,
        frontend=frontend, indexed_resize=copy.deepcopy(expected_source))


def capture_nfs_attach_detach(instance_uuid, observations, binding, expected_source,
                              *, running, topology, connection_info, frontend):
    from nova.compute import pvs_resize
    if (frontend is not None or connection_info.get('driver_volume_type') != 'nfs' or
            expected_source != pvs_resize.source(connection_info)):
        conflict()
    return _capture_disk_detach(instance_uuid, observations, binding,
        expected_source, running=running, topology=topology, connection_info=connection_info,
        indexed_resize=copy.deepcopy(expected_source))


def _indexed_file_block(root, disk, expected):
    from nova.virt.libvirt import ordinary_swap_xml
    ordinary_swap_xml._indices(root)
    source = ordinary_swap_xml._single(disk, 'source', True)
    if len(source) or source.text and source.text.strip() or disk.find('auth') is not None:
        conflict()
    actual = _source(disk)
    ordinary_swap_xml._index(actual['attributes'].pop('index', None))
    if actual != expected:
        conflict()


def _capture_disk_detach(instance_uuid, observations, binding, expected_source,
                        *, running, topology, connection_info=None,
                        frontend=None, rbd_resize=None, indexed_resize=None):
    """Bind the seen target and whole remaining frontend before any removal."""
    baseline = (capture_unmanaged(instance_uuid, observations, running=running)
                if topology is None else capture(instance_uuid, observations,
                    running=running, topology=topology))
    contract.exact(binding, ('bdm_uuid', 'volume_id', 'attachment_id',
        'device_name', 'device_type', 'disk_bus', 'connection_info_hash'))
    for name in ('bdm_uuid', 'volume_id'):
        contract.uuid(binding[name])
    if binding['attachment_id'] is not None:
        contract.uuid(binding['attachment_id'])
    if (not isinstance(binding['device_name'], str) or
            not binding['device_name'].startswith('/dev/') or
            binding['device_type'] not in (None, 'disk', 'cdrom')):
        conflict()
    readonly = binding['device_type'] == 'cdrom'
    if connection_info is not None:
        if contract.digest(connection_info) != binding['connection_info_hash']:
            conflict()
        readonly = contract.disk_readonly(
            binding['device_type'], connection_info)
    if frontend is not None:
        from nova.compute import ordinary_nvme_swap
        if topology is not None:
            conflict()
        full_binding = dict(instance_uuid=instance_uuid, uuid=binding['bdm_uuid'],
            volume_id=binding['volume_id'], attachment_id=binding['attachment_id'],
            device_name=binding['device_name'])
        for xml in observations.values():
            ordinary_nvme_swap.frontend_disk(frontend, full_binding, xml)
    target, hashes, delta = binding['device_name'][5:], {}, None
    for scope in baseline['scopes']:
        root = _ordinary_root(observations[scope])
        found = [d for d in root.findall('./devices/disk')
                 if d.find('target') is not None and
                 d.find('target').get('dev') == target]
        if len(found) != 1:
            conflict()
        disk = found[0]
        if rbd_resize is not None:
            from nova.virt.libvirt import ordinary_rbd_resize
            ordinary_rbd_resize.check(root, disk, rbd_resize)
        elif indexed_resize is not None:
            _indexed_file_block(root, disk, indexed_resize)
        elif _source(disk) != expected_source:
            conflict()
        if (disk.get('device') != (binding['device_type'] or 'disk') or
                (disk.find('readonly') is not None) != readonly or
                (binding['disk_bus'] is not None and
                 disk.find('target').get('bus') != binding['disk_bus'])):
            conflict()
        alias = disk.find('alias')
        alias = alias.get('name') if alias is not None else None
        current = dict(identity='disk:' + target,
            address=_serialized_address(disk.find('address')),
            alias=alias if alias and alias.startswith('ua-') else None,
            model=disk.get('model'), shape=lun._shape(disk))
        if delta is not None and current != delta:
            conflict()
        delta = current
        if _target_mode(baseline):
            baseline['snapshot']['ordinary']['target_hashes'].setdefault(
                target, {})[scope] = _target_hash(root, target)
        root.find('devices').remove(disk)
        hashes[scope] = _ordinary_hash(root)
    baseline['snapshot']['devices'][delta['identity']] = delta
    baseline['snapshot']['removal'] = dict(binding=copy.deepcopy(binding),
        scope_hashes=hashes, source_hash=contract.digest(expected_source),
        readonly=readonly)
    if frontend is not None:
        baseline['snapshot']['removal']['frontend'] = copy.deepcopy(frontend)
    return baseline


def _source_free(xml, target, target_only=False):
    root = _ordinary_root(xml)
    disks = [d for d in root.findall('./devices/disk')
             if d.find('target') is not None and
             d.find('target').get('dev') == target]
    if len(disks) != 1:
        conflict()
    disk = disks[0]
    sources = disk.findall('source')
    if len(sources) != 1 or disk.find('mirror') is not None:
        conflict()
    source = _source(disk)
    disk.remove(sources[0])
    return _ordinary_hash(disk if target_only else root), source


def capture_disk_replacement(instance_uuid, observations, binding,
                             expected_source, *, running, topology,
                             connection_info=None):
    before = capture_disk_detach(instance_uuid, observations, binding,
        expected_source, running=running, topology=topology,
        connection_info=connection_info)
    target = binding['device_name'][5:]
    hashes = {scope: _source_free(xml, target)[0]
              for scope, xml in observations.items()}
    result = dict(before=before, source_free_hashes=hashes)
    if _target_mode(before):
        result.update(proof_mode='target_v1', target_source_free_hashes={
            scope: _source_free(xml, target, target_only=True)[0]
            for scope, xml in observations.items()})
    return result


def disk_replace(baseline, observations, expected_source):
    before = baseline['before']
    if set(observations) != set(before['scopes']):
        conflict()
    original = before['snapshot']['removal']
    target = original['binding']['device_name'][5:]
    for scope, xml in observations.items():
        target_only = baseline.get('proof_mode') == 'target_v1'
        digest, source = _source_free(xml, target, target_only=target_only)
        hashes = (baseline['target_source_free_hashes'] if target_only
                  else baseline['source_free_hashes'])
        if target_only:
            _check_domain(before, _ordinary_root(xml), scope)
        if (digest != hashes[scope] or
                source != expected_source):
            conflict()
    return dict(kind='disk_replace', baseline_hash=contract.digest(baseline),
        descriptor=copy.deepcopy(
            before['snapshot']['devices']['disk:' + target]),
        scopes=before['scopes'][:], old_source_hash=original['source_hash'],
        new_source_hash=contract.digest(expected_source),
        readonly=original['readonly'])


def copy_ready(xml, target, expected_source, status):
    # Job identity is the retained, known copy launch on this exact target,
    # after a successful no-job preflight. Absence never proves completion.
    if (status is None or status.job != 2 or
            type(status.cur) is not int or type(
        status.end) is not int or status.cur < 0 or status.end < status.cur):
        conflict()
    if status.cur != status.end or not status.end:
        return False
    root = _ordinary_root(xml)
    disks = [d for d in root.findall('./devices/disk')
             if d.find('target') is not None and
             d.find('target').get('dev') == target]
    if len(disks) != 1:
        conflict()
    mirrors = disks[0].findall('mirror')
    if len(mirrors) != 1 or mirrors[0].get('job') != 'copy':
        conflict()
    if _source(mirrors[0]) != expected_source:
        conflict()
    return mirrors[0].get('ready') == 'yes'


def disk_detach(baseline, observations, binding):
    proof = baseline['snapshot']['removal']
    if (proof['binding'] != binding or
            set(observations) != set(baseline['scopes'])):
        conflict()
    target = binding['device_name'][5:]
    original_serial = (proof['frontend']['frontend']['serial']
        if 'frontend' in proof else binding['volume_id'])
    for scope in baseline['scopes']:
        root = _ordinary_root(observations[scope])
        if any(d.find('target') is not None and
               d.find('target').get('dev') == target
               for d in root.findall('./devices/disk')):
            conflict()
        if _target_mode(baseline):
            _check_domain(baseline, root, scope)
            alias = baseline['snapshot']['devices']['disk:' + target]['alias']
            for disk in root.findall('./devices/disk'):
                current_alias = disk.find('alias')
                if (original_serial is not None and
                        disk.findtext('serial') == original_serial or
                        (alias and current_alias is not None and
                         current_alias.get('name') == alias) or
                        (disk.find('source') is not None and
                         contract.digest(_source(disk)) ==
                         proof['source_hash'])):
                    conflict()
        elif _ordinary_hash(root) != proof['scope_hashes'][scope]:
            conflict()
    after = copy.deepcopy(baseline['snapshot'])
    delta = after['devices'].pop('disk:' + target)
    return dict(kind='disk_detach', baseline_hash=contract.digest(baseline),
        result_hash=contract.digest(after), delta=delta,
        binding=copy.deepcopy(binding), scopes=baseline['scopes'][:],
        source_hash=proof['source_hash'], readonly=proof['readonly'])


def check_before(baseline, observations):
    snapshot = baseline['snapshot']
    hashes = snapshot.get(
        'scope_hashes') or snapshot['ordinary']['scope_hashes']
    if set(observations) != set(baseline['scopes']):
        conflict()
    if _target_mode(baseline):
        for scope in baseline['scopes']:
            root = _ordinary_root(observations[scope])
            _check_domain(baseline, root, scope)
            for target, expected in snapshot['ordinary'][
                    'target_hashes'].items():
                if _target_hash(root, target) != expected[scope]:
                    conflict()
    elif any(_ordinary_hash(_ordinary_root(observations[scope])) !=
             hashes[scope]
             for scope in baseline['scopes']):
        conflict()


def check_detach_configuration(baseline, xml):
    disk = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
    proof = baseline['snapshot']['removal']
    target = disk.find('target')
    if (target is None or target.get('dev') != proof['binding'][
        'device_name'][5:] or
            contract.digest(_source(disk)) != proof['source_hash'] or
            (disk.find('readonly') is not None) != proof['readonly']):
        conflict()
    expected = baseline['snapshot']['devices']['disk:' + target.get('dev')]
    if (_serialized_address(disk.find('address')) != expected['address'] or
            lun._shape(disk) != expected['shape']):
        conflict()


def interface_attach(baseline, observations, binding):
    contract.exact(binding, ('port_id', 'mac'))
    contract.uuid(binding['port_id'])
    if (not isinstance(binding['mac'], str) or not re.fullmatch(
            r'[0-9a-f]{2}(:[0-9a-f]{2}){5}', binding['mac'])):
        conflict()
    after, delta = _addition(baseline, observations,
                             'interface:' + binding['mac'])
    return dict(kind='interface_attach',
                baseline_hash=contract.digest(baseline),
                result_hash=contract.digest(after), delta=delta,
                binding=copy.deepcopy(binding), scopes=baseline['scopes'][:])


def network_no_change(baseline, observations):
    if set(observations) != set(baseline['scopes']):
        conflict()
    for scope, xml in observations.items():
        if baseline['topology_revision'] is None:
            # Fixed-IP injection is a real libvirt no-op. Independent admitted
            # unmanaged storage/NIC effects may change their own device nodes.
            _check_domain(baseline, _ordinary_root(xml), scope)
        elif (snapshot(xml) != {k: v for k, v in baseline['snapshot'].items()
                                if k not in ('scope_hashes',
                                    'network_targets')} or
                _ordinary_hash(_ordinary_root(xml)) !=
                baseline['snapshot']['scope_hashes'][scope]):
            conflict()
    return dict(kind='network_no_change',
        baseline_hash=contract.digest(baseline),
        result_hash=contract.digest(baseline['snapshot']),
        scopes=baseline['scopes'][:])


def _network_identity(node):
    if node.tag == 'interface' and node.find('mac') is not None:
        return 'interface:' + node.find('mac').get('address').lower()
    if node.tag == 'hostdev' and node.get('type') == 'pci':
        source = node.find('source/address')
        if source is not None:
            values = _serialized_address(etree.Element('address', type='pci',
                **{k: source.get(k) for k in ('domain', 'bus', 'slot',
                    'function')}))
            return 'hostdev:pci:' + ':'.join(values[k] for k in (
                'domain', 'bus', 'slot', 'function'))
    conflict()


def _network_config(node):
    def shape(element):
        attributes = dict(element.attrib)
        if element.tag == 'address' and all(k in attributes for k in (
                'domain', 'bus', 'slot', 'function')):
            attributes = _serialized_address(etree.Element(
                'address', **dict(attributes, type='pci')))
        return dict(tag=element.tag, attributes=attributes,
                    children=[shape(child) for child in element])
    node = copy.deepcopy(node)
    for tag in ('address', 'alias', 'target'):
        for child in node.findall(tag):
            node.remove(child)
    return shape(node)


def _network_delta(node):
    address = node.find('address')
    if address is None:
        conflict()
    alias = node.find('alias')
    alias = alias.get('name') if alias is not None else None
    if alias and not alias.startswith('ua-'):
        alias = None
    return dict(identity=_network_identity(node),
        address=_serialized_address(address), model=node.get('model'),
        alias=alias, shape=lun._shape(node))


def capture_network(instance_uuid, observations, *, running, topology):
    if topology is not None:
        baseline = capture(instance_uuid, observations, running=running,
                           topology=topology)
    else:
        baseline = capture_unmanaged(instance_uuid, observations,
            running=running)
    targets = {}
    for scope, xml in observations.items():
        devices = {}
        root = _ordinary_root(xml)
        for index, node in enumerate(root.find('devices')):
            if node.tag not in ('interface', 'hostdev'):
                continue
            try:
                key = _network_identity(node)
            except (exception.DeviceMutationConflict,
                    exception.LunHotplugUnsupported):
                # Opaque unrelated frontend is not an unmanaged NIC ban.
                continue
            if key in devices:
                conflict()
            try:
                delta = _network_delta(node)
            except (exception.DeviceMutationConflict,
                    exception.LunHotplugUnsupported):
                delta = None
            remainder = copy.deepcopy(root)
            remainder.find('devices').remove(remainder.find('devices')[index])
            devices[key] = dict(hash=_ordinary_hash(node), delta=delta,
                config_hash=contract.digest(_network_config(node)),
                remainder_hash=_ordinary_hash(remainder))
        targets[scope] = devices
    if topology is not None:
        baseline['snapshot']['network_targets'] = targets
    else:
        baseline['snapshot']['ordinary']['network_targets'] = targets
    return baseline


def _network_matches(root, identity):
    result = []
    for node in root.find('devices'):
        if node.tag not in ('interface', 'hostdev'):
            continue
        try:
            found = _network_identity(node)
        except (exception.DeviceMutationConflict,
            exception.LunHotplugUnsupported):
            continue
        if found == identity:
            result.append(node)
    return result


def network_attach(baseline, observations, binding, config_xml):
    return _network_change(baseline, observations, binding, config_xml, False)


def network_detach(baseline, observations, binding, config_xml):
    return _network_change(baseline, observations, binding, config_xml, True)


def _network_change(baseline, observations, binding, config_xml, removing):
    contract.exact(binding, ('port_id', 'mac'))
    contract.uuid(binding['port_id'])
    conf = etree.fromstring(config_xml.encode() if isinstance(config_xml, str)
                            else config_xml)
    identity = _network_identity(conf)
    if conf.tag == 'interface' and identity != 'interface:' + binding['mac']:
        conflict()
    if set(observations) != set(baseline['scopes']):
        conflict()
    config_hash = contract.digest(_network_config(conf))
    managed = baseline['topology_revision'] is not None
    delta = None
    after = copy.deepcopy(baseline['snapshot'])
    for scope, xml in observations.items():
        root = _ordinary_root(xml)
        matches = _network_matches(root, identity)
        if managed:
            if conf.tag != 'interface':
                raise exception.DeviceMutationUnsupported()
            prior = baseline['snapshot']['network_targets'][scope].get(
                identity)
        else:
            _check_domain(baseline, root, scope)
            prior = baseline['snapshot']['ordinary']['network_targets'][
                scope].get(identity)
        if removing:
            if matches or prior is None:
                conflict()
            if managed:
                # Strict managed removal retains all other native fields.
                current = snapshot(xml)
                expected = {k: copy.deepcopy(v) for k, v in after.items()
                            if k not in ('scope_hashes', 'network_targets')}
                expected['devices'].pop(identity)
                if (current != expected or
                    prior['config_hash'] != config_hash or
                        _ordinary_hash(root) != prior['remainder_hash']):
                    conflict()
                candidate = prior['delta']
            else:
                if prior['config_hash'] != config_hash or prior[
                    'delta'] is None:
                    conflict()
                candidate = prior['delta']
        else:
            if prior is not None or len(matches) != 1:
                conflict()
            node = matches[0]
            if contract.digest(_network_config(node)) != config_hash:
                conflict()
            target = conf.find('target')
            if target is not None and target.get('dev') and (
                    node.find('target') is None or node.find('target').get(
                        'dev') != target.get('dev')):
                conflict()
            candidate = _network_delta(node)
            occupied = lun._occupancy(node, node.find('address'))
            for other in root.find('devices'):
                if other is node or other.find('address') is None:
                    continue
                try:
                    if lun._occupancy(other,
                        other.find('address')) == occupied:
                        conflict()
                except exception.LunHotplugUnsupported:
                    if other.find('address').get('type') == node.find(
                            'address').get('type'):
                        conflict()
        if delta is not None and delta != candidate:
            conflict()
        delta = candidate
    if managed and not removing:
        after, delta = _addition(baseline, observations, identity)
        after['network_targets'] = copy.deepcopy(baseline['snapshot'][
            'network_targets'])
    elif removing:
        after['devices'].pop(identity, None)
    else:
        after['devices'][identity] = delta
    return dict(kind='interface_detach' if removing else 'interface_attach',
        baseline_hash=contract.digest(baseline),
            result_hash=contract.digest(after),
        binding=copy.deepcopy(binding), delta=delta,
            scopes=baseline['scopes'][:],
        config_hash=config_hash)


def saved_snapshot(topology):
    machine = copy.deepcopy(topology['machine'])
    pci = machine.pop('pci_controllers')
    usb = machine.pop('usb_controllers')
    devices = {d['identity']: copy.deepcopy(d)
               for d in topology['preserved_devices']}
    if len(devices) != len(topology['preserved_devices']):
        conflict()
    for desc in devices.values():
        desc['address'] = _serialized_address(
            etree.Element('address', **desc['address']))
    return dict(machine=machine, devices=devices,
                pci_controllers=_ports(pci), usb_controllers=_ports(usb))


def validate_delta(baseline, delta):
    """Validate the bounded serialized addition at the repository boundary.

    Hash linkage is insufficient: a rehashed malformed descriptor or reused
    address must never poison durable topology. This does not prove native
    truth, which still requires disk_attach's actual before/after observations.
    """
    from nova import exception
    contract.exact(delta, ('identity', 'address', 'model', 'alias', 'shape'))
    before = baseline['snapshot']['devices']
    if delta['identity'] in before:
        conflict()
    devices = dict(before)
    devices[delta['identity']] = delta
    addresses, aliases = set(), set()
    for identity, desc in devices.items():
        contract.exact(desc, ('identity', 'address', 'model', 'alias',
                              'shape'))
        if (desc['identity'] != identity or
                not isinstance(desc['shape'], dict) or
                not isinstance(desc['address'], dict)):
            conflict()
        try:
            address = etree.Element('address', **desc['address'])
            canonical = _serialized_address(address)
            occupied = lun._address(address)
        except (TypeError, ValueError, exception.LunHotplugUnsupported):
            conflict()
        if canonical != desc['address']:
            conflict()
        if occupied[0] == 'drive':
            target = desc['shape'].get('target')
            if not isinstance(target, dict) or not target.get('bus'):
                conflict()
            occupied = (occupied[0], target['bus']) + occupied[1:]
        if occupied in addresses:
            conflict()
        addresses.add(occupied)
        alias = desc['alias']
        if alias is not None:
            if not isinstance(alias, str) or not alias.startswith('ua-'):
                conflict()
            if alias in aliases:
                conflict()
            aliases.add(alias)
