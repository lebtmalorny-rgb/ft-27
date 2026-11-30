# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

"""Conservative, host-independent LUN topology planning helpers."""

import copy
import os
import re
import uuid

from lxml import etree

from nova import exception
from nova.virt.libvirt import config
from nova.virt.libvirt import lun_boot

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code


def _identity(device):
    if device.tag == 'controller':
        ident = 'controller:%s:%s' % (device.get('type'), device.get('index'))
        if device.get('type') == 'usb':
            ident += ':' + str(device.get('model'))
        return ident
    if device.tag == 'disk':
        target = device.find('target')
        if target is not None and target.get('dev'):
            return 'disk:' + target.get('dev')
    if device.tag == 'interface':
        mac = device.find('mac')
        if mac is not None and mac.get('address'):
            return 'interface:' + mac.get('address').lower()
    if device.tag == 'filesystem':
        target, driver = device.find('target'), device.find('driver')
        if (device.get('type') != 'mount' or
                device.get('accessmode') != 'passthrough' or
                driver is None or driver.get('type') != 'virtiofs' or
                target is None or not target.get('dir')):
            raise exception.LunHotplugUnsupported()
        return 'filesystem:' + target.get('dir')
    if device.tag in ('video', 'memballoon', 'rng', 'watchdog', 'sound'):
        return device.tag
    if device.tag == 'input':
        return 'input:%s:%s' % (device.get('type'), device.get('bus'))
    if device.tag in ('serial', 'console', 'channel'):
        target = device.find('target')
        if target is not None:
            return '%s:%s:%s' % (device.tag, target.get('type'),
                                 target.get('name') or target.get('port'))
    raise exception.LunHotplugUnsupported()


def _controller_attributes(node):
    values = dict(node.attrib)
    for name in ('index', 'chassis', 'port', 'busNr', 'startport'):
        if name in values:
            try:
                values[name] = str(int(values[name], 0))
            except ValueError:
                raise exception.LunHotplugUnsupported()
    return values


def _shape(device):
    # Backend paths, runtime fields and generated aliases are not topology.
    shape = (_controller_attributes(device) if device.tag == 'controller'
             else dict(device.attrib))
    if device.tag == 'disk':
        shape.pop('type', None)
    names = ('target', 'model', 'master')
    if device.tag == 'filesystem':
        names += ('driver',)
    for name in names:
        child = device.find(name)
        if child is not None:
            if device.tag == 'interface' and name == 'target':
                continue  # Libvirt's runtime tap name is not guest identity.
            values = (_controller_attributes(child)
                      if device.tag == 'controller' else dict(child.attrib))
            values.pop('state', None)
            if device.tag == 'video' and name == 'model':
                values = {'type': child.get('type')}
            shape[name] = values
    if device.tag in ('serial', 'console'):
        models = device.findall('./target/model')
        if (len(models) > 1 or any(set(m.attrib) != {'name'} or len(m)
                                   for m in models)):
            raise exception.LunHotplugUnsupported()
        # Explicit absence distinguishes complete new captures from historical
        # descriptors which silently omitted nested console model identity.
        shape['target_model'] = dict(models[0].attrib) if models else None
    return shape


def _address(element):
    kind = element.get('type')
    fields = {'pci': ('domain', 'bus', 'slot', 'function'),
              'drive': ('controller', 'bus', 'target', 'unit')}.get(kind)
    if kind == 'usb':
        try:
            return (kind, int(element.get('bus'), 0),
                    tuple(int(x) for x in element.get('port').split('.')))
        except (ValueError, TypeError, AttributeError):
            raise exception.LunHotplugUnsupported()
    fields = fields or {
        'isa': ('iobase', 'irq'),
        'virtio-serial': ('controller', 'bus', 'port'),
    }.get(kind)
    if not fields:
        raise exception.LunHotplugUnsupported()
    try:
        values = tuple(int(element.get(k), 0) for k in fields)
        bounds = {'pci': (65535, 255, 31, 7),
                  'drive': (255, 255, 255, 16383),
                  'isa': (65535, 255),
                  'virtio-serial': (255, 255, 65535)}[kind]
        if any(value < 0 or value > bound
               for value, bound in zip(values, bounds)):
            raise exception.LunHotplugUnsupported()
        return (kind,) + values
    except (TypeError, ValueError):
        raise exception.LunHotplugUnsupported()


