# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

import copy
import os
import tempfile
from unittest import mock

from nova import exception
from nova import objects
from nova import test
from nova.compute import lun_startup
from nova.tests.unit.compute import test_lun_startup
from nova.virt.libvirt import imagebackend


class GuestInputTest(test_lun_startup._StartupFixture):
    def setUp(self):
        super().setUp()
        from nova.db.main import api as db
        service = db.service_get_by_host_and_binary(self.context, 'compute1',
                                                    'nova-compute')
        db.service_update(self.context, service['id'], {'version': 80})

    def session(self, action='resume'):
        self.flags(device_mutation_enabled=True, group='compute')
        instance = objects.Instance.get_by_uuid(self.context,
            test_lun_startup.uuids.instance)
        return lun_startup.Session(self.context, instance, 'compute1', action)

    def test_actual_owner_captures_inputs_and_rejects_later_drift(self):
        from nova.db.main import api as db
        session = self.session()
        self.assertTrue(hasattr(objects.InstanceDeviceMutation,
                                'startup_guest_inputs'))
        session.action('guest_inputs')
        receipt = session.record['action_receipts']['guest_inputs']
        self.assertEqual(1, receipt['version'])
        self.assertEqual([], receipt['bdms'])
        self.assertIsNone(receipt['numa'])
        before = copy.deepcopy(session.record)
        session.action('guest_inputs')
        self.assertEqual(before, session.record)
        # Independent DB mutation simulates an uncooperative historical writer.
        with db.get_context_manager(self.context).writer.using(self.context):
            from nova.db.main import models
            self.context.session.query(models.Instance).filter_by(
                uuid=session.record['instance_uuid']).update(
                    {'root_device_name': '/dev/changed'})
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'check')

    def test_wrong_action_cannot_capture_guest_plan_inputs(self):
        session = self.session('metadata')
        self.assertTrue(hasattr(objects.InstanceDeviceMutation,
                                'startup_guest_inputs'))
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'guest_inputs')

    def test_old_compute_cannot_supply_new_guest_inputs(self):
        from nova.db.main import api as db
        session = self.session()
        service = db.service_get_by_host_and_binary(self.context, 'compute1',
                                                    'nova-compute')
        db.service_update(self.context, service['id'], {'version': 79})
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'guest_inputs')

    def test_old_conductor_object_cannot_serialize_materialization(self):
        self.assertEqual('1.18', objects.InstanceDeviceMutation.VERSION)
        self.assertRaises(exception.ObjectActionError,
            objects.InstanceDeviceMutation().obj_to_primitive,
            target_version='1.17')

    def test_old_topology_peer_cannot_drop_console_model(self):
        self.assertEqual('1.4', objects.InstanceLunTopology.VERSION)
        self.assertRaises(exception.ObjectActionError,
            objects.InstanceLunTopology().obj_to_primitive,
            target_version='1.3')

    def test_real_stop_owner_cannot_borrow_guest_phases(self):
        from nova.tests.unit.compute import test_lun_local_power
        from nova.compute import lun_local_power
        from nova.virt.libvirt import lun_guest
        record = test_lun_local_power.LocalPowerAdmissionTest.admit(
            self, 'stop', clean_shutdown=True)
        record = self.handoff(record, step='lifecycle_stop')
        session = lun_local_power.LocalPowerSession(self.context, record)
        for phase in ('guest_disk:disk', 'guest_serial:0'):
            self.assertRaises(exception.DeviceMutationConflict,
                              session.action, 'dispatch', phase, {})
        self.assertRaises(exception.DeviceMutationConflict,
                          lun_guest._capable, session)
        self.assertEqual({}, session.record['phases'])


