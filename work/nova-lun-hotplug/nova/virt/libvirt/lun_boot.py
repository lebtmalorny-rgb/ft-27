# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Protected current boot configuration, independent of future PVS policy.

File names are identity/configuration only. This module never opens firmware
or NVRAM, and does not authorize destination resource relocation.
"""
import posixpath

from lxml import etree

from nova import exception

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code


_OS_FIELDS = ('boot', 'loader', 'nvram', 'bios', 'bootmenu', 'firmware',
              'smbios')


def _unsupported():
    raise exception.LunHotplugUnsupported()


def _attributes(node, allowed):
    if set(node.attrib) - set(allowed) or len(node):
        _unsupported()
    values = dict(node.attrib)
    for key, choices in allowed.items():
        if key in values and choices and values[key] not in choices:
            _unsupported()
    return values


def _path(value):
    if (not isinstance(value, str) or not value.startswith('/') or
            value != posixpath.normpath(value) or '\x00' in value):
        _unsupported()
    return value


def observe(root):
    """Canonical supported native configuration; no BDM order inference."""
    from nova.virt.libvirt import lun_topology
    os = root.find('os')
    if (os is None or set(os.attrib) - {'firmware'} or
            os.get('firmware') not in (None, 'bios', 'efi') or
            len(root.findall('os')) != 1 or len(os.findall('type')) != 1):
        _unsupported()
    os_type = os.find('type')
    if (os_type.text != 'hvm' or set(os_type.attrib) - {'arch', 'machine'} or
            root.find('bootloader') is not None or
            root.find('bootloader_args') is not None):
        _unsupported()
    if any(c.tag not in ('type',) + _OS_FIELDS for c in os):
        _unsupported()
    result = dict(firmware=os.get('firmware'), boot=[], loader=None,
                  nvram=None, bios=None, bootmenu=None, features=[],
                  smbios=None)
    for tag in _OS_FIELDS:
        nodes = os.findall(tag)
        if tag != 'boot' and len(nodes) > 1:
            _unsupported()
        for node in nodes:
            if tag == 'boot':
                attrs = _attributes(node, {'dev': ('hd', 'network', 'cdrom',
                                                   'fd')})
                if set(attrs) != {'dev'} or attrs['dev'] in result['boot']:
                    _unsupported()
                result['boot'].append(attrs['dev'])
            elif tag == 'firmware':
                if node.attrib:
                    _unsupported()
                for feature in node:
                    if feature.tag != 'feature':
                        _unsupported()
                    attrs = _attributes(feature, {
                        'name': ('secure-boot', 'enrolled-keys'),
                        'enabled': ('yes', 'no')})
                    if set(attrs) != {'name', 'enabled'}:
                        _unsupported()
                    result['features'].append(attrs)
                names = [x['name'] for x in result['features']]
                if len(set(names)) != len(names):
                    _unsupported()
                result['features'].sort(key=lambda f: f['name'])
            elif tag == 'smbios':
                result[tag] = _attributes(node, {
                    'mode': ('sysinfo', 'emulate', 'host')})
            elif tag == 'loader':
                attrs = _attributes(node, {
                    'readonly': ('yes', 'no'), 'type': ('rom', 'pflash'),
                    'secure': ('yes', 'no'), 'stateless': ('yes', 'no')})
                result[tag] = dict(path=_path(node.text), attributes=attrs)
            elif tag == 'nvram':
                attrs = _attributes(node, {
                    'template': (), 'format': ('raw', 'qcow2'),
                    'templateFormat': ('raw', 'qcow2'), 'type': ('file',)})
                if 'template' in attrs:
                    _path(attrs['template'])
                # Explicit file is semantically the ordinary text-path form.
                attrs.pop('type', None)
                result[tag] = dict(path=_path(node.text), attributes=attrs)
            else:
                allowed = ({'useserial': ('yes', 'no'), 'rebootTimeout': ()}
                           if tag == 'bios' else
                           {'enable': ('yes', 'no'), 'timeout': ()})
                attrs = _attributes(node, allowed)
                for key in ('rebootTimeout', 'timeout'):
                    if key in attrs:
                        try:
                            value = int(attrs[key], 10)
                        except ValueError:
                            _unsupported()
                        if value < (-1 if key == 'rebootTimeout' else 0):
                            _unsupported()
                        attrs[key] = str(value)
                result[tag] = attrs
    if result['nvram'] and (not result['loader'] or
            result['loader']['attributes'].get('type') != 'pflash'):
        _unsupported()
    orders, identities, devices = set(), set(), []
    for device in root.findall('./devices/*'):
        boots = device.findall('boot')
        if not boots:
            continue
        if len(boots) != 1 or device.tag not in ('disk', 'interface'):
            _unsupported()
        attrs = _attributes(boots[0], {'order': ()})
        try:
            order = int(attrs['order'], 10)
        except (KeyError, ValueError):
            _unsupported()
        ident = lun_topology._identity(device)
        if order < 1 or order in orders or ident in identities:
            _unsupported()
        orders.add(order)
        identities.add(ident)
        devices.append(dict(identity=ident, order=order))
    if devices and result['boot']:
        _unsupported()
    return dict(version=1, os=result,
                devices=sorted(devices, key=lambda d: d['identity']))


def capture(root, bindings, origin=None):
    result = observe(root)
    associated = {}
    for device in result['devices']:
        if not device['identity'].startswith('disk:'):
            continue
        name = device['identity'].split(':', 1)[1]
        matches = [b for b in bindings if b['device_name'] in
                   (name, '/dev/' + name)]
        if len(matches) > 1:
            raise exception.LunHotplugConflict()
        if matches:
            associated[device['identity']] = _association(matches[0])
    return dict(result, bindings=associated, origin=origin)


def saved(topology):
    if topology.get('schema_version') != 2:
        return None
    value = (topology.get('machine') or {}).get('boot')
    if (not isinstance(value, dict) or set(value) != {
            'version', 'os', 'devices', 'bindings', 'origin'} or
            type(value['version']) is not int or value['version'] != 1):
        raise exception.LunHotplugConflict()
    return value


def check(root, topology):
    expected = saved(topology)
    if expected and observe(root) != {k: expected[k] for k in
                                     ('version', 'os', 'devices')}:
        raise exception.LunHotplugConflict()


def apply(root, descriptor):
    """Populate synthetic/regenerated XML only, never an existing domain."""
    from nova.virt.libvirt import lun_topology
    os = root.find('os')
    for child in list(os):
        if child.tag != 'type':
            os.remove(child)
    os.attrib.clear()
    value = descriptor['os']
    if value['firmware']:
        os.set('firmware', value['firmware'])
    for tag in ('loader', 'nvram'):
        if value[tag]:
            etree.SubElement(os, tag, **value[tag]['attributes']).text = (
                value[tag]['path'])
    if value['features']:
        firmware = etree.SubElement(os, 'firmware')
        for feature in value['features']:
            etree.SubElement(firmware, 'feature', **feature)
    for name in value['boot']:
        etree.SubElement(os, 'boot', dev=name)
    for tag in ('bios', 'bootmenu', 'smbios'):
        if value[tag] is not None:
            etree.SubElement(os, tag, **value[tag])
    nodes = {}
    for device in root.findall('./devices/*'):
        for boot in device.findall('boot'):
            device.remove(boot)
        try:
            ident = lun_topology._identity(device)
        except exception.LunHotplugUnsupported:
            continue
        if ident in nodes:
            raise exception.LunHotplugConflict()
        nodes[ident] = device
    for device in descriptor['devices']:
        if device['identity'] not in nodes:
            raise exception.LunHotplugConflict()
        etree.SubElement(nodes[device['identity']], 'boot',
                         order=str(device['order']))


def rebuild(root, topology, explicit_policy=False):
    expected = saved(topology)
    if expected is None:
        return
    actual = observe(root)
    # Generated default order is not current order. Firmware resource identity
    # must nevertheless be supplied by the builder, never copied to a new host
    # as if this module had established ownership or relocation.
    for key in ('firmware', 'loader', 'nvram', 'features'):
        if actual['os'][key] != expected['os'][key]:
            raise exception.LunHotplugConflict()
    if explicit_policy and (actual['devices'] != expected['devices'] or
            actual['os']['boot'] != expected['os']['boot']):
        raise exception.LunHotplugConflict()
    apply(root, expected)
    check(root, topology)


def release(topology, identity):
    expected = saved(topology)
    if expected:
        expected['devices'] = [d for d in expected['devices']
                               if d['identity'] != identity]
        expected['bindings'].pop(identity, None)


class ResourceUnavailable(exception.LunHotplugUnsupported):
    msg_fmt = 'Accepted firmware resources lack a current local binding.'


def require_local_resources(topology, instance, host):
    descriptor = saved(topology)
    if descriptor and (descriptor['os']['loader'] or
                       descriptor['os']['nvram']):
        if descriptor['origin'] != dict(host=host, node=instance.node,
                                       instance_uuid=instance.uuid):
            # Current target contracts have no relocation/resource receipt.
            # Read-only compatibility is still allowed, but source paths are
            # not destination ownership or permission to prepare resources.
            raise ResourceUnavailable()


def prepare_guest(guest, topology, instance, host):
    require_local_resources(topology, instance, host)
    descriptor = saved(topology)
    if descriptor and descriptor['os']['nvram']:
        nvram = descriptor['os']['nvram']
        if (guest.os_nvram is None and guest.os_nvram_template ==
                nvram['attributes'].get('template')):
            # Existing source-host configuration, not new-host relocation.
            guest.os_nvram = nvram['path']


def _association(binding):
    from oslo_utils import uuidutils
    result = {k: binding[k] for k in ('uuid', 'volume_id')}
    if not uuidutils.is_uuid_like(result['uuid']):
        raise exception.LunHotplugConflict()
    if result['volume_id'] is not None:
        if (not uuidutils.is_uuid_like(result['volume_id']) or
                binding.get('source_type', 'volume') != 'volume' or
                binding.get('destination_type', 'volume') != 'volume'):
            raise exception.LunHotplugConflict()
    else:
        if (binding.get('source_type') not in ('image', 'blank') or
                binding.get('destination_type') != 'local'):
            raise exception.LunHotplugConflict()
        result.update(source_type=binding['source_type'],
                      destination_type='local')
    return result


def check_bindings(topology, bindings):
    descriptor = saved(topology)
    if descriptor is None:
        return
    for identity, association in descriptor['bindings'].items():
        name = identity.split(':', 1)[1]
        matches = [b for b in bindings if b['device_name'] in
                   (name, '/dev/' + name)]
        if len(matches) != 1 or _association(matches[0]) != association:
            raise exception.LunHotplugConflict()


def current_bindings(topology, context, instance_uuid):
    """Read complete BDMs through OVO in the caller's authoritative cell."""
    from nova.compute import storage_contract
    from nova import objects
    descriptor = saved(topology)
    if descriptor is None or not descriptor['bindings']:
        return []
    if topology['instance_uuid'] != instance_uuid or context is None:
        raise exception.LunHotplugConflict()
    bindings = [storage_contract.bdm_binding(b) for b in
                objects.BlockDeviceMappingList.get_by_instance_uuid(
                    context, instance_uuid)]
    check_bindings(topology, bindings)
    return bindings