def _semantic_address(element):
    """Normalize address meaning without discarding PCI function topology.

    Occupancy uses only numeric coordinates. Equality also checks supported
    attributes and rejects extensions which this x86 planner cannot preserve.
    Libvirt defines omitted PCI multifunction as off.
    """
    parsed = _address(element)
    fields = {
        'pci': ('domain', 'bus', 'slot', 'function'),
        'drive': ('controller', 'bus', 'target', 'unit'),
        'usb': ('bus', 'port'),
        'isa': ('iobase', 'irq'),
        'virtio-serial': ('controller', 'bus', 'port'),
    }[parsed[0]]
    allowed = {'type', *fields}
    if parsed[0] == 'pci':
        allowed.add('multifunction')
    if set(element.attrib) - allowed or len(element):
        raise exception.LunHotplugUnsupported()
    values = dict(zip(fields, (str(value) for value in parsed[1:])))
    values['type'] = parsed[0]
    if parsed[0] == 'pci':
        multifunction = element.get('multifunction', 'off')
        if multifunction not in ('on', 'off'):
            raise exception.LunHotplugUnsupported()
        values['multifunction'] = multifunction
    return tuple(sorted(values.items()))


def _occupancy(device, address):
    parsed = _address(address)
    if parsed[0] == 'drive':
        target = device.find('target')
        return (parsed[0], target.get('bus')) + parsed[1:]
    return parsed


def _validate_usb_groups(devices):
    groups = {}
    for dev in devices.findall('controller[@type="usb"]'):
        groups.setdefault(dev.get('index'), []).append(dev)
    expected = {'ich9-ehci1': (7, None), 'ich9-uhci1': (0, 0),
                'ich9-uhci2': (1, 2), 'ich9-uhci3': (2, 4)}
    for group in groups.values():
        if len(group) == 1:
            continue
        if (len(group) != 4 or
                {d.get('model') for d in group} != set(expected)):
            raise exception.LunHotplugUnsupported()
        slots = set()
        for dev in group:
            address = dev.find('address')
            if address is None:
                raise exception.LunHotplugUnsupported()
            parsed = _address(address)
            function, startport = expected[dev.get('model')]
            master = dev.find('master')
            if (parsed[0] != 'pci' or parsed[4] != function or
                    (startport is not None and
                     (master is None or master.get('startport') !=
                      str(startport)))):
                raise exception.LunHotplugUnsupported()
            slots.add(parsed[1:4])
        if len(slots) != 1:
            raise exception.LunHotplugUnsupported()


def _local_slot(device, instance_uuid, source_context):
    # Context exists only at actual source observation, never synthetic XML or
    # conductor-local configuration. Retain a symbolic slot, never a path.
    if source_context['instance_uuid'] != instance_uuid:
        raise exception.LunHotplugConflict()
    source = device.find('source')
    if source is None:
        return None
    name = None
    if device.get('type') == 'file' and set(source.attrib) == {'file'}:
        path = source.get('file')
        base = os.path.join(source_context['instances_path'], instance_uuid)
        if os.path.dirname(path) == base:
            name = os.path.basename(path)
    elif (device.get('type') == 'network' and
          set(source.attrib) == {'protocol', 'name'} and
          source.get('protocol') == 'rbd'):
        prefix = source_context['rbd_pool'] + '/' + instance_uuid + '_'
        if source.get('name', '').startswith(prefix):
            name = source.get('name')[len(prefix):]
    if name and re.fullmatch(r'disk(?:\.local|\.swap|\.config|\.eph[0-9]+)?',
                             name):
        return name
    return None


def _retain_slots(devices, topology, source_context):
    if source_context is None:
        # A frontend-only refresh cannot manufacture or erase a source witness.
        for old in topology.get('preserved_devices', []):
            if 'local_disk_slot' in old and old['identity'] in devices:
                devices[old['identity']]['local_disk_slot'] = old[
                    'local_disk_slot']


