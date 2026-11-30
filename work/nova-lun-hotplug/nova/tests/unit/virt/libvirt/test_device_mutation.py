# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import copy
import importlib

from nova import exception
from nova import test
from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
from nova.virt.libvirt import lun_topology

DISK = '''<disk type="file" device="disk"><source file="/fake/volume"/>
<target dev="vdb" bus="virtio"/><alias name="ua-ordinary"/>
<address type="pci" domain="0" bus="0" slot="7" function="0"/></disk>'''
SOURCE = dict(type='file', attributes={'file': '/fake/volume'}, children=[])
BINDING = dict(bdm_uuid=fixture.BDM, volume_id=fixture.VOLUME,
               attachment_id='d361f01e-0eaa-4a8e-92f1-e9f97c6dd895',
               device_name='/dev/vdb', device_type='disk', disk_bus='virtio',
               connection_info_hash='a' * 64)


class OrdinaryDescriptorTest(test.NoDBTestCase):
    @property
    def subject(self):
        self.assertTrue(hasattr(lun_topology, '_snapshot'))
        return importlib.import_module('nova.virt.libvirt.device_mutation')

    def capture(self, running=True, topology=None):
        observations = {'config': fixture.XML}
        if running:
            observations['live'] = fixture.XML
        return self.subject.capture(fixture.UUID, observations,
                                    running=running, topology=topology)

    def verify(self, baseline, disk=DISK, binding=None, source=None):
        after = fixture.XML.replace('</devices>', disk + '</devices>')
        return self.subject.disk_attach(
            baseline, {scope: after for scope in baseline['scopes']},
            binding or BINDING, source or SOURCE)

    def test_running_and_stopped_add_exact_disk(self):
        for running, scopes in ((True, ['live', 'config']),
                                (False, ['config'])):
            baseline = self.capture(running)
            saved = copy.deepcopy(baseline)
            result = self.verify(baseline)
            self.assertEqual(scopes, result['scopes'])
            self.assertEqual('disk:vdb', result['delta']['identity'])
            self.assertEqual(BINDING, result['binding'])
            self.assertEqual(saved, baseline)
            self.assertNotIn('/fake/volume', repr(result))

    def test_cdrom_readonly_and_exact_source_required(self):
        baseline = self.capture(False)
        disk = DISK.replace('device="disk"', 'device="cdrom"')
        binding = dict(BINDING, device_type='cdrom')
        self.assertRaises(exception.DeviceMutationConflict, self.verify,
                          baseline, disk=disk, binding=binding)
        result = self.verify(baseline,
            disk=disk.replace('</disk>', '<readonly/></disk>'),
            binding=binding)
        self.assertTrue(result['readonly'])
        self.assertRaises(exception.DeviceMutationConflict, self.verify,
                          baseline, source=dict(SOURCE,
                              attributes={'file': '/wrong/volume'}))

    def test_attach_accepts_unique_generated_file_block_source_index(self):
        for kind, attribute in (('file', 'file'), ('block', 'dev')):
            for unmanaged in (False, True):
                with self.subTest(kind=kind, unmanaged=unmanaged):
                    before = {'live': fixture.XML, 'config': fixture.XML}
                    capture = (self.subject.capture_unmanaged if unmanaged
                               else self.subject.capture)
                    kwargs = {} if unmanaged else {'topology': None}
                    baseline = capture(fixture.UUID, before, running=True,
                                       **kwargs)
                    disk = DISK.replace('type="file"', 'type="%s"' % kind)
                    disk = disk.replace('source file=', 'source %s=' % attribute)
                    after = fixture.XML.replace('</devices>', disk + '</devices>')
                    live = after.replace('<source ', '<source index="17" ')
                    source = dict(type=kind,
                        attributes={attribute: '/fake/volume'}, children=[])
                    result = self.subject.disk_attach(baseline,
                        {'live': live, 'config': after}, BINDING, source)
                    self.assertEqual('disk:vdb', result['delta']['identity'])

    def test_attach_generated_index_does_not_relax_source_or_uniqueness(self):
        before = fixture.XML.replace('<target dev="sda"',
            '<source file="/root" index="9"/><target dev="sda"')
        baseline = self.subject.capture_unmanaged(fixture.UUID,
            {'live': before, 'config': before}, running=True)
        after = before.replace('</devices>', DISK + '</devices>')
        indexed = after.replace('file="/fake/volume"',
                                'file="/fake/volume" index="17"')
        mutations = [indexed.replace('index="17"', 'index="%s"' % value)
                     for value in ('0', '-1', '01', '4294967296', '9')]
        mutations += [indexed.replace('/fake/volume', '/wrong'),
                      indexed.replace('index="17"', 'index="17" extra="x"'),
                      indexed.replace('index="17"/>',
                          'index="17"><host name="unexpected"/></source>')]
        for changed in mutations:
            with self.subTest(xml=changed):
                self.assertRaises(exception.DeviceMutationConflict,
                    self.subject.disk_attach, baseline,
                    {'live': changed, 'config': after}, BINDING, SOURCE)

    def test_unmanaged_unrelated_frontend_has_no_managed_layout_policy(self):
        xml = fixture.XML.replace('x86_64', 'aarch64').replace(
            'pc-i440fx-8.2', 'virt-10.0')
        opaque = ('<hostdev mode="subsystem" type="pci">'
                  '<source><address domain="0" bus="2" slot="0" '
                  'function="0"/></source><address type="pci" domain="0" '
                  'bus="0" slot="9" function="0"/></hostdev>')
        xml = xml.replace('</devices>', opaque + '</devices>')
        baseline = self.subject.capture_unmanaged(fixture.UUID,
            {'live': xml, 'config': xml}, running=True)
        after = xml.replace('</devices>', DISK + '</devices>')
        result = self.subject.disk_attach(baseline,
            {'live': after, 'config': after}, BINDING, SOURCE)
        self.assertEqual('disk:vdb', result['delta']['identity'])
        self.assertEqual(['live', 'config'], result['scopes'])
        self.assertIsNone(baseline['topology_hash'])
        self.assertNotIn('hostdev', repr(baseline))
        drift = after.replace('slot="9"', 'slot="10"')
        self.subject.disk_attach(baseline,
            {'live': drift, 'config': after}, BINDING, SOURCE)
        historical = copy.deepcopy(baseline)
        for key in ('proof_mode', 'domain_hashes', 'target_hashes'):
            historical['snapshot']['ordinary'].pop(key)
        self.assertRaises(exception.DeviceMutationConflict,
            self.subject.disk_attach, historical,
            {'live': drift, 'config': after}, BINDING, SOURCE)

    def test_unmanaged_disk_proofs_admit_independent_nic_change(self):
        changed = fixture.XML.replace('52:54:00:00:00:01', '52:54:00:00:00:02')
        before = fixture.XML.replace('</devices>', DISK + '</devices>')
        after = changed.replace('</devices>', DISK + '</devices>')
        baseline = self.subject.capture_unmanaged(fixture.UUID,
            {'config': fixture.XML}, running=False)
        self.subject.disk_attach(baseline, {'config': after}, BINDING, SOURCE)
        removal = self.subject.capture_disk_detach(fixture.UUID,
            {'config': before}, BINDING, SOURCE, running=False, topology=None)
        self.subject.check_before(removal, {'config': after})
        self.subject.disk_detach(removal, {'config': changed}, BINDING)
        replacement = self.subject.capture_disk_replacement(fixture.UUID,
            {'config': before}, BINDING, SOURCE, running=False, topology=None)
        source = dict(SOURCE, attributes={'file': '/fake/new'})
        self.subject.disk_replace(replacement,
            {'config': after.replace('/fake/volume', '/fake/new')}, source)
        for drift in (after.replace('slot="7"', 'slot="8"'),
                      after.replace('/fake/volume', '/fake/wrong'),
                      after.replace('ua-ordinary', 'ua-other')):
            self.assertRaises(exception.DeviceMutationConflict,
                self.subject.check_before, removal, {'config': drift})

    def test_unmanaged_detach_cannot_mistake_renamed_target_for_removal(self):
        before = fixture.XML.replace('</devices>', DISK + '</devices>')
        baseline = self.subject.capture_disk_detach(fixture.UUID,
            {'config': before}, BINDING, SOURCE, running=False, topology=None)
        renamed = before.replace('dev="vdb"', 'dev="vdc"')
        self.assertRaises(exception.DeviceMutationConflict,
            self.subject.disk_detach, baseline, {'config': renamed}, BINDING)

    def test_unrelated_drift_scope_machine_and_collisions_reject(self):
        baseline = self.capture()
        after = fixture.XML.replace('</devices>', DISK + '</devices>')
        mutations = [after.replace('slot="0x03"', 'slot="0x04"'),
                     after.replace('pc-i440fx-8.2', 'pc-i440fx-9.0'),
                     after.replace('slot="7"', 'slot="3"'),
                     after.replace('</devices>', DISK.replace(
                         'vdb', 'vdc') + '</devices>'),
                     after.replace('device="disk"', 'device="cdrom"', 1)]
        for xml in mutations:
            self.assertRaises((exception.DeviceMutationConflict,
                               exception.LunHotplugConflict),
                              self.subject.disk_attach, baseline,
                              {'live': xml, 'config': xml}, BINDING, SOURCE)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.subject.disk_attach, baseline,
                          {'config': after}, BINDING, SOURCE)
        numeric = after.replace('slot="0x03"', 'slot="3"')
        self.subject.disk_attach(baseline,
            {'live': numeric, 'config': after}, BINDING, SOURCE)

    def test_detach_requires_seen_exact_target_and_preserves_every_other_field(
        self):
        before = fixture.XML.replace('</devices>', DISK + '</devices>')
        observations = {'live': before, 'config': before}
        baseline = self.subject.capture_disk_detach(fixture.UUID,
            observations, BINDING, SOURCE, running=True, topology=None)
        # Historical whole-layout mode keeps its sealed meaning.
        for key in ('proof_mode', 'domain_hashes', 'target_hashes'):
            baseline['snapshot']['ordinary'].pop(key)
        result = self.subject.disk_detach(baseline,
            {'live': fixture.XML, 'config': fixture.XML}, BINDING)
        self.assertEqual('disk:vdb', result['delta']['identity'])
        self.assertEqual('disk_detach', result['kind'])
        for bad in (before, fixture.XML.replace('slot="0x03"', 'slot="0x04"'),
                    fixture.XML.replace('<target dev="sda"',
                        '<source file="/wrong"/><target dev="sda"')):
            self.assertRaises(exception.DeviceMutationConflict,
                self.subject.disk_detach, baseline,
                {'live': bad, 'config': fixture.XML}, BINDING)
        self.assertRaises(exception.DeviceMutationConflict,
            self.subject.capture_disk_detach, fixture.UUID,
            {'config': fixture.XML}, BINDING, SOURCE,
            running=False, topology=None)

    def test_storage_detach_seal_rejects_malformed_removal_proof(self):
        from nova.compute import device_mutation_contract as contract
        from nova.compute import storage_contract
        before = fixture.XML.replace('</devices>', DISK + '</devices>')
        baseline = self.subject.capture_disk_detach(fixture.UUID,
            {'config': before}, BINDING, SOURCE, running=False, topology=None)
        binding = dict(uuid=BINDING['bdm_uuid'], instance_uuid=fixture.UUID,
            volume_id=BINDING['volume_id'], attachment_id=BINDING[
                'attachment_id'],
            device_name='/dev/vdb', device_type='disk', disk_bus='virtio',
            connection_info=dict(data={}), volume_size=1, source_type='volume',
            destination_type='volume', delete_on_termination=False, tag=None,
            boot_index=None, guest_format=None, snapshot_id=None)
        record = dict(kind='volume_detach', instance_uuid=fixture.UUID,
                      request={'binding': binding})
        baseline['snapshot']['removal']['binding']['connection_info_hash'] = (
            contract.digest(binding['connection_info']))
        storage_contract.validate_intent(record, 'compute_volume_detach',
            dict(binding=binding, baseline=baseline, metadata_before='null'))
        for path, value in ((('version',), True),
                            (('snapshot', 'removal', 'source_hash'),
                                'unknown'),
                            (('snapshot', 'removal', 'readonly'), 1),
                            (('snapshot', 'removal', 'scope_hashes'), {})):
            altered = copy.deepcopy(baseline)
            node = altered
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            self.assertRaises(exception.DeviceMutationConflict,
                storage_contract.validate_intent, record,
                    'compute_volume_detach',
                dict(binding=binding, baseline=altered,
                    metadata_before='null'))

    def test_unknown_truthy_access_mode_cannot_verify_a_disk(self):
        from nova.compute import device_mutation_contract as contract
        self.assertRaises(exception.DeviceMutationConflict,
            contract.disk_readonly, 'disk', {'data': {
                'access_mode': 'invalid'}})

    def test_swap_source_only_keeps_exact_target_and_unrelated_frontend(self):
        before = fixture.XML.replace('</devices>', DISK + '</devices>')
        baseline = self.subject.capture_disk_replacement(fixture.UUID,
            {'config': before}, BINDING, SOURCE, running=False, topology=None)
        baseline.pop('proof_mode')
        baseline.pop('target_source_free_hashes')
        for key in ('proof_mode', 'domain_hashes', 'target_hashes'):
            baseline['before']['snapshot']['ordinary'].pop(key)
        source = dict(SOURCE, attributes={'file': '/fake/new'})
        after = before.replace('/fake/volume', '/fake/new')
        proof = self.subject.disk_replace(baseline, {'config': after}, source)
        self.assertEqual('disk_replace', proof['kind'])
        self.assertEqual(baseline['before']['snapshot']['devices']['disk:vdb'],
                         proof['descriptor'])
        for changed in (
    after.replace(
        'slot="7"',
        'slot="8"'),
        after.replace(
            'ua-ordinary',
            'ua-changed'),
            after.replace(
                'device="disk"',
                'device="cdrom"'),
                after.replace(
                    '<target dev="sda"',
                     '<source file="/other"/><target dev="sda"')):
            self.assertRaises(
    exception.DeviceMutationConflict, self.subject.disk_replace, baseline, {
        'config': changed}, source)

    def test_attach_cannot_change_unrelated_source_or_interface_policy(self):
        baseline = self.capture()
        after = fixture.XML.replace('</devices>', DISK + '</devices>')
        for changed in (after.replace('<target dev="sda"',
                '<source file="/wrong-root"/><target dev="sda"'),
                after.replace('<interface type="bridge">',
                    '<interface type="bridge"><filterref filter="changed"/>')):
            self.assertRaises(exception.DeviceMutationConflict,
                self.subject.disk_attach, baseline,
                {'live': changed, 'config': changed}, BINDING, SOURCE)

    def test_saved_topology_drift_and_managed_lun_preservation(self):
        machine, devices, pci, usb = lun_topology._snapshot(fixture.XML)
        topology = dict(instance_uuid=fixture.UUID, revision=8,
                        machine=dict(machine, pci_controllers=pci,
                                     usb_controllers=usb), controllers=[],
                        allocations={}, preserved_devices=list(
                            devices.values()))
        baseline = self.capture(topology=topology)
        self.assertEqual(8, baseline['topology_revision'])
        self.verify(baseline)
        topology['preserved_devices'][0]['model'] = 'changed'
        self.assertRaises(exception.DeviceMutationConflict,
                          self.capture, topology=topology)

    def test_interface_identity_binds_exact_port_and_mac(self):
        binding = {'port_id': fixture.VOLUME, 'mac': '52:54:00:00:00:02'}
        interface = '''<interface type="bridge">
<mac address="52:54:00:00:00:02"/>
<model type="virtio"/><address type="pci" domain="0" bus="0" slot="7"
function="0"/></interface>'''
        baseline = self.capture()
        xml = fixture.XML.replace('</devices>', interface + '</devices>')
        result = self.subject.interface_attach(baseline,
            {'live': xml, 'config': xml}, binding)
        self.assertEqual(binding, result['binding'])
        self.assertRaises(exception.DeviceMutationConflict,
                          self.subject.interface_attach, baseline,
                          {'live': xml, 'config': xml},
                          dict(binding, mac='52:54:00:00:00:03'))

    def test_managed_lun_and_usb_controller_drift_reject(self):
        from lxml import etree
        xml = fixture.XML.replace('<disk type="file" device="disk">',
            '<disk type="block" device="lun"><alias name="ua-managed"/>')
        xml = xml.replace('<controller type="scsi" index="0" '
                          'model="virtio-scsi">',
            '<controller type="scsi" index="0" model="virtio-scsi">'
            '<alias name="ua-controller"/>')
        usb = ('<controller type="usb" index="0" model="qemu-xhci">'
               '<address type="pci" domain="0" bus="0" slot="8" '
               'function="0"/></controller>')
        xml = xml.replace('</devices>', usb + '</devices>')
        machine, devices, pci, usb_ports = lun_topology._snapshot(xml)
        topology = dict(instance_uuid=fixture.UUID, revision=8,
            machine=dict(machine, pci_controllers=pci,
                         usb_controllers=usb_ports),
            preserved_devices=list(devices.values()), controllers=[{
                'index': 0, 'alias': 'ua-controller', 'model': 'virtio-scsi',
                'pci_address': dict(domain=0, bus=0, slot=5, function=0)}],
            allocations={fixture.VOLUME: dict(alias='ua-managed',
                bdm_uuid=fixture.BDM, controller=0, bus=0, target=0, unit=0)})
        baseline = self.subject.capture(fixture.UUID,
            {'live': xml, 'config': xml}, running=True, topology=topology)
        after = xml.replace('</devices>', DISK + '</devices>')
        self.subject.disk_attach(baseline, {'live': after, 'config': after},
                                  BINDING, SOURCE)
        for xpath, attribute, value in (
                ('./devices/disk/address', 'unit', '2'),
                ('./devices/controller[@type="usb"]/address', 'slot', '9')):
            root = etree.fromstring(after.encode())
            root.find(xpath).set(attribute, value)
            changed = etree.tostring(root, encoding='unicode')
            self.assertRaises(exception.DeviceMutationConflict,
                self.subject.disk_attach, baseline,
                {'live': changed, 'config': changed}, BINDING, SOURCE)

    def test_usb_endpoint_roundtrip_and_nested_disk_delta(self):
        from lxml import etree
        for port in ('1', '1.2'):
            endpoint = ('<input type="tablet" bus="usb">'
                        '<address type="usb" bus="0x00" port="%s"/>'
                        '</input>' % port)
            xml = fixture.XML.replace('</devices>', endpoint + '</devices>')
            baseline = self.subject.capture(fixture.UUID,
                {'live': xml, 'config': xml}, running=True, topology=None)
            tablet = baseline['snapshot']['devices']['input:tablet:usb']
            self.assertEqual({'type': 'usb', 'bus': '0', 'port': port},
                             tablet['address'])
            self.assertEqual(
                ('usb', 0, tuple(int(x) for x in port.split('.'))),
                lun_topology._address(etree.Element(
                    'address', **tablet['address'])))
            for disk_port in ('2', '2.3'):
                disk = DISK.replace('bus="virtio"', 'bus="usb"').replace(
                    'type="pci" domain="0" bus="0" slot="7" function="0"',
                    'type="usb" bus="0" port="%s"' % disk_port)
                after = xml.replace('</devices>', disk + '</devices>')
                result = self.subject.disk_attach(baseline,
                    {'live': after, 'config': after},
                    dict(BINDING, disk_bus='usb'), SOURCE)
                self.assertEqual(disk_port, result['delta']['address']['port'])
                self.subject.validate_delta(baseline, result['delta'])
                machine, devices, pci, usb = lun_topology._snapshot(after)
                topology = dict(machine=dict(machine, pci_controllers=pci,
                                              usb_controllers=usb),
                                preserved_devices=list(devices.values()))
                self.assertEqual(self.subject.snapshot(after),
                                 self.subject.saved_snapshot(topology))
                # Same numeric endpoint spelling remains semantically equal.
                equivalent = after.replace('bus="0x00"', 'bus="0"')
                self.subject.disk_attach(baseline,
                    {'live': equivalent, 'config': after},
                    dict(BINDING, disk_bus='usb'), SOURCE)

    def test_usb_endpoint_drift_and_collision_reject(self):
        endpoint = ('<input type="tablet" bus="usb">'
                    '<address type="usb" bus="0" port="1.2"/></input>')
        xml = fixture.XML.replace('</devices>', endpoint + '</devices>')
        baseline = self.subject.capture(fixture.UUID, {'config': xml},
                                         running=False, topology=None)
        after = xml.replace('</devices>', DISK + '</devices>')
        self.assertRaises(exception.DeviceMutationConflict,
            self.subject.disk_attach, baseline,
            {'config': after.replace('port="1.2"', 'port="1.3"')},
            BINDING, SOURCE)
        collision = DISK.replace('bus="virtio"', 'bus="usb"').replace(
            'type="pci" domain="0" bus="0" slot="7" function="0"',
            'type="usb" bus="0" port="1.2"')
        self.assertRaises(exception.LunHotplugConflict,
            self.subject.disk_attach, baseline,
            {'config': xml.replace('</devices>', collision + '</devices>')},
            dict(BINDING, disk_bus='usb'), SOURCE)
        delta = copy.deepcopy(baseline['snapshot']['devices'][
            'input:tablet:usb'])
        delta.update(identity='disk:vdb',
                     shape={'device': 'disk',
                            'target': {'dev': 'vdb', 'bus': 'usb'}})
        self.assertRaises(exception.DeviceMutationConflict,
                          self.subject.validate_delta, baseline, delta)
