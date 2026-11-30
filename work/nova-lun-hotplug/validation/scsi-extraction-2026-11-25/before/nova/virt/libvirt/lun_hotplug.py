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

"""Internal, single-call LUN primitives for the durable coordinator.

These methods do not authorize, dispatch, retry or clean up an operation. The
coordinator must seal an intent, win its durable dispatch CAS, then invoke it
once. DISPATCHED/UNKNOWN phases may only be observed. A returned native call
is not proof of effect. Disconnect requires separately proved live AND config
absence and coordinator ownership; no exception path here disconnects storage.

XML/config objects and connection_info are protected local/BDM data. Only safe
intent dictionaries and observation states may enter topology/public results.
"""

import copy
import hashlib
import math
import re
import time

from lxml import etree
from os_brick import exception as brick_exception
from os_brick.initiator import linuxscsi
from oslo_serialization import jsonutils

import nova.conf
from nova import exception
from nova.privsep import lun_hotplug as identity
from nova.virt import block_device
from nova.virt.libvirt import guest as libvirt_guest
from nova.virt.libvirt import lun_boot
from nova.virt.libvirt import lun_topology


CONF = nova.conf.CONF


def _hash(value):
    return hashlib.sha256(jsonutils.dumps(
        value, sort_keys=True, separators=(',', ':'), allow_nan=False,
        default=None).encode('utf-8')).hexdigest()


def connection_identity(connection_info):
    """Extract target/LUN pairs, never credentials or host paths.

    Cinder plural target_luns are parallel to target_wwn/target_iqns, never a
    Cartesian product. A scalar target_lun can describe several target ports.
    """
    try:
        protocol = connection_info['driver_volume_type']
        if protocol not in ('fibre_channel', 'iscsi'):
            raise exception.LunHotplugUnsupported()
        data = connection_info['data']
        for source in (connection_info, data):
            if any(source.get(key) for key in (
                    'encrypted', 'encryption', 'multiattach', 'reservations',
                    'pr', 'encryption_key_id')):
                raise exception.LunHotplugUnsupported()
        if protocol == 'fibre_channel':
            targets = data.get('target_wwns') or data.get('target_wwn')
        else:
            targets = data.get('target_iqns') or data.get('target_iqn')
        if isinstance(targets, str):
            targets = [targets]
        if not isinstance(targets, list) or not targets:
            raise exception.LunHotplugUnsupported()
        luns = data.get('target_luns')
        if luns is None:
            luns = [data['target_lun']] * len(targets)
        if protocol == 'fibre_channel' and isinstance(luns, list) and (
                len(luns) == 1):
            luns = luns * len(targets)
        if not isinstance(luns, list) or len(luns) != len(targets):
            raise exception.LunHotplugUnsupported()
        paths = []
        for target, lun in zip(targets, luns):
            if isinstance(lun, bool) or not re.fullmatch(r'\d+', str(lun)):
                raise exception.LunHotplugUnsupported()
            lun = linuxscsi.LinuxSCSI.lun_for_addressing(
                int(lun), data.get('addressing_mode'))
            if not 0 <= lun < 2 ** 64:
                raise exception.LunHotplugUnsupported()
            path = {'target': identity.normalize_target(protocol, target),
                    'lun': lun}
            if path not in paths:
                paths.append(path)
        return {'protocol': protocol, 'paths': paths}
    except (KeyError, TypeError, ValueError,
            brick_exception.InvalidParameterValue):
        raise exception.LunHotplugUnsupported() from None


def _parse(xml):
    # No network, entity expansion or recovery of malformed XML.
    return etree.fromstring(xml.encode() if isinstance(xml, str) else xml,
                            etree.XMLParser(resolve_entities=False,
                                            no_network=True))


def _normalized_device(node):
    """Protected full device/backend fingerprint with narrow runtime removal.

    Do not use topology._shape here: it deliberately omits backend sources.
    Generated aliases and runtime tap names do not identify guest devices.
    Unknown/unsupported XML remains a conservative mismatch, not normalization.
    """
    attributes = dict(node.attrib)
    if node.tag == 'address':
        attributes = dict(lun_topology._semantic_address(node))
    elif node.tag == 'boot' and 'order' in attributes:
        try:
            attributes['order'] = str(int(attributes['order'], 10))
        except ValueError:
            raise exception.LunHotplugUnsupported()
    elif node.tag == 'nvram' and node.get('type') == 'file' and not len(node):
        attributes.pop('type')
    elif node.tag in ('bios', 'bootmenu'):
        key = 'rebootTimeout' if node.tag == 'bios' else 'timeout'
        if key in attributes:
            try:
                value = int(attributes[key], 10)
                if value >= (-1 if node.tag == 'bios' else 0):
                    attributes[key] = str(value)
            except ValueError:
                pass  # Unsupported old forms retain conservative raw hashing.
    elif node.tag == 'controller':
        attributes = lun_topology._controller_attributes(node)
    pty = node.tag in ('serial', 'console', 'channel') and (
        node.get('type') == 'pty')
    if pty:
        attributes.pop('tty', None)
    children = []
    for child in node:
        if pty and child.tag == 'source':
            continue  # Libvirt allocates the runtime pseudo-terminal.
        if (child.tag == 'alias' and
                not child.get('name', '').startswith('ua-')):
            continue
        if node.tag == 'interface' and child.tag == 'target':
            continue
        children.append(_normalized_device(child))
    return {'tag': node.tag, 'attributes': attributes,
            'text': node.text if node.text and node.text.strip() else None,
            'children': sorted(children, key=_hash)}