def _snapshot(xml, source_context=None):
    try:
        root = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
        machine = root.find('./os/type')
        info = {'uuid': root.findtext('uuid'), 'domain_type': root.get('type'),
                'arch': machine.get('arch'), 'type': machine.get('machine')}
    except (ValueError, TypeError, AttributeError, etree.XMLSyntaxError):
        raise exception.LunHotplugUnsupported()
    if (not info['uuid'] or info['domain_type'] != 'kvm' or
            info['arch'] != 'x86_64' or not info['type'] or
            not (info['type'].startswith('pc-i440fx-') or
                 info['type'].startswith('pc-q35-'))):
        raise exception.LunHotplugUnsupported()
    devices = root.find('devices')
    if devices is None:
        raise exception.LunHotplugUnsupported()
    _validate_usb_groups(devices)
    found, addresses, pci_controllers = {}, set(), []
    usb_controllers = []
    aliases = set()
    for dev in devices:
        address = dev.find('address')
        if dev.tag == 'controller' and dev.get('type') in ('pci', 'usb'):
            safe = etree.Element('controller', **dict(dev.attrib))
            for child in dev:
                if child.tag in ('model', 'target', 'address', 'master',
                                  'driver'):
                    safe.append(copy.deepcopy(child))
                elif (child.tag == 'alias' and
                      child.get('name', '').startswith('ua-')):
                    safe.append(copy.deepcopy(child))
            descriptors = (pci_controllers if dev.get('type') == 'pci'
                           else usb_controllers)
            descriptors.append(etree.tostring(safe, encoding='unicode'))
        if address is None:
            if (dev.tag == 'interface' or
                    (dev.tag == 'controller' and dev.get('type') == 'scsi') or
                    dev.tag == 'disk'):
                raise exception.LunHotplugUnsupported()
            continue
        ident = _identity(dev)
        if ident in found:
            raise exception.LunHotplugConflict()
        _semantic_address(address)  # Validate before persisting a descriptor.
        parsed = _occupancy(dev, address)
        if parsed in addresses:
            raise exception.LunHotplugConflict()
        addresses.add(parsed)
        alias = dev.find('alias')
        alias = alias.get('name') if alias is not None else None
        if alias and not alias.startswith('ua-'):
            alias = None
        if alias:
            if alias in aliases:
                raise exception.LunHotplugConflict()
            aliases.add(alias)
        found[ident] = {'identity': ident, 'address': dict(address.attrib),
                        'model': dev.get('model'), 'alias': alias,
                        'shape': _shape(dev)}
        if dev.tag == 'disk' and source_context is not None:
            found[ident]['local_disk_slot'] = _local_slot(
                dev, info['uuid'], source_context)
    return info, found, pci_controllers, usb_controllers


def _observed_shape(actual, saved):
    # Historical descriptors did not record nested console target models.
    # Preserve their existing-domain observation semantics only; preparation
    # still requires the full newly captured shape for executable rebuilds.
    if (actual is not None and saved is not None and
            'target_model' not in saved):
        actual = dict(actual)
        actual.pop('target_model', None)
    return actual == saved


def _same_device(a, b):
    if a is None or b is None:
        return False
    return (a['identity'] == b['identity'] and a['model'] == b['model'] and
            a['alias'] == b['alias'] and
            _observed_shape(a.get('shape'), b.get('shape')) and
            (('local_disk_slot' not in a or 'local_disk_slot' not in b) or
             a['local_disk_slot'] == b['local_disk_slot']) and
            _semantic_address(etree.Element('address', **a['address'])) ==
            _semantic_address(etree.Element('address', **b['address'])))


def _same_devices(a, b):
    return a.keys() == b.keys() and all(_same_device(a[k], b[k]) for k in a)


def _port_signature(xml):
    node = etree.fromstring(xml.encode())
    children = []
    for child in node:
        values = (_semantic_address(child) if child.tag == 'address' else
                  tuple(sorted(_controller_attributes(child).items())))
        children.append((child.tag, values))
    return (tuple(sorted(_controller_attributes(node).items())),
            tuple(sorted(children)))


def _same_ports(a, b):
    return sorted(_port_signature(x) for x in a) == sorted(
        _port_signature(x) for x in b)


def pin_image_meta(image_meta, topology):
    """Use the saved canonical machine without changing caller metadata."""
    canonical = topology['machine']['type']
    requested = image_meta.properties.get('hw_machine_type')
    aliases = {'pc': 'pc-i440fx-', 'q35': 'pc-q35-'}
    if (requested is not None and requested != canonical and
            (requested not in aliases or
             not canonical.startswith(aliases[requested]))):
        raise exception.LunHotplugConflict()
    pinned = copy.deepcopy(image_meta)
    pinned.properties.hw_machine_type = canonical
    return pinned


