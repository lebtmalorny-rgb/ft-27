# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""No seeded topology: actual attach publication to missing-domain startup."""
import copy
import os
from unittest import mock

from lxml import etree
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
import webob

from nova import exception
from nova import objects
from nova.objects import service as service_obj
from nova.compute import api as compute_api
from nova.compute import manager
from nova.compute import rpcapi as compute_rpcapi
from nova.conductor import rpcapi as conductor_rpcapi
from nova.db.main import api as db
from nova.tests.unit.api.openstack import fakes
from nova.tests.unit.compute import test_lun_hotplug as flow
from nova.tests.unit.compute import test_lun_hotplug_conductor as remote
from nova.tests.unit.virt.libvirt import test_driver
from nova.compute import lun_startup
from nova.virt import driver as virt_driver
from nova.virt.libvirt import guest
from nova.virt.libvirt import lun_topology
from nova.virt.libvirt import utils as libvirt_utils
from nova.virt.libvirt.volume import fibrechannel


REAL_TOPOLOGY_GET = objects.InstanceLunTopology.__dict__[
    'get_by_instance_uuid']


class InitialStartupTest(test_driver.LibvirtConnTestCase):
    USES_DB = True
    NUMBER_OF_CELLS = 2

    def _initial_fixture(self):
        self.stub_out('nova.objects.InstanceLunTopology.get_by_instance_uuid',
                      REAL_TOPOLOGY_GET)
        self.flags(host='compute1', resume_guests_state_on_host_boot=True)
        self.flags(enable_lun_hotplug=True, device_mutation_enabled=True,
            lun_hotplug_allowed_volume_type_ids=[uuids.type], group='compute')
        self.flags(images_type='flat', group='libvirt')
        self.flags(enabled=False, group='serial_console')
        self.stub_out('nova.console.serial._verify_port', lambda *a: None)
        self.test_instance.update(uuid=flow.UUID, project_id='project',
            ephemeral_gb=0, root_gb=1, host='compute1')
        source = []
        original = lun_topology.plan

        def remember(*args, **kwargs):
            source.append(args[0])
            return original(*args, **kwargs)
        with mock.patch.object(lun_topology, 'plan', side_effect=remember):
            drvr, instance, image, disk_info, ignored = (
                self._managed_guest_fixture(startup_plan=True))
        # The ordinary running XML above is fixture output. No schema/boot row
        # has been inserted: only actual attach publication may create it.
        db.service_create(self.context, dict(host='compute1',
            binary='nova-compute', topic='compute', version=service_obj.SERVICE_VERSION))
        data = {k: instance.get(k) for k in (
            'uuid', 'project_id', 'user_id', 'host', 'node', 'image_ref',
            'kernel_id', 'ramdisk_id', 'os_type', 'vm_mode', 'config_drive',
            'root_gb', 'ephemeral_gb')}
        data.update(vm_state='active', power_state=1, task_state=None,
                    architecture='x86_64', root_device_name='/dev/vda')
        db.instance_create(self.context, data)
        db.instance_system_metadata_update(self.context, instance.uuid, dict(
            instance.system_metadata, image_hw_scsi_model='virtio-scsi',
            image_hw_machine_type=ignored['machine']['type']), False)
        db.instance_extra_update_by_uuid(self.context, instance.uuid, dict(
            flavor=jsonutils.dumps(dict(cur=instance.flavor.obj_to_primitive(),
                                        old=None, new=None)),
            vcpu_model=jsonutils.dumps(
                instance.vcpu_model.obj_to_primitive())))
        instance = objects.Instance.get_by_uuid(self.context, instance.uuid,
            expected_attrs=['flavor', 'vcpu_model', 'system_metadata'])
        path = libvirt_utils.get_instance_path(instance)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, 'disk'), 'w'):
            pass
        self.stub_out('nova.virt.libvirt.imagebackend.images.qemu_img_info',
                      lambda *a: mock.Mock(file_format='raw'))
        self.events = []
        self.domain = flow.Domain(self.events)
        running = etree.fromstring(source[0])
        # The real libvirt peer assigns USB frontend addresses and inserts the
        # machine's implicit controller; the ordinary builder cannot do that.
        for node in running.findall('./devices/input[@bus="usb"]'):
            etree.SubElement(node, 'address', type='usb', bus='0', port='1')
        if running.findall('./devices/input[@bus="usb"]'):
            controllers = running.findall('./devices/controller[@type="usb"]')
            if not controllers:
                controllers = [etree.SubElement(running.find('devices'),
                    'controller', type='usb', index='0', model='piix3-uhci')]
            for usb in controllers:
                if usb.find('address') is None:
                    etree.SubElement(usb, 'address', type='pci', domain='0',
                                     bus='0', slot='20', function='0')
        xml = etree.tostring(running).decode()
        self.domain.xml = {key: xml for key in (0, 2)}
        drvr._host.get_guest = mock.Mock(return_value=guest.Guest(self.domain))
        drvr._host._check_machine_type = mock.Mock()
        self.volume_api = flow.Cinder(self.events)
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = drvr
        compute.volume_api = self.volume_api
        compute.require_device_mutation_contract = lambda c, f, v: v
        self.connected = False
        self.connector = dict(host='compute1', ip='192.0.2.11',
            wwpns=[flow.native_test.WWPN], wwnns=['5006016843e00abd'])
        drvr.get_volume_connector = lambda *a: self.connector
        drvr.get_lun_connector = lambda *a: self.connector
        backend = object.__new__(fibrechannel.LibvirtFibreChannelVolumeDriver)
        backend.host = drvr._host
        backend.connect_volume = self.connect
        backend.disconnect_volume = self.disconnect
        drvr._get_volume_driver = lambda ci: backend
        self.stub_out('nova.virt.libvirt.storage_adapters.volume_driver',
                      lambda *args: backend)
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_device',
                      self.inspect)
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.'
                      'observe_connection',
                      self.inventory)
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_backing',
                      lambda path, kind: {'wwids': ['3' + '1' * 32]})
        self.stub_out('nova.objects.Instance.get_network_info', lambda *a: [])
        self.stub_out('nova.volume.cinder.API', lambda: self.volume_api)
        from nova.tests.unit.compute import test_lun_firmware_inputs
        test_lun_firmware_inputs.bind_test_cell(self, instance.uuid)
        return compute, drvr, instance

    connect = flow.LunExecutorFixture.connect
    disconnect = flow.LunExecutorFixture.disconnect
    inspect = flow.LunExecutorFixture.inspect
    inventory = flow.LunExecutorFixture.inventory

    def test_guest_plan_actual_first_attach_then_missing_domain(self):
        self._initial_chain(*self._initial_fixture())

    def test_guest_plan_actual_uefi_first_attach_then_missing_domain(self):
        self._uefi_chain()

    def test_guest_plan_missing_provider_preserves_ordinary_lifecycle(self):
        self._uefi_chain(enabled=False)

    def test_guest_plan_known_permission_refusal_has_zero_attach_effects(self):
        self._uefi_chain(reject=True)

    def _uefi_chain(self, enabled=True, reject=False):
        from nova.tests.unit.virt.libvirt import lun_initial_firmware_peer
        from nova.tests.unit.virt.libvirt import test_lun_firmware_observer
        from nova.virt.libvirt import lun_boot
        compute, drvr, instance = self._initial_fixture()
        self.flags(lun_firmware_observer_enabled=enabled, group='libvirt')
        sample, unused = test_lun_firmware_observer.ObserverTest.fixture(self)
        for scope, xml in self.domain.xml.items():
            root = etree.fromstring(xml.encode())
            boot = lun_boot.observe(root)
            boot['os'].update({key: copy.deepcopy(sample['topology'][
                'machine']['boot']['os'][key]) for key in
                ('firmware', 'loader', 'nvram', 'features')})
            lun_boot.apply(root, boot)
            features = root.find('features')
            if features is None:
                features = etree.SubElement(root, 'features')
            etree.SubElement(features, 'smm', state='on')
            emulator = root.find('./devices/emulator')
            if emulator is None:
                emulator = etree.SubElement(root.find('devices'), 'emulator')
            emulator.text = '/usr/bin/qemu-system-x86_64'
            self.domain.xml[scope] = etree.tostring(root).decode()
        machine = root.find('./os/type').get('machine')
        with lun_initial_firmware_peer.peer(self, instance, self.domain,
                machine, reject=reject) as (state, files):
            before = files['/var/lib/libvirt/nvram/guest.fd']
            self._initial_chain(compute, drvr, instance,
                before_resume=lambda: state.update(absent=True),
                rejected=reject or not enabled)
            if reject or not enabled:
                self.assertEqual(before,
                    files['/var/lib/libvirt/nvram/guest.fd'])
                return
            self.assertEqual('initial_lun_attach', state['purposes'][0])
            self.assertIn('same_host_reuse', state['purposes'])
            self.assertEqual(len(state['nonces']), len(set(state['nonces'])))
            self.assertEqual(before,
                    files['/var/lib/libvirt/nvram/guest.fd'])

    def test_guest_plan_actual_first_attach_multiple_ephemeral_order(self):
        from nova.virt.libvirt import blockinfo
        compute, drvr, instance = self._initial_fixture()
        instance.ephemeral_gb = 5
        instance.flavor.ephemeral_gb = 5
        instance.save()
        for uuid, source, target, size, boot_index in (
                (uuids.original_root, 'image', '/dev/vda', 1, 0),
                ('ffffffff-ffff-4fff-afff-ffffffffffff', 'blank',
                 '/dev/vdb', 2, -1),
                ('00000000-0000-4000-a000-000000000001', 'blank',
                 '/dev/vdc', 3, -1)):
            db.block_device_mapping_create(self.context, dict(uuid=uuid,
                instance_uuid=instance.uuid, source_type=source,
                destination_type='local', device_name=target,
                device_type='disk', disk_bus='virtio',
                guest_format='ext4' if source == 'blank' else None,
                image_id=instance.image_ref if source == 'image' else None,
                volume_size=size, boot_index=boot_index), legacy=False)
        bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, instance.uuid)
        original_bdi = virt_driver.get_block_device_info(instance, bdms)
        for name in ('disk.eph0', 'disk.eph1'):
            with open(os.path.join(libvirt_utils.get_instance_path(instance),
                                   name), 'w'):
                pass
        image = instance.image_meta
        info = blockinfo.get_disk_info('kvm', instance, image,
                                       copy.deepcopy(original_bdi))
        root = drvr._get_guest_config(instance, [], image, info,
            block_device_info=copy.deepcopy(original_bdi),
            context=self.context).format_dom()
        # Reuse the source's actually assigned ordinary service/controller
        # frontends; disk addresses model this separate external boot.
        previous = etree.fromstring(self.domain.xml[0].encode())
        old_devices = previous.find('devices')
        for node in list(old_devices):
            if node.tag == 'disk':
                old_devices.remove(node)
        for index, disk in enumerate(root.findall('./devices/disk'), 3):
            address = disk.find('address')
            if address is not None:
                disk.remove(address)
            etree.SubElement(disk, 'address', type='pci', domain='0', bus='0',
                             slot=str(index + 6), function='0')
            old_devices.append(disk)
        xml = etree.tostring(previous).decode()
        self.domain.xml = {key: xml for key in (0, 2)}
        self._initial_chain(compute, drvr, instance, reverse_bdms=True)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, instance.uuid)
        slots = {d['local_disk_slot']: d['identity'] for d in
                 topology.preserved_devices if d.get('local_disk_slot')}
        self.assertEqual('disk:vdb', slots['disk.eph0'])
        self.assertEqual('disk:vdc', slots['disk.eph1'])

    def test_guest_plan_pending_future_policy_remains_unconsumed(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        from nova.db.main import models
        compute, drvr, instance = self._initial_fixture()
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        saved, pending = pvs_mutation.replace_boot(api, self.context,
                                                 instance, [])
        self.assertTrue(pending)
        with db.get_context_manager(self.context).reader.using(self.context):
            token_id = self.context.session.query(
                models.InstanceDeviceMutation).filter_by(
                    instance_uuid=instance.uuid,
                    kind='boot_order_replace').one().id
        before = dict(objects.InstanceDeviceMutation.get(
            self.context, token_id,
            instance_uuid=instance.uuid, project_id=instance.project_id))
        self._initial_chain(compute, drvr, instance)
        after = dict(objects.InstanceDeviceMutation.get(self.context, token_id,
            instance_uuid=instance.uuid, project_id=instance.project_id))
        for key in ('created_at', 'updated_at', 'closed_at'):
            # OVO wire truncates microseconds; compare semantic receipt
            # and exact revision, not direct-vs-remote datetime precision.
            before.pop(key)
            after.pop(key)
        self.assertEqual(before, after)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, instance.uuid)
        self.assertEqual(['hd'], topology.machine['boot']['os']['boot'])
        self.assertIsNone(topology.boot_policy_anchor)

    def _initial_chain(self, compute, drvr, instance, before_resume=None,
                       reverse_bdms=False, rejected=False):
        self.context.project_id = 'project'
        self.context.roles = ['admin', 'member', 'reader']
        wire = remote.ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        queued = []
        with mock.patch.object(compute_api.API, 'get',
                side_effect=lambda c, i, **kw:
                    objects.Instance.get_by_uuid(c, i)), \
                mock.patch.object(compute_rpcapi.ComputeAPI,
                    'preflight_lun_hotplug',
                    side_effect=compute.preflight_lun_hotplug), \
                mock.patch.object(compute_rpcapi.ComputeAPI,
                    'execute_lun_hotplug',
                    side_effect=lambda *a: queued.append(a)):
            req = webob.Request.blank(
                '/v2.1/servers/%s/os-volume_attachments' %
                instance.uuid, method='POST')
            req.headers['OpenStack-API-Version'] = 'compute 2.108'
            req.headers['Idempotency-Key'] = uuids.initial
            req.content_type = 'application/json'
            req.body = jsonutils.dump_as_bytes({'volumeAttachment': dict(
                volumeId=flow.VOLUME, device_type='lun',
                delete_on_termination='false')})
            response = req.get_response(fakes.wsgi_app_v21(
                fake_auth_context=self.context))
        self.assertEqual(200, response.status_int, response.text)
        self.assertEqual([], self.events)
        self.assertEqual(1, len(queued))
        if rejected:
            self.assertEqual('failed', compute.execute_lun_hotplug(
                *queued.pop())['status'])
            self.assertEqual([], self.events)
            self.assertRaises(exception.LunHotplugNotFound,
                objects.InstanceLunTopology.get_by_instance_uuid,
                self.context, instance.uuid)
            self.flags(device_mutation_enabled=False, group='compute')
            ordinary = lun_startup.Session(self.context, instance,
                                          'compute1', 'startup')
            self.assertIsNone(ordinary.record)
            self._public_status(response)
            return

        def unexpected_failure():
            raise
        with mock.patch('nova.compute.lun_hotplug._Execution.fail',
                        side_effect=unexpected_failure):
            self.assertEqual('succeeded', compute.execute_lun_hotplug(
                *queued.pop())['status'])
        self._public_status(response)
        topology = dict(objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, instance.uuid))
        self.assertEqual(2, topology['schema_version'])
        self.assertIsNone(topology['boot_policy_anchor'])
        self.assertTrue(self.domain.running)
        attached = copy.deepcopy(self.domain.xml)
        # External domain loss is simulated, never a shutdown/pause call.
        drvr._host.get_guest = mock.Mock(
            side_effect=exception.InstanceNotFound(
            instance_id=instance.uuid))
        self.volume_api.records[uuids.attachment]['connector'] = self.connector
        self.volume_api.volume['attachments'][0]['server_id'] = instance.uuid
        self.volume_api.records[uuids.attachment]['connection_info'].update(
            serial=flow.VOLUME, data=dict(target_wwn=[flow.native_test.WWPN],
                target_lun=7, device_path='/dev/mapper/test-lun'))
        bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, instance.uuid)
        bdi = virt_driver.get_block_device_info(instance,
            list(reversed(list(bdms))) if reverse_bdms else bdms)
        self.flags(enable_lun_hotplug=False, group='compute')
        effects, emitted = [], []
        drvr.plug_vifs = lambda *a: effects.append('vifs')

        def create(context, xml, owned):
            emitted.append(xml)
            effects.append('create')
            return mock.Mock(get_power_state=lambda *a: 1)
        if before_resume is not None:
            before_resume()
        with mock.patch.object(drvr, '_create_guest', side_effect=create):
            self.assertTrue(lun_startup.driver_resume(drvr, self.context,
                instance, [], [], bdi))
        self.assertEqual(['vifs', 'create'], effects)
        root = etree.fromstring(emitted[0].encode())
        self.assertEqual('lun', root.find(
            './devices/disk[@device="lun"]').get('device'))
        self.assertEqual(attached, self.domain.xml)
        self.assertEqual(topology, dict(objects.InstanceLunTopology.
            get_by_instance_uuid(self.context, instance.uuid)))

    def _public_status(self, response):
        shown = webob.Request.blank(response.headers['Location'])
        shown.headers['OpenStack-API-Version'] = 'compute 2.108'
        public = shown.get_response(fakes.wsgi_app_v21(
            fake_auth_context=copy.copy(self.context)))
        self.assertEqual(200, public.status_int, public.text)
        for private in ('initial_source', 'initial_placeholder', 'candidate',
                        '/usr/share/OVMF', '/var/lib/libvirt',
                        'source_context'):
            self.assertNotIn(private, public.text)