def target_compatibility(topology, capabilities):
    descriptor = saved(topology)
    if descriptor is None:
        return
    loader = descriptor['os']['loader']
    if loader:
        os = capabilities.os
        if (os is None or os.loader_supported != 'yes' or
                loader['path'] not in os.loader_paths or
                loader['attributes'].get('type') == 'pflash' and
                os.uefi_supported is not True or
                loader['attributes'].get('secure') == 'yes' and
                os.secure_boot_supported is not True):
            raise exception.LunHotplugUnsupported()


def validate(topology):
    """Validate saved nested JSON by round-tripping the supported grammar."""
    from oslo_utils import uuidutils
    descriptor = saved(topology)
    if descriptor is None:
        return
    try:
        if (not isinstance(descriptor['bindings'], dict) or
                not isinstance(descriptor['devices'], list)):
            raise ValueError()
        origin = descriptor['origin']
        if origin is not None and (set(origin) != {
                'host', 'node', 'instance_uuid'} or
                not uuidutils.is_uuid_like(origin['instance_uuid']) or
                not isinstance(origin['host'], str) or not origin['host'] or
                origin['node'] is not None and (
                    not isinstance(origin['node'], str) or
                    not origin['node'])):
            raise ValueError()
        root = etree.Element('domain')
        etree.SubElement(
            etree.SubElement(root, 'os'), 'type').text = 'hvm'
        devices = etree.SubElement(root, 'devices')
        identities = set()
        for device in descriptor['devices']:
            if (set(device) != {'identity', 'order'} or
                    type(device['order']) is not int):
                raise ValueError()
            kind, name = device['identity'].split(':', 1)
            node = etree.SubElement(devices, kind)
            if kind == 'disk':
                etree.SubElement(node, 'target', dev=name)
            elif kind == 'interface':
                etree.SubElement(node, 'mac', address=name)
            else:
                raise ValueError()
            identities.add(device['identity'])
        for identity, association in descriptor['bindings'].items():
            if (identity not in identities or
                    not identity.startswith('disk:') or
                    set(association) != ({'uuid', 'volume_id'} if
                        association.get('volume_id') is not None else
                        {'uuid', 'volume_id', 'source_type',
                         'destination_type'}) or
                    _association(association) != association):
                raise ValueError()
        apply(root, descriptor)
        if observe(root) != {k: descriptor[k] for k in
                             ('version', 'os', 'devices')}:
            raise ValueError()
    except (AttributeError, KeyError, TypeError, ValueError):
        raise exception.LunHotplugConflict() from None