def _unaddressed_service(node):
    """Known non-addressed service/backend XML, not unproved guest hardware.

    These nodes cannot attach a whole block disk via a missing frontend
    address. Full scoped hashes still protect their non-runtime XML during
    detach. File/dev character backends and unknown hardware fail closed.
    """
    if node.tag == 'emulator':
        return True
    if node.tag == 'controller':
        return node.get('type') in ('pci', 'usb')
    if node.tag == 'graphics':
        return node.get('type') in (
            'vnc', 'spice', 'egl-headless', 'sdl', 'dbus')
    if node.tag in ('serial', 'console', 'channel'):
        return node.get('type') in (
            'pty', 'unix', 'tcp', 'spicevmc', 'spiceport')
    if node.tag == 'input':
        return node.get('bus') == 'ps2' and node.get('type') in (
            'mouse', 'keyboard')
    if node.tag == 'memballoon':
        return node.get('model') == 'none'
    if node.tag == 'video':
        return node.find('model') is not None and node.find('model').get(
            'type') == 'none'
    if node.tag == 'audio':
        return node.get('type') in ('none', 'spice')
    return False


def _validate_detach_layout(xmls):
    """Read-only common admission: never attach into an undetachable layout."""
    disk_backends = {}
    for scope, xml in xmls.items():
        nodes = _parse(xml).find('devices')
        if nodes is None:
            raise exception.LunHotplugUnsupported()
        for node in nodes:
            if (node.find('address') is None and
                    not _unaddressed_service(node)):
                raise exception.LunHotplugUnsupported()
        disk_backends[scope] = sorted(
            _hash(_normalized_device(node)) for node in nodes
            if node.tag == 'disk')
    # Storage backends must agree. Other service XML can have scope-specific
    # generated details (e.g. VNC port), frozen in its own per-scope hash.
    if disk_backends['live'] != disk_backends['config']:
        raise exception.LunHotplugConflict()


def _backing_sources(disk):
    """Read only explicit, bounded raw/qcow2 chains in libvirt XML.

    A qcow2 node needs an explicit backingStore, including an empty terminal
    marker when it has no backing. An omitted inactive chain is unknown.
    """
    if (disk.find('.//dataStore') is not None or
            disk.find('mirror') is not None):
        raise exception.LunHotplugUnsupported()
    if not disk.findall('source') and disk.get('device') == 'cdrom':
        return []
    result, seen, node = [], set(), disk
    for depth in range(32):
        sources = node.findall('source')
        format_node = node.find('driver' if depth == 0 else 'format')
        if (len(sources) != 1 or format_node is None or
                format_node.get('type') not in ('raw', 'qcow2')):
            raise exception.LunHotplugUnsupported()
        kind, source = node.get('type'), sources[0]
        key = (kind, _hash(_normalized_device(source)))
        if key in seen:
            raise exception.LunHotplugUnsupported()
        seen.add(key)
        result.append((kind, source))
        stores = node.findall('backingStore')
        if not stores and format_node.get('type') == 'raw':
            return result
        if len(stores) != 1:
            raise exception.LunHotplugUnsupported()
        node = stores[0]
        if not len(node) and not node.attrib:
            return result
        if format_node.get('type') == 'raw':
            raise exception.LunHotplugUnsupported()
    raise exception.LunHotplugUnsupported()


def _independent_backing(xml, wwid=None, departing_alias=None):
    """Prove supported same-domain disks and optionally exclude one LUN.

    Every explicit file/block source and image backing source must resolve.
    RBD objects are independent of the host's FC/iSCSI block namespace.
    This read-only gate is shared by attach admission and detach observation.
    """
    devices = _parse(xml).find('devices')
    if devices is None:
        raise exception.LunHotplugUnsupported()
    for disk in devices.findall('disk'):
        if departing_alias is not None and _selected(disk, departing_alias):
            continue
        for kind, source in _backing_sources(disk):
            if kind == 'network':
                if (source.get('protocol') != 'rbd' or
                        not source.get('name')):
                    raise exception.LunHotplugUnsupported()
                continue
            attribute = {'file': 'file', 'block': 'dev'}.get(kind)
            if attribute is None or not source.get(attribute):
                raise exception.LunHotplugUnsupported()
            proof = identity.inspect_backing(source.get(attribute), kind)
            if wwid is not None and wwid in proof['wwids']:
                raise exception.LunHotplugConflict()


def _devices_digest(xml, departing_alias=None):
    machine, devices, pci, usb = lun_topology._snapshot(xml)
    root = _parse(xml)
    native = root.find('devices')
    if departing_alias is not None:
        matches = [node for node in native
                   if node.tag == 'disk' and _selected(node, departing_alias)]
        if len(matches) != 1:
            raise exception.LunHotplugConflict()
        native.remove(matches[0])
    return _hash({'machine': machine, 'devices': _normalized_device(native),
                  'os': {'attributes': dict(root.find('os').attrib),
                         'children': [_normalized_device(c)
                                      for c in root.find('os')]}})