def allocation_matches(descriptor, allocation):
    """Schema2 adopted identities do not promote runtime aliases."""
    if allocation.get('identity_kind') == 'adopted':
        return (descriptor['identity'] == 'disk:' + allocation[
            'target_dev'] and
                descriptor['alias'] == allocation['alias'])
    return (descriptor['identity'].startswith('disk:') and
            descriptor['alias'] == allocation['alias'])


def adopt(live_xml, persistent_xml, topology, bindings, boot_bindings=None,
          boot_origin=None, source_context=None):
    """Accept existing frontend identities only; never allocate or edit XML.

    Bindings are protected server-side BDM observations. Storage authorization
    and whole-device identity are qualified by the caller before publication.
    """
    machine, live, ports, usb = _snapshot(live_xml, source_context)
    other, inactive, other_ports, other_usb = _snapshot(
        persistent_xml, source_context)
    if (machine != other or machine['uuid'] != topology['instance_uuid'] or
            not _same_devices(live, inactive) or
            not _same_ports(ports, other_ports) or
            not _same_ports(usb, other_usb)):
        raise exception.LunHotplugConflict()
    saved = topology.get('machine')
    if saved and (any(saved.get(k) != v for k, v in machine.items()) or
                  not _same_ports(saved.get('pci_controllers', []), ports) or
                  not _same_ports(saved.get('usb_controllers', []), usb)):
        raise exception.LunHotplugConflict()
    for descriptor in topology.get('preserved_devices', []):
        if not _same_device(live.get(descriptor['identity']), descriptor):
            raise exception.LunHotplugConflict()
    result = copy.deepcopy(topology)
    boot = lun_boot.capture(etree.fromstring(live_xml),
                            bindings if boot_bindings is None
                            else boot_bindings,
                            origin=boot_origin)
    if lun_boot.observe(etree.fromstring(persistent_xml)) != {
            k: boot[k] for k in ('version', 'os', 'devices')}:
        raise exception.LunHotplugConflict()
    if topology.get('schema_version') == 2 and topology.get('machine'):
        lun_boot.check(etree.fromstring(live_xml), topology)
        boot = copy.deepcopy(lun_boot.saved(topology))
    result['schema_version'] = 2
    result['machine'] = dict(machine, pci_controllers=ports,
        usb_controllers=usb, boot=boot)
    _retain_slots(live, topology, source_context)
    result['preserved_devices'] = list(live.values())
    seen = set()
    for binding in bindings:
        volume = binding['volume_id']
        name = binding['device_name'].removeprefix('/dev/')
        descriptor = live.get('disk:' + name)
        if volume in seen or descriptor is None:
            raise exception.LunHotplugConflict()
        seen.add(volume)
        shape = descriptor['shape']
        address = _address(etree.Element('address', **descriptor['address']))
        if (shape.get('device') != 'lun' or
                shape.get('target', {}).get('bus') != 'scsi' or
                address[0] != 'drive'):
            raise exception.LunHotplugUnsupported()
        index = address[1]
        controller = live.get('controller:scsi:%s' % index)
        if not controller or controller['model'] != 'virtio-scsi':
            raise exception.LunHotplugUnsupported()
        pci = _address(etree.Element('address', **controller['address']))
        if pci[0] != 'pci':
            raise exception.LunHotplugUnsupported()
        existing = result['allocations'].get(volume)
        if existing:
            if (existing['bdm_uuid'] != binding['uuid'] or
                    not allocation_matches(descriptor, existing) or
                    address[1:] != tuple(existing[k] for k in
                        ('controller', 'bus', 'target', 'unit'))):
                raise exception.LunHotplugConflict()
        else:
            result['allocations'][volume] = dict(
                volume_id=volume, bdm_uuid=binding['uuid'],
                identity_kind='adopted', target_dev=name,
                alias=descriptor['alias'],
                **dict(zip(('controller', 'bus', 'target', 'unit'),
                           address[1:])))
        matching = [c for c in result['controllers'] if c['index'] == index]
        if matching:
            current = matching[0]
            if (current['alias'] != controller['alias'] or
                    current['model'] != controller['model'] or
                    tuple(current['pci_address'][k] for k in
                        ('domain', 'bus', 'slot', 'function')) != pci[1:]):
                raise exception.LunHotplugConflict()
        else:
            # Stable deterministic internal ID; never installed as an alias.
            ident = str(uuid.uuid5(uuid.UUID(machine['uuid']),
                                  'adopted-scsi:%s' % index))
            result['controllers'].append(dict(
                id=ident, type='scsi', index=index, model='virtio-scsi',
                    managed=False,
                pci_multifunction=controller['address'].get(
                    'multifunction', 'off'),
                identity_kind='adopted', alias=controller['alias'],
                pci_address=dict(zip(('domain', 'bus', 'slot', 'function'),
                                     pci[1:]))))
    actual = {d['identity'] for d in live.values()
              if d.get('shape', {}).get('device') == 'lun'}
    expected = {'disk:' + b['device_name'].removeprefix('/dev/')
                for b in bindings}
    if actual != expected or not actual or not set(
            topology['allocations']).issubset(seen):
        raise exception.LunHotplugConflict()
    return result