class BootTransition:
    """Finite preparation data without native or publication authority."""
    def __init__(self, current, desired, mode, policy_reference,
                 topology_binding, device_bindings):
        import copy
        self.current = copy.deepcopy(current)
        self.desired = copy.deepcopy(desired)
        self.mode = mode
        self.policy_reference = copy.deepcopy(policy_reference)
        self.topology_binding = copy.deepcopy(topology_binding)
        self.device_bindings = copy.deepcopy(device_bindings)


def _frontend_bindings(inputs, frontend):
    """Check the builder's full identity map against protected row inventory.

    c2 must produce each entry from its one assembled disk/VIF configuration.
    XML addresses and the complete frontend are independently checked by the
    ManagedGuest builder. This function does not authorize caller XML.
    """
    from nova.compute import device_mutation_contract as common
    expected = {}
    bdms = inputs['bdms']
    nics = inputs['nics']
    if len({b['uuid'] for b in bdms}) != len(bdms) or (
            len({n['uuid'] for n in nics}) != len(nics)):
        common.conflict()
    for bdm in bdms:
        if bdm['no_device']:
            continue
        kind = bdm['device_type'] or 'disk'
        if kind not in ('disk', 'lun', 'cdrom') or not bdm['device_name']:
            common.conflict()
        expected[('cdrom' if kind == 'cdrom' else 'disk', bdm['uuid'])] = (
            'disk:' + bdm['device_name'].removeprefix('/dev/'), kind, bdm)
    instance = inputs['instance']
    if instance['image_ref'] and not any(
            not b['no_device'] and b['boot_index'] == 0 for b in bdms):
        name = instance['root_device_name']
        expected[('disk', 'root')] = (
            'disk:' + name.removeprefix('/dev/') if name else None, 'disk',
            dict(image_ref=instance['image_ref'], root_device_name=name))
    for nic in nics:
        if not isinstance(nic['address'], str):
            common.conflict()
        expected[('network', nic['uuid'])] = (
            'interface:' + nic['address'].lower(), 'interface', nic)
    seen, identities, result = set(), set(), {}
    if not isinstance(frontend, list):
        common.conflict()
    for entry in frontend:
        common.exact(entry, ('device', 'identity', 'device_type', 'binding'))
        common.exact(entry['device'], ('device_type', 'device_id'))
        key = (entry['device']['device_type'], entry['device']['device_id'])
        if (key not in expected or key in seen or
                entry['identity'] in identities):
            common.conflict()
        identity, kind, binding = expected[key]
        if (entry['binding'] != binding or entry['device_type'] != kind or
                identity is not None and entry['identity'] != identity or
                identity is None and (not isinstance(entry['identity'], str) or
                    not entry['identity'].startswith('disk:'))):
            common.conflict()
        seen.add(key)
        identities.add(entry['identity'])
        result[key] = entry
    if seen != set(expected):
        common.conflict()
    return result