class ProjectionTest(test.NoDBTestCase):
    def test_flat_raw_and_qcow2_projection_is_read_only(self):
        self.assertTrue(hasattr(imagebackend.Backend, 'guest_projection'))
        from nova.virt.libvirt import utils as libvirt_utils
        for fmt in ('raw', 'qcow2'):
            for cached in (False, True):
                with tempfile.TemporaryDirectory() as directory:
                    self.flags(instances_path=directory)
                    instance = objects.Instance(
                        uuid=test_lun_startup.uuids.disk)
                    path = libvirt_utils.get_instance_path(instance)
                    os.makedirs(path)
                    disk = os.path.join(path, 'disk')
                    with open(disk, 'w'):
                        pass
                    cache = os.path.join(path, 'disk.info')
                    if cached:
                        from oslo_serialization import jsonutils
                        with open(cache, 'w') as stream:
                            stream.write(jsonutils.dumps({disk: fmt}))
                    with mock.patch.object(imagebackend.Flat, '__init__',
                            side_effect=AssertionError('constructor')), \
                            mock.patch.object(imagebackend.images,
                                'qemu_img_info', return_value=mock.Mock(
                                    file_format=fmt)) as info:
                        backend, conf = imagebackend.Backend(
                            False).guest_projection(
                            instance, 'disk', 'flat',
                            dict(bus='virtio', type='disk', dev='vda'),
                            'none', {}, None, None)
                    self.assertEqual('flat', backend)
                    self.assertEqual(fmt, conf.driver_format)
                    self.assertEqual(not cached, info.called)
                    self.assertEqual(cached, os.path.exists(cache))
                    self.assertFalse(os.path.exists(cache + '.tmp'))

    def test_projection_materialization_writes_cache_only_in_constructor(self):
        from nova.virt.libvirt import utils as libvirt_utils
        from oslo_serialization import jsonutils
        for fmt in ('raw', 'qcow2'):
            for cached in (False, True):
                with tempfile.TemporaryDirectory() as directory:
                    self.flags(instances_path=directory)
                    instance = objects.Instance(
                        uuid=test_lun_startup.uuids.disk)
                    path = libvirt_utils.get_instance_path(instance)
                    os.makedirs(path)
                    disk = os.path.join(path, 'disk')
                    with open(disk, 'w'):
                        pass
                    cache = os.path.join(path, 'disk.info')
                    if cached:
                        with open(cache, 'w') as stream:
                            stream.write(jsonutils.dumps({disk: fmt}))
                    backend = imagebackend.Backend(False)
                    mapping = dict(bus='virtio', type='disk', dev='vda')
                    with mock.patch.object(imagebackend.images,
                        'qemu_img_info',
                            return_value=mock.Mock(file_format=fmt)):
                        selected, before = backend.guest_projection(instance,
                            'disk', 'flat', mapping, 'none', {}, None, None)
                        self.assertEqual(cached, os.path.exists(cache))
                        constructed = backend.by_name(instance, 'disk',
                            selected,
                            disk_info_mapping=mapping)
                        actual = constructed.libvirt_info('none', {})
                    self.assertEqual(before.to_xml(), actual.to_xml())
                    with open(cache) as stream:
                        self.assertEqual({disk: fmt}, jsonutils.loads(
                            stream.read()))

    def test_rbd_configdrive_flat_fallback_selected_without_constructor(self):
        from nova.virt.libvirt import utils as libvirt_utils
        with tempfile.TemporaryDirectory() as directory:
            self.flags(instances_path=directory)
            instance = objects.Instance(uuid=test_lun_startup.uuids.disk)
            path = libvirt_utils.get_instance_path(instance)
            os.makedirs(path)
            with open(os.path.join(path, 'disk.config'), 'w'):
                pass
            backend = imagebackend.Backend(False)
            mapping = dict(bus='ide', type='cdrom', dev='hda')
            with mock.patch.object(imagebackend.Rbd, '__init__',
                    side_effect=AssertionError('RBD constructor')), \
                    mock.patch.object(imagebackend.Flat, '__init__',
                    side_effect=AssertionError('Flat constructor')), \
                    mock.patch.object(imagebackend.rbd_utils, 'RBDDriver',
                    return_value=mock.Mock(exists=lambda *a: False)), \
                    mock.patch.object(imagebackend.images, 'qemu_img_info',
                    return_value=mock.Mock(file_format='raw')):
                selected, conf = backend.guest_projection(instance,
                    'disk.config',
                    'rbd', mapping, 'none', {}, None, None)
            self.assertEqual('flat', selected)
            self.assertEqual('raw', conf.driver_format)
            self.assertEqual('cdrom', conf.source_device)
            self.assertFalse(os.path.exists(os.path.join(path, 'disk.info')))
