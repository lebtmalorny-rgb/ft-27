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


import copy
from unittest import mock

from nova import exception
from nova import test
from nova.virt.libvirt import config
from nova.virt.libvirt import lun_topology
from nova.virt.libvirt.volume import volume

UUID = 'e43a1eaf-9dba-4e44-90c4-b98aff321cf0'
VOLUME = 'b6c3b875-fcc0-4ab9-829f-fb64b26cc477'
BDM = '624e9427-2eba-4d1a-9798-b3449a263d0f'
XML = '''<domain type="kvm"><uuid>%s</uuid><os><type arch="x86_64"
 machine="pc-i440fx-8.2">hvm</type></os><devices>
 <controller type="pci" index="0" model="pci-root"/>
 <controller type="scsi" index="0" model="virtio-scsi">
 <address type="pci" domain="0x0000" bus="0x00" slot="0x05" function="0x0"/>
 </controller><disk type="file" device="disk"><target dev="sda" bus="scsi"/>
 <address type="drive" controller="0" bus="0" target="0" unit="0"/></disk>
 <interface type="bridge"><mac address="52:54:00:00:00:01"/>
 <address type="pci" domain="0x0000" bus="0x00" slot="0x03" function="0x0"/>
 </interface></devices></domain>''' % UUID


def empty():
    return {'instance_uuid': UUID, 'controllers': [], 'allocations': {},
            'machine': None, 'preserved_devices': []}