def plan(live_xml, persistent_xml, topology, volume_id, bdm_uuid,
         source_context=None):
    live_machine, live, ports, usb = _snapshot(live_xml, source_context)
    inactive_machine, inactive, inactive_ports, inactive_usb = _snapshot(
        persistent_xml, source_context)
    for xml in (live_xml, persistent_xml):
        lun_boot.check(etree.fromstring(xml), topology)
    if live_machine != inactive_machine or not _same_devices(live, inactive):
        raise exception.LunHotplugConflict()
    # PCI descriptors include target topology which addresses alone omit.
    if (not _same_ports(ports, inactive_ports) or
            not _same_ports(usb, inactive_usb)):
        raise exception.LunHotplugConflict()
    if topology['instance_uuid'] != live_machine['uuid']:
        raise exception.LunHotplugConflict()
    saved_machine = topology.get('machine')
    if saved_machine and any(saved_machine.get(k) != v
                             for k, v in live_machine.items()):
        raise exception.LunHotplugConflict()
    if saved_machine and not _same_ports(
            saved_machine.get('pci_controllers', []), ports):
        raise exception.LunHotplugConflict()
    if saved_machine and not _same_ports(
            saved_machine.get('usb_controllers', []), usb):
        raise exception.LunHotplugConflict()
    for previous in topology.get('preserved_devices', []):
        if not _same_device(live.get(previous['identity']), previous):
            raise exception.LunHotplugConflict()
    result = copy.deepcopy(topology)
    if volume_id in result['allocations']:
        raise exception.LunHotplugConflict()
    result['machine'] = dict(live_machine, pci_controllers=ports,
                             usb_controllers=usb)
    if lun_boot.saved(topology):
        result['machine']['boot'] = copy.deepcopy(lun_boot.saved(topology))
    _retain_slots(live, topology, source_context)
    result['preserved_devices'] = list(live.values())
    controllers = result['controllers']
    scsi_indices = {int(k.split(':')[2]) for k in live
                    if k.startswith('controller:scsi:')}
    occupied = {_address(etree.Element('address', **d['address']))
                for d in live.values()}
    managed_indices = {c['index'] for c in controllers}
    for allocation in result['allocations'].values():
        matching = [d for d in live.values()
                    if allocation_matches(d, allocation)]
        expected = ('drive',) + tuple(allocation[k] for k in
                                      ('controller', 'bus', 'target', 'unit'))
        if (len(matching) != 1 or
                allocation['controller'] not in managed_indices or
                matching[0]['shape'].get('device') != 'lun' or
                matching[0]['shape'].get('target', {}).get('bus') != 'scsi' or
                _address(etree.Element('address', **matching[0]['address'])) !=
                expected):
            raise exception.LunHotplugConflict()
    chosen = None
    for controller in controllers:
        ident = 'controller:scsi:%s' % controller['index']
        actual = live.get(ident)
        pci = controller.get('pci_address')
        expected = _semantic_address(etree.Element(
            'address', type='pci', multifunction=controller.get(
                'pci_multifunction', 'off'),
            **{k: str(v) for k, v in pci.items()}))
        if (not actual or actual['model'] != 'virtio-scsi' or
                actual['alias'] != controller['alias'] or
                _semantic_address(etree.Element(
                    'address', **actual['address'])) != expected):
            raise exception.LunHotplugConflict()
        if chosen is None:
            chosen = controller
    if chosen is None:
        index = 0
        while index in scsi_indices:
            index += 1
        used_pci = {a[1:] for a in occupied if a[0] == 'pci'}
        if 'i440fx' in live_machine['type']:
            candidates = [(0, 0, slot, 0) for slot in range(3, 32)]
            candidates = [c for c in candidates if not any(
                x[:3] == c[:3] for x in used_pci)]
        else:
            candidates = []
            for port in ports:
                node = etree.fromstring(port.encode())
                target = node.find('target')
                if (node.get('model') == 'pcie-root-port' and
                        target is not None and target.get('hotplug') != 'off'):
                    bus = int(node.get('index'))
                    if not any(x[1] == bus for x in used_pci):
                        candidates.append((0, bus, 0, 0))
        if not candidates:
            raise exception.LunHotplugUnsupported()
        pci = dict(zip(('domain', 'bus', 'slot', 'function'), candidates[0]))
        ident = str(uuid.uuid4())
        chosen = {'id': ident, 'alias': 'ua-' + ident, 'index': index,
                  'model': 'virtio-scsi', 'managed': True, 'pci_address': pci}
        controllers.append(chosen)
    used = {(a[1], a[2], a[3], a[4]) for a in occupied if a[0] == 'drive'}
    used.update((a['controller'], a['bus'], a['target'], a['unit'])
                for a in result['allocations'].values())
    for unit in range(256):
        if (chosen['index'], 0, 0, unit) not in used:
            break
    else:
        raise exception.LunHotplugUnsupported()
    allocation = {'volume_id': volume_id, 'bdm_uuid': bdm_uuid,
                  'alias': config.make_libvirt_device_alias(volume_id),
                  'controller': chosen['index'], 'bus': 0, 'target': 0,
                  'unit': unit}
    result['allocations'][volume_id] = allocation
    return result, allocation


