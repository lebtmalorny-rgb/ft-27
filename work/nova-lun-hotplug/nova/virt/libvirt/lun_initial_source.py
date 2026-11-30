# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Running source capture; no lifecycle completion or policy consume."""
import copy

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova.compute import guest_plan
from nova import exception
from nova.virt.libvirt import lun_boot
from nova.virt.libvirt import lun_topology


def capture(topology, inputs, xmls, source_context):
    common.exact(xmls, ('live', 'config'))
    common.exact(source_context,
                 ('instance_uuid', 'instances_path', 'rbd_pool'))
    if topology['schema_version'] == 1 and topology['machine']:
        # Only qualified c1 lifecycle completion may promote established v1.
        raise exception.LunHotplugUnsupported()
    machine, live, ports, usb = lun_topology._snapshot(
        xmls['live'], source_context)
    other, config, other_ports, other_usb = lun_topology._snapshot(
        xmls['config'], source_context)
    if (machine != other or machine['uuid'] != topology['instance_uuid'] or
            not lun_topology._same_devices(live, config) or
            not lun_topology._same_ports(ports, other_ports) or
            not lun_topology._same_ports(usb, other_usb)):
        common.conflict()
    boot = lun_boot.capture(etree.fromstring(xmls['live'].encode()),
        inputs['bdms'], origin=dict(instance_uuid=topology['instance_uuid'],
            host=inputs['source']['host'], node=inputs['source']['node']))
    if lun_boot.observe(etree.fromstring(xmls['config'].encode())) != {
            k: boot[k] for k in ('version', 'os', 'devices')}:
        common.conflict()
    result = copy.deepcopy(topology)
    result.update(schema_version=2, machine=dict(machine,
        pci_controllers=ports, usb_controllers=usb, boot=boot),
        preserved_devices=list(live.values()))
    if topology['machine']:
        for xml in xmls.values():
            lun_boot.check(etree.fromstring(xml.encode()), topology)
        result['machine']['boot'] = copy.deepcopy(lun_boot.saved(topology))
        if result['machine'] != topology['machine']:
            common.conflict()
        for previous in topology['preserved_devices']:
            if not lun_topology._same_device(live.get(previous['identity']),
                                            previous):
                common.conflict()
    lun_boot.check_bindings(result, inputs['bdms'])
    local = guest_plan.local_inventory(inputs, result)
    expected = {'disk:' + value['dev'] for value in local.values()}
    for bdm in inputs['bdms']:
        if bdm['no_device']:
            continue
        identity = 'disk:' + (bdm['device_name'] or '').removeprefix('/dev/')
        expected.add(identity)
        if bdm['device_type'] == 'lun' and topology['allocations'].get(
                bdm['volume_id'], {}).get('bdm_uuid') != bdm['uuid']:
            common.conflict()
        for xml in xmls.values():
            roots = [node for node in etree.fromstring(xml.encode()).findall(
                './devices/disk') if lun_topology._identity(node) == identity]
            if len(roots) != 1:
                common.conflict()
            node = roots[0]
            if (node.get('device') != (bdm['device_type'] or 'disk') or
                    bdm['disk_bus'] and node.find('target').get('bus') !=
                    bdm['disk_bus'] or bdm['volume_id'] and
                    bdm['device_type'] != 'lun' and
                    node.findtext('serial') != bdm['volume_id']):
                common.conflict()
    expected.update('interface:' + nic['address'].lower()
                    for nic in inputs['nics'])
    actual = {d['identity'] for d in result['preserved_devices'] if
              d['identity'].startswith(('disk:', 'interface:'))}
    if actual != expected:
        common.conflict()
    return result