def _descriptor(node, selector=None):
    alias = node.find('alias')
    alias = None if alias is None else alias.get('name')
    adopted = isinstance(selector, dict) and selector.get(
        'identity_kind') == 'adopted'
    if adopted:
        alias = alias if alias and alias.startswith('ua-') else None
        if alias != selector.get('alias'):
            raise exception.LunHotplugConflict()
    elif not alias or not re.fullmatch('ua-[0-9a-f-]{36}', alias):
        raise exception.LunHotplugUnsupported()
    address = node.find('address')
    if address is None:
        raise exception.LunHotplugUnsupported()
    result = {'kind': node.tag, 'alias': alias,
              'address': dict(lun_topology._semantic_address(address))}
    if node.tag == 'controller':
        if (node.get('type') != 'scsi' or
                node.get('model') != 'virtio-scsi' or
                address.get('type') != 'pci'):
            raise exception.LunHotplugUnsupported()
        result.update(model='virtio-scsi', index=int(node.get('index')))
    elif node.tag == 'disk':
        driver, target, source = (node.find(key) for key in
                                  ('driver', 'target', 'source'))
        if (node.get('device') != 'lun' or node.get('type') != 'block' or
                address.get('type') != 'drive' or driver is None or
                driver.get('type') != 'raw' or target is None or
                target.get('bus') != 'scsi' or
                not re.fullmatch('sd[a-z]+', target.get('dev', '')) or
                source is None or set(source.attrib) != {'dev'} or
                not source.get('dev') or len(source) or
                any(node.find(key) is not None for key in
                    ('serial', 'blockio', 'encryption', 'shareable'))):
            raise exception.LunHotplugUnsupported()
        result.update(target=target.get('dev'), bus='scsi', type='block',
                      device='lun', format='raw')
    else:
        raise exception.LunHotplugUnsupported()
    if adopted:
        result['identity_kind'] = 'adopted'
    return result


def _selected(node, selector):
    if isinstance(selector, dict):
        if selector.get('identity_kind') != 'adopted':
            raise exception.LunHotplugConflict()
        if node.tag != ('controller' if 'index' in selector else 'disk'):
            return False
        try:
            descriptor = _descriptor(node, selector)
        except (exception.LunHotplugUnsupported,
                exception.LunHotplugConflict, ValueError, TypeError):
            return False
        if node.tag == 'controller':
            return (descriptor['index'] == selector['index'] and
                    descriptor['model'] == selector['model'] and
                    descriptor['address'] == dict(
                        lun_topology._semantic_address(
                        etree.Element('address', type='pci',
                            multifunction=selector.get(
                            'pci_multifunction', 'off'), **{
                            k: str(v) for k, v in
                            selector['pci_address'].items()}))))
        target = selector.get('target_dev', selector.get('target'))
        address = selector.get('address') or dict(type='drive', **{
            k: str(selector[k]) for k in ('controller', 'bus', 'target',
                'unit')})
        return descriptor['target'] == target and descriptor[
            'address'] == address
    alias = node.find('alias')
    return alias is not None and alias.get('name') == selector


def _saved_device(nodes, saved):
    if saved.get('identity_kind') != 'adopted':
        return _managed_device(nodes, saved['alias'])
    matches = [node for node in nodes if _selected(node, saved)]
    if len(matches) != 1:
        raise exception.LunHotplugConflict()
    return matches[0], _descriptor(matches[0], saved)


def _managed_device(nodes, alias):
    """Strict existing managed frontend, never a topology-only disk shape."""
    matches = [node for node in nodes if node.find('alias') is not None and
               node.find('alias').get('name') == alias]
    if len(matches) != 1:
        raise exception.LunHotplugConflict()
    try:
        return matches[0], _descriptor(matches[0])
    except exception.LunHotplugUnsupported:
        # Durable managed identity exists, but its native shape has drifted.
        raise exception.LunHotplugConflict() from None


def _safe_identity(value):
    if not isinstance(value, dict) or set(value) != {
            'protocol', 'wwid', 'paths', 'multipath', 'authorized_paths',
            'connection_ref'}:
        raise exception.LunHotplugUnsupported()
    if value['protocol'] not in ('fibre_channel', 'iscsi') or not isinstance(
            value['multipath'], bool):
        raise exception.LunHotplugUnsupported()
    for paths in (value['paths'], value['authorized_paths']):
        if not isinstance(paths, list) or not paths:
            raise exception.LunHotplugUnsupported()
        for path in paths:
            if (set(path) != {'target', 'lun'} or
                    type(path['lun']) is not int or
                    path['lun'] < 0 or identity.normalize_target(
                        value['protocol'], path['target']) != path['target']):
                raise exception.LunHotplugUnsupported()
    if any(path not in value['authorized_paths'] for path in value['paths']):
        raise exception.LunHotplugUnsupported()
    reference = value['connection_ref']
    if (not isinstance(reference, dict) or set(reference) != {
            'bdm_uuid', 'volume_id', 'connection_sha256'} or
            any(not isinstance(reference[k], str) or not re.fullmatch(
                '[0-9a-f-]{36}', reference[k]) for k in ('bdm_uuid',
                                                       'volume_id')) or
            not isinstance(reference['connection_sha256'], str) or
            not re.fullmatch('[0-9a-f]{64}', reference['connection_sha256'])):
        raise exception.LunHotplugUnsupported()
    if identity.normalize_wwid(value['wwid']) != value['wwid']:
        raise exception.LunHotplugUnsupported()
    return copy.deepcopy(value)