def restore_xml(xml, topology, observation=False):
    root = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
    lun_boot.check(root, topology)
    os_type = root.find('./os/type')
    machine = topology['machine']
    if (root.get('type') != machine['domain_type'] or
            root.findtext('uuid') != machine['uuid'] or os_type is None or
            os_type.get('arch') != machine['arch'] or
            os_type.get('machine') != machine['type']):
        raise exception.LunHotplugConflict()
    devices = root.find('devices')
    if devices is None:
        raise exception.LunHotplugConflict()
    for dev in list(devices):
        if dev.tag == 'controller' and dev.get('type') == 'pci':
            devices.remove(dev)
    for desc in topology['machine'].get('pci_controllers', []):
        devices.insert(0, etree.fromstring(desc.encode()))
    saved_usb = [etree.fromstring(x.encode())
                 for x in machine.get('usb_controllers', [])]
    indices = {d.get('index') for d in saved_usb}
    for index in indices:
        current = [d for d in devices.findall('controller[@type="usb"]')
                   if d.get('index') == index]
        saved = [d for d in saved_usb if d.get('index') == index]
        models = {d.get('model') for d in current}
        if current and models not in ({None}, {d.get('model') for d in saved}):
            raise exception.LunHotplugConflict()
        for dev in current:
            devices.remove(dev)
        devices.extend(saved)
    by_id = {}
    for dev in devices:
        try:
            ident = _identity(dev)
        except exception.LunHotplugUnsupported:
            continue
        if ident in by_id:
            raise exception.LunHotplugConflict()
        by_id[ident] = dev
    for desc in topology['preserved_devices']:
        dev = by_id.get(desc['identity'])
        parts = desc['identity'].split(':')
        if (dev is None and parts[0] == 'controller' and
                parts[1] in ('usb', 'ide', 'sata', 'virtio-serial')):
            # Libvirt materializes these machine defaults, while Nova may
            # leave them implicit. Recreate only their saved frontend shape.
            shape = desc['shape']
            dev = etree.Element('controller', **{
                k: v for k, v in shape.items() if not isinstance(v, dict)})
            for name, values in shape.items():
                if isinstance(values, dict):
                    dev.append(etree.Element(name, **values))
            devices.append(dev)
        if (dev is not None and parts[:2] == ['controller', 'usb'] and
                dev.get('model') is None and desc['model'] is not None):
            dev.set('model', desc['model'])  # Original autodetect result.
        shape_matches = (dev is not None and (
            _observed_shape(_shape(dev), desc.get('shape')) if observation
            else _shape(dev) == desc.get('shape')))
        if (dev is None or dev.get('model') != desc['model'] or
                not shape_matches):
            raise exception.LunHotplugConflict()
        old = dev.find('address')
        if old is not None:
            dev.remove(old)
        dev.append(etree.Element('address', **desc['address']))
        if desc['alias']:
            old_alias = dev.find('alias')
            if old_alias is not None:
                dev.remove(old_alias)
            dev.append(etree.Element('alias', name=desc['alias']))
    restored = etree.tostring(root, encoding='unicode')
    # Reject collisions introduced by new generated devices.
    _snapshot(restored)
    return restored