def prepare_boot_overlay(snapshot, current_boot, generated_default_boot,
                         frontend):
    """Pure current-to-desired boot transition for one prepared frontend.

    Only a protected v2 local-power snapshot is understood. Schema1 callers
    must supply a qualified observed current descriptor; schema1 is not BIOS.
    The later builder owns observation provenance, defaults and map production.
    """
    import copy
    from types import SimpleNamespace
    from nova.compute import boot_policy
    from nova.compute import device_mutation_contract as common
    from nova.compute import lun_hotplug
    from nova.compute import pvs_contract

    if (snapshot.get('version') != 2 or type(snapshot['version']) is not int or
            snapshot.get('boot_inputs', {}).get('version') != 1 or
            current_boot is None):
        common.conflict()
    inputs = snapshot['boot_inputs']
    topology = snapshot['topology']
    if (topology is None or
            topology['instance_uuid'] != inputs['instance']['uuid']):
        common.conflict()
    anchor = inputs['anchor']
    boot_policy.validate_anchor(anchor)
    if topology.get('boot_policy_anchor') != anchor:
        common.conflict()
    validate(dict(schema_version=2, machine={'boot': current_boot}))
    validate(dict(schema_version=2, machine={'boot': generated_default_boot}))
    if topology['schema_version'] == 2 and saved(topology) != current_boot:
        common.conflict()
    check_bindings(dict(schema_version=2, machine={'boot': current_boot}),
                   inputs['bdms'])
    mapping = _frontend_bindings(inputs, frontend)
    identities = {m['identity'] for m in mapping.values()}
    for descriptor in (current_boot, generated_default_boot):
        if any(d['identity'] not in identities for d in descriptor['devices']):
            common.conflict()
    binding = dict(lun_hotplug.semantic_topology(topology),
                   revision=topology['revision'])
    policy = snapshot['policy']
    reference = None
    desired = copy.deepcopy(current_boot)
    mode = 'preserve'
    if policy is not None:
        reference = {k: policy[k] for k in (
            'token_id', 'generation', 'request_hash')}
        boot_policy.policy_reference(reference)
        pvs_contract.order(policy['order'])
        consumed = anchor is not None and anchor['policy'] == reference
        if consumed:
            # A consumed policy is retained history. Its selected device may
            # have been legitimately removed; never invent a current binding.
            if policy['current_binding'] is not None:
                common.conflict()
        else:
            selected = pvs_contract.boot_binding(
                SimpleNamespace(**inputs['instance']),
                [SimpleNamespace(**b) for b in inputs['bdms']],
                [SimpleNamespace(**n) for n in inputs['nics']],
                    policy['order'])
            if policy['current_binding'] != selected:
                common.conflict()
            historical = copy.deepcopy(policy['binding'])
            stable = copy.deepcopy(selected)
            for values in (historical, stable):
                for value in values:
                    value['identity'].pop('attachment_id', None)
            if historical != stable:
                common.conflict()
        if anchor is None and policy.get('boot_context') != dict(
                version=1, topology=binding):
            common.conflict()
        if consumed:
            mode = 'consumed'
        else:
            if anchor is not None and anchor['policy'] is not None and (
                    reference['generation'] <= anchor['policy']['generation']):
                common.conflict()
            desired['devices'] = []
            desired['bindings'] = {}
            if policy['order']:
                mode = 'replace'
                desired['os']['boot'] = []
                for index, selected_device in enumerate(policy['order'], 1):
                    key = (selected_device['device_type'],
                           selected_device['device_id'])
                    if key not in mapping:
                        common.conflict()
                    item = mapping[key]
                    desired['devices'].append(dict(
                        identity=item['identity'], order=index))
                    if key[0] != 'network' and key[1] != 'root':
                        desired['bindings'][item['identity']] = _association(
                            item['binding'])
                desired['devices'].sort(key=lambda d: d['identity'])
            else:
                mode = 'clear'
                desired['os']['boot'] = copy.deepcopy(
                    generated_default_boot['os']['boot'])
                desired['devices'] = copy.deepcopy(
                    generated_default_boot['devices'])
                desired['bindings'] = copy.deepcopy(
                    generated_default_boot['bindings'])
    elif snapshot['policy_rows']:
        common.conflict()
    validate(dict(schema_version=2, machine={'boot': desired}))
    check_bindings(dict(schema_version=2, machine={'boot': desired}),
                   inputs['bdms'])
    return BootTransition(current_boot, desired, mode, reference, binding,
                          frontend)


