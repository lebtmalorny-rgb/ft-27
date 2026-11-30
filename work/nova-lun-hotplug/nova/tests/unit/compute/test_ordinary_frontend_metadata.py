# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Addressed metadata association only; no disk removal/native authority."""
import copy
import importlib

from oslo_utils.fixture import uuidsentinel as uuids
from nova import exception, objects, test
from nova.compute import device_mutation_contract as common
from nova.tests.unit.virt.libvirt import test_ordinary_nvme_swap as swap_tests


class FrontendMetadataTest(test.NoDBTestCase):
    def candidate(self):
        native = importlib.import_module('nova.compute.ordinary_frontend_metadata')
        record = swap_tests.SwapContractTest.record(self)
        reference = dict(operation_id=record['id'], grant=record['phases']['legacy_nvme_swap']['grant'],
            frontend=dict(version=1, instance_uuid=uuids.instance, bdm_uuid=uuids.bdm,
                volume_id=uuids.new_volume, attachment_id=uuids.new_attachment,
                target='/dev/vdb', serial=None))
        binding = dict(instance_uuid=uuids.instance, uuid=uuids.bdm,
            volume_id=uuids.new_volume, attachment_id=uuids.new_attachment, device_name='/dev/vdb', tag='data')
        xml = '<domain><devices><disk type="block" device="disk"><source dev="/dev/nvme4n2"/><target dev="vdb" bus="virtio"/><address type="pci" domain="0x0000" bus="0x00" slot="0x06" function="0x0"/></disk></devices></domain>'
        selected = objects.DiskMetadata(serial=uuids.earliest_volume, tags=['data'],
            bus=objects.PCIDeviceBus(address='0000:00:06.0'))
        other = objects.DiskMetadata(serial=None, tags=['other'], bus=objects.PCIDeviceBus(address='0000:00:07.0'))
        before = common.metadata_value(objects.InstanceDeviceMetadata(devices=[selected, other]).obj_to_primitive())
        return native, reference, binding, dict(config=xml, live=xml), before

    def scsi_candidate(self, bus='scsi'):
        from lxml import etree
        from types import SimpleNamespace
        from nova.virt.libvirt import config, driver
        native, reference, binding, observed, before = self.candidate()
        binding['disk_bus'] = bus
        reference['frontend']['serial'] = uuids.earliest_volume
        for scope, xml in observed.items():
            root = etree.fromstring(xml.encode())
            disk = root.find('./devices/disk')
            disk.find('target').set('bus', bus)
            disk.remove(disk.find('address'))
            if bus == 'usb':
                etree.SubElement(disk, 'address', type='usb', bus='0', port='1.2')
            else:
                etree.SubElement(disk, 'address', type='drive', controller='0', bus='0', target='0', unit='1')
            etree.SubElement(disk, 'serial').text = uuids.earliest_volume
            observed[scope] = etree.tostring(root, encoding='unicode')
        dev = config.LibvirtConfigGuestDisk()
        dev.parse_dom(disk)
        generated = object.__new__(driver.LibvirtDriver)._build_disk_metadata(dev,
            {'vdb': SimpleNamespace(volume_id=binding['volume_id'], tag=binding['tag'])})
        before['nova_object.data']['devices'][0] = common.metadata_value(generated.obj_to_primitive())
        return native, reference, binding, observed, before

    def test_current_scsi_uuid_is_independent_of_guest_serial_and_cas_preserves_peers(self):
        native, reference, binding, observed, before = self.scsi_candidate()
        selector = native.capture(reference, binding, observed, before)
        self.assertEqual(dict(version=2, kind='SCSIDeviceBus', volume_id=uuids.new_volume, tag='data'), selector)
        after = native.remove(before, selector)
        current = copy.deepcopy(before)
        current['nova_object.data']['devices'][1]['nova_object.data']['tags'] = ['new-peer-tag']
        merged = native.merge(current, before, after, selector)
        self.assertEqual(current['nova_object.data']['devices'][1:], merged['nova_object.data']['devices'])
        native.check(merged, native.output(before, after, selector), selector)
        changed = copy.deepcopy(before)
        changed['nova_object.data']['devices'][0]['nova_object.data']['path'] = '/changed'
        self.assertRaises(exception.DeviceMutationConflict, native.merge, changed, before, after, selector)

    def test_current_scsi_duplicate_uuid_and_wrong_bus_never_select_by_tag(self):
        native, reference, binding, observed, before = self.scsi_candidate()
        selector = dict(version=2, kind='SCSIDeviceBus', volume_id=binding['volume_id'], tag='data')
        for mutation in ('duplicate_other_tag', 'historical', 'null_address', 'wrong_bus'):
            bad = copy.deepcopy(before)
            data = bad['nova_object.data']['devices'][0]['nova_object.data']
            if mutation == 'duplicate_other_tag':
                other = copy.deepcopy(bad['nova_object.data']['devices'][0])
                other['nova_object.data']['tags'] = ['foreign']
                bad['nova_object.data']['devices'].append(other)
            elif mutation == 'historical':
                data['serial'] = uuids.earliest_volume
            elif mutation == 'null_address':
                data['bus']['nova_object.data']['address'] = None
            else:
                data['bus']['nova_object.name'] = 'IDEDeviceBus'
            self.assertRaises(exception.DeviceMutationConflict, native.entries, bad, selector, required=True)

    def test_current_scsi_selector_binds_protected_uuid_and_drive_baseline(self):
        native, reference, binding, observed, before = self.scsi_candidate()
        selector = dict(version=2, kind='SCSIDeviceBus', volume_id=binding['volume_id'], tag='data')
        baseline = dict(snapshot=dict(devices={'disk:vdb': dict(
            address=dict(type='drive', controller='0', bus='0', target='0', unit='1'),
            shape=dict(target=dict(bus='scsi')))}))
        native.bind_baseline(selector, baseline, '/dev/vdb', binding=binding)
        for field, value in (('volume_id', uuids.foreign), ('tag', 'foreign'), ('disk_bus', 'ide'), ('device_name', '/dev/vdc')):
            changed = dict(binding, **{field: value})
            self.assertRaises(exception.DeviceMutationConflict, native.bind_baseline, selector, baseline, '/dev/vdb', binding=changed)
        for mutate in (lambda delta: delta['address'].update(type='pci'), lambda delta: delta['shape']['target'].update(bus='ide')):
            changed = copy.deepcopy(baseline)
            mutate(changed['snapshot']['devices']['disk:vdb'])
            self.assertRaises(exception.DeviceMutationConflict, native.bind_baseline, selector, changed, '/dev/vdb', binding=binding)

    def test_pci_selection_uses_bus_tag_not_guest_or_current_volume_serial(self):
        native, reference, binding, observed, before = self.candidate()
        selector = native.capture(reference, binding, observed, before)
        self.assertEqual(dict(version=1, kind='PCIDeviceBus', address='0000:00:06.0', tag='data'), selector)
        after = native.remove(before, selector)
        self.assertEqual([before['nova_object.data']['devices'][1]], after['nova_object.data']['devices'])
        self.assertEqual(2, len(before['nova_object.data']['devices']))
        actual = copy.deepcopy(before)
        actual['nova_object.data']['devices'][1]['nova_object.data']['tags'] = ['changed-unrelated']
        merged = native.merge(actual, before, after, selector)
        self.assertEqual([actual['nova_object.data']['devices'][1]], merged['nova_object.data']['devices'])
        receipt = native.output(before, after, selector)
        native.check(merged, receipt, selector)
        changed = copy.deepcopy(actual)
        changed['nova_object.data']['devices'][0]['nova_object.data']['serial'] = uuids.foreign
        self.assertRaises(exception.DeviceMutationConflict, native.merge, changed, before, after, selector)
        duplicate = copy.deepcopy(actual)
        duplicate['nova_object.data']['devices'].append(copy.deepcopy(duplicate['nova_object.data']['devices'][0]))
        self.assertRaises(exception.DeviceMutationConflict, native.merge, duplicate, before, after, selector)

    def test_untagged_absent_address_preserves_metadata_but_checks_frontend(self):
        native, reference, binding, observed, before = self.candidate()
        binding['tag'] = None
        observed = {key: value.replace('<address type="pci" domain="0x0000" bus="0x00" slot="0x06" function="0x0"/>', '') for key, value in observed.items()}
        self.assertIsNone(native.capture(reference, binding, observed, before))
        observed['live'] = observed['live'].replace('<target', '<serial>foreign</serial><target')
        self.assertRaises(exception.DeviceMutationConflict, native.capture, reference, binding, observed, before)

    def test_tagged_missing_address_duplicate_bus_or_metadata_never_uses_serial(self):
        native, reference, binding, observed, before = self.candidate()
        missing = {key: value.replace('type="pci"', 'type="drive"') for key, value in observed.items()}
        self.assertRaises(exception.DeviceMutationConflict, native.capture, reference, binding, missing, before)
        foreign = copy.deepcopy(before)
        foreign['nova_object.data']['devices'][0]['nova_object.data']['bus']['nova_object.data']['address'] = '0000:00:08.0'
        self.assertRaises(exception.DeviceMutationConflict, native.capture, reference, binding, observed, foreign)
        duplicate = {key: value.replace('</devices>', value.split('<devices>')[1].split('</devices>')[0].replace('vdb', 'vdc') + '</devices>') for key, value in observed.items()}
        self.assertRaises(exception.DeviceMutationConflict, native.capture, reference, binding, duplicate, before)

    def test_empty_tag_and_present_original_serial_remain_untagged(self):
        native, reference, binding, observed, before = self.candidate()
        binding['tag'] = ''
        reference['frontend']['serial'] = uuids.earliest_volume
        observed = {key: value.replace('<target', '<serial>%s</serial><target' % uuids.earliest_volume).replace('<address type="pci" domain="0x0000" bus="0x00" slot="0x06" function="0x0"/>', '') for key, value in observed.items()}
        unchanged = copy.deepcopy(before)
        self.assertIsNone(native.capture(reference, binding, observed, before))
        self.assertEqual(unchanged, before)

    def test_detach_descriptor_and_contract_bind_original_frontend(self):
        self._descriptor_contract()

    def test_current_scsi_contract_rejects_tampered_selector_and_baseline(self):
        self._descriptor_contract(current_scsi=True)

    def _descriptor_contract(self, current_scsi=False, current_bus=None):
        from nova.compute import storage_contract
        from nova.tests.unit.virt.libvirt import test_device_mutation as descriptor_tests
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.virt.libvirt import device_mutation as descriptors
        native, reference, short, observed, before = self.candidate()
        binding = dict(short, device_type='disk', disk_bus='virtio', connection_info=dict(data={}), volume_size=1, source_type='volume', destination_type='volume', delete_on_termination=False, boot_index=None, guest_format=None, snapshot_id=None)
        reference['frontend'].update(instance_uuid=fixture.UUID, bdm_uuid=fixture.BDM, volume_id=fixture.VOLUME, attachment_id=descriptor_tests.BINDING['attachment_id'], serial=uuids.earliest_volume)
        binding.update(instance_uuid=fixture.UUID, uuid=fixture.BDM, volume_id=fixture.VOLUME, attachment_id=descriptor_tests.BINDING['attachment_id'])
        disk = descriptor_tests.DISK.replace('domain="0" bus="0" slot="7" function="0"', 'domain="0x0000" bus="0x00" slot="0x06" function="0x0"').replace('<target', '<serial>%s</serial><target' % uuids.earliest_volume)
        current_bus = current_bus or ('scsi' if current_scsi else None)
        if current_bus:
            binding['disk_bus'] = current_bus
            disk = disk.replace('bus="virtio"', 'bus="%s"' % current_bus).replace(
                '<address type="pci" domain="0x0000" bus="0x00" slot="0x06" function="0x0"/>',
                '<address type="drive" controller="0" bus="0" target="0" unit="1"/>')
            if current_bus == 'usb':
                disk = disk.replace('<address type="drive" controller="0" bus="0" target="0" unit="1"/>', '<address type="usb" bus="0" port="1"/>')
            bus_class = {'scsi': objects.SCSIDeviceBus, 'ide': objects.IDEDeviceBus, 'usb': objects.USBDeviceBus}[current_bus]
            before['nova_object.data']['devices'][0] = common.metadata_value(objects.DiskMetadata(
                serial=binding['volume_id'], tags=['data'], bus=bus_class()).obj_to_primitive())
        empty = fixture.XML
        if current_bus in ('ide', 'usb'):
            controller = ('<controller type="ide" index="0"><address type="pci" domain="0" bus="0" slot="1" function="1"/></controller>' if current_bus == 'ide' else '<controller type="usb" index="0" model="piix3-uhci"><address type="pci" domain="0" bus="0" slot="6" function="0"/></controller>')
            empty = empty.replace('</devices>', controller + '</devices>')
        xml = empty.replace('</devices>', disk + '</devices>')
        observations = dict(config=xml, live=xml)
        minimal = dict(descriptor_tests.BINDING, connection_info_hash=common.digest(binding['connection_info']))
        if current_bus:
            minimal['disk_bus'] = current_bus
        baseline = descriptors.capture_disk_detach(fixture.UUID, observations, minimal, descriptor_tests.SOURCE, running=True, topology=None, connection_info=binding['connection_info'], frontend=reference)
        before['nova_object.data']['devices'][1]['nova_object.data']['tags'] = ['data']
        selector = native.capture(reference, binding, observations, before)
        record = dict(kind='volume_detach', instance_uuid=fixture.UUID, request={'binding': binding})
        intent = dict(binding=binding, baseline=baseline, metadata_before=common.canonical(before), frontend=reference, frontend_metadata=selector)
        storage_contract.validate_intent(record, 'compute_volume_detach', intent)
        descriptors.disk_detach(baseline, dict(config=empty, live=empty), minimal)
        # Renamed source/alias also changed: retained original serial still refuses.
        remaining = disk.replace('vdb', 'vdc').replace('/fake/volume', '/fake/other').replace('ua-ordinary', 'ua-other')
        changed = empty.replace('</devices>', remaining + '</devices>')
        self.assertRaises(exception.DeviceMutationConflict, descriptors.disk_detach, baseline, dict(config=changed, live=changed), minimal)
        for mutate in (
                lambda value: value.pop('frontend'),
                lambda value: value.pop('frontend_metadata'),
                lambda value: value['frontend_metadata'].update(tag='other'),
                lambda value: value['frontend_metadata'].update(address='0000:00:07.0'),
                lambda value: value['baseline']['snapshot']['removal'].pop('frontend')):
            changed_intent = copy.deepcopy(intent)
            mutate(changed_intent)
            self.assertRaises(exception.DeviceMutationConflict, storage_contract.validate_intent, record, 'compute_volume_detach', changed_intent)
        if current_bus:
            for mutate in (
                    lambda value: value['frontend_metadata'].update(volume_id=uuids.foreign),
                    lambda value: value['baseline']['snapshot']['devices']['disk:vdb']['shape']['target'].update(bus='virtio'),
                    lambda value: value['baseline']['snapshot']['devices']['disk:vdb']['address'].update(type='pci')):
                changed_intent = copy.deepcopy(intent)
                mutate(changed_intent)
                self.assertRaises(exception.DeviceMutationConflict, storage_contract.validate_intent, record, 'compute_volume_detach', changed_intent)

    def test_contract_rejects_truthful_other_metadata_address(self):
        # Both entries have a valid matching tag: shape/metadata alone cannot
        # distinguish them. Only the selected target's sealed PCI address can.
        native, reference, binding, observed, before = self.candidate()
        before['nova_object.data']['devices'][1]['nova_object.data']['tags'] = ['data']
        selector = native.capture(reference, binding, observed, before)
        wrong = dict(selector, address='0000:00:07.0')
        native.entries(before, wrong, required=True)
        baseline = dict(snapshot=dict(devices={'disk:vdb': dict(address=dict(
            type='pci', domain='0', bus='0', slot='6', function='0'))}))
        self.assertRaises(exception.DeviceMutationConflict,
            native.bind_baseline, wrong, baseline, '/dev/vdb')
        native.bind_baseline(selector, baseline, '/dev/vdb')

    def test_current_ide_usb_selector_preserves_peers_and_full_selected_entry(self):
        for bus, kind in (('ide', 'IDEDeviceBus'), ('usb', 'USBDeviceBus')):
            with self.subTest(bus=bus):
                native, reference, binding, observed, before = self.scsi_candidate(bus)
                selector = native.capture(reference, binding, observed, before)
                self.assertEqual(dict(version=3, kind=kind, volume_id=uuids.new_volume, tag='data'), selector)
                after = native.remove(before, selector)
                current = copy.deepcopy(before)
                current['nova_object.data']['devices'][1]['nova_object.data']['tags'] = ['peer-changed']
                merged = native.merge(current, before, after, selector)
                self.assertEqual(current['nova_object.data']['devices'][1:], merged['nova_object.data']['devices'])
                native.check(merged, native.output(before, after, selector), selector)
                current['nova_object.data']['devices'][0]['nova_object.data']['path'] = '/different-selected'
                self.assertRaises(exception.DeviceMutationConflict, native.merge, current, before, after, selector)

    def test_current_ide_usb_metadata_requires_unique_current_uuid_before_kind_tag(self):
        for bus in ('ide', 'usb'):
            native, reference, binding, observed, before = self.scsi_candidate(bus)
            native.capture(reference, binding, observed, before)
            for mutation in ('duplicate', 'historical', 'wrong_bus', 'null_address'):
                with self.subTest(bus=bus, mutation=mutation):
                    changed = copy.deepcopy(before)
                    data = changed['nova_object.data']['devices'][0]['nova_object.data']
                    if mutation == 'duplicate':
                        peer = copy.deepcopy(changed['nova_object.data']['devices'][0])
                        peer['nova_object.data']['tags'] = ['other-tag']
                        peer['nova_object.data']['bus']['nova_object.name'] = 'SCSIDeviceBus'
                        changed['nova_object.data']['devices'].append(peer)
                    elif mutation == 'historical':
                        data['serial'] = uuids.earliest_volume
                    elif mutation == 'wrong_bus':
                        data['bus']['nova_object.name'] = 'SCSIDeviceBus'
                    else:
                        data['bus']['nova_object.data']['address'] = None
                    self.assertRaises(exception.DeviceMutationConflict, native.capture, reference, binding, observed, changed)

    def test_current_ide_usb_requires_actual_address_bus_and_equal_scopes(self):
        from lxml import etree
        for bus in ('ide', 'usb'):
            native, reference, binding, observed, before = self.scsi_candidate(bus)
            for mutation in ('missing', 'family', 'attribute', 'child', 'bus', 'scope_address'):
                with self.subTest(bus=bus, mutation=mutation):
                    changed = copy.deepcopy(observed)
                    root = etree.fromstring(changed['live'].encode())
                    disk = root.find('./devices/disk')
                    address = disk.find('address')
                    if mutation == 'missing':
                        disk.remove(address)
                    elif mutation == 'family':
                        address.set('type', 'pci')
                    elif mutation == 'attribute':
                        address.set('extra', '0')
                    elif mutation == 'child':
                        etree.SubElement(address, 'extra')
                    elif mutation == 'bus':
                        disk.find('target').set('bus', 'scsi')
                    else:
                        address.set('port' if bus == 'usb' else 'unit', '2')
                    changed['live'] = etree.tostring(root, encoding='unicode')
                    self.assertRaises(exception.DeviceMutationConflict, native.capture, reference, binding, changed, before)
            changed_binding = dict(binding, disk_bus='scsi')
            self.assertRaises(exception.DeviceMutationConflict, native.capture, reference, changed_binding, observed, before)

    def test_current_ide_usb_version_and_baseline_cannot_substitute_bus_or_uuid(self):
        for bus, kind, address in (
                ('ide', 'IDEDeviceBus', dict(type='drive', controller='0', bus='0', target='0', unit='1')),
                ('usb', 'USBDeviceBus', dict(type='usb', bus='0', port='1.2'))):
            native, reference, binding, observed, before = self.scsi_candidate(bus)
            selector = native.capture(reference, binding, observed, before)
            baseline = dict(snapshot=dict(devices={'disk:vdb': dict(address=address, shape=dict(target=dict(bus=bus)))}))
            native.bind_baseline(selector, baseline, '/dev/vdb', binding=binding)
            for field, value in (('version', 2), ('version', True), ('kind', 'SCSIDeviceBus'), ('volume_id', uuids.foreign)):
                changed = dict(selector, **{field: value})
                self.assertRaises(exception.DeviceMutationConflict, native.bind_baseline, changed, baseline, '/dev/vdb', binding=binding)
            for mutate in (lambda delta: delta['shape']['target'].update(bus='scsi'), lambda delta: delta['address'].update(type='pci')):
                changed = copy.deepcopy(baseline)
                mutate(changed['snapshot']['devices']['disk:vdb'])
                self.assertRaises(exception.DeviceMutationConflict, native.bind_baseline, selector, changed, '/dev/vdb', binding=binding)

    def test_current_ide_full_contract_rejects_tampered_selector_and_baseline(self):
        self._descriptor_contract(current_bus='ide')

    def test_current_usb_full_contract_rejects_tampered_selector_and_baseline(self):
        self._descriptor_contract(current_bus='usb')