class DeferredVolume(config.LibvirtConfigGuestDisk):
    """Frontend-only config used solely during managed guest preflight."""

    def __init__(self):
        super().__init__()
        # Network without a protocol emits no source. This object must always
        # be replaced before returning the completed guest configuration.
        self.source_type = 'network'


class ManagedGuest(config.LibvirtConfigGuest):
    """Guest whose every XML serialization restores durable addresses."""

    def __init__(self, topology):
        super().__init__()
        self.lun_topology = topology

    def format_dom(self):
        root = super().format_dom()
        lun_boot.rebuild(root, self.lun_topology,
                         getattr(self, 'lun_boot_explicit_policy', False))
        return etree.fromstring(restore_xml(
            etree.tostring(root), self.lun_topology).encode())


class AdoptedPCIAddress(config.LibvirtConfigGuestDeviceAddressPCI):
    """Preserve the accepted controller's PCI multifunction semantics."""
    def __init__(self, multifunction):
        super().__init__()
        self.multifunction = multifunction

    def format_dom(self):
        result = super().format_dom()
        result.set('multifunction', self.multifunction)
        return result


def apply_config(guest_storage_config, topology, bdms):
    """Restore managed disks and retain managed controllers when empty."""
    volumes = {bdm['volume_id']: bdm['uuid'] for bdm in bdms
               if bdm.get('volume_id')}
    disks = {}
    controllers = {}
    for device in guest_storage_config:
        if isinstance(device, config.LibvirtConfigGuestDisk) and device.alias:
            if device.alias in disks:
                raise exception.LunHotplugConflict()
            disks[device.alias] = device
        if (isinstance(device, config.LibvirtConfigGuestController) and
                device.type == 'scsi'):
            index = int(device.index or 0)
            if index in controllers:
                raise exception.LunHotplugConflict()
            controllers[index] = device
    for volume_id, allocation in topology['allocations'].items():
        if allocation.get('identity_kind') == 'adopted':
            matches = [d for d in guest_storage_config
                       if isinstance(d, config.LibvirtConfigGuestDisk) and
                       d.target_dev == allocation['target_dev'] and
                       d.alias in (allocation['alias'],
                                   config.make_libvirt_device_alias(
                                       volume_id))]
            disk = matches[0] if len(matches) == 1 else None
        else:
            disk = disks.get(allocation['alias'])
        if (volumes.get(volume_id) != allocation['bdm_uuid'] or not disk or
                disk.target_bus != 'scsi' or disk.source_device != 'lun'):
            raise exception.LunHotplugConflict()
        if allocation.get('identity_kind') == 'adopted':
            disk.alias = allocation['alias']
        disk.device_addr = config.LibvirtConfigGuestDeviceAddressDrive()
        for name in ('controller', 'bus', 'target', 'unit'):
            setattr(disk.device_addr, name, allocation[name])
    for controller in topology['controllers']:
        index = controller['index']
        device = controllers.get(index)
        if device:
            if device.model != controller['model']:
                raise exception.LunHotplugConflict()
        else:
            device = config.LibvirtConfigGuestController()
            device.type = 'scsi'
            device.index = index
            device.model = controller['model']
            guest_storage_config.append(device)
        device.alias = controller['alias']
        device.device_addr = (AdoptedPCIAddress(controller[
            'pci_multifunction'])
            if controller.get('identity_kind') == 'adopted' else
            config.LibvirtConfigGuestDeviceAddressPCI())
        for name, value in controller['pci_address'].items():
            setattr(device.device_addr, name, value)


