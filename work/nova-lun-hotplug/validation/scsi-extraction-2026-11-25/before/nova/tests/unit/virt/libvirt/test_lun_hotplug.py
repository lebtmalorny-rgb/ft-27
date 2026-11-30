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
import functools
from types import SimpleNamespace
from unittest import mock

from lxml import etree

from nova import exception
from nova import objects
from nova import test
from nova.tests import fixtures as nova_fixtures
from nova.tests.fixtures import libvirt as fakelibvirt
from nova.tests.unit.virt.libvirt import test_lun_topology as topology_test
from nova.virt.libvirt import guest
from nova.virt.libvirt import lun_hotplug
from nova.virt.libvirt.volume import fibrechannel

UUID = topology_test.UUID
VOLUME = topology_test.VOLUME
BDM = topology_test.BDM
XML = topology_test.XML.replace(
    '<target dev="sda"',
    '<driver name="qemu" type="raw"/>'
    '<source file="/var/lib/nova/root.raw"/><target dev="sda"')
WWID = '36006016094602800a4ba5c89b8c3e011'
WWPN = '5006016843e00abc'


class NativeAdapterTest(test.NoDBTestCase):
    def test_local_slot_capture_actual_attach_and_adoption(self):
        self.flags(instances_path='/source/instances')
        xml = XML.replace('/var/lib/nova/root.raw',
                          '/source/instances/%s/disk.eph0' % UUID)
        self.domain.XMLDesc.return_value = xml
        topology, _, _ = self.adapter.preflight(topology_test.empty(),
                                                VOLUME, BDM)
        self.assertEqual('disk.eph0', topology['preserved_devices'][
            1]['local_disk_slot'])

    def test_local_slot_rbd_capture_is_not_conductor_configuration(self):
        from nova.virt.libvirt import lun_topology
        self.flags(images_rbd_pool='source-pool', group='libvirt')
        xml = XML.replace('type="file" device="disk"',
                          'type="network" device="disk"').replace(
            '<source file="/var/lib/nova/root.raw"/>',
            '<source protocol="rbd" name="source-pool/%s_disk.eph0"/>' % UUID)
        self.domain.XMLDesc.return_value = xml
        topology, _, _ = self.adapter.preflight(topology_test.empty(),
                                                VOLUME, BDM)
        self.assertEqual('disk.eph0', topology['preserved_devices'][
            1]['local_disk_slot'])
        self.flags(instances_path='/different-conductor-root')
        self.flags(images_rbd_pool='different-conductor-pool', group='libvirt')
        logical = copy.deepcopy(topology)
        logical['allocations'] = {}
        synthetic = lun_topology.saved_frontend(logical, [])
        _, devices, _, _ = lun_topology._snapshot(synthetic)
        self.assertNotIn('local_disk_slot', devices['disk:sda'])
        self.assertEqual('disk.eph0', topology['preserved_devices'][
            1]['local_disk_slot'])

    def test_local_slot_capture_disagrees_between_live_and_config(self):
        self.flags(instances_path='/source/instances')
        live = XML.replace('/var/lib/nova/root.raw',
                           '/source/instances/%s/disk.eph0' % UUID)
        inactive = live.replace('disk.eph0', 'disk.eph1')
        self.domain.XMLDesc.side_effect = lambda flags=0: (
            inactive if flags else live)
        self.assertRaises(exception.LunHotplugConflict, self.adapter.preflight,
                          topology_test.empty(), VOLUME, BDM)

    def test_unsupported_negative_boot_timeout_hashes_remain_distinct(self):
        for tag, key, first, second in (
                ('bios', 'rebootTimeout', '-02', '-2'),
                ('bootmenu', 'timeout', '-01', '-1')):
            with self.subTest(tag=tag):
                left = etree.Element(tag, {key: first})
                right = etree.Element(tag, {key: second})
                self.assertNotEqual(lun_hotplug._normalized_device(left),
                                    lun_hotplug._normalized_device(right))

    def setUp(self):
        super().setUp()
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.domain = mock.Mock(spec=fakelibvirt.virDomain)
        self.domain.UUIDString.return_value = UUID
        self.domain.info.return_value = (1, 0, 0, 0, 0)
        self.domain.isPersistent.return_value = 1
        self.domain.XMLDesc.return_value = XML
        self.driver = mock.Mock()
        self.driver._host.get_guest.return_value = guest.Guest(self.domain)
        self.instance = SimpleNamespace(
            uuid=UUID, image_meta=objects.ImageMeta(
                properties=objects.ImageMetaProps(hw_machine_type='pc')))
        self.adapter = lun_hotplug.NativeAdapter(self.driver, self.instance)
        self.adapter.execute_connection = functools.partial(
            self.adapter.execute_connection, scope=mock.Mock())
        self.stub_out(
            'nova.virt.libvirt.storage_adapters.volume_driver',
            lambda host, scope, ci: self.driver._get_volume_driver(ci),
        )
        self.connection = {'driver_volume_type': 'fibre_channel',
                           'serial': VOLUME, 'data': {
                               'target_wwn': [WWPN], 'target_lun': 7,
                               'device_path': '/dev/mapper/private-path'}}
        self.identity = {'protocol': 'fibre_channel', 'wwid': WWID,
                         'paths': [{'target': WWPN, 'lun': 7}],
                         'multipath': True}
        self.backend = object.__new__(
            fibrechannel.LibvirtFibreChannelVolumeDriver)
        self.backend.host = mock.Mock()
        self.backend.host.find_secret.return_value = None
        self.driver._get_volume_config.side_effect = (
            lambda instance, ci, di, image_meta=None:
                self.backend.get_config(ci, di))
        patcher = mock.patch.object(lun_hotplug.identity, 'inspect_device',
                                    return_value=self.identity)
        self.inspect = patcher.start()
        self.addCleanup(patcher.stop)

        backing = mock.patch.object(lun_hotplug.identity, 'inspect_backing',
                                    return_value={'wwids': ['3' + '1' * 32]})
        self.backing = backing.start()
        self.addCleanup(backing.stop)

    def test_destination_preflight_has_no_domain_or_storage_dependency(self):
        topology, allocation, unused = self.plan()
        topology['allocations'][VOLUME]['wwid'] = WWID
        self.instance.flavor = objects.Flavor(
            extra_specs={}, root_gb=10, ephemeral_gb=0, swap=0,
            vcpus=2, memory_mb=2048)
        self.driver.reset_mock()
        self.driver._host.get_guest.side_effect = exception.InstanceNotFound(
            instance_id=UUID)
        from nova.virt.libvirt import config
        caps = config.LibvirtConfigDomainCaps()
        caps.parse_str('<domainCapabilities><machine>' +
            topology['machine']['type'] + '</machine><devices>'
            '<disk supported="yes"><enum name="bus"><value>scsi</value>'
            '</enum><enum name="diskDevice"><value>lun</value>'
            '<value>disk</value></enum></disk></devices></domainCapabilities>')
        self.driver._host._get_domain_capabilities.return_value = caps
        with mock.patch('nova.virt.libvirt.storage_adapters.qualify_selected'):
            result = self.adapter.target_preflight(
                topology, [{'uuid': BDM, 'volume_id': VOLUME,
                            'device_name': '/dev/sdb'}],
                self.instance.image_meta, self.instance.flavor)
        self.assertEqual(topology['machine'], result['machine'])
        self.driver._host.get_guest.assert_not_called()
        self.driver._connect_volume.assert_not_called()
        self.driver._get_guest_config.assert_not_called()
        self.driver._create_consoles.assert_not_called()
        self.driver._create_guest.assert_not_called()

    def test_uefi_target_compatibility_does_not_require_resource_preparation(
            self):
        from nova.virt.libvirt import config
        live, inactive, bindings = topology_test.LunAdoptionTopologyTest(
            'test_adopt_complete_existing_controller_without_allocating'
        ).fixture()
        firmware = ('<loader readonly="yes" type="pflash" secure="yes">'
                    '/firmware/OVMF.fd</loader><nvram template="/firmware/'
                    'VARS.fd">/instances/vars.fd</nvram>')
        topology = topology_test.lun_topology.adopt(
            live.replace('</os>', firmware + '</os>'),
            inactive.replace('</os>', firmware + '</os>'),
            topology_test.empty(), bindings)
        for allocation in topology['allocations'].values():
            allocation['wwid'] = WWID
        self.instance.flavor = objects.Flavor(
            extra_specs={}, root_gb=10, ephemeral_gb=0, swap=0,
            vcpus=2, memory_mb=2048)
        caps = config.LibvirtConfigDomainCaps()
        caps.parse_str('<domainCapabilities><machine>' +
            topology['machine']['type'] + '</machine><os supported="yes">'
            '<loader supported="yes"><value>/firmware/OVMF.fd</value>'
            '<enum name="type"><value>pflash</value></enum>'
            '<enum name="secure"><value>yes</value></enum></loader></os>'
            '<devices><disk supported="yes"><enum name="bus">'
            '<value>scsi</value></enum><enum name="diskDevice">'
            '<value>lun</value><value>disk</value></enum></disk></devices>'
            '</domainCapabilities>')
        self.driver._host._get_domain_capabilities.return_value = caps
        self.driver._host.get_guest.side_effect = AssertionError(
            'compatibility must be domainless')
        with mock.patch('nova.virt.libvirt.storage_adapters.qualify_selected'):
            result = self.adapter.target_preflight(topology, bindings,
                self.instance.image_meta, self.instance.flavor)
            self.assertEqual('/instances/vars.fd',
                result['machine']['boot']['os']['nvram']['path'])
            caps.os.secure_boot_supported = False
            self.assertRaises(exception.LunHotplugUnsupported,
                self.adapter.target_preflight, topology, bindings,
                self.instance.image_meta, self.instance.flavor)
        self.driver._connect_volume.assert_not_called()
        self.driver._create_guest.assert_not_called()

    def test_backing_overlap_in_either_scope_rejects_detach_entry(self):
        topology, allocation, config = self.installed_disk()
        unrelated = {'wwids': ['3' + '1' * 32]}
        overlap = {'wwids': [WWID]}
        for scopes in ((overlap, unrelated), (unrelated, overlap)):
            self.backing.side_effect = scopes
            self.assertRaises(exception.LunHotplugConflict,
                              self.adapter.detach_topology_intent,
                              topology, VOLUME)
        self.backing.side_effect = None

    def test_backing_unknown_is_not_disjoint_at_detach_entry(self):
        topology, allocation, config = self.installed_disk()
        self.backing.side_effect = exception.LunHotplugUnsupported
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.adapter.detach_topology_intent,
                          topology, VOLUME)

    def test_backing_alias_rebound_after_snapshot_preserves_unknown(self):
        topology, allocation, config = self.installed_disk()
        intent = self.adapter.detach_topology_intent(topology, VOLUME)
        self.backing.side_effect = exception.LunHotplugUnsupported
        self.assertEqual({'state': 'UNKNOWN'},
                         self.adapter.observe_detach_topology(
                             intent, {'live': False, 'config': False}))

    def test_backing_rbd_raw_and_empty_cdrom_support_attach_detach(self):
        for backend in (
                '<disk type="network" device="disk"><driver type="raw"/>'
                '<source protocol="rbd" name="pool/image">'
                '<host name="ceph" port="6789"/></source>',
                '<disk type="file" device="cdrom">'):
            root = etree.fromstring(XML.encode())
            disk = root.find('devices/disk')
            replacement = etree.fromstring((backend + '</disk>').encode())
            replacement.append(copy.deepcopy(disk.find('target')))
            replacement.append(copy.deepcopy(disk.find('address')))
            root.find('devices').replace(disk, replacement)
            self.domain.XMLDesc.return_value = etree.tostring(
                root, encoding='unicode')
            topology, allocation, meta = self.plan()
            self.assertIn(VOLUME, topology['allocations'])

    def test_backing_complete_qcow2_chain_identifies_every_source(self):
        root = etree.fromstring(XML.encode())
        disk = root.find('devices/disk')
        disk.find('driver').set('type', 'qcow2')
        backing = etree.SubElement(
            disk, 'backingStore', type='file', index='1')
        etree.SubElement(backing, 'format', type='qcow2')
        etree.SubElement(backing, 'source', file='/base.qcow2')
        terminal = etree.SubElement(backing, 'backingStore',
                                    type='block', index='2')
        etree.SubElement(terminal, 'format', type='raw')
        etree.SubElement(terminal, 'source', dev='/dev/base')
        etree.SubElement(terminal, 'backingStore')
        xml = etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc.return_value = xml
        self.plan()
        paths = [call.args for call in self.backing.call_args_list]
        self.assertIn(('/base.qcow2', 'file'), paths)
        self.assertIn(('/dev/base', 'block'), paths)
        self.backing.side_effect = lambda path, kind: {
            'wwids': [WWID] if path == '/dev/base' else ['3' + '1' * 32]}
        self.assertRaises(exception.LunHotplugConflict,
                          lun_hotplug._independent_backing, xml, WWID)

    def test_backing_qcow2_explicit_empty_chain_is_supported(self):
        root = etree.fromstring(XML.encode())
        disk = root.find('devices/disk')
        disk.find('driver').set('type', 'qcow2')
        etree.SubElement(disk, 'backingStore')
        self.domain.XMLDesc.return_value = etree.tostring(
            root, encoding='unicode')
        self.plan()

    def test_backing_chain_unknown_leaf_and_depth_fail_closed(self):
        root = etree.fromstring(XML.encode())
        disk = root.find('devices/disk')
        disk.find('driver').set('type', 'qcow2')
        store = disk
        for index in range(40):
            store = etree.SubElement(store, 'backingStore', type='file')
            etree.SubElement(store, 'format', type='qcow2')
            etree.SubElement(store, 'source', file='/image-%s' % index)
        etree.SubElement(store, 'backingStore')
        self.domain.XMLDesc.return_value = etree.tostring(
            root, encoding='unicode')
        self.assertRaises(exception.LunHotplugUnsupported, self.plan)
        self.domain.XMLDesc.return_value = XML
        self.backing.side_effect = exception.LunHotplugUnsupported
        self.assertRaises(exception.LunHotplugUnsupported, self.plan)

    def test_backing_opaque_layout_rejected_before_attach_effects(self):
        for change in ('qcow2', 'iscsi', 'backing', 'data', 'unknown'):
            root = etree.fromstring(XML.encode())
            disk = root.find('devices/disk')
            if change == 'qcow2':
                disk.find('driver').set('type', 'qcow2')
            elif change == 'iscsi':
                disk.set('type', 'network')
                disk.find('source').attrib.clear()
                disk.find('source').set('protocol', 'iscsi')
                disk.find('source').set('name', 'iqn.example/7')
            elif change in ('backing', 'data'):
                store = etree.SubElement(disk, change + 'Store', type='block')
                etree.SubElement(store, 'source', dev='/dev/sdz')
            else:
                disk.set('type', 'volume')
            self.domain.XMLDesc.return_value = etree.tostring(
                root, encoding='unicode')
            self.assertRaises(exception.LunHotplugUnsupported, self.plan)
        self.domain.attachDeviceFlags.assert_not_called()
        self.driver._get_volume_driver.assert_not_called()

    def test_adoption_inventory_reads_existing_sources_without_connecting(
        self):
        self.flags(instances_path='/source/instances')
        config, verified = self.disk()
        node = config.format_dom()
        node.remove(node.find('alias'))
        node.find('address').set('controller', '0')
        node.find('address').set('unit', '7')
        xml = XML.replace('/var/lib/nova/root.raw',
                          '/source/instances/%s/disk' % UUID).replace(
            '</devices>', etree.tostring(
                node, encoding='unicode') + '</devices>')
        self.domain.XMLDesc.return_value = xml
        collector = getattr(self.adapter, 'adoption_inventory', None)
        self.assertIsNotNone(collector, 'missing readonly adoption inventory')
        topology, evidence = collector(topology_test.empty(), [dict(
            volume_id=VOLUME, uuid=BDM, device_name='/dev/sdb',
            connection_info=self.connection)])
        self.assertEqual('disk', topology['preserved_devices'][
            1]['local_disk_slot'])
        self.assertEqual(WWID, topology['allocations'][VOLUME]['wwid'])
        self.assertEqual({'live', 'config'}, set(evidence['native']))
        self.assertEqual(2, len(evidence['identities'][VOLUME]))
        self.driver._connect_volume.assert_not_called()
        self.driver.get_volume_connector.assert_not_called()
        self.domain.attachDeviceFlags.assert_not_called()
        self.domain.detachDeviceFlags.assert_not_called()

    def test_adopted_generated_alias_detach_uses_existing_native_path(self):
        from nova.virt.libvirt import lun_topology
        config, verified = self.disk()
        node = config.format_dom()
        node.remove(node.find('alias'))
        node.find('address').set('controller', '0')
        node.find('address').set('unit', '7')
        inactive = XML.replace('</devices>', etree.tostring(
            node, encoding='unicode') + '</devices>')
        etree.SubElement(node, 'alias', name='scsi0-0-0-7')
        live = XML.replace('</devices>', etree.tostring(
            node, encoding='unicode') + '</devices>')
        self.domain.XMLDesc.side_effect = lambda flags=0: (
            live if flags == 0 else inactive)
        topology = lun_topology.adopt(live, inactive, topology_test.empty(),
            [dict(volume_id=VOLUME, uuid=BDM, device_name='/dev/sdb')])
        topology['allocations'][VOLUME]['wwid'] = WWID
        configs, intents = self.adapter.detach_preflight(topology,
            self.connection, bdm_uuid=BDM, attachment_id=BDM,
            volume_id=VOLUME, target_dev='sdb')
        guard = self.adapter.detach_topology_intent(topology, VOLUME)
        self.assertEqual('adopted', intents['live']['device']['identity_kind'])
        self.assertEqual({'state': 'MATCH'}, self.adapter.observe_device(
            intents['live']))
        self.assertEqual({'state': 'MATCH'},
            self.adapter.observe_detach_topology(
                guard, {'live': False, 'config': False}))
        self.domain.detachDeviceFlags.assert_not_called()
        self.driver._connect_volume.assert_not_called()
        self.adapter.execute_device(intents['live'], configs['live'])
        self.assertEqual(1, self.domain.detachDeviceFlags.call_count)
        self.domain.XMLDesc.side_effect = None
        self.domain.XMLDesc.return_value = XML
        self.assertEqual({'state': 'ABSENT'}, self.adapter.observe_device(
            intents['live']))
        self.assertEqual({'state': 'MATCH'},
            self.adapter.observe_detach_topology(
                guard, {'live': True, 'config': True}))

    def plan(self):
        return self.adapter.preflight(topology_test.empty(), VOLUME, BDM)

    def disk(self):
        topology, allocation, meta = self.plan()
        config, identity = self.adapter.disk_config(
            self.connection, allocation, 'sdb', meta)
        return config, identity

    def test_readiness_is_strict_and_has_no_effects(self):
        result = self.adapter.readiness(topology_test.empty())
        self.assertEqual(1, result['version'])
        self.assertEqual('pc-i440fx-8.2', result['machine']['type'])
        self.driver._get_volume_driver.assert_not_called()
        self.domain.attachDeviceFlags.assert_not_called()
        self.domain.detachDeviceFlags.assert_not_called()
        self.domain.XMLDesc.side_effect = lambda flags=0: (
            XML if flags == 0 else XML.replace('unit="0"', 'unit="1"'))
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.readiness, topology_test.empty())

    def test_readiness_unknown_domain_or_machine_never_means_absence(self):
        original = self.domain.XMLDesc.return_value
        for xml in ('<domain>', XML.replace('x86_64', 'aarch64'),
                    XML.replace('type="kvm"', 'type="qemu"'),
                    XML.replace('pc-i440fx-8.2', 'pc')):
            self.domain.XMLDesc.return_value = xml
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.adapter.readiness, topology_test.empty())
        self.domain.XMLDesc.return_value = original
        for attr, value in [('UUIDString', 'wrong'), ('info', (3, 0, 0, 0, 0)),
                            ('isPersistent', 0)]:
            method = getattr(self.domain, attr)
            old = method.return_value
            method.return_value = value
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.adapter.readiness, topology_test.empty())
            method.return_value = old
        self.domain.XMLDesc.side_effect = RuntimeError('domain vanished')
        self.assertRaises(RuntimeError, self.adapter.readiness,
                          topology_test.empty())
        self.domain.attachDeviceFlags.assert_not_called()
        self.domain.detachDeviceFlags.assert_not_called()

    def installed_disk(self):
        topology, allocation, meta = self.plan()
        config, identity = self.adapter.disk_config(
            self.connection, allocation, 'sdb', meta)
        allocation['wwid'] = identity['wwid']
        controller = self.adapter.controller_config(topology['controllers'][0])
        xml = XML.replace('</devices>', controller.to_xml() + config.to_xml() +
                          '</devices>')
        self.domain.XMLDesc.return_value = xml
        return topology, allocation, config

    def assert_readiness_rejects_changed_managed_disk(self, change):
        topology, allocation, config = self.installed_disk()
        live = self.domain.XMLDesc.return_value
        root = etree.fromstring(live.encode())
        disk = next(n for n in root.find('devices')
                    if n.find('alias') is not None and
                    n.find('alias').get('name') == allocation['alias'])
        change(disk)
        altered = etree.tostring(root, encoding='unicode')
        for changed_scope in (2, 0):
            self.domain.XMLDesc.side_effect = lambda flags=0: (
                altered if flags == changed_scope else live)
            self.assertRaises(exception.LunHotplugConflict,
                              self.adapter.readiness, topology)
        self.domain.attachDeviceFlags.assert_not_called()
        self.domain.detachDeviceFlags.assert_not_called()
        self.driver._get_volume_driver.assert_not_called()

    def test_readiness_rejects_inactive_file_lun(self):
        def change(disk):
            disk.set('type', 'file')
            disk.find('source').attrib.clear()
            disk.find('source').set('file', '/private/unrelated-image')
        self.assert_readiness_rejects_changed_managed_disk(change)

    def test_readiness_rejects_inactive_nonraw_lun(self):
        self.assert_readiness_rejects_changed_managed_disk(
            lambda disk: disk.find('driver').set('type', 'qcow2'))

    def test_readiness_cannot_authorize_unproved_source_path_drift(self):
        self.assert_readiness_rejects_changed_managed_disk(
            lambda disk: disk.find('source').set('dev', '/dev/other-path'))

    def test_readiness_checks_inactive_controller_semantics(self):
        topology, allocation, config = self.installed_disk()
        live = self.domain.XMLDesc.return_value
        root = etree.fromstring(live.encode())
        controller = next(n for n in root.find('devices')
                          if n.find('alias') is not None and
                          n.find('alias').get('name') ==
                          topology['controllers'][0]['alias'])
        controller.set('model', 'lsilogic')
        altered = etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc.side_effect = lambda flags=0: (
            altered if flags == 2 else live)
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.readiness, topology)
        self.domain.attachDeviceFlags.assert_not_called()
        self.domain.detachDeviceFlags.assert_not_called()

    def test_detach_preflight_captures_exact_xml_and_references(self):
        topology, allocation, config = self.installed_disk()
        configs, intents = self.adapter.detach_preflight(
            topology, self.connection, bdm_uuid=BDM,
            attachment_id=UUID, volume_id=VOLUME, target_dev='sdb')
        for scope in ('live', 'config'):
            intent = intents[scope]
            self.assertEqual('detach', intent['action'])
            self.assertEqual(scope, intent['scope'])
            self.assertEqual(BDM, intent['identity']['connection_ref'][
                'bdm_uuid'])
            self.assertEqual(lun_hotplug._hash(configs[scope].to_xml()),
                             intent['xml_sha256'])
        self.domain.attachDeviceFlags.assert_not_called()
        self.domain.detachDeviceFlags.assert_not_called()
        self.driver._get_volume_driver.assert_not_called()
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.detach_preflight,
                          topology, self.connection, bdm_uuid=UUID,
                          attachment_id=UUID, volume_id=VOLUME,
                          target_dev='sdb')

    def test_detach_preflight_rejects_absent_disk_and_missing_saved_wwid(self):
        topology, allocation, config = self.installed_disk()
        self.domain.XMLDesc.return_value = XML
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.detach_preflight,
                          topology, self.connection, bdm_uuid=BDM,
                          attachment_id=UUID, volume_id=VOLUME,
                          target_dev='sdb')
        allocation.pop('wwid')
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.detach_preflight,
                          topology, self.connection, bdm_uuid=BDM,
                          attachment_id=UUID, volume_id=VOLUME,
                          target_dev='sdb')

    def test_detach_topology_rejects_other_disk_backend_disagreement(self):
        topology, allocation, config = self.installed_disk()
        live = self.domain.XMLDesc.return_value
        root = etree.fromstring(live.encode())
        disk = root.find("devices/disk[@device='disk']")
        etree.SubElement(disk, 'source', file='/different-backend')
        config_xml = etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc.side_effect = lambda flags=0: (
            config_xml if flags == 2 else live)
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.detach_topology_intent,
                          topology, VOLUME)

    def test_detach_topology_observes_intentional_intermediate_scopes(self):
        topology, allocation, config = self.installed_disk()
        intent = self.adapter.detach_topology_intent(topology, VOLUME)
        present = self.domain.XMLDesc.return_value
        root = etree.fromstring(present.encode())
        root.find('devices').remove(root.find("devices/disk[@device='lun']"))
        absent = etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc.side_effect = lambda flags=0: (
            present if flags == 2 else absent)
        self.assertEqual({'state': 'MATCH'},
                         self.adapter.observe_detach_topology(
                             intent, {'live': True, 'config': False}))
        self.assertEqual({'state': 'MISMATCH'},
                         self.adapter.observe_detach_topology(
                             intent, {'live': True, 'config': True}))
        self.domain.XMLDesc.side_effect = RuntimeError('private read error')
        self.assertEqual({'state': 'UNKNOWN'},
                         self.adapter.observe_detach_topology(
                             intent, {'live': True, 'config': False}))
        self.domain.detachDeviceFlags.assert_not_called()
        self.driver._get_volume_driver.assert_not_called()

    def test_detach_topology_normalizes_runtime_alias_tap_and_address(self):
        topology, allocation, config = self.installed_disk()
        intent = self.adapter.detach_topology_intent(topology, VOLUME)
        root = etree.fromstring(self.domain.XMLDesc.return_value.encode())
        interface = root.find('devices/interface')
        etree.SubElement(interface, 'alias', name='net0')
        etree.SubElement(interface, 'target', dev='vnet923')
        address = interface.find('address')
        address.set('slot', str(int(address.get('slot'), 0)))
        self.domain.XMLDesc.return_value = etree.tostring(
            root, encoding='unicode')
        self.assertEqual({'state': 'MATCH'},
                         self.adapter.observe_detach_topology(
                             intent, {'live': False, 'config': False}))
        self.domain.detachDeviceFlags.assert_not_called()

    def test_detach_topology_rejects_untracked_unaddressed_frontend(self):
        topology, allocation, config = self.installed_disk()
        root = etree.fromstring(self.domain.XMLDesc.return_value.encode())
        etree.SubElement(root.find('devices'), 'hostdev', type='pci')
        self.domain.XMLDesc.return_value = etree.tostring(
            root, encoding='unicode')
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.adapter.detach_topology_intent,
                          topology, VOLUME)

    def test_connected_observation_needs_whole_device_and_allowlist(self):
        topology, allocation, meta = self.plan()
        expected = lun_hotplug.connection_identity(self.connection)
        with mock.patch.object(lun_hotplug.identity, 'observe_connection',
                               return_value={'state': 'CONNECTED'}) as scan:
            observed = self.adapter.observe_connected(
                self.connection, allocation, expected)
            self.assertEqual('CONNECTED', observed['state'])
            self.assertEqual(expected['paths'],
                             observed['identity']['authorized_paths'])
            self.inspect.side_effect = exception.LunHotplugUnsupported()
            self.assertEqual({'state': 'UNKNOWN'},
                             self.adapter.observe_connected(
                                 self.connection, allocation, expected))
            self.inspect.side_effect = None
            self.connection['data']['target_wwn'].append('5006016843e00fff')
            self.assertEqual({'state': 'MISMATCH'},
                             self.adapter.observe_connected(
                                 self.connection, allocation, expected))
            scan.assert_called_once_with(expected, WWID)
        self.driver._get_volume_driver.assert_not_called()

    def test_transport_privsep_failure_is_unknown_without_error_text(self):
        intent = self.adapter.connection_intent(
            'disconnect', BDM, UUID, self.connection,
            encrypted=False, multiattach=False)
        with mock.patch.object(lun_hotplug.identity, 'observe_connection',
                               side_effect=RuntimeError('secret transport')):
            self.assertEqual({'state': 'UNKNOWN'},
                             self.adapter.observe_connection(intent, WWID))
        self.driver._get_volume_driver.assert_not_called()

    def test_transport_observation_preserves_uncertainty_without_effect(self):
        intent = self.adapter.connection_intent(
            'disconnect', BDM, UUID, self.connection,
            encrypted=False, multiattach=False)
        with mock.patch.object(lun_hotplug.identity, 'observe_connection',
                               return_value={'state': 'UNKNOWN'}) as scan:
            self.assertEqual({'state': 'UNKNOWN'},
                             self.adapter.observe_connection(intent, WWID))
            scan.assert_called_once_with(intent['connection_identity'], WWID)
        self.driver._get_volume_driver.assert_not_called()

    def test_preflight_strict_uuid_running_persistent_and_canonical_meta(self):
        topology, allocation, meta = self.plan()
        self.assertEqual('pc-i440fx-8.2', meta.properties.hw_machine_type)
        self.assertEqual(
            'pc', self.instance.image_meta.properties.hw_machine_type)
        self.driver._host._check_machine_type.assert_called_once_with(
            self.driver._host.get_capabilities.return_value, 'pc-i440fx-8.2')
        self.assertEqual([mock.call(flags=0), mock.call(flags=2)],
                         self.domain.XMLDesc.call_args_list)
        self.driver._get_volume_driver.assert_not_called()
        for attr, value in [('UUIDString', 'wrong'), ('info', (3, 0, 0, 0, 0)),
                            ('isPersistent', 0)]:
            method = getattr(self.domain, attr)
            previous = method.return_value
            method.return_value = value
            self.assertRaises(exception.LunHotplugUnsupported, self.plan)
            method.return_value = previous

    def test_preflight_read_and_machine_errors_do_not_connect(self):
        for xml in ('<domain>', XML.replace('x86_64', 'aarch64'),
                    XML.replace('type="kvm"', 'type="qemu"')):
            self.domain.XMLDesc.return_value = xml
            self.assertRaises(exception.LunHotplugUnsupported, self.plan)
        self.domain.XMLDesc.side_effect = RuntimeError('secret xml error')
        self.assertRaises(RuntimeError, self.plan)
        self.driver._get_volume_driver.assert_not_called()

    def test_disk_is_raw_block_lun_saved_tuple_alias_no_serial(self):
        config, _ = self.disk()
        node = etree.fromstring(config.to_xml().encode())
        self.assertEqual('block', node.get('type'))
        self.assertEqual('lun', node.get('device'))
        self.assertEqual('raw', node.find('driver').get('type'))
        self.assertEqual('none', node.find('driver').get('cache'))
        self.assertEqual('ua-' + VOLUME, node.find('alias').get('name'))
        self.assertEqual('1', node.find('address').get('controller'))
        self.assertIsNone(node.find('serial'))
        self.assertIsNone(node.find('blockio'))
        self.inspect.assert_called_with(
            self.connection['data']['device_path'],
            {'protocol': 'fibre_channel',
             'paths': [{'target': WWPN, 'lun': 7}]}, None)

    def test_sealed_payload_safe_and_exact_mutations_single(self):
        config, identity = self.disk()
        for scope, flag in [('live', 1), ('config', 2)]:
            for action in ('attach', 'detach'):
                intent = self.adapter.device_intent(action, scope, config,
                                                    identity)
                self.assertNotIn('/dev/', str(intent))
                self.assertNotIn('<disk', str(intent))
                self.adapter.execute_device(intent, config)
                method = getattr(self.domain, action + 'DeviceFlags')
                method.assert_called_with(config.to_xml(), flags=flag)
        self.assertEqual(2, self.domain.attachDeviceFlags.call_count)
        self.assertEqual(2, self.domain.detachDeviceFlags.call_count)
        self.domain.destroy.assert_not_called()
        self.domain.reset.assert_not_called()

    def test_tampered_device_arguments_and_controller_detach_rejected(self):
        config, identity = self.disk()
        intent = self.adapter.device_intent('attach', 'live', config, identity)
        config.source_path = '/dev/other'
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.execute_device, intent, config)
        topology, _, _ = self.plan()
        controller = self.adapter.controller_config(topology['controllers'][0])
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.adapter.device_intent, 'detach', 'live',
                          controller)
        self.domain.attachDeviceFlags.assert_not_called()
        self.domain.detachDeviceFlags.assert_not_called()

    def test_native_error_propagates_once_without_disconnect_or_retry(self):
        config, identity = self.disk()
        intent = self.adapter.device_intent('detach', 'live', config, identity)
        self.domain.detachDeviceFlags.side_effect = RuntimeError('ambiguous')
        self.assertRaises(RuntimeError, self.adapter.execute_device,
                          intent, config)
        self.assertEqual(1, self.domain.detachDeviceFlags.call_count)
        self.driver._get_volume_driver.assert_not_called()

    def test_observation_absence_mismatch_match_and_unknown(self):
        config, identity = self.disk()
        intent = self.adapter.device_intent('attach', 'live', config, identity)
        self.assertEqual(
            'ABSENT', self.adapter.observe_device(intent)['state'])
        disk_xml = config.to_xml()
        live = XML.replace('</devices>', disk_xml + '</devices>')
        self.domain.XMLDesc.return_value = live
        self.assertEqual('MATCH', self.adapter.observe_device(intent)['state'])
        for wrong in [live.replace('device="lun"', 'device="disk"'),
                      live.replace('unit="0"', 'unit="2"'),
                      live.replace('ua-' + VOLUME, 'ua-other')]:
            self.domain.XMLDesc.return_value = wrong
            self.assertEqual('MISMATCH',
                             self.adapter.observe_device(intent)['state'])
        self.domain.XMLDesc.side_effect = RuntimeError('credentials')
        result = self.adapter.observe_device(intent)
        self.assertEqual({'state': 'UNKNOWN'}, result)

    def test_persistent_observation_really_uses_inactive_xml(self):
        config, identity = self.disk()
        live = XML.replace('</devices>', config.to_xml() + '</devices>')
        self.domain.XMLDesc.side_effect = (
            lambda flags: live if flags == 0 else XML)
        intent = self.adapter.device_intent(
            'attach', 'config', config, identity)
        self.assertEqual(
            'ABSENT', self.adapter.observe_device(intent)['state'])
        intent = self.adapter.device_intent('attach', 'live', config, identity)
        self.assertEqual('MATCH', self.adapter.observe_device(intent)['state'])

    def test_wait_only_reads_until_absent_and_never_reissues_detach(self):
        config, identity = self.disk()
        intent = self.adapter.device_intent('detach', 'live', config, identity)
        live = XML.replace('</devices>', config.to_xml() + '</devices>')
        self.domain.XMLDesc.side_effect = [live, XML]
        self.assertEqual({'state': 'ABSENT'}, self.adapter.wait_live_absent(
            intent, timeout=1, interval=0.001))
        self.domain.detachDeviceFlags.assert_not_called()
        self.domain.XMLDesc.side_effect = RuntimeError('gone')
        self.assertEqual({'state': 'UNKNOWN'}, self.adapter.wait_live_absent(
            intent, timeout=1))

    def test_connection_intent_verifies_bdm_then_one_call(self):
        original = copy.deepcopy(self.connection)
        for action in ('connect', 'disconnect'):
            intent = self.adapter.connection_intent(
                action, BDM, 'attachment-id', self.connection,
                encrypted=False, multiattach=False)
            self.assertNotIn('/dev/', str(intent))
            self.adapter.execute_connection(
                intent, self.connection, bdm_uuid=BDM,
                attachment_id='attachment-id')
            method = getattr(self.driver._get_volume_driver.return_value,
                             action + '_volume')
            self.assertEqual(1, method.call_count)
        self.assertEqual(original, self.connection)
        self.connection['data']['target_lun'] = 9
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.execute_connection,
                          intent, self.connection, bdm_uuid=BDM,
                          attachment_id='attachment-id')

    def test_rejects_protocol_encryption_multiattach_before_connection(self):
        for field, value in [('driver_volume_type', 'rbd'),
                             ('encrypted', True), ('multiattach', True)]:
            ci = dict(self.connection, **{field: value})
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.adapter.connection_intent, 'connect', BDM,
                              'attachment-id', ci, encrypted=False,
                              multiattach=False)
        self.driver._get_volume_driver.assert_not_called()

    def test_parallel_targets_pair_with_luns_without_cross_product(self):
        ci = {'driver_volume_type': 'iscsi', 'serial': VOLUME, 'data': {
            'target_iqns': ['iqn.example:a', 'iqn.example:b'],
            'target_luns': [7, 9], 'target_portals': ['a:3260', 'b:3260']}}
        self.assertEqual({'protocol': 'iscsi', 'paths': [
            {'target': 'iqn.example:a', 'lun': 7},
            {'target': 'iqn.example:b', 'lun': 9}]},
            lun_hotplug.connection_identity(ci))
        ci['data']['target_luns'] = [7]
        self.assertRaises(exception.LunHotplugUnsupported,
                          lun_hotplug.connection_identity, ci)

    def test_wrong_source_is_mismatch_but_unreadable_source_is_unknown(self):
        config, verified = self.disk()
        intent = self.adapter.device_intent('attach', 'live', config, verified)
        self.domain.XMLDesc.return_value = XML.replace(
            '</devices>', config.to_xml() + '</devices>')
        self.inspect.side_effect = exception.LunHotplugConflict()
        self.assertEqual(
            'MISMATCH', self.adapter.observe_device(intent)['state'])
        self.inspect.side_effect = exception.LunHotplugUnsupported()
        self.assertEqual(
            'UNKNOWN', self.adapter.observe_device(intent)['state'])

    def test_backend_cannot_change_saved_scsi_address(self):
        config, _ = self.disk()
        config.device_addr.controller = 8
        self.driver._get_volume_config.side_effect = None
        self.driver._get_volume_config.return_value = config
        self.assertRaises(exception.LunHotplugConflict, self.disk)

    def test_controller_observation_checks_model_index_alias_and_address(self):
        topology, _, _ = self.plan()
        config = self.adapter.controller_config(topology['controllers'][0])
        intent = self.adapter.device_intent('attach', 'config', config)
        self.adapter.execute_device(intent, config)
        self.domain.attachDeviceFlags.assert_called_once_with(config.to_xml(),
                                                              flags=2)
        xml = XML.replace('</devices>', config.to_xml() + '</devices>')
        self.domain.XMLDesc.return_value = xml
        self.assertEqual('MATCH', self.adapter.observe_device(intent)['state'])
        self.domain.XMLDesc.return_value = xml.replace(
            'model="virtio-scsi"', 'model="lsilogic"')
        self.assertEqual(
            'MISMATCH', self.adapter.observe_device(intent)['state'])

    def test_connect_error_never_disconnects_and_timeout_only_observes(self):
        intent = self.adapter.connection_intent(
            'connect', BDM, 'attachment-id', self.connection,
            encrypted=False, multiattach=False)
        backend = self.driver._get_volume_driver.return_value
        backend.connect_volume.side_effect = RuntimeError('ambiguous')
        self.assertRaises(RuntimeError, self.adapter.execute_connection,
                          intent, self.connection, bdm_uuid=BDM,
                          attachment_id='attachment-id')
        backend.disconnect_volume.assert_not_called()
        config, verified = self.disk()
        intent = self.adapter.device_intent('detach', 'live', config, verified)
        self.domain.XMLDesc.return_value = XML.replace(
            '</devices>', config.to_xml() + '</devices>')
        self.assertEqual('MATCH', self.adapter.wait_live_absent(
            intent, timeout=0)['state'])
        self.domain.detachDeviceFlags.assert_not_called()

    def test_device_guard_hook_runs_after_physical_read_before_mutation(self):
        config, identity = self.disk()
        intent = self.adapter.device_intent('attach', 'live', config, identity)
        order = []

        def inspect(*args, **kwargs):
            order.append('inspect')
            return self.identity

        def reject():
            order.append('guard')
            raise exception.LunHotplugConflict()
        self.inspect.side_effect = inspect
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.execute_device, intent, config,
                          before_send=reject)
        self.assertEqual(['inspect', 'guard'], order)
        self.domain.attachDeviceFlags.assert_not_called()
        order.clear()
        self.domain.attachDeviceFlags.side_effect = (
            lambda *a, **k: order.append('effect'))
        self.adapter.execute_device(
            intent, config, before_send=lambda: order.append('guard'))
        self.assertEqual(['inspect', 'guard', 'effect'], order)

    def test_connection_guard_after_driver_read_before_mutation(self):
        intent = self.adapter.connection_intent(
            'connect', BDM, 'attachment-id', self.connection,
            encrypted=False, multiattach=False)
        backend = self.driver._get_volume_driver.return_value
        order = []

        def lookup(*args, **kwargs):
            order.append('lookup')
            return backend

        def reject():
            order.append('guard')
            raise exception.LunHotplugConflict()
        self.driver._get_volume_driver.side_effect = lookup
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.execute_connection, intent,
                          self.connection, bdm_uuid=BDM,
                          attachment_id='attachment-id', before_send=reject)
        self.assertEqual(['lookup', 'guard'], order)
        backend.connect_volume.assert_not_called()
        order.clear()
        backend.connect_volume.side_effect = (
            lambda *a, **k: order.append('effect'))
        self.adapter.execute_connection(
            intent, self.connection, bdm_uuid=BDM,
            attachment_id='attachment-id',
            before_send=lambda: order.append('guard'))
        self.assertEqual(['lookup', 'guard', 'effect'], order)

    def test_connection_execution_verifies_actual_bdm_references(self):
        intent = self.adapter.connection_intent(
            'connect', BDM, 'attachment-id', self.connection,
            encrypted=False, multiattach=False)
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.execute_connection,
                          intent, self.connection, bdm_uuid='wrong',
                          attachment_id='attachment-id')
        self.driver._get_volume_driver.assert_not_called()

    def test_declared_connection_wwid_cannot_disagree_with_saved_wwid(self):
        self.connection['data']['multipath_id'] = '3' + 'a' * 32
        topology, allocation, meta = self.plan()
        self.assertRaises(exception.LunHotplugConflict,
                          self.adapter.disk_config, self.connection,
                          allocation, 'sdb', meta, saved_wwid=WWID)

    def test_connection_lun_uses_same_addressing_as_os_brick(self):
        self.connection['data'].update(target_lun=256, addressing_mode='SAM2')
        expected = lun_hotplug.connection_identity(self.connection)
        self.assertEqual(16640, expected['paths'][0]['lun'])
        self.connection['data'].update(
            target_lun=7, addressing_mode='SAM3-flat')
        expected = lun_hotplug.connection_identity(self.connection)
        self.assertEqual(16391, expected['paths'][0]['lun'])
        self.connection['data']['addressing_mode'] = 'guess'
        self.assertRaises(exception.LunHotplugUnsupported,
                          lun_hotplug.connection_identity, self.connection)

    def test_fc_plural_wwns_follow_os_brick_target_lun_pairing(self):
        self.connection['data'] = {
            'target_wwns': [WWPN, '5006016843e00def'],
            'target_luns': [7, 9]}
        expected = lun_hotplug.connection_identity(self.connection)
        self.assertEqual([{'target': WWPN, 'lun': 7},
                          {'target': '5006016843e00def', 'lun': 9}],
                         expected['paths'])
        self.connection['data']['target_luns'] = [7]
        expected = lun_hotplug.connection_identity(self.connection)
        self.assertEqual([7, 7], [p['lun'] for p in expected['paths']])

    def test_execute_uses_single_immutable_xml_snapshot(self):
        config, verified = self.disk()
        intent = self.adapter.device_intent('attach', 'live', config, verified)
        xml = config.to_xml()
        other = xml.replace('/dev/mapper/private-path', '/dev/changed')
        with mock.patch.object(
                config, 'to_xml', side_effect=[xml, other]) as fmt:
            self.adapter.execute_device(intent, config)
            self.domain.attachDeviceFlags.assert_called_once_with(xml, flags=1)
            self.assertEqual(1, fmt.call_count)

    def test_device_intent_survives_durable_json_roundtrip(self):
        from oslo_serialization import jsonutils

        config, verified = self.disk()
        intent = self.adapter.device_intent('attach', 'live', config, verified)
        saved = jsonutils.loads(jsonutils.dumps(intent))
        self.assertEqual(intent, saved)
        self.adapter.execute_device(saved, config)
        self.domain.XMLDesc.return_value = XML.replace(
            '</devices>', config.to_xml() + '</devices>')
        self.assertEqual('MATCH', self.adapter.observe_device(saved)['state'])

    def late_path(self):
        """Model changing path observations behind the privsep boundary."""
        self.connection['data']['target_wwn'].append('5006016843e00def')
        current = copy.deepcopy(self.identity)

        def inspect(path, expected, saved_wwid):
            if any(p not in expected['paths'] for p in current['paths']):
                raise exception.LunHotplugConflict()
            if saved_wwid is not None and current['wwid'] != saved_wwid:
                raise exception.LunHotplugConflict()
            return copy.deepcopy(current)
        self.inspect.side_effect = inspect
        config, verified = self.disk()
        intent = self.adapter.device_intent('attach', 'live', config, verified)
        return config, intent, current

    def test_authorized_path_before_execution_uses_sealed_allowlist(self):
        config, intent, current = self.late_path()
        saved = copy.deepcopy(intent)
        current['paths'].append({'target': '5006016843e00def', 'lun': 7})
        self.adapter.execute_device(intent, config)
        self.domain.attachDeviceFlags.assert_called_once_with(config.to_xml(),
                                                              flags=1)
        self.assertEqual(saved, intent)

    def test_authorized_path_recovery_after_attach_remains_matching(self):
        config, intent, current = self.late_path()
        self.adapter.execute_device(intent, config)
        self.domain.XMLDesc.return_value = XML.replace(
            '</devices>', config.to_xml() + '</devices>')
        saved = copy.deepcopy(intent)
        current['paths'].append({'target': '5006016843e00def', 'lun': 7})
        self.assertEqual('MATCH', self.adapter.observe_device(intent)['state'])
        self.assertEqual(saved, intent)
        self.assertEqual(1, self.domain.attachDeviceFlags.call_count)

    def test_path_authorization_is_anchored_to_original_bdm_connection(self):
        _, intent, _ = self.late_path()
        verified = intent['identity']
        self.assertEqual([{'target': WWPN, 'lun': 7}], verified['paths'])
        self.assertEqual([{'target': WWPN, 'lun': 7},
                          {'target': '5006016843e00def', 'lun': 7}],
                         verified['authorized_paths'])
        self.assertEqual({'bdm_uuid': BDM, 'volume_id': VOLUME,
                          'connection_sha256': lun_hotplug._hash(
                              self.connection)}, verified['connection_ref'])
        self.connection['data']['target_wwn'].append('5006016843e00eee')
        self.assertEqual(2, len(verified['authorized_paths']))
        self.assertNotIn('/dev/', str(verified))

    def test_new_target_lun_or_wwid_never_broadens_sealed_authorization(self):
        config, intent, current = self.late_path()
        saved = copy.deepcopy(intent)
        self.domain.XMLDesc.return_value = XML.replace(
            '</devices>', config.to_xml() + '</devices>')
        for path, wwid in [({'target': '5006016843e00eee', 'lun': 7}, WWID),
                           ({'target': '5006016843e00def', 'lun': 8}, WWID),
                           ({'target': '5006016843e00def', 'lun': 7},
                            '3' + 'a' * 32)]:
            current['paths'] = [path]
            current['wwid'] = wwid
            self.assertRaises(exception.LunHotplugConflict,
                              self.adapter.execute_device, intent, config)
            self.assertEqual('MISMATCH',
                             self.adapter.observe_device(intent)['state'])
            self.assertEqual(saved, intent)
        self.domain.attachDeviceFlags.assert_not_called()
