# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite tagged-disk metadata association, independent of Guest serial.

A historical serial remains opaque payload. This selector grants no native
removal or current BDM association. Addressless bus metadata requires the
current BDM UUID and the independently sealed Guest bus/address relation.
"""
import copy
import re

from lxml import etree
from nova import exception
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_swap


MODE = 'disk_frontend_v1'
_CURRENT_BUSES = {'SCSIDeviceBus': 'scsi', 'IDEDeviceBus': 'ide',
                  'USBDeviceBus': 'usb'}


def validate(selector):
    if not isinstance(selector, dict):
        common.conflict()
    current = selector.get('version') in (2, 3)
    common.exact(selector, ('version', 'kind', 'volume_id' if current else 'address', 'tag'))
    if (type(selector['version']) is not int or selector['version'] not in (1, 2, 3) or
            not isinstance(selector['tag'], str) or not selector['tag'] or len(selector['tag']) > 255):
        common.conflict()
    if current:
        common.uuid(selector['volume_id'])
        if selector['kind'] not in (('SCSIDeviceBus',) if selector['version'] == 2
                else ('IDEDeviceBus', 'USBDeviceBus')):
            common.conflict()
    elif (selector['kind'] != 'PCIDeviceBus' or not isinstance(selector['address'], str) or
            not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]', selector['address']) or
            int(selector['address'][8:10], 16) > 31):
        common.conflict()


def bind_baseline(selector, baseline, target, *, binding=None):
    """Bind the selector to the already validated selected disk descriptor."""
    validate(selector)
    delta = baseline['snapshot']['devices']['disk:' + target[5:]]
    address = delta['address']
    if selector['version'] in (2, 3):
        bus = _CURRENT_BUSES[selector['kind']]
        address_type = 'usb' if bus == 'usb' else 'drive'
        if (binding is None or binding['volume_id'] != selector['volume_id'] or
                binding['tag'] != selector['tag'] or binding['device_name'] != target or
                binding.get('disk_bus') not in (None, bus) or
                delta['shape']['target'].get('bus') != bus or address.get('type') != address_type):
            common.conflict()
        return
    if address.get('type') != 'pci':
        common.conflict()
    actual = '%04x:%02x:%02x.%x' % tuple(
        int(address[key]) for key in ('domain', 'bus', 'slot', 'function'))
    if actual != selector['address']:
        common.conflict()


def _address(disk):
    from nova.virt.libvirt import config
    values = disk.findall('address')
    if not values:
        return None
    if len(values) != 1:
        common.conflict()
    node = values[0]
    if node.get('type') != 'pci':
        return None  # Existing drive producer has no persisted address.
    address = config.LibvirtConfigGuestDeviceAddressPCI()
    address.parse_dom(node)
    return address.format_address()


def capture(reference, binding, observations, before):
    return _capture(reference, binding, observations, before, current=False)


def capture_current(binding, observations, before):
    """Select current producer metadata; this grants no source/native authority.

    The fixed swap caller independently proves the old source and whole Guest
    frontend before using this metadata-only relation.
    """
    return _capture(None, binding, observations, before, current=True)


def _capture(reference, binding, observations, before, *, current):
    try:
        if not isinstance(observations, dict) or not observations or set(observations) - {'config', 'live'}:
            common.conflict()
        selected = []
        current_addresses = []
        for xml in observations.values():
            if current:
                target = binding['device_name']
                if not isinstance(target, str) or not target.startswith('/dev/'):
                    common.conflict()
                root = etree.fromstring(xml.encode())
                found = [node for node in root.findall('./devices/disk')
                         if any(item.get('dev') == target[5:] for item in node.findall('target'))]
                if len(found) != 1 or len(found[0].findall('target')) != 1:
                    common.conflict()
                disk = found[0]
            else:
                disk = ordinary_nvme_swap.frontend_disk(reference, binding, xml)
            if not binding['tag']:
                continue  # None and empty tag are untagged in the real producer.
            address = _address(disk)
            if address is None:
                from nova.virt.libvirt import lun_topology
                addresses, targets = disk.findall('address'), disk.findall('target')
                if len(addresses) != 1 or len(targets) != 1:
                    common.conflict()
                bus = targets[0].get('bus')
                address_type = 'usb' if bus == 'usb' else 'drive'
                attributes = ({'type', 'bus', 'port'} if bus == 'usb' else
                              {'type', 'controller', 'bus', 'target', 'unit'})
                if (bus not in _CURRENT_BUSES.values() or
                        binding.get('disk_bus') not in (None, bus) or
                        set(addresses[0].attrib) != attributes or
                        addresses[0].get('type') != address_type or len(addresses[0]) or
                        (addresses[0].text or '').strip()):
                    common.conflict()
                if current:
                    # Metadata cannot disambiguate two current disks occupying
                    # the same bus address. This is private forward-swap proof,
                    # not a new topology rule for old receipt consumers.
                    occupied = []
                    for peer in root.findall('./devices/disk'):
                        peer_targets = peer.findall('target')
                        if not any(item.get('bus') == bus for item in peer_targets):
                            continue
                        peer_addresses = peer.findall('address')
                        if len(peer_targets) != 1 or len(peer_addresses) != 1:
                            common.conflict()
                        if peer_addresses[0].get('type') != address_type:
                            common.conflict()
                        occupied.append(lun_topology._address(peer_addresses[0]))
                    if occupied.count(lun_topology._address(addresses[0])) != 1:
                        common.conflict()
                actual_address = lun_topology._address(addresses[0])
                kind = next(kind for kind, value in _CURRENT_BUSES.items() if value == bus)
                selector = dict(version=2 if bus == 'scsi' else 3, kind=kind,
                    volume_id=binding['volume_id'], tag=binding['tag'])
                if current or selector['version'] == 3:
                    current_addresses.append(actual_address)
            else:
                selector = dict(version=1, kind='PCIDeviceBus', address=address, tag=binding['tag'])
            validate(selector)
            root = etree.fromstring(xml.encode())
            if address is not None and sum(_address(node) == address for node in root.findall('./devices/disk')) != 1:
                common.conflict()
            selected.append(selector)
        if not binding['tag']:
            return None
        if (any(value != selected[0] for value in selected) or
                current_addresses and any(value != current_addresses[0] for value in current_addresses)):
            common.conflict()
        entries(before, selected[0], required=True)
        return selected[0]
    except Exception:
        raise exception.DeviceMutationConflict() from None


def entries(value, selector, *, required=False):
    validate(selector)
    found = []
    for device in common.metadata_devices(value):
        if not isinstance(device, dict) or device.get('nova_object.name') != 'DiskMetadata':
            continue
        data = device.get('nova_object.data', {})
        bus = data.get('bus')
        if selector['version'] in (2, 3):
            if data.get('serial') != selector['volume_id']:
                continue
            # Match current UUID before bus/tag filtering: another matching
            # UUID with different metadata is ambiguous, never a peer to skip.
            if not isinstance(bus, dict) or bus.get('nova_object.name') != selector['kind'] or bus.get('nova_object.data') != {}:
                common.conflict()
        else:
            if (not isinstance(bus, dict) or bus.get('nova_object.name') != selector['kind'] or
                    bus.get('nova_object.data', {}).get('address') != selector['address']):
                continue
        common.exact(bus, ('nova_object.name', 'nova_object.namespace', 'nova_object.version', 'nova_object.data'))
        common.exact(bus['nova_object.data'], () if selector['version'] in (2, 3) else ('address',))
        if (bus['nova_object.namespace'] != 'nova' or bus['nova_object.version'] != '1.0' or
                device.get('nova_object.namespace') != 'nova' or device.get('nova_object.version') != '1.0' or
                data.get('tags') != [selector['tag']]):
            common.conflict()
        found.append(device)
    if len(found) > 1 or required and len(found) != 1:
        common.conflict()
    return found


def remove(before, selector):
    previous = entries(before, selector, required=True)
    after = copy.deepcopy(before)
    after['nova_object.data']['devices'] = [copy.deepcopy(item)
        for item in common.metadata_devices(before) if item not in previous]
    return after


def detached(before, after, selector):
    if after != remove(before, selector):
        common.conflict()


def merge(actual, before, after, selector):
    detached(before, after, selector)
    previous = entries(before, selector, required=True)
    if entries(actual, selector, required=True) != previous:
        common.conflict()
    merged = copy.deepcopy(actual)
    merged['nova_object.data']['devices'] = [copy.deepcopy(item)
        for item in common.metadata_devices(actual) if item not in previous]
    return merged


def output(before, after, selector):
    detached(before, after, selector)
    return dict(metadata_mode=MODE,
        target_before_hash=common.digest(entries(before, selector, required=True)),
        target_after_hash=common.digest(entries(after, selector)))


def check(value, receipt, selector):
    if (receipt.get('metadata_mode') != MODE or
            common.digest(entries(value, selector)) != receipt['target_after_hash']):
        common.conflict()