def release_allocation(topology, volume_id):
    """Release a confirmed detached disk; retain its empty controller.

    This pure helper cannot authorize cleanup. The coordinator may persist its
    result only after native disk absence and attachment cleanup are confirmed.
    Ordinary disk/NIC mutation must likewise maintain preserved_devices under
    the lifecycle guard; stale descriptors deliberately fail regeneration.
    """
    result = copy.deepcopy(topology)
    allocation = result['allocations'].pop(volume_id, None)
    if allocation is not None:
        matches = [d['identity'] for d in result['preserved_devices']
                   if allocation_matches(d, allocation)]
        # A schema1 promotion preserves descriptors exactly; its managed
        # allocation may not yet have a preserved_devices entry. The accepted
        # boot association supplies the same exact BDM/volume identity.
        boot = lun_boot.saved(result)
        if boot is not None:
            matches.extend(identity for identity, binding in
                boot['bindings'].items() if binding == dict(
                    uuid=allocation['bdm_uuid'], volume_id=volume_id))
        for identity in set(matches):
            lun_boot.release(result, identity)
        result['preserved_devices'] = [d for d in result['preserved_devices']
            if not allocation_matches(d, allocation)]
    return result


def saved_frontend(topology, bindings):
    """Validate a saved layout without discovering a domain or any backend.

    This is a compatibility probe only. Its synthetic sources must never be
    supplied to a domain definition; actual regeneration uses ManagedGuest.
    """
    lun_boot.check_bindings(topology, bindings)
    machine = topology['machine']
    root = etree.Element('domain', type=machine['domain_type'])
    etree.SubElement(root, 'uuid').text = machine['uuid']
    os = etree.SubElement(root, 'os')
    etree.SubElement(os, 'type', arch=machine['arch'],
                     machine=machine['type']).text = 'hvm'
    devices = etree.SubElement(root, 'devices')
    managed = {c['alias'] for c in topology['controllers'] if c['alias']}
    managed.update(a['alias'] for a in topology['allocations'].values()
                   if a['alias'])
    adopted = {'controller:scsi:%s' % c['index']
               for c in topology['controllers']
               if c.get('identity_kind') == 'adopted'}
    adopted.update('disk:' + a['target_dev']
                   for a in topology['allocations'].values()
                   if a.get('identity_kind') == 'adopted')
    raw_ids = set()
    for key in ('pci_controllers', 'usb_controllers'):
        for xml in machine.get(key, []):
            node = etree.fromstring(xml.encode())
            raw_ids.add(_identity(node))
            devices.append(node)
    for descriptor in topology['preserved_devices']:
        if (descriptor['alias'] in managed or
                descriptor['identity'] in raw_ids | adopted):
            continue
        shape = descriptor['shape']
        node = etree.SubElement(
            devices, descriptor['identity'].split(':')[0],
            **{k: v for k, v in shape.items()
               if not isinstance(v, dict) and k != 'target_model'})
        for key, value in shape.items():
            if isinstance(value, dict) and key != 'target_model':
                etree.SubElement(node, key, **value)
        if shape.get('target_model') is not None:
            etree.SubElement(node.find('target'), 'model',
                             **shape['target_model'])
        if descriptor['identity'].startswith('interface:'):
            etree.SubElement(node, 'mac', address=
                             descriptor['identity'].split(':', 1)[1])
        if descriptor['alias']:
            etree.SubElement(node, 'alias', name=descriptor['alias'])
        etree.SubElement(node, 'address', **descriptor['address'])
    configs, bdms = [], []
    for allocation in topology['allocations'].values():
        matches = [b for b in bindings
                   if b['uuid'] == allocation['bdm_uuid'] and
                   b['volume_id'] == allocation['volume_id']]
        if len(matches) != 1:
            raise exception.LunHotplugConflict()
        binding = matches[0]
        disk = config.LibvirtConfigGuestDisk()
        disk.source_device = 'lun'
        disk.source_type = 'block'
        disk.source_path = '/dev/qualification-only'
        disk.driver_format = 'raw'
        disk.target_bus = 'scsi'
        disk.target_dev = binding['device_name'].removeprefix('/dev/')
        disk.alias = allocation['alias']
        configs.append(disk)
        bdms.append(dict(volume_id=binding['volume_id'], uuid=binding['uuid'],
                         mount_device=binding['device_name']))
    apply_config(configs, topology, bdms)
    devices.extend(c.format_dom() for c in configs)
    if lun_boot.saved(topology):
        lun_boot.apply(root, lun_boot.saved(topology))
    xml = etree.tostring(root, encoding='unicode')
    restored = restore_xml(xml, topology)
    _snapshot(restored)
    return restored
