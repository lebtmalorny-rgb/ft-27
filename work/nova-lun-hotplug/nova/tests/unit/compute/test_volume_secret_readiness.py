# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

from types import SimpleNamespace
from unittest import mock

from nova import context
from nova import exception
from nova import test
from nova.virt.libvirt import driver
from nova.compute import device_mutation_wire as wire
from nova.compute import storage_mutation


class SecretReadinessTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        self.transport = SimpleNamespace(require_storage_contract=lambda *a: 1)
        self.flags(device_mutation_enabled=True, group='compute')

    def test_old_custom_transport_refuses_before_admission(self):
        self.assertRaises(exception.DeviceMutationUnsupported,
            storage_mutation.preflight, self.context, self.transport,
            'compute1', secret=True)

    def test_current_target_family_requires_current_published_service(self):
        compute = SimpleNamespace(host='compute1',
            driver=object.__new__(driver.LibvirtDriver))
        with mock.patch('nova.objects.Service.get_by_compute_host',
                return_value=SimpleNamespace(version=82)):
            self.assertEqual(1, wire.qualify(compute, self.context,
                                            'volume_secret', 1))

    def test_old_published_service_cannot_advertise_new_target_code(self):
        compute = SimpleNamespace(host='compute1',
            driver=object.__new__(driver.LibvirtDriver))
        with mock.patch('nova.objects.Service.get_by_compute_host',
                return_value=SimpleNamespace(version=81)):
            self.assertRaises(exception.DeviceMutationUnsupported,
                wire.qualify, compute, self.context, 'volume_secret', 1)

    def test_offloaded_path_needs_no_host_secret_capability(self):
        storage_mutation.preflight(self.context, self.transport, None, secret=True)

    def test_attributes_path_needs_no_secret_capability(self):
        storage_mutation.preflight(self.context, self.transport, 'compute1')


class SecretWireReadinessTest(test.TestCase):
    def setUp(self):
        super().setUp()
        from nova.compute import manager
        from nova.conductor import rpcapi as conductor_rpcapi
        from nova.db.main import api as db
        from nova import objects
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        from nova.tests.unit.compute.test_device_mutation_wire import SerializedComputeWire
        self.context = context.get_admin_context()
        self.flags(device_mutation_enabled=True, group='compute')
        db.service_create(self.context, dict(host='compute1', binary='nova-compute',
            topic='compute', version=objects.service.SERVICE_VERSION))
        self.conductor = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.conductor):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.compute = object.__new__(manager.ComputeManager)
        self.compute.host = 'compute1'
        self.compute.driver = object.__new__(driver.LibvirtDriver)
        self.peer = SerializedComputeWire(self.compute)
        from nova.compute import rpcapi
        self.patch(rpcapi.ComputeAPI, 'router', property(lambda api: self.peer))
        self.transport = wire.Transport(object.__new__(rpcapi.ComputeAPI))
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)

    def preflight(self):
        storage_mutation.preflight(self.context, self.transport, 'compute1', secret=True)

    def refused_before_attach_effects(self, error):
        from nova.compute import device_mutation_repository as repository
        from oslo_utils.fixture import uuidsentinel as uuids
        api = SimpleNamespace(volume_api=mock.Mock())
        instance = SimpleNamespace(host='compute1')
        with mock.patch.object(repository, 'begin') as begin:
            self.assertRaises(error, storage_mutation.attach,
                api, self.context, instance, dict(id=uuids.volume), None,
                None, None, None, False, False, self.transport)
            begin.assert_not_called()
        self.assertEqual([], api.volume_api.mock_calls)

    def test_current_actual_target_and_conductor_advertise_before_attach(self):
        self.preflight()
        self.assertIn(('object_class_action_versions', 'require_volume_secret_contract'),
                      self.conductor.calls)
        self.assertEqual(2, len(self.peer.deliveries))

    def test_old_actual_target_unknown_family_refuses_before_attach(self):
        original = self.compute.require_device_mutation_contract

        def old(context, family, version):
            if family == 'volume_secret':
                raise exception.DeviceMutationUnsupported()
            return original(context, family, version)
        self.compute.require_device_mutation_contract = old
        self.refused_before_attach_effects(exception.DeviceMutationUnsupported)
        self.assertEqual(1, len(self.peer.deliveries))

    def test_wrong_target_reply_refuses_before_attach(self):
        self.compute.require_device_mutation_contract = lambda *a, **kw: True
        self.refused_before_attach_effects(exception.DeviceMutationUnsupported)

    def test_old_published_target_service_refuses_before_attach(self):
        from nova.db.main import api as db
        from nova.db.main import models
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).filter_by(
                    host='compute1').update({'version': 81})
        self.refused_before_attach_effects(exception.DeviceMutationUnsupported)

    def test_old_conductor_object_refuses_before_target_or_attach(self):
        from nova.objects import base
        from oslo_versionedobjects import exception as ovo_exception

        class OldObject(base.NovaObject):
            VERSION = '1.19'

            @classmethod
            def obj_name(cls):
                return 'InstanceDeviceMutation'
        self.conductor.server_registry = dict(base.NovaObjectRegistry.obj_classes())
        self.conductor.server_registry['InstanceDeviceMutation'] = [OldObject]
        self.refused_before_attach_effects(ovo_exception.IncompatibleObjectVersion)
        self.assertEqual([], self.peer.deliveries)