class LunTopologyTest(test.NoDBTestCase):
    def test_dedicated_controller_and_immutable_input(self):
        original = empty()
        before = copy.deepcopy(original)
        topology, allocation = lun_topology.plan(
            XML, XML, original, VOLUME, BDM)
        self.assertEqual(before, original)
        self.assertEqual(1, allocation['controller'])
        self.assertEqual('ua-' + VOLUME, allocation['alias'])
        self.assertTrue(topology['controllers'][0]['managed'])
        self.assertNotIn(topology['controllers'][0]['pci_address']['slot'],
                         (3, 5))

    def test_rejects_changed_nic_address(self):
        changed = XML.replace('slot="0x03"', 'slot="0x04"')
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.plan, XML, changed, empty(),
                          VOLUME, BDM)

    def test_auto_alias_live_only_is_ignored(self):
        live = XML.replace(
            '<mac address=', '<alias name="net0"/><mac address=')
        topology, allocation = lun_topology.plan(
            live, XML, empty(), VOLUME, BDM)
        self.assertEqual(1, allocation['controller'])

    def test_reuses_managed_controller_with_next_unit(self):
        topology, allocation = lun_topology.plan(
            XML, XML, empty(), VOLUME, BDM)
        controller = topology['controllers'][0]
        addr = controller['pci_address']
        managed = ('<controller type="scsi" index="1" model="virtio-scsi">'
                   '<alias name="%s"/><address type="pci" domain="%s" '
                   'bus="%s" slot="%s" function="%s"/></controller>' %
                   (controller['alias'], addr['domain'], addr['bus'],
                    addr['slot'], addr['function']))
        disk = ('<disk device="lun"><target dev="sdb" bus="scsi"/>'
                '<alias name="%s"/><address type="drive" controller="1" '
                'bus="0" target="0" unit="%s"/></disk>' %
                (allocation['alias'], allocation['unit']))
        current = XML.replace('</devices>', managed + disk + '</devices>')
        other = 'aabb712e-cbed-4be7-b80d-bcf5b9a2dcea'
        updated, result = lun_topology.plan(current, current, topology, other,
                                            'bdm-other')
        self.assertEqual(1, result['controller'])
        self.assertNotEqual(allocation['unit'], result['unit'])
        self.assertEqual(1, len(updated['controllers']))

    def test_restore_addresses_and_nic_by_mac(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        regenerated = XML.replace('<address type="pci" domain="0x0000" '
                                  'bus="0x00" slot="0x03" function="0x0"/>',
                                  '')
        restored = lun_topology.restore_xml(regenerated, topology)
        self.assertIn('slot="0x03"', restored)
        self.assertIn('52:54:00:00:00:01', restored)

    def test_apply_keeps_empty_controller_and_allocated_address(self):
        topology, allocation = lun_topology.plan(
            XML, XML, empty(), VOLUME, BDM)
        disk = config.LibvirtConfigGuestDisk()
        disk.alias = allocation['alias']
        disk.target_bus = 'scsi'
        disk.source_device = 'lun'
        devices = [disk]
        lun_topology.apply_config(devices, topology,
                                  [{'uuid': BDM, 'volume_id': VOLUME}])
        self.assertEqual(1, disk.device_addr.controller)
        self.assertEqual(allocation['unit'], disk.device_addr.unit)
        controller = devices[1]
        self.assertEqual('virtio-scsi', controller.model)
        self.assertEqual(topology['controllers'][0]['alias'], controller.alias)
        controller_xml = controller.format_dom()
        self.assertEqual(controller.alias,
                         controller_xml.find('alias').get('name'))
        self.assertEqual('pci', controller_xml.find('address').get('type'))
        devices = []
        lun_topology.apply_config(devices, dict(topology, allocations={}), [])
        self.assertEqual(1, len(devices))
        self.assertEqual('virtio-scsi', devices[0].model)

    def test_q35_uses_unoccupied_root_port(self):
        q35 = XML.replace('pc-i440fx-8.2', 'pc-q35-8.2').replace(
            '<controller type="pci" index="0" model="pci-root"/>',
            '<controller type="pci" index="0" model="pcie-root"/>'
            '<controller type="pci" index="1" model="pcie-root-port">'
            '<target chassis="1" port="0x10"/>'
            '<address type="pci" domain="0" bus="0" slot="6" function="0"/>'
            '</controller>')
        topology, _ = lun_topology.plan(q35, q35, empty(), VOLUME, BDM)
        self.assertEqual({'domain': 0, 'bus': 1, 'slot': 0, 'function': 0},
                         topology['controllers'][0]['pci_address'])
        regenerated = q35.replace('index="1" model="pcie-root-port"',
                                  'index="9" model="pcie-root-port"')
        restored = lun_topology.restore_xml(regenerated, topology)
        self.assertIn('index="1" model="pcie-root-port"', restored)
        self.assertNotIn('index="9" model="pcie-root-port"', restored)

    def test_rejects_changed_preserved_address_on_reuse(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        changed = XML.replace('slot="0x03"', 'slot="0x04"')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          changed, changed, topology, 'another', 'bdm')

    def test_live_and_inactive_address_numbers_compare_semantically(self):
        changed = XML.replace('domain="0x0000"', 'domain="0"').replace(
            'slot="0x03"', 'slot="3"').replace('slot="0x05"', 'slot="5"')
        lun_topology.plan(XML, changed, empty(), VOLUME, BDM)

    def test_rejects_unaddressed_existing_scsi_disk(self):
        changed = XML.replace('<address type="drive" controller="0" bus="0" '
                              'target="0" unit="0"/>', '')
        self.assertRaises(exception.LunHotplugUnsupported,
                          lun_topology.plan, changed, changed, empty(),
                          VOLUME, BDM)

    def test_rejects_invalid_pci_address(self):
        changed = XML.replace('slot="0x03"', 'slot="0x20"')
        self.assertRaises(exception.LunHotplugUnsupported,
                          lun_topology.plan, changed, changed, empty(),
                          VOLUME, BDM)

    def test_rejects_missing_persisted_lun(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        controller = topology['controllers'][0]
        addr = controller['pci_address']
        managed = ('<controller type="scsi" index="1" model="virtio-scsi">'
                   '<alias name="%s"/><address type="pci" domain="%s" '
                   'bus="%s" slot="%s" function="%s"/></controller>' %
                   (controller['alias'], addr['domain'], addr['bus'],
                    addr['slot'], addr['function']))
        current = XML.replace('</devices>', managed + '</devices>')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          current, current, topology, 'another', 'other')

    def test_restore_rejects_machine_change_before_connect(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        changed = XML.replace('pc-i440fx-8.2', 'pc-i440fx-7.2')
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.restore_xml, changed, topology)

    def test_restore_rejects_missing_nic(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        from lxml import etree
        root = etree.fromstring(XML.encode())
        devices = root.find('devices')
        devices.remove(devices.find('interface'))
        changed = etree.tostring(root, encoding='unicode')
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.restore_xml, changed, topology)

    def test_q35_rejects_non_hotpluggable_root_port(self):
        q35 = XML.replace('pc-i440fx-8.2', 'pc-q35-8.2').replace(
            '<controller type="pci" index="0" model="pci-root"/>',
            '<controller type="pci" index="0" model="pcie-root"/>'
            '<controller type="pci" index="1" model="pcie-root-port">'
            '<target chassis="1" port="0x10" hotplug="off"/>'
            '<address type="pci" domain="0" bus="0" slot="6" function="0"/>'
            '</controller>')
        self.assertRaises(exception.LunHotplugUnsupported,
                          lun_topology.plan, q35, q35, empty(), VOLUME, BDM)

    def test_normal_pci_devices_are_preserved(self):
        extra = ('<video><model type="virtio"/><address type="pci" '
                 'domain="0" bus="0" slot="7" function="0"/></video>'
                 '<memballoon model="virtio"><address type="pci" '
                 'domain="0" bus="0" slot="8" function="0"/></memballoon>'
                 '<rng model="virtio"><address type="pci" '
                 'domain="0" bus="0" slot="9" function="0"/></rng>')
        xml = XML.replace('</devices>', extra + '</devices>')
        topology, _ = lun_topology.plan(xml, xml, empty(), VOLUME, BDM)
        self.assertEqual(6, len(topology['preserved_devices']))
        self.assertIn('slot="7"', lun_topology.restore_xml(xml, topology))

    def test_restore_rejects_changed_disk_bus(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        changed = XML.replace('dev="sda" bus="scsi"',
                              'dev="sda" bus="virtio"')
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.restore_xml, changed, topology)

    def test_restore_rejects_new_device_address_collision(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        changed = XML.replace('</devices>',
            '<disk device="disk"><target dev="sdc" bus="scsi"/>'
            '<address type="drive" controller="0" bus="0" target="0" '
            'unit="0"/></disk></devices>')
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.restore_xml, changed, topology)

    def test_scsi_address_without_legacy_unit(self):
        driver = volume.LibvirtBaseVolumeDriver(
            mock.Mock(find_secret=mock.Mock(return_value=None)), True)
        disk = driver.get_config({'serial': VOLUME},
            {'type': 'lun', 'bus': 'scsi', 'dev': 'sdb',
             'scsi_address': {'controller': 2, 'bus': 0,
                              'target': 1, 'unit': 9}})
        self.assertIsNotNone(disk.device_addr)
        self.assertEqual(2, disk.device_addr.controller)
        self.assertEqual(9, disk.device_addr.unit)

    def test_normal_usb_and_serial_addresses_are_preserved(self):
        extra = ('<input type="tablet" bus="usb"><address type="usb" '
                 'bus="0" port="1"/></input>'
                 '<serial type="pty"><target type="isa-serial" port="0"/>'
                 '<address type="isa" iobase="0x3f8" irq="4"/></serial>')
        xml = XML.replace('</devices>', extra + '</devices>')
        topology, _ = lun_topology.plan(xml, xml, empty(), VOLUME, BDM)
        self.assertIn('iobase="0x3f8"',
                      lun_topology.restore_xml(xml, topology))

    def test_historical_serial_observation_does_not_grant_rebuild(self):
        extra = ('<serial type="pty"><target type="isa-serial" port="0">'
                 '<model name="isa-serial"/></target><address type="isa" '
                 'iobase="0x3f8" irq="4"/></serial>')
        xml = XML.replace('</devices>', extra + '</devices>')
        topology, _ = lun_topology.plan(xml, xml, empty(), VOLUME, BDM)
        saved = copy.deepcopy(topology)
        for device in saved['preserved_devices']:
            if device['identity'].startswith('serial:'):
                device['shape'].pop('target_model')
        # The previously accepted running frontend stays observable, but its
        # incomplete historical descriptor cannot prepare executable XML.
        lun_topology.restore_xml(xml, saved, observation=True)
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.restore_xml, xml, saved)

    def test_rejects_all_duplicate_user_aliases(self):
        changed = XML.replace('<mac address=',
            '<alias name="ua-duplicate"/><mac address=').replace(
            '<target dev="sda"', '<alias name="ua-duplicate"/>'
            '<target dev="sda"')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          changed, changed, empty(), VOLUME, BDM)

    def test_drive_occupancy_is_separate_for_ide_and_scsi(self):
        xml = XML.replace('</devices>', '<disk device="cdrom">'
            '<target dev="hda" bus="ide"/><address type="drive" '
            'controller="0" bus="0" target="0" unit="0"/></disk></devices>')
        lun_topology.plan(xml, xml, empty(), VOLUME, BDM)

    def test_rejects_every_changed_managed_controller(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        controller = topology['controllers'][0]
        addr = controller['pci_address']
        managed = ('<controller type="scsi" index="1" model="virtio-scsi">'
            '<alias name="%s"/><address type="pci" domain="%s" bus="%s" '
            'slot="%s" function="%s"/></controller>' %
            (controller['alias'], addr['domain'], addr['bus'],
             addr['slot'], addr['function']))
        topology['allocations'] = {}
        another = dict(controller, id='7e54af84-5e8c-4bf2-a243-262760471b7f',
                       index=2, alias='ua-missing-controller')
        topology['controllers'].append(another)
        xml = XML.replace('</devices>', managed + '</devices>')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          xml, xml, topology, VOLUME, BDM)

    def test_release_allocation_preserves_controller_and_other_devices(self):
        topology, allocation = lun_topology.plan(
            XML, XML, empty(), VOLUME, BDM)
        topology['preserved_devices'].append({
            'identity': 'disk:sdb', 'alias': allocation['alias'],
            'address': {'type': 'drive', 'controller': '1', 'bus': '0',
                        'target': '0', 'unit': '0'}, 'model': None})
        original = copy.deepcopy(topology)
        released = lun_topology.release_allocation(topology, VOLUME)
        self.assertEqual(original, topology)
        self.assertEqual({}, released['allocations'])
        self.assertEqual(topology['controllers'], released['controllers'])
        self.assertEqual(topology['preserved_devices'][:-1],
                         released['preserved_devices'])
        self.assertEqual(released,
            lun_topology.release_allocation(released, VOLUME))

    def _retained_controller(self):
        topology, _ = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        controller = topology['controllers'][0]
        addr = controller['pci_address']
        managed = ('<controller type="scsi" index="1" model="virtio-scsi">'
            '<alias name="%s"/><address type="pci" domain="%s" bus="%s" '
            'slot="%s" function="%s"/></controller>' %
            (controller['alias'], addr['domain'], addr['bus'],
             addr['slot'], addr['function']))
        topology['allocations'] = {}
        return topology, XML.replace('</devices>', managed + '</devices>')

    def test_retained_controller_reserves_root_and_cdrom_units(self):
        topology, xml = self._retained_controller()
        disks = ''.join('<disk device="%s"><target dev="sd%s" bus="scsi"/>'
            '<address type="drive" controller="1" bus="0" target="0" '
            'unit="%s"/></disk>' % (kind, n, n)
            for n, kind in enumerate(('disk', 'cdrom')))
        xml = xml.replace('</devices>', disks + '</devices>')
        updated, allocation = lun_topology.plan(
            xml, xml, topology, VOLUME, BDM)
        self.assertEqual(2, allocation['unit'])
        self.assertEqual(1, len(updated['controllers']))

    def test_full_retained_controller_is_rejected(self):
        topology, xml = self._retained_controller()
        disks = ''.join('<disk device="disk"><target dev="sd%s" bus="scsi"/>'
            '<address type="drive" controller="1" bus="0" target="0" '
            'unit="%s"/></disk>' % (n, n) for n in range(256))
        xml = xml.replace('</devices>', disks + '</devices>')
        self.assertRaises(exception.LunHotplugUnsupported, lun_topology.plan,
                          xml, xml, topology, VOLUME, BDM)

    def test_sparse_controller_indices_use_first_free_index(self):
        xml = XML.replace('index="0" model="virtio-scsi"',
                          'index="7" model="virtio-scsi"').replace(
                          'controller="0"', 'controller="7"')
        topology, allocation = lun_topology.plan(
            xml, xml, empty(), VOLUME, BDM)
        self.assertEqual(0, allocation['controller'])

    def test_full_i440fx_pci_space_is_rejected(self):
        devices = ''.join('<interface type="bridge"><mac address="52:54:00:'
            '00:01:%02x"/><address type="pci" domain="0" bus="0" '
            'slot="%s" function="0"/></interface>' % (slot, slot)
            for slot in range(3, 32) if slot not in (3, 5))
        xml = XML.replace('</devices>', devices + '</devices>')
        self.assertRaises(exception.LunHotplugUnsupported, lun_topology.plan,
                          xml, xml, empty(), VOLUME, BDM)

    def test_restore_preserves_user_aliases(self):
        xml = XML.replace(
            '<mac address=', '<alias name="ua-nic"/><mac address=')
        topology, _ = lun_topology.plan(xml, xml, empty(), VOLUME, BDM)
        restored = lun_topology.restore_xml(XML, topology)
        self.assertIn('name="ua-nic"', restored)

    def test_interface_target_and_video_defaults_are_not_identity(self):
        extra = ('<video><model type="virtio"/><address type="pci" '
                 'domain="0" bus="0" slot="7" function="0"/></video>')
        inactive = XML.replace('</devices>', extra + '</devices>')
        live = inactive.replace('<mac address=',
            '<target dev="tap-runtime"/><mac address=').replace(
            '<model type="virtio"/>', '<model type="virtio" vram="16384"/>')
        topology, _ = lun_topology.plan(live, inactive, empty(), VOLUME, BDM)
        lun_topology.restore_xml(inactive, topology)

    def test_rejects_unaddressed_existing_virtio_disk(self):
        xml = XML.replace('</devices>', '<disk device="disk">'
            '<target dev="vda" bus="virtio"/></disk></devices>')
        self.assertRaises(exception.LunHotplugUnsupported, lun_topology.plan,
                          xml, xml, empty(), VOLUME, BDM)

    def test_q35_port_descriptors_compare_semantic_xml(self):
        xml = XML.replace('pc-i440fx-8.2', 'pc-q35-8.2').replace(
            '<controller type="pci" index="0" model="pci-root"/>',
            '<controller type="pci" index="0" model="pcie-root"/>'
            '<controller type="pci" index="1" model="pcie-root-port">'
            '<target chassis="1" port="0x10"/>'
            '<address type="pci" domain="0" bus="0" slot="6" function="0"/>'
            '</controller>')
        changed = xml.replace('port="0x10"', 'port="16"').replace(
            '<target chassis="1"', '\n  <target chassis="1"')
        lun_topology.plan(xml, changed, empty(), VOLUME, BDM)

    def test_restore_implicit_controllers_and_usb_autodetect_model(self):
        extra = ('<controller type="usb" index="0" model="piix3-uhci">'
                 '<address type="pci" domain="0" bus="0" slot="1" '
                 'function="2"/></controller>'
                 '<controller type="virtio-serial" index="0" model="virtio">'
                 '<address type="pci" domain="0" bus="0" slot="8" '
                 'function="0"/></controller>')
        xml = XML.replace('</devices>', extra + '</devices>')
        topology, _ = lun_topology.plan(xml, xml, empty(), VOLUME, BDM)
        generated = XML.replace('</devices>',
            '<controller type="usb" index="0"/></devices>')
        restored = lun_topology.restore_xml(generated, topology)
        self.assertIn('model="piix3-uhci"', restored)
        self.assertIn('type="virtio-serial"', restored)

    def test_q35_restores_ich9_usb_companion_group_from_autodetect(self):
        q35 = XML.replace('pc-i440fx-8.2', 'pc-q35-8.2').replace(
            '<controller type="pci" index="0" model="pci-root"/>',
            '<controller type="pci" index="0" model="pcie-root"/>'
            '<controller type="pci" index="1" model="pcie-root-port">'
            '<target chassis="1" port="0x10"/>'
            '<address type="pci" domain="0" bus="0" slot="6" function="0"/>'
            '</controller>')
        companions = []
        for model, function, startport in (
                ('ich9-ehci1', 7, None), ('ich9-uhci1', 0, 0),
                ('ich9-uhci2', 1, 2), ('ich9-uhci3', 2, 4)):
            master = ('' if startport is None else
                      '<master startport="%s"/>' % startport)
            companions.append('<controller type="usb" index="0" model="%s">'
                '%s<address type="pci" domain="0" bus="0" slot="29" '
                'function="%s" multifunction="on"/></controller>' %
                (model, master, function))
        live = q35.replace('</devices>', ''.join(companions) + '</devices>')
        topology, _ = lun_topology.plan(live, live, empty(), VOLUME, BDM)
        generated = q35.replace('</devices>',
            '<controller type="usb" index="0"/></devices>')
        restored = lun_topology.restore_xml(generated, topology)
        from lxml import etree
        usb = etree.fromstring(restored.encode()).findall(
            './devices/controller[@type="usb"]')
        self.assertEqual(4, len(usb))
        self.assertEqual({'0', '1', '2', '7'},
                         {c.find('address').get('function') for c in usb})
        self.assertEqual({'0', '2', '4'},
                         {c.find('master').get('startport') for c in usb
                          if c.find('master') is not None})
        self.assertEqual(4, len(topology['machine']['usb_controllers']))
        self.assertEqual(
            restored, lun_topology.restore_xml(restored, topology))

    def test_rejects_ambiguous_usb_controller_group(self):
        extra = ('<controller type="usb" index="0" model="piix3-uhci">'
            '<address type="pci" domain="0" bus="0" slot="7" '
            'function="0"/></controller>'
            '<controller type="usb" index="0" model="qemu-xhci">'
            '<address type="pci" domain="0" bus="0" slot="8" '
            'function="0"/></controller>')
        xml = XML.replace('</devices>', extra + '</devices>')
        self.assertRaises(exception.LunHotplugUnsupported, lun_topology.plan,
                          xml, xml, empty(), VOLUME, BDM)

    def _first_allocation_xml(
        self, device='lun', bus='scsi', controller=None,
    ):
        topology, allocation = lun_topology.plan(
            XML, XML, empty(), VOLUME, BDM)
        managed = topology['controllers'][0]
        pci = managed['pci_address']
        disk_controller = (allocation['controller'] if controller is None
                           else controller)
        allocation['controller'] = disk_controller
        extra = ('<controller type="scsi" index="%s" model="virtio-scsi">'
            '<alias name="%s"/><address type="pci" domain="%s" bus="%s" '
            'slot="%s" function="%s"/></controller><disk device="%s">'
            '<target dev="sdb" bus="%s"/><alias name="%s"/>'
            '<address type="drive" controller="%s" bus="0" target="0" '
            'unit="%s"/></disk>' %
            (managed['index'], managed['alias'], pci['domain'], pci['bus'],
             pci['slot'], pci['function'], device, bus, allocation['alias'],
             disk_controller, allocation['unit']))
        return topology, XML.replace('</devices>', extra + '</devices>')

    def test_first_allocation_rejects_ordinary_disk_replacement(self):
        topology, xml = self._first_allocation_xml(device='disk')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          xml, xml, topology, 'another', 'other-bdm')

    def test_first_allocation_rejects_non_scsi_bus(self):
        topology, xml = self._first_allocation_xml(bus='virtio')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          xml, xml, topology, 'another', 'other-bdm')

    def test_first_allocation_rejects_unmanaged_controller(self):
        topology, xml = self._first_allocation_xml(controller=99)
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          xml, xml, topology, 'another', 'other-bdm')

    def test_pci_device_multifunction_must_match(self):
        live = XML.replace('slot="0x03" function="0x0"',
                           'slot="0x03" function="0x0" multifunction="on"')
        inactive = live.replace('multifunction="on"', 'multifunction="off"')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          live, inactive, empty(), VOLUME, BDM)

    def test_pci_device_multifunction_default_is_off(self):
        inactive = XML.replace('slot="0x03" function="0x0"',
                           'slot="3" function="0" multifunction="off"')
        lun_topology.plan(XML, inactive, empty(), VOLUME, BDM)

    def test_pci_descriptor_multifunction_must_match(self):
        live = ('<controller type="pci" index="1" model="pcie-root-port">'
            '<target chassis="1" port="0x10"/><address type="pci" domain="0" '
            'bus="0" slot="6" function="0" multifunction="on"/></controller>')
        inactive = live.replace('multifunction="on"', 'multifunction="off"')
        self.assertFalse(lun_topology._same_ports([live], [inactive]))

    def test_pci_descriptor_multifunction_default_is_off(self):
        live = ('<controller type="pci" index="1" model="pcie-root-port">'
            '<target chassis="1" port="0x10"/><address type="pci" domain="0" '
            'bus="0" slot="6" function="0"/></controller>')
        inactive = live.replace('function="0"',
                                'function="0" multifunction="off"')
        self.assertTrue(lun_topology._same_ports([live], [inactive]))

    def test_unknown_pci_address_attributes_reject(self):
        xml = XML.replace('slot="0x03" function="0x0"',
                           'slot="0x03" function="0x0" unknown="on"')
        self.assertRaises(exception.LunHotplugUnsupported, lun_topology.plan,
                          xml, xml, empty(), VOLUME, BDM)

    def test_unknown_pci_address_extension_rejects(self):
        xml = XML.replace('slot="0x03" function="0x0"/>',
            'slot="0x03" function="0x0"><unknown/></address>')
        self.assertRaises(exception.LunHotplugUnsupported, lun_topology.plan,
                          xml, xml, empty(), VOLUME, BDM)

    def test_new_controller_multifunction_matches_planned_default(self):
        topology, xml = self._first_allocation_xml()
        xml = xml.replace('function="0"/>',
                          'function="0" multifunction="on"/>')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          xml, xml, topology, 'another', 'other-bdm')

    def test_multifunction_does_not_create_a_second_occupancy_slot(self):
        xml = XML.replace('</devices>',
            '<interface type="bridge"><mac address="52:54:00:00:00:02"/>'
            '<address type="pci" domain="0" bus="0" slot="3" function="0" '
            'multifunction="on"/></interface></devices>')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.plan,
                          xml, xml, empty(), VOLUME, BDM)

    def test_virtiofs_tag_and_address_are_preserved_for_lun_hotplug(self):
        fs = ('<filesystem type="mount" accessmode="passthrough">'
              '<driver type="virtiofs"/><source dir="/mnt/share"/>'
              '<target dir="data"/><address type="pci" domain="0x0000" '
              'bus="0x00" slot="0x08" function="0x0"/></filesystem>')
        xml = XML.replace('</devices>', fs + '</devices>')
        topology, unused = lun_topology.plan(xml, xml, empty(), VOLUME, BDM)
        preserved = [d for d in topology['preserved_devices']
                     if d['identity'] == 'filesystem:data']
        self.assertEqual(1, len(preserved))
        regenerated = xml.replace('slot="0x08"', 'slot="0x09"')
        self.assertIn('slot="0x08"', lun_topology.restore_xml(
            regenerated, topology))
        changed = xml.replace('<target dir="data"', '<target dir="other"')
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.restore_xml, changed, topology)