def _promote_schema1(source, desired_boot, bindings, approved_xml, live,
                     persistent, binding):
    """Compare qualified post-native observations; return only a candidate.

    d/e must obtain distinct live/config reads for the confirmed current run,
    recheck the winning owner and publish atomically. The pure binding below
    is comparison data, not a way to manufacture observation provenance.
    No adoption, native call, resource allocation or publication occurs here.
    """
    import copy
    from nova.compute import device_mutation_contract as common
    from nova.virt.libvirt import lun_topology

    common.exact(binding, ('token_id', 'owner_generation', 'topology_revision',
                           'instance_uuid', 'live_id'))
    common.uuid(binding['token_id'])
    common.uuid(binding['instance_uuid'])
    if (source['schema_version'] != 1 or
            source['revision'] != binding['topology_revision'] or
            source['instance_uuid'] != binding['instance_uuid'] or
            type(binding['live_id']) is not int or binding['live_id'] < 0 or
            type(binding['owner_generation']) is not int or
            binding['owner_generation'] < 1 or
            type(binding['topology_revision']) is not int):
        common.conflict()
    for observation, view in ((live, 'live'), (persistent, 'config')):
        common.exact(observation, ('view', 'read_id', 'binding', 'xml'))
        common.uuid(observation['read_id'])
        if observation['view'] != view or observation['binding'] != binding:
            common.conflict()
    if live['read_id'] == persistent['read_id']:
        common.conflict()
    candidate = copy.deepcopy(source)
    candidate['schema_version'] = 2
    candidate['machine']['boot'] = copy.deepcopy(desired_boot)
    validate(candidate)
    check_bindings(candidate, bindings)
    # Synthetic source is used only for finite frontend comparison; never
    # returned as an executable definition or native/live evidence.
    expected = lun_topology._snapshot(lun_topology.saved_frontend(
        source, bindings))
    for xml in (approved_xml, live['xml'], persistent['xml']):
        machine, devices, pci, usb = lun_topology._snapshot(xml)
        if (machine != expected[0] or
                not lun_topology._same_devices(devices, expected[1]) or
                not lun_topology._same_ports(pci, expected[2]) or
                not lun_topology._same_ports(usb, expected[3]) or
                capture(etree.fromstring(xml), bindings,
                        desired_boot['origin']) != desired_boot):
            common.conflict()
    return candidate
