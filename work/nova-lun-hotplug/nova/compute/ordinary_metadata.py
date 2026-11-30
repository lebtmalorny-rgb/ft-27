# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite device metadata from protected inputs and confirmed replacement XML."""
import re
from types import SimpleNamespace

from nova import block_device
from nova.compute import device_mutation_contract as common
from nova.compute import local_power_contract
from nova import objects
from nova.virt import netutils
from nova.virt.libvirt import config


def inputs(record):
    captured = record['action_receipts']['ordinary_inputs']
    network = record['action_receipts']['start']['network']['data']
    vlans = netutils.get_cached_vifs_with_vlan(network)
    trusted = netutils.get_cached_vifs_with_trusted(network)
    vifs = {item['address']: objects.VirtualInterface(
        address=item['address'], tag=item['tag']) for item in captured['nic_tags']
        if item['tag'] or vlans.get(item['address'])}
    bdms = {block_device.strip_dev(item['device_name']): SimpleNamespace(**item)
            for item in captured['bdm_tags'] if item['tag']}
    shares = [SimpleNamespace(**item) for item in captured['shares']]
    guest = config.LibvirtConfigGuest()
    guest.parse_str(common.output(record, 'ordinary_observe')['live'])
    return guest, vifs, vlans, trusted, bdms, shares


def pci_address(device):
    value = '%s:%s:%s.%s' % tuple(value[2:] for value in (
        device.domain, device.bus, device.slot, device.function))
    if not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[0-1][0-9a-f]\.[0-7]', value):
        common.conflict()
    return value


def pci_keys(record):
    guest, vifs, unused, unused2, unused3, unused4 = inputs(record)
    return [pci_address(dev) for dev in guest.devices if vifs and
            isinstance(dev, config.LibvirtConfigGuestHostdevPCI)]


def bus(device):
    address = device.device_addr
    result = None
    if isinstance(address, config.LibvirtConfigGuestDeviceAddressPCI):
        result = objects.PCIDeviceBus()
    elif isinstance(device, config.LibvirtConfigGuestDisk):
        cls = dict(scsi=objects.SCSIDeviceBus, ide=objects.IDEDeviceBus,
                   usb=objects.USBDeviceBus).get(device.target_bus)
        if cls is not None:
            result = cls()
    if result is not None and address is not None:
        value = address.format_address()
        if value is not None:
            result.address = value
    return result


def project(record, pci_macs, driver=None):
    """Driver helpers produce; the SQL consumer independently derives fields."""
    if not isinstance(pci_macs, dict) or set(pci_macs) != set(pci_keys(record)):
        common.conflict()
    for value in pci_macs.values():
        if value is not None and (not isinstance(value, str) or
                not re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}', value)):
            common.conflict()
    guest, vifs, vlans, trusted, bdms, shares = inputs(record)
    devices = []
    for dev in guest.devices:
        value = None
        if isinstance(dev, config.LibvirtConfigGuestDisk):
            bdm = bdms.get(dev.target_dev)
            if driver is not None:
                value = driver._build_disk_metadata(dev, bdms)
            elif bdm is not None:
                value = objects.DiskMetadata(tags=[bdm.tag], serial=bdm.volume_id)
                address = bus(dev)
                if address is not None:
                    value.bus = address
        elif isinstance(dev, config.LibvirtConfigGuestInterface):
            vif = vifs.get(dev.mac_addr)
            if driver is not None:
                value = driver._build_interface_metadata(dev, vifs, vlans, trusted)
            elif vif is not None:
                value = objects.NetworkInterfaceMetadata(mac=vif.address)
                if vif.tag:
                    value.tags = [vif.tag]
                address = bus(dev)
                if address is not None:
                    value.bus = address
                if vlans.get(vif.address):
                    value.vlan = int(vlans[vif.address])
                value.vf_trusted = trusted.get(vif.address, False)
        elif isinstance(dev, config.LibvirtConfigGuestFilesys):
            if driver is not None:
                value = driver._build_share_metadata(dev, shares)
            else:
                for share in shares:
                    if dev.driver_type == 'virtiofs' and share.tag == dev.target_dir:
                        value = objects.ShareMetadata(share_id=share.share_id,
                                                      tag=share.tag)
                        break
        elif isinstance(dev, config.LibvirtConfigGuestHostdevPCI) and vifs:
            address = pci_address(dev)
            mac = pci_macs[address]
            if driver is not None:
                value = driver._build_hostdev_metadata(dev, vifs, vlans,
                    mac_resolver=lambda pci, pf_interface: pci_macs[pci])
            elif mac in vifs:
                vif = vifs[mac]
                value = objects.NetworkInterfaceMetadata(mac=mac,
                    bus=objects.PCIDeviceBus(address=address))
                if vif.tag:
                    value.tags = [vif.tag]
                if vlans.get(mac):
                    value.vlan = int(vlans[mac])
        if value is not None:
            devices.append(value)
    value = objects.InstanceDeviceMetadata(devices=devices) if devices else None
    return (common.canonical(local_power_contract.numa_binding(
        value.obj_to_primitive())) if value is not None else None)


def result(record, value):
    common.exact(value, ('device_metadata', 'pci_macs'))
    if value['device_metadata'] != project(record, value['pci_macs']):
        common.conflict()