class LunAdoptionTopologyTest(test.NoDBTestCase):
    def fixture(self):
        volumes = [VOLUME, 'aabb712e-cbed-4be7-b80d-bcf5b9a2dcea']
        bindings = [dict(volume_id=v, uuid=b, device_name='/dev/sd' + dev)
                    for v, b, dev in zip(volumes, [BDM,
                        'c1affd3e-f3ce-48f0-9a8d-442869ec068d'], ['b', 'c'])]
        disks = ''.join('<disk type="block" device="lun"><driver type="raw"/>'
            '<source dev="/dev/test%s"/><target dev="sd%s" bus="scsi"/>'
            '<address type="drive" controller="0" bus="1" target="2" '
            'unit="%s"/></disk>' % (i, dev, i)
            for i, dev in [(3, 'b'), (7, 'c')])
        cdrom = ('<disk device="cdrom"><target dev="sdd" bus="scsi"/>'
                 '<address type="drive" controller="0" bus="0" target="0" '
                 'unit="9"/></disk>')
        inactive = XML.replace('</devices>', disks + cdrom + '</devices>')
        live = inactive.replace('<source dev=',
                        '<alias name="scsi-generated"/><source dev=', 1)
        return live, inactive, bindings

    def test_adopt_complete_existing_controller_without_allocating(self):
        live, inactive, bindings = self.fixture()
        before = empty()
        saved = copy.deepcopy(before)
        adopt = getattr(lun_topology, 'adopt', None)
        self.assertIsNotNone(adopt, 'missing explicit adoption planner')
        topology = adopt(live, inactive, before, bindings)
        self.assertEqual(saved, before)
        self.assertEqual(2, topology['schema_version'])
        self.assertEqual(1, len(topology['controllers']))
        controller = topology['controllers'][0]
        self.assertEqual('adopted', controller['identity_kind'])
        self.assertFalse(controller['managed'])
        self.assertIsNone(controller['alias'])
        self.assertEqual(0, controller['index'])
        self.assertEqual(5, controller['pci_address']['slot'])
        self.assertEqual(6, len(topology['preserved_devices']))
        for binding, unit in zip(bindings, [3, 7]):
            allocation = topology['allocations'][binding['volume_id']]
            self.assertEqual('adopted', allocation['identity_kind'])
            self.assertIsNone(allocation['alias'])
            self.assertEqual(binding['device_name'][5:],
                             allocation['target_dev'])
            self.assertEqual(binding['uuid'], allocation['bdm_uuid'])
            self.assertEqual((0, 1, 2, unit), tuple(allocation[k]
                for k in ('controller', 'bus', 'target', 'unit')))
        self.assertEqual(lun_topology._snapshot(inactive),
                         lun_topology._snapshot(
                             lun_topology.restore_xml(inactive, topology)))

    def test_readonly_adoption_keeps_accepted_boot_origin(self):
        live, inactive, bindings = self.fixture()
        topology = lun_topology.adopt(live, inactive, empty(), bindings)
        original = copy.deepcopy(topology['machine']['boot'])
        # Established BIOS history can have unknown origin. A fresh observation
        # is not authority to rewrite that accepted source or anchor.
        self.assertIsNone(original['origin'])
        observed = lun_topology.adopt(live, inactive, topology, bindings,
            boot_origin=dict(host='compute1', node=None, instance_uuid=UUID))
        self.assertEqual(original, observed['machine']['boot'])

    def test_adopted_restore_release_and_new_plan_keep_sparse_occupancy(self):
        live, inactive, bindings = self.fixture()
        topology = lun_topology.adopt(live, inactive, empty(), bindings)
        devices = []
        for binding in bindings:
            disk = config.LibvirtConfigGuestDisk()
            disk.target_dev = binding['device_name'][5:]
            disk.target_bus = 'scsi'
            disk.source_device = 'lun'
            disk.alias = 'ua-' + binding['volume_id']
            devices.append(disk)
        lun_topology.apply_config(devices, topology, bindings)
        self.assertEqual([3, 7], [d.device_addr.unit for d in devices[:2]])
        self.assertEqual([None, None], [d.alias for d in devices[:2]])
        planned, allocation = lun_topology.plan(live, inactive, topology,
            'd548054a-efaa-41ee-a6b8-076e67dac06d', BDM)
        self.assertEqual(0, allocation['controller'])
        self.assertEqual(1, allocation['unit'])
        released = lun_topology.release_allocation(topology, VOLUME)
        self.assertEqual(5, len(released['preserved_devices']))
        self.assertNotIn('disk:sdb', [d['identity']
                                    for d in released['preserved_devices']])
        self.assertIn('disk:sda', [d['identity']
                                 for d in released['preserved_devices']])

    def test_adoption_rejects_subset_and_live_address_or_user_alias_drift(
        self):
        live, inactive, bindings = self.fixture()
        for current, persistent, selected in (
                (live, inactive, bindings[:1]),
                (live.replace('unit="7"', 'unit="8"'), inactive, bindings),
                (live.replace('scsi-generated', 'ua-user'), inactive,
                    bindings)):
            self.assertRaises(exception.LunHotplugConflict,
                lun_topology.adopt, current, persistent, empty(), selected)

    def test_adopted_controller_preserves_pci_multifunction(self):
        live, inactive, bindings = self.fixture()
        live = live.replace('slot="0x05" function="0x0"',
                            'slot="0x05" function="0x0" multifunction="on"')
        inactive = inactive.replace('slot="0x05" function="0x0"',
                            'slot="0x05" function="0x0" multifunction="on"')
        topology = lun_topology.adopt(live, inactive, empty(), bindings)
        self.assertEqual('scsi', topology['controllers'][0].get('type'))
        self.assertEqual('on',
            topology['controllers'][0].get('pci_multifunction'))
        configs = []
        lun_topology.apply_config(configs, dict(topology, allocations={}), [])
        self.assertEqual('on',
            configs[0].format_dom().find('address').get('multifunction'))

    def test_adoption_rejects_os_boot_scope_drift(self):
        live, inactive, bindings = self.fixture()
        live = live.replace('</os>', '<boot dev="hd"/></os>')
        inactive = inactive.replace('</os>', '<boot dev="network"/></os>')
        self.assertRaises(exception.LunHotplugConflict, lun_topology.adopt,
                          live, inactive, empty(), bindings)

    def test_boot_order_changes_native_digest(self):
        from nova.virt.libvirt import lun_hotplug as native
        live, inactive, bindings = self.fixture()
        hd = live.replace('</os>', '<boot dev="hd"/></os>')
        network = live.replace('</os>', '<boot dev="network"/></os>')
        self.assertNotEqual(native._devices_digest(hd),
                            native._devices_digest(network))

    def test_restore_refuses_unexplained_accepted_boot_drift(self):
        live, inactive, bindings = self.fixture()
        live = live.replace('</os>', '<boot dev="hd"/></os>')
        inactive = inactive.replace('</os>', '<boot dev="hd"/></os>')
        topology = lun_topology.adopt(live, inactive, empty(), bindings)
        changed = inactive.replace('dev="hd"', 'dev="network"')
        self.assertRaises(exception.LunHotplugConflict,
                          lun_topology.restore_xml, changed, topology)

    def test_uefi_file_nvram_and_nondefault_order_survive_saved_frontend(self):
        from lxml import etree
        live, inactive, bindings = self.fixture()
        firmware = ('<loader readonly="yes" type="pflash" secure="yes">'
                    '/firmware/OVMF.fd</loader><nvram template="/firmware/'
                    'VARS.fd">/instances/vars.fd</nvram>'
                    '<boot dev="network"/><boot dev="hd"/>')
        live = live.replace('</os>', firmware + '</os>')
        inactive = inactive.replace('</os>', firmware + '</os>')
        topology = lun_topology.adopt(live, inactive, empty(), bindings)
        self.assertIn('boot', topology['machine'])
        xml = lun_topology.saved_frontend(topology, bindings)
        root = etree.fromstring(xml.encode())
        self.assertEqual(['network', 'hd'],
                         [b.get('dev') for b in root.findall('os/boot')])
        self.assertEqual('/instances/vars.fd', root.findtext('os/nvram'))
        self.assertEqual('yes', root.find('os/loader').get('secure'))
        for old, new in (('/instances/vars.fd', '/different/vars.fd'),
                         ('secure="yes"', 'secure="no"'),
                         ('/firmware/OVMF.fd', '/other/OVMF.fd')):
            self.assertRaises(exception.LunHotplugConflict,
                lun_topology.adopt, live, inactive.replace(old, new),
                empty(), bindings)

    def test_actual_device_boot_order_is_not_bdm_boot_index(self):
        from lxml import etree
        live, inactive, bindings = self.fixture()
        bindings[0]['boot_index'] = -1
        live = live.replace('<target dev="sdb"',
                            '<boot order="02"/><target dev="sdb"')
        inactive = inactive.replace('<target dev="sdb"',
                                    '<boot order="2"/><target dev="sdb"')
        topology = lun_topology.adopt(live, inactive, empty(), bindings)
        self.assertIn('boot', topology['machine'])
        root = etree.fromstring(lun_topology.saved_frontend(
            topology, bindings).encode())
        disk = root.find('./devices/disk/target[@dev="sdb"]/..')
        self.assertEqual('2', disk.find('boot').get('order'))
        changed = inactive.replace('order="2"', 'order="3"')
        self.assertRaises(exception.LunHotplugConflict,
            lun_topology.adopt, live, changed, empty(), bindings)

    def test_adoption_refuses_unsupported_or_ambiguous_boot(self):
        live, inactive, bindings = self.fixture()
        for addition in ('<kernel>/private/kernel</kernel>',
                         '<boot dev="hd"/><boot dev="hd"/>',
                         '<nvram type="network"><source protocol="rbd"/>'
                         '</nvram>'):
            current = live.replace('</os>', addition + '</os>')
            persistent = inactive.replace('</os>', addition + '</os>')
            self.assertRaises(exception.LunHotplugUnsupported,
                lun_topology.adopt, current, persistent, empty(), bindings)

    def test_boot_descriptor_rejects_duplicate_orders_and_unknown_extensions(
            self):
        live, inactive, bindings = self.fixture()
        for first, second in (('order="1"', 'order="1"'),
                              ('order="0"', 'order="2"'),
                              ('order="1" loadparm="secret"', 'order="2"')):
            current = live.replace('<target dev="sdb"',
                '<boot ' + first + '/><target dev="sdb"').replace(
                '<target dev="sdc"', '<boot ' + second + '/><target dev="sdc"')
            persistent = inactive.replace('<target dev="sdb"',
                '<boot ' + first + '/><target dev="sdb"').replace(
                '<target dev="sdc"', '<boot ' + second + '/><target dev="sdc"')
            self.assertRaises(exception.LunHotplugUnsupported,
                lun_topology.adopt, current, persistent, empty(), bindings)

    def test_schema1_boot_semantics_are_not_reinterpreted_as_observed(self):
        topology, unused = lun_topology.plan(XML, XML, empty(), VOLUME, BDM)
        topology['schema_version'] = 1
        self.assertNotIn('boot', topology['machine'])
        current = XML.replace('</os>', '<boot dev="network"/></os>')
        self.assertIn('dev="network"',
                      lun_topology.restore_xml(current, topology))

    def test_adoption_refuses_unrepresented_boot_loader_and_os_mode(self):
        live, inactive, bindings = self.fixture()
        for transform in (
                lambda x: x.replace('hvm</type>', 'exe</type>'),
                lambda x: x.replace('<devices>',
                    '<bootloader>/private/pygrub</bootloader><devices>')):
            self.assertRaises(exception.LunHotplugUnsupported,
                lun_topology.adopt, transform(live), transform(inactive),
                empty(), bindings)
