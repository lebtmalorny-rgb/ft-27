# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Actual API/RPC/manager/libvirt local-power chain, fake native peers only."""
import copy
from unittest import mock

from lxml import etree
from oslo_utils import timeutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import objects
from nova.compute import api
from nova.compute import manager
from nova.compute import rpcapi
from nova.db.main import api as db
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
from nova.tests.unit.virt.libvirt import test_driver
from nova.virt.libvirt import guest as libvirt_guest
from nova.virt.libvirt import lun_firmware


_TOPOLOGY_READER = objects.InstanceLunTopology.get_by_instance_uuid.__func__


class LocalStartTest(test_driver.LibvirtConnTestCase):
    USES_DB = True

    def pending_shared_secret_fixture(self, original):
        from nova.tests.unit.db.main.test_volume_secret import SecretDispatchTest

        def fixture(*args, **kwargs):
            result = original(*args, **kwargs)
            SecretDispatchTest.pending_peer(self, uuids.guest_volume)
            return result
        return fixture

    def test_actual_startup_connect_refuses_other_pending_secret(self):
        with mock.patch.object(self, '_guest_plan_fixture', side_effect=
                self.pending_shared_secret_fixture(self._guest_plan_fixture)):
            self.assertRaises(exception.DeviceMutationConflict,
                self._guest_plan_actual_chain, 'initialize', conductor=True,
                serial_enabled=False)

    def test_actual_managed_local_start_refuses_other_pending_secret(self):
        with mock.patch.object(self, '_guest_plan_fixture', side_effect=
                self.pending_shared_secret_fixture(self._guest_plan_fixture)):
            self.assertRaises(exception.DeviceMutationConflict,
                self._actual_start, conductor=True)

    def local_share_mapping(self, driver, instance):
        return objects.ShareMapping(self.context, uuid=uuids.mapping,
            instance_uuid=instance.uuid, share_id=uuids.share, status='inactive',
            tag='data', export_location='server:/share', share_proto='NFS')

    def retained_ceph_mapping(self, driver, instance):
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import ceph_witness, ceph_source
        from nova.virt.libvirt import share_mount
        mapping = objects.ShareMapping(self.context, uuid=uuids.mapping,
            instance_uuid=instance.uuid, share_id=uuids.share, status='inactive',
            tag='data', export_location='192.0.2.1:/export', share_proto='CEPHFS')
        base = share_mount.prepare(driver, instance, mapping, 'mount')
        witness = ceph_witness()
        witness['witness']['mount']['mountpoint'] = base['mountpoint']
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path: copy.deepcopy(witness))
        self.stub_out('nova.privsep.ceph_mount_observation.epoch', lambda:
            dict(boot_id=witness['witness']['boot_id'], namespace=witness['witness']['namespace']))
        self.stub_out('nova.virt.libvirt.ceph_resolver.resolve', lambda export: ceph_source())
        self.stub_out('nova.share.ceph_access.read', lambda *args, **kw: self.fail('unused Ceph access'))
        self.stub_out('nova.objects.share_mapping.ShareMapping.enhance_with_ceph_credentials',
                      lambda *args, **kw: self.fail('unused Ceph credentials'))
        return mapping

    def test_actual_managed_start_hard_retains_ceph_v2_without_credentials(self):
        with mock.patch.object(self, 'local_share_mapping', side_effect=self.retained_ceph_mapping):
            self._actual_start(hard=True, shares=True, conductor=True)
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertEqual(1, len(refs['current']))
        intent, output = refs['current'][0]
        self.assertEqual(2, intent['version'])
        self.assertEqual('retained', intent['ceph']['mode'])
        self.assertEqual(intent['ceph']['mount'], output['ceph_mount'])

    def needed_ceph_mapping(self, driver, instance):
        import base64
        import struct
        from nova.compute import device_mutation_contract as common
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededContractTest, CephNeededResultTest
        self.flags(ceph_mount_point_base='/nova', ceph_mount_options=[], group='libvirt')
        mapping = self.retained_ceph_mapping(driver, instance)
        template = CephNeededContractTest().plan()
        recipe = template['ceph']['directory']
        observed, mounted = copy.deepcopy(recipe), []
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path:
            copy.deepcopy(mounted[-1]) if mounted else None)
        self.stub_out('nova.privsep.ceph_mount.candidate', lambda configured: copy.deepcopy(template['ceph']['native']))
        self.stub_out('nova.virt.libvirt.ceph_directory.capture', lambda *args: copy.deepcopy(observed))
        self.stub_out('nova.virt.libvirt.ceph_directory.parent', lambda *args: copy.deepcopy(template['ceph']['parent']))
        key = base64.b64encode(struct.pack('<HIIH', 1, 0, 0, 16) + b'x' * 16).decode()
        self.stub_out('nova.share.ceph_access.read', lambda *args, **kw: (template['ceph']['access'], key))
        def create(intent, check_native):
            check_native()
            output = dict(recipe_sha256=common.digest(recipe), index=0, context=recipe['context'],
                node=dict(path=recipe['path'], identity=dict(recipe['existing'][-1]['identity'], ino=90)))
            observed['existing'].append(copy.deepcopy(output['node']))
            observed['missing'] = []
            self.ceph_calls.append('directory')
            return output
        def mount_owned(intent, operation_id, grant_id, private_key):
            self.assertEqual(key, private_key)
            self.assertNotIn(key, repr(intent))
            mounted.append(CephNeededResultTest.mounted(self, intent))
            self.ceph_calls.append('mount')
            return copy.deepcopy(mounted[-1])
        self.ceph_calls = []
        self.stub_out('nova.virt.libvirt.ceph_directory.create', create)
        self.stub_out('nova.privsep.ceph_mount.mount_owned', mount_owned)
        return mapping

    def test_actual_managed_start_creates_ceph_directory_and_mount_then_hard_retains(self):
        with mock.patch.object(self, 'local_share_mapping', side_effect=self.needed_ceph_mapping):
            self._actual_start(hard=True, shares=True, conductor=True)
        self.assertEqual(['directory', 'mount'], self.ceph_calls)
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertEqual(1, len(refs['current']))
        self.assertEqual('retained', refs['current'][0][0]['ceph']['mode'])

    def test_managed_needed_directory_unknown_keeps_reservation_without_mount(self):
        from nova.db.main import models, device_mutation as journal
        from nova.virt.libvirt.volume import mount
        calls = []
        def fixture(driver, instance):
            mapping = self.needed_ceph_mapping(driver, instance)
            def unknown(*args):
                calls.append('directory')
                raise TimeoutError('directory result unknown')
            self.stub_out('nova.virt.libvirt.ceph_directory.create', unknown)
            return mapping
        with mock.patch.object(self, 'local_share_mapping', side_effect=fixture):
            self.assertRaises(TimeoutError, self._actual_start, shares=True, conductor=True)
        self.assertEqual(['directory'], calls)
        self.assertEqual([], self.ceph_calls)
        with db.get_context_manager(self.context).reader.using(self.context):
            row = self.context.session.query(models.InstanceDeviceMutation).filter_by(
                kind='lifecycle_start').one()
            record = journal._dict(row)
        phase = 'share_directory:' + uuids.mapping + ':0'
        self.assertEqual('UNKNOWN', record['phases'][phase]['state'])
        self.assertNotIn('mount:' + uuids.mapping, record['phases'])
        singleton = mount.get_manager()
        self.assertEqual([record['phases'][phase]['grant']],
                         [value['grant'] for value in singleton.directory_pending])
        reserved = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual('UNKNOWN', next(value['state'] for value in reserved['reservations'] if value['phase'] == phase))

    def configure_managed_share(self, driver, instance, topology):
        import json
        from types import SimpleNamespace
        from nova.db.main import models
        from nova.virt.libvirt import config
        from nova.virt.libvirt import lun_topology
        from nova.virt.libvirt import share_mount
        from nova.virt.libvirt.volume import mount
        mapping = self.local_share_mapping(driver, instance)
        mapping.create()
        intent = share_mount.prepare(driver, instance, mapping, 'mount')
        conf = config.LibvirtConfigGuest()
        driver._guest_add_virtiofs_for_share(conf, instance, [mapping])
        device = conf.devices[0]
        device.device_addr = config.LibvirtConfigGuestDeviceAddressPCI()
        device.device_addr.domain, device.device_addr.bus = 0, 0
        device.device_addr.slot, device.device_addr.function = 29, 0
        from nova.compute import storage_contract
        bindings = [storage_contract.bdm_binding(b) for b in
            objects.BlockDeviceMappingList.get_by_instance_uuid(
                self.context, instance.uuid)]
        root = etree.fromstring(lun_topology.saved_frontend(topology,
            bindings))
        native_device = device.format_dom()
        native_device.set('accessmode', 'passthrough')
        native_device.append(device.device_addr.format_dom())
        root.find('devices').append(native_device)
        topology['preserved_devices'].append(lun_topology._snapshot(
            etree.tostring(root))[1]['filesystem:data'])
        with db.get_context_manager(self.context).writer.using(
            self.context):
            self.context.session.query(
                models.InstanceLunTopology).filter_by(
                instance_uuid=instance.uuid).update(dict(
                    preserved_devices=json.dumps(topology[
                        'preserved_devices'])))
        table = [share_mount.expected_mount(intent) if mapping.share_proto == 'CEPHFS' else None]
        host_manager = mount._HostMountStateManager()
        host_manager.bind_reservations(self.context, instance.host)
        host_manager.host_up(SimpleNamespace(list_guests=lambda **kw: []))
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__',
            host_manager)
        if mapping.share_proto == 'CEPHFS':
            from nova.privsep import ceph_mount_observation
            self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path:
                share_mount.expected_mount(intent) if ceph_mount_observation.capture(path) else None)
        else:
            self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path: table[0])
        self.stub_out(
            'nova.virt.libvirt.volume.mount.fileutils.ensure_tree',
                      lambda path: None)
        self.stub_out('nova.privsep.fs.mount',
            lambda *a: table.__setitem__(
            0, share_mount.expected_mount(intent)))
        return mapping, host_manager

    def startup_share_fixture(self, driver, instance, topology):
        bind_test_cell(self, instance.uuid)
        mapping, manager = self.configure_managed_share(driver, instance, topology)
        return [mapping]

    def test_actual_startup_retained_ceph_seals_plan_before_effects(self):
        with mock.patch.object(self, 'local_share_mapping', side_effect=self.retained_ceph_mapping):
            session = self._guest_plan_actual_chain('initialize', conductor=True,
                serial_enabled=False, share_fixture=self.startup_share_fixture)
        self.assertEqual('retained', session.record['action_receipts']['share_plan'][0]['ceph']['mode'])
        self.assertEqual('CONFIRMED', session.record['phases']['mount:' + uuids.mapping]['state'])

    def test_actual_existing_managed_resume_retains_ceph_without_prepared_guest(self):
        from nova.compute import lun_startup
        from nova.virt import driver as virt_driver
        self.flags(resume_guests_state_on_host_boot=True)
        with mock.patch.object(self, 'local_share_mapping', side_effect=self.retained_ceph_mapping):
            driver, current, topology, effects, deliveries = self._actual_start(
                conductor=True, shares=True)
        compute = object.__new__(manager.ComputeManager)
        compute.host, compute.driver = current.host, driver
        compute._get_share_info = lambda *args: objects.ShareMappingList.get_by_instance_uuid(
            self.context, current.uuid)
        compute._get_instance_block_device_info = lambda *args: virt_driver.get_block_device_info(
            current, objects.BlockDeviceMappingList.get_by_instance_uuid(self.context, current.uuid))
        finished, original = [], lun_startup.Session.finish
        def finish(session, *args):
            result = original(session, *args)
            self.assertIsNone(getattr(session, 'prepared_guest', None))
            finished.append(copy.deepcopy(session.record))
            return result
        effects.clear()
        with mock.patch.object(lun_startup.Session, 'finish', finish), \
                mock.patch.object(driver, '_prepare_guest_config',
                    side_effect=AssertionError('existing guest must not be assembled')), \
                mock.patch.object(objects.ShareMapping, 'enhance_with_ceph_credentials',
                    side_effect=AssertionError('unused Manila read')):
            self.assertTrue(lun_startup.resume(compute, self.context, current, []))
        self.assertEqual([], effects)
        self.assertEqual(1, len(finished))
        self.assertIsNotNone(finished[0]['request']['topology'])
        self.assertEqual('retained', finished[0]['action_receipts']['share_plan'][0]['ceph']['mode'])
        self.assertEqual('CONFIRMED', finished[0]['phases']['resume']['state'])

    def test_actual_resume_needed_ceph_uses_published_directory_and_private_mount(self):
        with mock.patch.object(self, 'local_share_mapping', side_effect=self.needed_ceph_mapping):
            session = self._guest_plan_actual_chain('resume', conductor=True,
                serial_enabled=False, share_fixture=self.startup_share_fixture)
        self.assertEqual('needed', session.record['action_receipts']['share_plan'][0]['ceph']['mode'])
        self.assertEqual(['directory', 'mount'], self.ceph_calls)
        self.assertEqual('CONFIRMED', session.record['phases']['share_directory:' + uuids.mapping + ':0']['state'])

    def test_startup_share_publication_lost_reply_retains_not_sent_before_effects(self):
        from nova.compute import lun_startup
        original = lun_startup.Session.action
        saved = []
        def lost(session, name, *args):
            result = original(session, name, *args)
            if name == 'prepare_shares':
                saved.append(copy.deepcopy(session.record))
                raise TimeoutError('share publication committed reply lost')
            return result
        with mock.patch.object(self, 'local_share_mapping', side_effect=self.needed_ceph_mapping), \
                mock.patch.object(lun_startup.Session, 'action', lost):
            self.assertRaises(TimeoutError, self._guest_plan_actual_chain, 'initialize',
                conductor=True, serial_enabled=False, share_fixture=self.startup_share_fixture)
        self.assertEqual(1, len(saved))
        self.assertEqual({}, saved[0]['phases'])
        self.assertEqual([], self.ceph_calls)
        restored = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual(['NOT_SENT', 'NOT_SENT'], [value['state'] for value in restored['reservations']])
        self.assertTrue(all(value['operation_id'] == saved[0]['id'] for value in restored['reservations']))

    def test_resume_needed_mount_unknown_retains_exact_reservation_without_resume(self):
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        original = lun_startup.Session.action
        saved, calls = [], []
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'unknown':
                saved.append(copy.deepcopy(session.record))
            return result
        def fixture(driver, instance):
            mapping = self.needed_ceph_mapping(driver, instance)
            def unknown(*args):
                calls.append('mount')
                error = self.assertRaises(AssertionError,
                    objects.InstanceDeviceMutation.startup_mount_reservations,
                    self.context, 'compute1', None)
                self.assertIn('conductor call inside native helper', str(error))
                raise TimeoutError('key-bearing-private-canary')
            self.stub_out('nova.privsep.ceph_mount.mount_owned', unknown)
            return mapping
        with mock.patch.object(self, 'local_share_mapping', side_effect=fixture), \
                mock.patch.object(lun_startup.Session, 'action', action):
            error = self.assertRaises(exception.DeviceMutationConflict, self._guest_plan_actual_chain,
                'resume', conductor=True, serial_enabled=False, share_fixture=self.startup_share_fixture)
        self.assertNotIn('key-bearing-private-canary', str(error))
        self.assertEqual(['mount'], calls)
        self.assertEqual(['directory'], self.ceph_calls)
        self.assertEqual(1, len(saved))
        phase = 'mount:' + uuids.mapping
        self.assertEqual('UNKNOWN', saved[0]['phases'][phase]['state'])
        self.assertNotIn('resume', saved[0]['phases'])
        restored = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual(['UNKNOWN'], [value['state'] for value in restored['reservations']])
        singleton = mount.get_manager()
        singleton.host_down()
        lun_startup.restore_mounts(self.context, 'compute1', singleton, mock.Mock(list_guests=lambda **kw: []))
        path = saved[0]['phases'][phase]['intent']['arguments']['mountpoint']
        self.assertEqual([saved[0]['phases'][phase]['grant']],
            [value['grant'] for value in singleton.pending_mounts[path]])
        self.assertRaises(exception.DeviceMutationConflict, singleton.state._require_settled, path)

    def _actual_start(self, uefi=False, hard=False, saved=False,
        ordinary=False,
                      policy=None, conductor=False, flagoff=False,
                          fault=None, newpath=False, schema1=False,
                              serial_enabled=False, encryption=None,
                                  shares=False, cpus=False,
                                      detach_history=False,
                                          replace_after=None, paused=False,
                                              existing_stopped=False,
                                                  nic=False):
        self.test_instance['node'] = 'node1'
        driver, instance, topology = self._guest_plan_fixture(serial_enabled)
        self._guest_plan_add_lun(driver, instance, topology)
        bind_test_cell(self, instance.uuid)
        network = []
        if nic:
            import json
            from nova.network import model as network_model
            from nova.db.main import models
            from nova.virt.libvirt import config
            from nova.virt.libvirt import lun_topology
            from nova.compute import storage_contract
            vif = network_model.VIF(id=uuids.start_vif,
                address='52:54:00:00:01:02', type='bridge', vnic_type='normal',
                details={}, profile={}, network=network_model.Network(
                    id=uuids.start_network, bridge='br-test', subnets=[]))
            network = network_model.NetworkInfo([vif])
            db.virtual_interface_create(self.context, dict(uuid=vif['id'],
                instance_uuid=instance.uuid, address=vif['address'],
                    network_id=1))
            db.instance_info_cache_update(self.context, instance.uuid,
                                          dict(network_info=network.json()))
            device = driver.vif_driver.get_config(instance, vif,
                instance.image_meta, instance.flavor, 'kvm')
            device.device_addr = config.LibvirtConfigGuestDeviceAddressPCI()
            device.device_addr.domain, device.device_addr.bus = 0, 0
            device.device_addr.slot, device.device_addr.function = 28, 0
            bindings = [storage_contract.bdm_binding(b) for b in
                objects.BlockDeviceMappingList.get_by_instance_uuid(
                    self.context, instance.uuid)]
            root = etree.fromstring(lun_topology.saved_frontend(topology,
                bindings))
            native_device = device.format_dom()
            native_device.append(device.device_addr.format_dom())
            root.find('devices').append(native_device)
            topology['preserved_devices'].append(lun_topology._snapshot(
                etree.tostring(root))[1]['interface:' + vif['address']])
            with db.get_context_manager(self.context).writer.using(
                self.context):
                self.context.session.query(
                    models.InstanceLunTopology).filter_by(
                    instance_uuid=instance.uuid).update(dict(
                        preserved_devices=json.dumps(topology[
                            'preserved_devices'])))
        if shares:
            mapping, host_manager = self.configure_managed_share(driver, instance, topology)
        if cpus:
            self.flags(cpu_power_management=True,
                       cpu_power_management_strategy='cpu_state',
                           group='libvirt')
            self.flags(cpu_dedicated_set='1', group='compute')
            numa = objects.InstanceNUMATopology(self.context,
                instance_uuid=instance.uuid, cells=[objects.InstanceNUMACell(
                    id=0, cpuset=set(), pcpuset={0}, memory=512,
                    cpu_pinning_raw={'0': '1'}, cpuset_reserved=set())])
            numa.create()
            from nova.tests import fixtures
            self.useFixture(fixtures.PrivsepFixture())
            self.stub_out('nova.virt.libvirt.cpu.core.exists',
                lambda path: True)
            cpu_state = ['1']
            self.stub_out('nova.filesystem.write_sys', lambda path, data:
                          cpu_state.__setitem__(0, data))
            self.stub_out('nova.filesystem.read_sys',
                lambda path: cpu_state[0])
        if ordinary:
            import json
            from nova.db.main import models
            from nova.virt.libvirt import config
            from nova.virt.libvirt import lun_topology
            from nova.tests.unit.virt.libvirt import test_lun_hotplug as native
            target = 'sdc' if ordinary == 'cdrom' else 'vdb'
            bus = 'scsi' if ordinary == 'cdrom' else 'virtio'
            kind = 'cdrom' if ordinary == 'cdrom' else 'disk'
            ci = dict(driver_volume_type='fibre_channel',
                serial=uuids.ordinary,
                data=dict(target_wwn=[native.WWPN], target_lun=9,
                          device_path='/dev/old-ordinary'))
            if kind == 'cdrom':
                ci['data']['access_mode'] = 'ro'
            if encryption:
                ci['data']['encrypted'] = True
                if encryption == 'luks':
                    driver._host.create_secret('volume', uuids.ordinary,
                        password='synthetic-existing-key',
                            uuid=uuids.crypto_secret)
            db.block_device_mapping_create(self.context, dict(
                uuid=uuids.ordinary_bdm, instance_uuid=instance.uuid,
                volume_id=uuids.ordinary,
                    attachment_id=uuids.ordinary_attachment,
                device_name='/dev/' + target, device_type=kind, disk_bus=bus,
                source_type='volume', destination_type='volume', boot_index=-1,
                connection_info=json.dumps(ci)), legacy=False)
            conf = driver._get_volume_config(instance, ci,
                dict(bus=bus, type=kind, dev=target))
            conf.device_addr = config.LibvirtConfigGuestDeviceAddressPCI()
            conf.device_addr.domain, conf.device_addr.bus = 0, 0
            conf.device_addr.slot, conf.device_addr.function = 30, 0
            if kind == 'cdrom':
                conf.device_addr = (
                    config.LibvirtConfigGuestDeviceAddressDrive())
                conf.device_addr.controller = topology['controllers'][0][
                    'index']
                conf.device_addr.bus, conf.device_addr.target = 0, 0
                conf.device_addr.unit = 4
            from nova.compute import storage_contract
            bindings = [storage_contract.bdm_binding(b) for b in
                objects.BlockDeviceMappingList.get_by_instance_uuid(
                    self.context, instance.uuid)]
            root = etree.fromstring(lun_topology.saved_frontend(
                topology, bindings))
            root.find('devices').append(conf.format_dom())
            descriptor = lun_topology._snapshot(etree.tostring(root))[1][
                'disk:' + target]
            descriptor['local_disk_slot'] = None
            topology['preserved_devices'].append(descriptor)
            with db.get_context_manager(self.context).writer.using(
                self.context):
                self.context.session.query(
                    models.InstanceLunTopology).filter_by(
                    instance_uuid=instance.uuid).update(dict(
                        preserved_devices=json.dumps(topology[
                            'preserved_devices'])))
            connector = driver.get_lun_connector(instance)
            from nova.volume import cinder
            original_api = cinder.API
            original_attachment = original_api().attachment_get

            def attachment(context, attachment_id):
                if attachment_id != uuids.ordinary_attachment:
                    return original_attachment(context, attachment_id)
                return dict(id=attachment_id, volume_id=uuids.ordinary,
                    instance=instance.uuid, status='attached',
                    connection_info=dict(ci, connector=connector))
            self.stub_out('nova.volume.cinder.API', lambda: mock.Mock(
                attachment_get=attachment))
            self.stub_out('nova.virt.libvirt.storage_adapters.fc_connector',
                lambda *a, **kw: mock.Mock(connect_volume=lambda data: {
                    'path': '/dev/test-lun' if data['target_lun'] == 7
                    else '/dev/test-ordinary'}))
        if encryption:
            from types import SimpleNamespace
            driver._volume_api.get_volume_encryption_metadata = (
                lambda *args: dict(
                provider=encryption, control_location='front-end',
                encryption_key_id=uuids.key))
            proof = dict(version=1, kind='absent',
                         device_id=dict(dev=1, ino=2, rdev=3))
            self.stub_out('nova.privsep.libvirt.inspect_encryption_mapping',
                          lambda *a: proof)
            self.stub_out('nova.privsep.libvirt.probe_luks_header_regions',
                lambda *a: dict(version=1, device_id=proof['device_id'],
                               result='header_present', read_offsets=[0]))
            key = SimpleNamespace(get_encoded=lambda: b'synthetic-key',
                                  managed_type=lambda: 'symmetric')
            self.stub_out('nova.virt.libvirt.driver.key_manager.API',
                          lambda *a: SimpleNamespace(get=lambda *a: key))
            self.stub_out(
                'nova.virt.libvirt.storage_adapters.rootwrap.execute',
                          lambda *a, **kw: ('', ''))
        if uefi:
            import json
            from nova.db.main import models
            from nova.tests.unit.virt.libvirt import test_lun_firmware_observer
            ObserverTest = test_lun_firmware_observer.ObserverTest
            inputs, unused = ObserverTest.fixture(self, False)
            topology['machine']['boot']['os'].update(copy.deepcopy(
                inputs['topology']['machine']['boot']['os']))
            with db.get_context_manager(self.context).writer.using(
                self.context):
                self.context.session.query(
                    models.InstanceLunTopology).filter_by(
                    instance_uuid=instance.uuid).update(
                        {'machine': json.dumps(topology['machine'])})
            self.flags(lun_firmware_observer_enabled=True, group='libvirt')
        db.instance_update(self.context, instance.uuid,
            dict(vm_state='stopped', power_state=4,
                 launched_at=timeutils.utcnow()))
        instance = objects.Instance.get_by_uuid(self.context, instance.uuid,
            expected_attrs=['system_metadata', 'flavor', 'vcpu_model'])
        self.stub_out('nova.objects.InstanceLunTopology.get_by_instance_uuid',
                      _TOPOLOGY_READER)
        if policy is not None:
            from types import SimpleNamespace
            from nova.compute import pvs_mutation
            control = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
                require_pvs_contract=lambda context, host, version: version))
            order = [] if policy == 'clear' else [dict(device_type='disk',
                device_id=uuids.ordinary_bdm if policy == 'ordinary'
                else 'root')]
            pvs_mutation.replace_boot(control, self.context, instance, order)
        if flagoff:
            self.flags(enable_lun_hotplug=False, device_mutation_enabled=False,
                       group='compute')
        if conductor:
            from nova.conductor import rpcapi as conductor_rpc
            from nova.compute import lun_local_power
            from nova.compute import lun_startup
            from nova.tests.unit.compute.test_lun_hotplug_conductor import (
                ConductorWire)
            wire = ConductorWire(self)
            owned_instances = []
            original_instance = lun_local_power.LocalPowerSession.instance

            def owned(session):
                current = original_instance(session)
                owned_instances.append(current)
                return current
            self.stub_out(
                'nova.compute.lun_local_power.LocalPowerSession.instance',
                          owned)
            original_startup_instance = lun_startup.Session.instance
            def startup_owned(session):
                current = original_startup_instance(session)
                owned_instances.append(current)
                return current
            self.stub_out('nova.compute.lun_startup.Session.instance', startup_owned)

            def outside_native(method, request):
                from eventlet import patcher
                for current in owned_instances:
                    scope = getattr(current, '_startup_invocation', None)
                    self.assertTrue(scope is None or (scope._workers == 0 and
                        scope._owner_thread == patcher.original('_thread').get_ident()),
                        'conductor inside unsettled native closure')
                return request
            wire.before = outside_native
            with mock.patch('nova.rpc.get_client', return_value=wire):
                indirection = conductor_rpc.ConductorAPI()
            self.stub_out('nova.objects.base.NovaObject.indirection_api',
                indirection)
            self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        armed = [False]
        effects = []
        expected_lun_path = ['/dev/test-lun']
        domains = []
        firmware_state = None

        self_context = self.context

        class Domain:
            def __init__(self, xml):
                self.xml = xml
                self.raw = 5
                self.run_id = None
                self.saved = False
                self.reads = 0
                self.new_definition = armed[0]

            def UUIDString(self):
                return instance.uuid

            def XMLDesc(self, flags=0):
                self.reads += 1
                root = etree.fromstring(self.xml.encode())
                if (self.new_definition and fault == 'define_drift' and
                        self.reads > 1):
                    root.find('os/boot').set('dev', 'network')
                if (self.new_definition and fault == 'post_compare' and
                        self.raw == 1):
                    root.find('os').append(etree.Element('boot',
                        dev='network'))
                if self.run_id is not None and flags == 0:
                    root.set('id', str(self.run_id))
                return etree.tostring(root, encoding='unicode')

            def info(self):
                return self.raw, 0, 0, 0, 0

            def ID(self):
                return self.run_id if self.run_id is not None else -1

            def isActive(self):
                return self.raw in (1, 3)

            def isPersistent(self):
                return 1

            def autostart(self):
                return 0

            def hasManagedSaveImage(self, flags):
                return int(self.saved)

            def managedSaveRemove(self, flags):
                effects.append('remove_saved_memory')
                self.saved = False
                if armed[0] and fault == 'save':
                    raise TimeoutError('lost save-removal reply')
                return 0

            def destroy(self):
                effects.append('destroy')
                self.raw, self.run_id = 5, None
                if armed[0] and fault == 'late_owner':
                    from nova.db.main import models
                    token = deliveries[-1][1]['token_id']
                    with db.get_context_manager(self_context).writer.using(
                        self_context):
                        row = self_context.session.query(
                            models.InstanceDeviceMutation).filter_by(
                            id=token).one()
                        row.owner_generation += 1
                        row.owner_id = uuids.replacement_owner
                    replacement = Domain(self.xml)
                    replacement.raw, replacement.run_id = 1, 101
                    domains.append(replacement)
                if armed[0] and fault == 'destroy':
                    raise TimeoutError('lost destroy reply')
                return 0

            def createWithFlags(self, flags):
                self.assert_launch_flags = flags
                effects.append('launch')
                self.raw, self.run_id = 1, 93
                if armed[0] and fault == 'launch':
                    raise TimeoutError('lost launch reply')
                return 0

        def define(xml):
            effects.append('define')
            if firmware_state is not None:
                firmware_state['absent'] = False
            domain = Domain(xml)
            domains.append(domain)
            if armed[0] and fault == 'define':
                raise TimeoutError('lost define reply')
            return domain

        if existing_stopped:
            from nova.compute import storage_contract
            from nova.virt.libvirt import lun_topology
            bindings = [storage_contract.bdm_binding(b) for b in
                objects.BlockDeviceMappingList.get_by_instance_uuid(
                    self.context, instance.uuid)]
            root = etree.fromstring(lun_topology.saved_frontend(topology,
                bindings))
            from nova.virt.libvirt import firmware_runtime
            etree.SubElement(root.find('devices'),
                'emulator').text = firmware_runtime.QEMU
            if uefi:
                etree.SubElement(etree.SubElement(root, 'features'), 'smm',
                    state='on')
            domains.append(Domain(etree.tostring(root, encoding='unicode')))

        connection = driver._host.get_connection()
        connection.defineXML = define
        driver._host.get_connection = lambda: connection

        def guest(owned):
            if not domains:
                raise exception.InstanceNotFound(instance_id=owned.uuid)
            return libvirt_guest.Guest(domains[-1])
        driver._host.get_guest = guest
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = driver
        compute.network_api = mock.Mock(
            get_instance_nw_info=lambda *a: network)
        client = mock.Mock()
        client.can_send_version.return_value = True
        client.prepare.return_value = client
        deliveries = []

        def deliver(context, method, **kwargs):
            deliveries.append((method, kwargs))
            return getattr(compute, method)(context, **kwargs)
        client.call.side_effect = client.cast.side_effect = deliver
        router = mock.Mock()
        router.client.return_value = client
        self.stub_out('nova.compute.rpcapi._ROUTER', router)
        producer = object.__new__(api.API)
        producer.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)
        self.assertTrue(hasattr(compute, 'require_local_start'))

        def run_action():
            producer.start(self.context, instance)
            if hard:
                current = objects.Instance.get_by_uuid(self.context,
                    instance.uuid, expected_attrs=['system_metadata'])
                if paused:
                    db.instance_update(self.context, instance.uuid,
                                       dict(vm_state='paused', power_state=3))
                    domains[-1].raw = 3
                    current = objects.Instance.get_by_uuid(self.context,
                        instance.uuid)
                if saved:
                    db.instance_update(self.context, instance.uuid,
                                       dict(vm_state='suspended',
                                           power_state=4))
                    domains[-1].raw, domains[-1].run_id = 5, None
                    domains[-1].saved = True
                    current = objects.Instance.get_by_uuid(self.context,
                        instance.uuid, expected_attrs=['system_metadata'])
                effects.clear()
                armed[0] = True
                if schema1:
                    import json
                    from nova.db.main import models
                    previous = objects.InstanceLunTopology.\
                        get_by_instance_uuid(
                        self.context, instance.uuid)
                    machine = dict(previous.machine)
                    machine.pop('boot')
                    with db.get_context_manager(self.context).writer.using(
                            self.context):
                        self.context.session.query(
                            models.InstanceLunTopology).filter_by(
                                instance_uuid=instance.uuid).update(dict(
                                    schema_version=1, machine=json.dumps(
                                        machine)))
                if detach_history:
                    import json
                    from nova.db.main import models
                    from nova.virt.libvirt import lun_boot
                    old = objects.InstanceLunTopology.get_by_instance_uuid(
                        self.context, instance.uuid)
                    value = {key: getattr(old, key) for key in (
                        'schema_version', 'machine', 'preserved_devices')}
                    lun_boot.release(value, 'disk:vdb')
                    value['preserved_devices'] = [d for d in
                        value['preserved_devices'] if d[
                            'identity'] != 'disk:vdb']
                    # Seed the intervening accepted detach state. The retained
                    # policy/publication are real earlier terminal rows; this
                    # fixture is not an acceptance test of detach itself.
                    objects.BlockDeviceMapping.get_by_volume_and_instance(
                        self.context, uuids.ordinary, instance.uuid).destroy()
                    with db.get_context_manager(self.context).writer.using(
                            self.context):
                        self.context.session.query(
                            models.InstanceLunTopology).filter_by(
                            instance_uuid=instance.uuid).update(dict(
                            machine=json.dumps(value['machine']),
                            preserved_devices=json.dumps(value[
                                'preserved_devices']),
                            revision=old.revision + 1))
                    root = etree.fromstring(domains[-1].xml)
                    disks = root.find('devices')
                    disks.remove(next(d for d in disks.findall('disk') if
                                      d.find('target').get('dev') == 'vdb'))
                    domains[-1].xml = etree.tostring(root, encoding='unicode')
                if replace_after is not None:
                    from types import SimpleNamespace
                    from nova.compute import pvs_mutation
                    control = SimpleNamespace(
                        _pvs_mutation_transport=SimpleNamespace(
                        require_pvs_contract=lambda context, host,
                            version: version))
                    replacement_order = [] if replace_after == 'clear' else [
                        dict(device_type='disk', device_id='root')]
                    pvs_mutation.replace_boot(control, self.context, current,
                                              replacement_order)
                if newpath:
                    from nova.virt.libvirt import lun_hotplug as native
                    original_inspect = native.identity.inspect_device
                    disconnected = []

                    def connect(data):
                        disconnected.append(True)
                        return {'path': '/dev/new-lun'}

                    def inspect(path, *args):
                        if disconnected and path == '/dev/test-lun':
                            raise exception.LunHotplugConflict()
                        return original_inspect(path, *args)
                    self.stub_out(
                        'nova.virt.libvirt.storage_adapters.fc_connector',
                        lambda *a, **kw: mock.Mock(connect_volume=connect))
                    self.stub_out(
                        'nova.virt.libvirt.lun_hotplug.identity.'
                        'inspect_device',
                                  inspect)
                    expected_lun_path[0] = '/dev/new-lun'
                if fault == 'firmware':
                    files.pop('/var/lib/libvirt/nvram/guest.fd')
                if fault == 'frontend':
                    root = etree.fromstring(domains[-1].xml.encode())
                    root.find('./devices/disk/target').set('dev', 'bad')
                    domains[-1].xml = etree.tostring(root, encoding='unicode')
                if fault == 'attachment':
                    self.stub_out('nova.volume.cinder.API', lambda: mock.Mock(
                        attachment_get=lambda *args: dict(id=uuids.wrong)))
                if fault == 'crypto':
                    driver._get_volume_encryption = lambda *a: dict(
                        provider='unsupported', control_location='front-end')
                if fault == 'wwid':
                    from nova.virt.libvirt import lun_hotplug as native
                    before_inspect = native.identity.inspect_device
                    connected = []

                    def bad_connect(data):
                        connected.append(True)
                        return {'path': '/dev/wrong-lun'}

                    def wrong_identity(path, *args):
                        proof = before_inspect(path, *args)
                        if connected:
                            proof['wwid'] = '3600508b400105e210000900000490001'
                        return proof
                    self.stub_out(
                        'nova.virt.libvirt.storage_adapters.fc_connector',
                        lambda *a, **kw: mock.Mock(connect_volume=bad_connect))
                    self.stub_out(
                        'nova.virt.libvirt.lun_hotplug.identity.'
                        'inspect_device',
                                  wrong_identity)
                if fault in ('destroy', 'save', 'define', 'launch',
                    'define_drift',
                             'wwid', 'post_compare', 'late_owner'):
                    previous = objects.InstanceLunTopology.\
                        get_by_instance_uuid(
                        self.context, instance.uuid).obj_to_primitive()
                    self.assertRaises((TimeoutError,
                        exception.DeviceMutationConflict,
                        exception.LunHotplugConflict,
                        exception.LunHotplugUnsupported), producer.reboot,
                        self.context, current, 'HARD')
                    from nova.compute import device_mutation_repository as repo
                    method, args = deliveries[-1]
                    record = repo.get(self.context, args['token_id'],
                        instance_uuid=instance.uuid,
                            project_id=instance.project_id)
                    expected_phase = {'destroy': 'start_stop',
                        'save': 'start_save',
                        'define': 'start_define', 'launch': 'start_launch',
                        'define_drift': 'start_launch',
                            'post_compare': 'start_observe',
                        'wwid': 'connect:' + uuids.guest_bdm,
                        'late_owner': 'start_stop'}[fault]
                    self.assertEqual(
                        'DISPATCHED' if fault == 'late_owner' else 'UNKNOWN',
                        record['phases'][expected_phase]['state'])
                    self.assertEqual('open' if fault == 'late_owner' else
                                     'needs_reconciliation', record['status'])
                    if fault == 'late_owner':
                        self.assertEqual(uuids.replacement_owner, record[
                            'owner_id'])
                        self.assertEqual(['destroy'], effects)
                        self.assertEqual((1, 101), (domains[-1].raw,
                            domains[-1].run_id))
                    self.assertEqual(previous,
                        objects.InstanceLunTopology.get_by_instance_uuid(
                            self.context, instance.uuid).obj_to_primitive())
                    if fault in ('define_drift', 'wwid'):
                        self.assertNotIn('launch', effects)
                    captured = list(effects)
                    getattr(compute, method)(self.context, **args)
                    self.assertEqual(captured, effects)
                    stale = dict(args, generation=args['generation'] + 1)
                    self.assertRaises(exception.DeviceMutationConflict,
                        getattr(compute, method), self.context, **stale)
                    self.assertEqual(captured, effects)
                    return
                if fault in ('attachment', 'crypto', 'firmware', 'frontend'):
                    self.assertRaises((exception.DeviceMutationConflict,
                        exception.LunHotplugConflict,
                        exception.DeviceMutationUnsupported,
                            lun_firmware.Unavailable, KeyError),
                        producer.reboot, self.context, current, 'HARD')
                    self.assertEqual([], effects)
                    return
                producer.reboot(self.context, current, 'HARD')
                self.assertEqual(0 if saved else 1, effects.count('destroy'))
                self.assertEqual(int(saved), effects.count(
                    'remove_saved_memory'))
                if saved:
                    self.assertLess(effects.index('remove_saved_memory'),
                                    effects.index('define'))

        if uefi:
            from nova.tests.unit.virt.libvirt import lun_initial_firmware_peer

            class Proxy:
                @property
                def running(self):
                    return bool(domains and domains[-1].raw in (1, 3))

                def __getattr__(self, name):
                    return getattr(domains[-1], name)

            with lun_initial_firmware_peer.peer(self, instance, Proxy(),
                    topology['machine']['type']) as (state, files):
                firmware_state = state
                state['absent'] = not domains
                nvram = bytes(files['/var/lib/libvirt/nvram/guest.fd'])
                run_action()
                if fault != 'firmware':
                    self.assertEqual(nvram, files[
                        '/var/lib/libvirt/nvram/guest.fd'])
                self.assertEqual({'local_power'}, set(state['purposes']))
                self.assertEqual(len(state['nonces']), len(set(state[
                    'nonces'])))
        else:
            run_action()
        if fault is not None:
            return
        current = objects.Instance.get_by_uuid(self.context, instance.uuid)
        self.assertEqual('active', current.vm_state)
        self.assertEqual(1, current.power_state)
        self.assertIsNone(current.task_state)
        published = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, instance.uuid)
        if shares:
            self.assertEqual('active', objects.ShareMapping.
                get_by_instance_uuid_and_share_id(self.context, instance.uuid,
                                                  uuids.share).status)
            self.assertEqual({}, host_manager.state.pending_mounts)
        if cpus:
            self.assertEqual('1', cpu_state[0])
        if policy is None and replace_after is None:
            self.assertIsNone(published.boot_policy_anchor)
        else:
            self.assertIsNotNone(published.boot_policy_anchor)
            self.assertEqual(['hd'] if (
                replace_after or policy) == 'clear' else [],
                             published.machine['boot']['os']['boot'])
        if ordinary and not detach_history:
            root = etree.fromstring(domains[-1].xml)
            disk = next(d for d in root.findall('./devices/disk')
                        if d.find('target').get('dev') == target)
            self.assertEqual('/dev/test-ordinary', disk.find('source').get(
                'dev'))
            if kind == 'cdrom':
                self.assertIsNotNone(disk.find('readonly'))
                self.assertEqual('4', disk.find('address').get('unit'))
            else:
                self.assertEqual(30, int(disk.find('address').get('slot'), 0))
        self.assertEqual(1, effects.count('define'))
        self.assertEqual(1, effects.count('launch'))
        self.assertEqual(expected_lun_path[0], etree.fromstring(domains[
            -1].xml).find(
            './devices/disk[@device="lun"]/source').get('dev'))
        return driver, current, published, effects, deliveries

    def test_actual_api_stopped_start_local_root_lun_publishes(self):
        self._actual_start()

    def test_actual_api_same_host_uefi_start_retains_nvram(self):
        self._actual_start(uefi=True)

    def test_actual_api_hard_reboot_destroys_original_once(self):
        self._actual_start(hard=True)

    def test_actual_api_uefi_hard_reboot_destroys_original_once(self):
        self._actual_start(uefi=True, hard=True)

    def test_actual_api_hard_suspended_discards_memory_preserves_nvram(self):
        self._actual_start(uefi=True, hard=True, saved=True)

    def test_actual_start_and_hard_keep_ordinary_volume_with_lun(self):
        self._actual_start(hard=True, ordinary=True)

    def test_actual_uefi_start_and_hard_keep_ordinary_volume_with_lun(self):
        self._actual_start(uefi=True, hard=True, ordinary=True)

    def test_actual_clear_policy_is_published_and_consumed_on_hard(self):
        self._actual_start(hard=True, ordinary=True, policy='clear')

    def test_actual_replacement_policy_is_published_and_consumed_on_hard(self):
        self._actual_start(hard=True, ordinary=True, policy='root')

    def test_actual_sql_disabled_conductor_start_and_hard(self):
        self._actual_start(hard=True, ordinary=True, conductor=True,
                           policy='root', flagoff=True)

    def test_actual_sql_disabled_uefi_start_and_hard(self):
        self._actual_start(uefi=True, hard=True, ordinary=True, conductor=True)

    def test_actual_hard_bad_attachment_refuses_before_destroy(self):
        self._actual_start(hard=True, ordinary=True, fault='attachment')

    def test_actual_hard_bad_crypto_refuses_before_destroy(self):
        self._actual_start(hard=True, ordinary=True, fault='crypto')

    def test_actual_hard_reconnect_new_path_same_wwid(self):
        self._actual_start(hard=True, newpath=True)

    def test_actual_hard_promotes_schema1_from_distinct_native_reads(self):
        self._actual_start(hard=True, ordinary=True, schema1=True)

    def test_actual_hard_destroy_unknown_retains_owner_no_replay(self):
        self._actual_start(hard=True, fault='destroy')

    def test_actual_hard_save_unknown_retains_owner_no_replay(self):
        self._actual_start(hard=True, saved=True, fault='save')

    def test_actual_hard_define_unknown_retains_owner_no_replay(self):
        self._actual_start(hard=True, fault='define')

    def test_actual_hard_launch_unknown_retains_owner_no_replay(self):
        self._actual_start(hard=True, fault='launch')

    def test_actual_hard_definition_drift_never_launches(self):
        self._actual_start(hard=True, fault='define_drift')

    def test_actual_hard_wrong_wwid_never_defines_guest(self):
        self._actual_start(hard=True, fault='wwid')

    def test_actual_hard_post_comparison_failure_keeps_previous_anchor(self):
        self._actual_start(hard=True, fault='post_compare', policy='root')

    def test_actual_start_hard_reallocates_tcp_serial_under_owner(self):
        self._actual_start(hard=True, serial_enabled=True, conductor=True)

    def test_actual_start_hard_keeps_readonly_cdrom(self):
        self._actual_start(hard=True, ordinary='cdrom')

    def test_actual_start_hard_keeps_native_luks1(self):
        self._actual_start(hard=True, ordinary=True, encryption='luks')

    def test_actual_start_hard_keeps_external_luks2(self):
        self._actual_start(hard=True, ordinary=True, encryption='luks2')

    def test_actual_start_hard_mounts_share_with_terminal_status(self):
        self._actual_start(hard=True, shares=True, conductor=True)

    def test_actual_start_hard_accounts_cpu_down_and_up(self):
        self._actual_start(hard=True, cpus=True)

    def test_actual_conductor_destroy_unknown_stays_outside_native(self):
        self._actual_start(hard=True, fault='destroy', conductor=True)

    def test_actual_consumed_policy_survives_detached_selected_device(self):
        self._actual_start(hard=True, ordinary=True, policy='ordinary',
                           detach_history=True)

    def test_actual_new_clear_after_consumed_order_is_new_transition(self):
        self._actual_start(hard=True, ordinary=True, policy='root',
                           replace_after='clear')

    def test_actual_fresh_protected_legacy_policy_is_consumed_and_promoted(
        self):
        self._actual_start(hard=True, ordinary=True, schema1=True,
                           replace_after='root')

    def test_untracked_managed_inner_power_paths_refuse_before_helpers(self):
        driver, instance, unused, effects, deliveries = self._actual_start()
        compute = object.__new__(manager.ComputeManager)
        compute.driver = driver
        compute.network_api = mock.Mock()
        with mock.patch.object(driver, 'destroy') as destroy, \
                mock.patch.object(driver,
                    '_get_all_assigned_mediated_devices') as mdev:
            self.assertRaises(exception.DeviceMutationConflict,
                driver._hard_reboot, self.context, instance, [], [])
            destroy.assert_not_called()
            mdev.assert_not_called()
        self.assertRaises(exception.DeviceMutationConflict,
                          compute._power_on, self.context, instance)
        self.assertRaises(exception.DeviceMutationConflict,
            compute._reboot_instance, self.context, instance, None, 'HARD')
        compute.network_api.get_instance_nw_info.assert_not_called()

    def test_unmanaged_feature_off_preserves_legacy_power_delegation(self):
        from nova.db.main import models
        driver, instance, unused, effects, deliveries = self._actual_start()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=instance.uuid).delete()
        self.flags(device_mutation_enabled=False, enable_lun_hotplug=False,
                   group='compute')
        with mock.patch.object(driver, '_hard_reboot') as reboot:
            driver.power_on(self.context, instance, [], block_device_info={})
            driver.reboot(self.context, instance, [], 'HARD',
                block_device_info={})
            self.assertEqual(2, reboot.call_count)

    def _ordinary_hold(self, action):
        from nova.db.main import models
        from nova.compute import device_mutation_repository as repo
        driver, instance, unused, effects, deliveries = self._actual_start()
        self.flags(device_mutation_enabled=True, group='compute')
        objects.BlockDeviceMapping.get_by_volume_and_instance(self.context,
            uuids.guest_volume, instance.uuid).destroy()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=instance.uuid).delete()
        if action == 'start':
            db.instance_update(self.context, instance.uuid,
                               dict(vm_state='stopped', power_state=4))
            instance = objects.Instance.get_by_uuid(self.context,
                instance.uuid)
        producer = object.__new__(api.API)
        producer.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)
        before = list(effects)
        self.assertRaises(exception.DeviceMutationUnsupported,
            producer.start if action == 'start' else producer.reboot,
            self.context, instance, *([] if action == 'start' else ['HARD']))
        record = repo.get(self.context, deliveries[-1][1]['token_id'],
            instance_uuid=instance.uuid, project_id=instance.project_id)
        self.assertIsNone(record['action_receipts']['local_power']['topology'])
        self.assertEqual('open', record['status'])
        self.assertEqual('compute', record['owner_role'])
        self.assertEqual({}, record['phases'])
        self.assertIsNotNone(objects.Instance.get_by_uuid(
            self.context, instance.uuid).task_state)
        self.assertEqual(before, effects)

    def test_feature_on_ordinary_start_holds_owner_without_native_effect(self):
        self._ordinary_hold('start')

    def test_feature_on_ordinary_hard_holds_owner_without_native_effect(self):
        self._ordinary_hold('hard')

    def test_network_preflight_rejects_unavailable_plugin_without_native(self):
        from types import SimpleNamespace
        from nova.virt.libvirt import network_adapters
        with mock.patch('nova.network.os_vif_util.nova_to_osvif_vif',
                        return_value=SimpleNamespace(plugin='missing')), \
                mock.patch('os_vif._EXT_MANAGER', {}):
            self.assertRaises(exception.DeviceMutationUnsupported,
                              network_adapters.qualify_network, [{}])

    def test_network_preflight_qualifies_real_ovs_without_backend_connection(
        self):
        from types import SimpleNamespace
        from vif_plug_ovs import ovs
        from vif_plug_ovs.ovsdb import ovsdb_lib
        from nova.virt.libvirt import network_adapters
        plugin = object.__new__(ovs.OvsPlugin)
        plugin.ovsdb = object.__new__(ovsdb_lib.BaseOVS)
        plugin.ovsdb.interface = 'native'
        with mock.patch('nova.network.os_vif_util.nova_to_osvif_vif',
                        return_value=SimpleNamespace(plugin='ovs')), \
                mock.patch('os_vif._EXT_MANAGER',
                           {'ovs': SimpleNamespace(obj=plugin)}):
            network_adapters.qualify_network([{}])

    def test_actual_paused_hard_destroys_original_and_starts_running(self):
        self._actual_start(hard=True, paused=True)

    def test_actual_late_destroy_reply_cannot_publish_or_touch_replacement(
        self):
        self._actual_start(hard=True, fault='late_owner', policy='root')

    def test_actual_stopped_existing_domain_is_started_without_destroy(self):
        self._actual_start(existing_stopped=True)

    def test_actual_uefi_stopped_existing_domain_preserves_nvram(self):
        self._actual_start(uefi=True, existing_stopped=True)

    def test_actual_hard_missing_nvram_refuses_before_destroy(self):
        self._actual_start(uefi=True, hard=True, fault='firmware')

    def test_actual_managed_hard_retains_bridge_nic_and_owned_vif_phases(self):
        self._actual_start(hard=True, nic=True)

    def _managed_admission_interlock(self, first):
        from nova.compute import device_mutation_repository as repo
        from nova.db.main import lun_hotplug
        from nova.tests.unit.db.main import test_device_mutation as journal
        unused, instance, unused, effects, unused = self._actual_start()
        before = list(effects)

        def ordinary():
            return repo.begin(self.context, uuids.ordinary_token,
                instance_uuid=instance.uuid, project_id=instance.project_id,
                kind='volume_attach', request=journal.REQUEST,
                admitted_host=instance.host, initial_owner=journal.API_OWNER)

        def lun():
            return lun_hotplug.admit(self.context, instance.uuid,
                instance.project_id, uuids.new_lun, 'attach', {},
                    uuids.new_key,
                instance.host, 'volume_hotplug')

        def power():
            return objects.InstanceDeviceMutation.local_power_admit(
                self.context, uuids.new_power, instance.uuid,
                    instance.project_id,
                instance.host, journal.API_OWNER, 'reboot',
                    {'reboot_type': 'HARD'})
        calls = dict(ordinary=ordinary, lun=lun, power=power)
        calls[first]()
        others = ('ordinary', 'lun') if first == 'power' else ('power',)
        for action in others:
            self.assertRaises((exception.DeviceMutationConflict,
                               exception.LunHotplugConflict), calls[action])
        self.assertEqual(before, effects)

    def test_managed_hard_owner_excludes_lun_and_ordinary_admission(self):
        self._managed_admission_interlock('power')

    def test_managed_lun_owner_excludes_hard_admission(self):
        self._managed_admission_interlock('lun')

    def test_managed_ordinary_owner_excludes_hard_admission(self):
        self._managed_admission_interlock('ordinary')

    def test_actual_hard_frontend_drift_refuses_before_destroy(self):
        self._actual_start(hard=True, fault='frontend')

    def test_managed_start_share_is_in_actual_restore_snapshot(self):
        unused_driver, instance, unused_topology, effects, deliveries = (
            self._actual_start(shares=True, conductor=True))
        references = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')
        self.assertEqual([], references['pending'])
        self.assertEqual(1, len(references['current']))
        intent, result = references['current'][0]
        self.assertEqual(instance.uuid, intent['instance_uuid'])
        self.assertEqual(uuids.mapping, intent['mapping_uuid'])
        self.assertEqual('mounted', result['outcome'])

    def test_managed_hard_share_is_in_actual_restore_snapshot(self):
        unused_driver, instance, unused_topology, effects, deliveries = (
            self._actual_start(hard=True, shares=True, conductor=True))
        references = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')
        self.assertEqual([], references['pending'])
        self.assertEqual(1, len(references['current']))
        self.assertEqual(instance.uuid,
                         references['current'][0][0]['instance_uuid'])

    def test_cold_managed_driver_explicit_cache_has_no_preplan_probe(self):
        original = self._guest_plan_fixture

        def cold_fixture(*args):
            driver, instance, topology = original(*args)
            driver._disk_cachemode = None
            driver.disk_cachemodes['file'] = 'directsync'
            self.stub_out('nova.privsep.utils.supports_direct_io',
                          lambda *a: self.fail('managed preplan cache probe'))
            return driver, instance, topology
        self._guest_plan_fixture = cold_fixture
        driver, current, topology, effects, deliveries = self._actual_start()
        self.assertIsNone(driver._disk_cachemode)
        self.assertIn('launch', effects)

    def cold_managed_cache_peer(self):
        import os
        from nova.virt.libvirt import lifecycle_cache
        calls = []
        original = self._guest_plan_fixture

        def fixture(*args):
            driver, instance, topology = original(*args)
            driver._disk_cachemode = None
            self.stub_out('nova.privsep.utils.supports_direct_io',
                          lambda *a: self.fail('managed preplan cache probe'))
            return driver, instance, topology
        self._guest_plan_fixture = fixture

        def opened(name, root_fd):
            calls.append('open')
            return os.open(name, os.O_WRONLY | os.O_NOFOLLOW, dir_fd=root_fd)

        def written(fd, buffer):
            calls.append('write')
            return os.write(fd, buffer)
        self.stub_out('nova.virt.libvirt.lifecycle_cache.direct_open', opened)
        self.stub_out('nova.virt.libvirt.lifecycle_cache.direct_write', written)
        return calls

    def test_managed_start_resolves_cold_cache_under_actual_phase_contract(self):
        calls = self.cold_managed_cache_peer()
        driver, current, topology, effects, deliveries = self._actual_start()
        self.assertEqual(['open', 'write'], calls)
        self.assertIsNone(driver._disk_cachemode)
        self.assertIn('launch', effects)

    def test_managed_startup_resolves_cold_cache_before_materialization(self):
        calls = self.cold_managed_cache_peer()
        self._guest_plan_actual_chain('initialize', serial_enabled=False)
        self.assertEqual(['open', 'write'], calls)

    def persisted_v2_guest_plan(self):
        from oslo_serialization import jsonutils
        from nova.compute import guest_plan
        from nova.compute import lun_startup
        from nova.db.main import models
        driver, instance, topology = self._guest_plan_fixture(False)
        driver._disk_cachemode = 'writeback'
        bdi = self._guest_plan_add_lun(driver, instance, topology)
        session = lun_startup.Session(self.context, instance, 'compute1', 'resume')
        owned = session.instance()
        lun_startup.prepare_resume(driver, owned, session, [], [], bdi)
        current_plan = copy.deepcopy(session.prepared_guest.plan)
        historical = copy.deepcopy(current_plan)
        historical['version'] = 2
        historical.pop('cache')
        receipts = copy.deepcopy(session.record['action_receipts'])
        receipts['guest_plan'] = historical
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceDeviceMutation).filter_by(
                id=session.record['id']).update(dict(
                    action_receipts=jsonutils.dumps(receipts)))
        session.action('check')
        return session, current_plan, historical

    def test_persisted_v2_pending_plan_is_not_upgraded_or_replayed(self):
        from nova.compute import lun_startup
        session, current, historical = self.persisted_v2_guest_plan()
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'prepare_guest', current)
        self.assertRaises(exception.DeviceMutationConflict,
            lun_startup.Session, self.context, session.instance(),
            'compute1', 'resume')
        after = session.action('check')
        self.assertEqual(historical, after['action_receipts']['guest_plan'])
        self.assertEqual({}, after['phases'])

    def test_persisted_v2_unknown_plan_keeps_original_owner_and_phase(self):
        from oslo_serialization import jsonutils
        from nova.compute import device_mutation_contract as common
        from nova.compute import lun_startup
        from nova.compute import device_mutation_repository as repository
        from nova.db.main import models
        session, current, historical = self.persisted_v2_guest_plan()
        # Exact persisted v2 dispatch envelope, with a native outcome lost by
        # the old process. This is fixture data, never a current invocation.
        phase = 'guest_disk:disk'
        intent = dict(version=2, plan_sha256=common.digest(historical),
                      slot=historical['disks'][0])
        envelope = dict(action='resume', phase=phase, arguments=intent,
                        binding=session.record['request']['binding'])
        grant = dict(id=uuids.old_cache_grant, token_id=session.record['id'],
            phase=phase, seal_hash=common.digest(envelope),
            revision=session.record['revision'] + 1,
            owner_generation=session.owner['generation'])
        phases = {phase: dict(state='UNKNOWN', intent=envelope,
                               hash=grant['seal_hash'], grant=grant)}
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceDeviceMutation).filter_by(
                id=session.record['id']).update(dict(phases=jsonutils.dumps(phases),
                    status='needs_reconciliation',
                    reason_code='startup_effect_unknown'))
        def read():
            return repository.get(self.context, session.record['id'],
                instance_uuid=session.record['instance_uuid'],
                project_id=session.record['project_id'])
        before = read()
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'prepare_guest', current)
        self.assertRaises(exception.DeviceMutationConflict,
            lun_startup.Session, self.context, objects.Instance.get_by_uuid(
                self.context, session.record['instance_uuid']),
            'compute1', 'resume')
        after = read()
        self.assertEqual(before, after)
        self.assertEqual(historical, after['action_receipts']['guest_plan'])
        self.assertEqual(phases, after['phases'])