class _XMLSnapshot:
    """Protected immutable XML string used by a later sealed detach."""

    def __init__(self, xml):
        self._xml = xml

    def to_xml(self):
        return self._xml


class NativeAdapter:
    """Trusted internal adapter; no public attach/detach workflow."""

    def __init__(self, driver, instance):
        self.driver = driver
        self.instance = instance

    def _local_source_context(self):
        return dict(instance_uuid=self.instance.uuid,
                    instances_path=CONF.instances_path,
                    rbd_pool=CONF.libvirt.images_rbd_pool)

    def _guest(self):
        guest = self.driver._host.get_guest(self.instance)
        if (guest.uuid != self.instance.uuid or
                not guest.has_persistent_configuration() or
                guest._domain.info()[0] !=
                libvirt_guest.libvirt.VIR_DOMAIN_RUNNING):
            raise exception.LunHotplugUnsupported()
        return guest

    def check_running(self):
        """Read domain identity/RUNNING during intentional partial topology."""
        self._guest()

    def _ready_snapshots(self, topology):
        guest = self._guest()
        xmls = {'live': guest.get_xml_desc(),
                'config': guest.get_xml_desc(dump_inactive=True)}
        machine, devices, pci, usb = lun_topology._snapshot(
            xmls['live'], self._local_source_context())
        other, inactive, other_pci, other_usb = lun_topology._snapshot(
            xmls['config'], self._local_source_context())
        for xml in xmls.values():
            lun_boot.check(_parse(xml), topology)
        saved = topology.get('machine')
        if (machine['uuid'] != self.instance.uuid or
                topology['instance_uuid'] != self.instance.uuid or
                machine != other or
                not lun_topology._same_devices(devices, inactive) or
                not lun_topology._same_ports(pci, other_pci) or
                not lun_topology._same_ports(usb, other_usb) or
                (saved and (any(saved.get(k) != v
                                for k, v in machine.items()) or
                            not lun_topology._same_ports(
                                saved.get('pci_controllers', []), pci) or
                            not lun_topology._same_ports(
                                saved.get('usb_controllers', []), usb)))):
            raise exception.LunHotplugConflict()
        for previous in topology.get('preserved_devices', []):
            if not lun_topology._same_device(
                    devices.get(previous['identity']), previous):
                raise exception.LunHotplugConflict()
        nodes = {scope: list(_parse(xml).find('devices'))
                 for scope, xml in xmls.items()}
        for controller in topology['controllers']:
            expected = _descriptor(
                self.controller_config(controller).format_dom(), controller)
            for scoped_nodes in nodes.values():
                node, descriptor = _saved_device(scoped_nodes, controller)
                if descriptor != expected:
                    raise exception.LunHotplugConflict()
        for allocation in topology['allocations'].values():
            expected = dict(type='drive', **{k: str(allocation[k]) for k in
                            ('controller', 'bus', 'target', 'unit')})
            descriptors, sources = [], []
            for scoped_nodes in nodes.values():
                node, descriptor = _saved_device(scoped_nodes, allocation)
                if (descriptor['kind'] != 'disk' or
                        descriptor['address'] != expected):
                    raise exception.LunHotplugConflict()
                descriptors.append(descriptor)
                sources.append(node.find('source').get('dev'))
            # Readiness has no protected BDM authorization with which to prove
            # that different paths identify the same whole LUN. Fail closed;
            # never emit source paths in the safe readiness response.
            if descriptors[0] != descriptors[1] or sources[0] != sources[1]:
                raise exception.LunHotplugConflict()
        self.driver._host._check_machine_type(
            self.driver._host.get_capabilities(), machine['type'])
        return xmls, dict(machine, pci_controllers=pci, usb_controllers=usb)

    def readiness(self, topology):
        """Strict read-only domain/topology readiness; no allocation/effect.

        This does not confer admission or dispatch authority. Call again under
        the executor lock with fresh durable state immediately before effects.
        """
        from nova.virt.libvirt import storage_adapters
        storage_adapters.qualify_selected()
        xmls, machine = self._ready_snapshots(topology)
        return {'version': 1, 'machine': machine}

    def adoption_inventory(self, topology, bindings, boot_bindings=None):
        """Observe already connected LUNs; no connector/setup/native scope."""
        from nova.virt.libvirt import storage_adapters
        storage_adapters.qualify_selected()
        guest = self._guest()
        xmls = {'live': guest.get_xml_desc(),
                'config': guest.get_xml_desc(dump_inactive=True)}
        _validate_detach_layout(xmls)
        proposed = lun_topology.adopt(
            xmls['live'], xmls['config'], topology, bindings,
            boot_bindings=boot_bindings, boot_origin=dict(
                host=getattr(self.instance, 'host', None),
                node=getattr(self.instance, 'node', None),
                instance_uuid=self.instance.uuid),
            source_context=self._local_source_context())
        evidence = dict(native={s: _devices_digest(x) for s,
            x in xmls.items()},
                        identities={})
        for binding in bindings:
            allocation = proposed['allocations'][binding['volume_id']]
            ci = binding['connection_info']
            authorization = connection_identity(ci)
            if block_device.get_volume_id(ci) != binding['volume_id']:
                raise exception.LunHotplugConflict()
            proofs = []
            for xml in xmls.values():
                node, descriptor = _saved_device(
                    list(_parse(xml).find('devices')), allocation)
                proof = identity.inspect_device(node.find('source').get('dev'),
                    authorization, allocation.get('wwid'))
                declared = ci['data'].get('multipath_id')
                if declared is not None and identity.normalize_wwid(
                        declared) != proof['wwid']:
                    raise exception.LunHotplugConflict()
                # Existing CI path must independently identify the same whole
                # device. A serial or arbitrary source string proves nothing.
                identity.inspect_device(ci['data']['device_path'],
                                        authorization, proof['wwid'])
                selector = (allocation if allocation.get('identity_kind') ==
                            'adopted' else allocation['alias'])
                _independent_backing(xml, proof['wwid'], selector)
                proofs.append(proof)
            if proofs[0]['wwid'] != proofs[1]['wwid']:
                raise exception.LunHotplugConflict()
            allocation['wwid'] = proofs[0]['wwid']
            evidence['identities'][binding['volume_id']] = proofs
        self._ready_snapshots(proposed)
        return proposed, evidence

    def detach_preflight(self, topology, connection_info, *, bdm_uuid,
                         attachment_id, volume_id, target_dev):
        """Return protected per-scope XML snapshots and safe detach intents.

        The coordinator independently reloads BDM/attachment ownership and
        verifies their hashes before sealing/dispatching these snapshots.
        Both scoped disk identities must currently match the saved allocation.
        """
        allocation = topology['allocations'].get(volume_id)
        if (not allocation or allocation['bdm_uuid'] != bdm_uuid or
                not allocation.get('wwid') or not attachment_id):
            raise exception.LunHotplugConflict()
        xmls, machine = self._ready_snapshots(topology)
        meta = lun_topology.pin_image_meta(
            self.instance.image_meta, dict(topology, machine=machine))
        config, verified = self.disk_config(
            connection_info, allocation, target_dev, meta,
            saved_wwid=allocation['wwid'])
        expected = _descriptor(config.format_dom(), allocation)
        configs, intents = {}, {}
        for scope, xml in xmls.items():
            nodes = [_saved_device(list(_parse(xml).find('devices')),
                                   allocation)[0]]
            if _descriptor(nodes[0], allocation) != expected:
                raise exception.LunHotplugConflict()
            identity.inspect_device(nodes[0].find('source').get('dev'), {
                'protocol': verified['protocol'],
                'paths': verified['authorized_paths']}, verified['wwid'])
            configs[scope] = _XMLSnapshot(etree.tostring(
                nodes[0], encoding='unicode'))
            intents[scope] = self.device_intent(
                'detach', scope, configs[scope], verified, selector=allocation)
        return configs, intents

    def detach_topology_intent(self, topology, volume_id):
        """Freeze only a complete known frontend set, including disk backends.

        Unexplained devices cannot become a trusted fresh baseline. Devices
        without durable frontend descriptors are unsupported unless they are
        recognized non-addressed service/backend nodes. PCI/USB controllers
        are already protected by saved machine descriptors. This does not
        change attach readiness. Hashes are internal, not a public projection.
        """
        xmls, machine = self._ready_snapshots(topology)
        known = {d['identity'] for d in topology['preserved_devices']}
        managed = {c['alias'] for c in topology['controllers'] if c['alias']}
        managed.update(a['alias'] for a in topology['allocations'].values()
                       if a['alias'])
        allocation = topology['allocations'][volume_id]
        alias = (allocation if allocation.get('identity_kind') == 'adopted'
                 else allocation['alias'])
        _validate_detach_layout(xmls)
        scopes = {}
        wwid = identity.normalize_wwid(
            topology['allocations'][volume_id]['wwid'])
        for scope, xml in xmls.items():
            _independent_backing(xml, wwid, alias)
            _, devices, _, _ = lun_topology._snapshot(xml)
            if any(key not in known and value['alias'] not in managed
                   for key, value in devices.items()):
                raise exception.LunHotplugConflict()
            scopes[scope] = {'present': _devices_digest(xml),
                             'absent': _devices_digest(xml, alias)}
        return {'version': 1, 'instance_uuid': self.instance.uuid,
                'scopes': scopes, 'wwid': wwid, 'departing_alias': alias}

    def observe_detach_topology(self, intent, detached):
        """Pure full per-scope snapshot observation; never effect settlement.

        detached maps live/config to booleans: each scope must equal its
        original validated snapshot, optionally minus exactly the saved disk.
        Sources, driver options and backend identity of all other disks remain
        in the protected hash, not just alias/address/frontend topology.
        """
        try:
            if (type(intent.get('version')) is not int or
                    intent['version'] != 1 or
                    intent['instance_uuid'] != self.instance.uuid or
                    set(detached) != {'live', 'config'} or
                    any(type(v) is not bool for v in detached.values())):
                return {'state': 'MISMATCH'}
            guest = self._guest()
            for scope in ('live', 'config'):
                xml = guest.get_xml_desc(dump_inactive=scope == 'config')
                _independent_backing(xml, intent['wwid'],
                                     intent['departing_alias'])
                key = 'absent' if detached[scope] else 'present'
                if _devices_digest(xml) != intent['scopes'][scope][key]:
                    return {'state': 'MISMATCH'}
            return {'state': 'MATCH'}
        except Exception:
            return {'state': 'UNKNOWN'}

    def observe_connection(self, intent, saved_wwid):
        """Inventory using the original sealed transport authorization.

        ABSENT is a point-in-time read, never proof a timed-out remote effect
        settled. CONNECTED alone cannot establish safe disk attachment.
        """
        if (intent.get('version') != 1 or
                intent.get('instance_uuid') != self.instance.uuid or
                intent.get('action') not in ('connect', 'disconnect')):
            return {'state': 'MISMATCH'}
        try:
            return identity.observe_connection(
                intent['connection_identity'], saved_wwid)
        except Exception:
            # Privsep communication failures carry no absence evidence.
            return {'state': 'UNKNOWN'}

    def observe_connected(self, connection_info, allocation,
                          authorized_identity, saved_wwid=None):
        """Prove whole-device identity AND inventory without native effects.

        ``authorized_identity`` comes from the original sealed connect intent,
        never from newly broadened connection data. Connection data is freshly
        loaded protected BDM state, including the derived device path. The
        returned safe identity hashes that complete protected state.
        """
        try:
            expected = connection_identity(connection_info)
            if (expected != authorized_identity or
                    block_device.get_volume_id(connection_info) !=
                    allocation['volume_id']):
                raise exception.LunHotplugConflict()
            saved = [saved_wwid, allocation.get('wwid'),
                     connection_info['data'].get('multipath_id')]
            saved = {identity.normalize_wwid(v)
                     for v in saved if v is not None}
            if len(saved) > 1:
                raise exception.LunHotplugConflict()
            verified = copy.deepcopy(identity.inspect_device(
                connection_info['data']['device_path'], expected,
                next(iter(saved), None)))
            verified['authorized_paths'] = copy.deepcopy(expected['paths'])
            verified['connection_ref'] = {
                'bdm_uuid': allocation['bdm_uuid'],
                'volume_id': allocation['volume_id'],
                'connection_sha256': _hash(connection_info)}
            verified = _safe_identity(verified)
            observed = identity.observe_connection(expected, verified['wwid'])
            if observed['state'] != 'CONNECTED':
                return observed if observed['state'] == 'MISMATCH' else {
                    'state': 'UNKNOWN'}
            return {'state': 'CONNECTED', 'identity': verified}
        except exception.LunHotplugConflict:
            return {'state': 'MISMATCH'}
        except Exception:
            return {'state': 'UNKNOWN'}

    def initial_source(self):
        from nova.virt.libvirt import network_adapters
        network_adapters.qualify_network(self.instance.get_network_info(
            ) or [])
        guest = self._guest()
        return (dict(live=guest.get_xml_desc(),
                     config=guest.get_xml_desc(dump_inactive=True)),
                self._local_source_context())

    def preflight(self, topology, volume_id, bdm_uuid):
        """Return planned topology, allocation, pinned image metadata.

        Read existing domain XML once per scope, before any storage connect.
        This never rebuilds a running VM or allocates console resources.
        """
        guest = self._guest()
        live = guest.get_xml_desc()
        inactive = guest.get_xml_desc(dump_inactive=True)
        planned, allocation = lun_topology.plan(
            live, inactive, topology, volume_id, bdm_uuid,
            source_context=self._local_source_context())
        _validate_detach_layout({'live': live, 'config': inactive})
        for xml in (live, inactive):
            _independent_backing(xml)
        meta = lun_topology.pin_image_meta(self.instance.image_meta, planned)
        self.driver._host._check_machine_type(
            self.driver._host.get_capabilities(),
            planned['machine']['type'])
        return planned, allocation, meta

    def target_preflight(self, topology, bindings, image_meta, flavor,
                         boot_bindings=None):
        """Read-only domainless destination check; no dispatch grant."""
        import nova.conf
        from nova.virt.libvirt import storage_adapters

        machine = topology['machine']
        if (nova.conf.CONF.libvirt.virt_type != 'kvm' or
                machine['domain_type'] != 'kvm' or
                machine['arch'] != 'x86_64' or
                machine['uuid'] != self.instance.uuid or
                any(not a.get('wwid')
                    for a in topology['allocations'].values())):
            raise exception.LunHotplugConflict()
        storage_adapters.qualify_selected()
        pinned = lun_topology.pin_image_meta(image_meta, topology)
        original = lun_topology.pin_image_meta(
            self.instance.image_meta, topology)
        before = {k: getattr(original.properties, k)
                  for k in original.properties.fields
                  if k.startswith('hw_') and
                  original.properties.obj_attr_is_set(k)}
        after = {k: getattr(pinned.properties, k)
                 for k in pinned.properties.fields
                 if k.startswith('hw_') and
                 pinned.properties.obj_attr_is_set(k)}
        if before != after or any(
                getattr(flavor, key) != getattr(self.instance.flavor, key)
                for key in ('extra_specs', 'root_gb', 'ephemeral_gb', 'swap')):
            raise exception.LunHotplugConflict()
        lun_topology.saved_frontend(topology, bindings if boot_bindings is None
                                    else boot_bindings)
        host = self.driver._host
        host._check_machine_type(host.get_capabilities(), machine['type'])
        caps = host._get_domain_capabilities(
            arch='x86_64', machine_type=machine['type'], virt_type='kvm')
        lun_boot.target_compatibility(topology, caps)
        disk = caps.devices.disk
        if (caps.machine_type != machine['type'] or disk is None or
                not disk.supported or 'scsi' not in disk.buses or
                not {'disk', 'lun'} <= disk.device_types):
            raise exception.LunHotplugUnsupported()
        return {'version': 1, 'machine': copy.deepcopy(machine)}

    def controller_config(self, controller):
        """Build exactly the durable controller alias/index/PCI address."""
        devices = []
        lun_topology.apply_config(devices, {'controllers': [controller],
                                           'allocations': {}}, [])
        _descriptor(devices[0].format_dom(), controller)
        return devices[0]

    def disk_config(self, connection_info, allocation, target_dev, image_meta,
                    saved_wwid=None):
        """Return (protected config, safe identity), with no storage effects.

        Use the metadata returned by preflight. Persist the returned WWID in
        allocation metadata and supply it for subsequent connections.
        """
        expected = connection_identity(connection_info)
        if (block_device.get_volume_id(connection_info) !=
                allocation['volume_id'] or
                not re.fullmatch('sd[a-z]+', target_dev)):
            raise exception.LunHotplugConflict()
        identifiers = [saved_wwid, allocation.get('wwid'),
                       connection_info['data'].get('multipath_id')]
        identifiers = {identity.normalize_wwid(value)
                       for value in identifiers if value is not None}
        if len(identifiers) > 1:
            raise exception.LunHotplugConflict()
        verified = identity.inspect_device(
            connection_info['data']['device_path'], expected,
            next(iter(identifiers), None))
        disk_info = {'type': 'lun', 'bus': 'scsi', 'dev': target_dev,
                     'scsi_address': {k: allocation[k] for k in
                                      ('controller', 'bus', 'target', 'unit')}}
        config = self.driver._get_volume_config(
            self.instance, connection_info, disk_info, image_meta=image_meta)
        if allocation.get('identity_kind') == 'adopted':
            if target_dev != allocation['target_dev']:
                raise exception.LunHotplugConflict()
            config.alias = allocation['alias']
        if (config.alias != allocation['alias'] or
                any(getattr(config.device_addr, k, None) != allocation[k]
                    for k in ('controller', 'bus', 'target', 'unit'))):
            raise exception.LunHotplugConflict()
        _descriptor(config.format_dom(), allocation)
        verified = copy.deepcopy(verified)
        # Observed paths are evidence, not the authorization boundary. A
        # previously unavailable Cinder-authorized path may recover later.
        verified['authorized_paths'] = copy.deepcopy(expected['paths'])
        verified['connection_ref'] = {
            'bdm_uuid': allocation['bdm_uuid'],
            'volume_id': allocation['volume_id'],
            'connection_sha256': _hash(connection_info)}
        if verified['protocol'] != expected['protocol']:
            raise exception.LunHotplugConflict()
        return config, _safe_identity(verified)

    def device_intent(self, action, scope, config, verified_identity=None,
                      selector=None):
        """Return JSON-safe native intent; XML itself remains protected."""
        return self._device_intent_xml(action, scope, config.to_xml(),
                                       verified_identity, selector)

    def _device_intent_xml(self, action, scope, xml, verified_identity,
                           selector=None):
        if (action not in ('attach', 'detach') or
                scope not in ('live', 'config')):
            raise exception.LunHotplugUnsupported()
        descriptor = _descriptor(_parse(xml), selector)
        if descriptor['kind'] == 'controller' and action != 'attach':
            raise exception.LunHotplugUnsupported()
        result = {'version': 1, 'instance_uuid': self.instance.uuid,
                  'action': action, 'scope': scope, 'device': descriptor,
                  'xml_sha256': _hash(xml)}
        if descriptor['kind'] == 'disk':
            result['identity'] = _safe_identity(verified_identity)
        elif verified_identity is not None:
            raise exception.LunHotplugUnsupported()
        return result

    def execute_device(self, intent, config, *, before_send=None):
        """Verify sealed arguments and issue one native effect, never retry.

        The coordinator MUST have committed DISPATCHED immediately before
        calling. Its internal before_send hook must refresh ownership after
        native pre-send reads; it is never supplied by an API/RPC request.
        Direct Guest._domain access avoids Guest's XML debug logging and the
        legacy driver's automatic disconnect/retries.
        """
        xml = config.to_xml()
        candidate = self._device_intent_xml(
            intent['action'], intent['scope'], xml, intent.get('identity'),
            intent['device'])
        if candidate != intent:
            raise exception.LunHotplugConflict()
        guest = self._guest()
        if intent['device']['kind'] == 'disk':
            expected = intent['identity']
            source_path = _parse(xml).find('source').get('dev')
            identity.inspect_device(source_path, {
                'protocol': expected['protocol'],
                'paths': expected['authorized_paths']}, expected['wwid'])
            if intent['action'] == 'attach':
                for inactive in (False, True):
                    _independent_backing(
                        guest.get_xml_desc(dump_inactive=inactive),
                        expected['wwid'], intent['device']['alias'])
        flags = (libvirt_guest.libvirt.VIR_DOMAIN_AFFECT_LIVE
                 if intent['scope'] == 'live' else
                 libvirt_guest.libvirt.VIR_DOMAIN_AFFECT_CONFIG)
        method = (guest._domain.attachDeviceFlags
                  if intent['action'] == 'attach' else
                  guest._domain.detachDeviceFlags)
        # Internal coordinator hook, never API-supplied authority. Physical
        # inspection above may block; refresh the durable guard after it.
        if before_send is not None:
            before_send()
        method(xml, flags=flags)

    def observe_device(self, intent):
        """Return only {state: ABSENT|MATCH|MISMATCH|UNKNOWN}.

        A source read failure is UNKNOWN. Native errors are never evidence of
        absence. Colliding aliases, addresses or disk targets are MISMATCH.
        """
        try:
            if (intent['instance_uuid'] != self.instance.uuid or
                    intent['scope'] not in ('live', 'config')):
                return {'state': 'MISMATCH'}
            guest = self._guest()
            root = _parse(guest.get_xml_desc(
                dump_inactive=intent['scope'] == 'config'))
            if root.findtext('uuid') != self.instance.uuid:
                return {'state': 'MISMATCH'}
            devices = root.find('devices')
            if devices is None:
                return {'state': 'UNKNOWN'}
            wanted = intent['device']
            candidates = []
            for node in devices:
                alias, address, target = (node.find(key) for key in
                                          ('alias', 'address', 'target'))
                same_address = address is not None and dict(
                    lun_topology._semantic_address(address)) == wanted[
                        'address']
                if ((alias is not None and alias.get('name') == wanted[
                        'alias']) or same_address or
                        (node.tag == 'disk' and target is not None and
                         target.get('dev') == wanted.get('target'))):
                    candidates.append(node)
            if not candidates:
                return {'state': 'ABSENT'}
            if len(candidates) != 1:
                return {'state': 'MISMATCH'}
            try:
                actual = _descriptor(candidates[0], wanted)
            except (exception.LunHotplugUnsupported, ValueError, TypeError):
                return {'state': 'MISMATCH'}
            if actual != wanted:
                return {'state': 'MISMATCH'}
            if actual['kind'] == 'disk':
                expected = intent['identity']
                identity.inspect_device(candidates[0].find('source').get(
                    'dev'), {'protocol': expected['protocol'],
                             'paths': expected['authorized_paths']},
                    expected['wwid'])
            return {'state': 'MATCH'}
        except exception.LunHotplugConflict:
            return {'state': 'MISMATCH'}
        except Exception:
            # Includes libvirt transport/read errors. Do not retain exception
            # text: native exceptions may contain XML, paths or credentials.
            return {'state': 'UNKNOWN'}

    def wait_live_absent(self, intent, timeout=30, interval=0.1):
        """Read-only bounded polling; no detach retry or event dependency."""
        if (intent['scope'] != 'live' or
                intent['device']['kind'] != 'disk' or
                not math.isfinite(timeout) or not 0 <= timeout <= 300 or
                not math.isfinite(interval) or not 0 < interval <= 5):
            raise exception.LunHotplugUnsupported()
        deadline = time.monotonic() + timeout
        while True:
            result = self.observe_device(intent)
            if (result['state'] != 'MATCH' or
                    time.monotonic() >= deadline):
                return result
            time.sleep(min(interval, max(0, deadline - time.monotonic())))

    def connection_intent(self, action, bdm_uuid, attachment_id,
                          connection_info, *, encrypted, multiattach):
        """Seal protected BDM reference plus exact connection-info hash.

        Booleans come from strict Cinder admission. The protected BDM must be
        durably saved before dispatch, and freshly loaded for verification.
        """
        if (action not in ('connect', 'disconnect') or
                encrypted is not False or multiattach is not False or
                not bdm_uuid or not attachment_id):
            raise exception.LunHotplugUnsupported()
        expected = connection_identity(connection_info)
        volume_id = block_device.get_volume_id(connection_info)
        if not volume_id:
            raise exception.LunHotplugUnsupported()
        return {'version': 1, 'instance_uuid': self.instance.uuid,
                'action': action, 'bdm_uuid': bdm_uuid,
                'attachment_id': attachment_id, 'volume_id': volume_id,
                'connection_sha256': _hash(connection_info),
                'connection_identity': expected}

    def execute_connection(self, intent, connection_info, *, bdm_uuid,
                           attachment_id, before_send=None, scope=None):
        """Single Nova volume-driver call; no automatic rollback/cleanup.

        Connect mutates connection_info with os-brick's device path: save this
        in the protected BDM, then call disk_config to validate identity. A
        failed identity check must NOT trigger disconnect while use is unknown.
        The coordinator supplies the trusted before_send guard after all
        adapter reads, as for execute_device; this is not dispatch authority.
        """
        candidate = self.connection_intent(
            intent['action'], bdm_uuid, attachment_id, connection_info,
            encrypted=False, multiattach=False)
        if candidate != intent:
            raise exception.LunHotplugConflict()
        from nova.virt.libvirt import storage_adapters
        if scope is None:
            raise exception.LunHotplugConflict()
        scope.check_native()
        driver = storage_adapters.volume_driver(
            self.driver._host, scope, connection_info)
        if before_send is not None:
            before_send()
        if intent['action'] == 'connect':
            driver.connect_volume(connection_info, self.instance)
        else:
            driver.disconnect_volume(connection_info, self.instance,
                                     force=False)
