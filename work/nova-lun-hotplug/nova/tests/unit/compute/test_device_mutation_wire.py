# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import rpcapi
from nova import exception
from nova import test


class DeviceMutationWireTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.client = mock.Mock()
        self.client.prepare.return_value = self.client
        self.api = object.__new__(rpcapi.ComputeAPI)
        self.patch(rpcapi.ComputeAPI, 'router', property(
            lambda api: SimpleNamespace(client=lambda context: self.client)))
        self.instance = SimpleNamespace(host='compute1', uuid=uuids.instance)

    def test_typed_rpc_exists_and_preserves_call_cast_contract(self):
        self.assertTrue(hasattr(self.api, 'execute_device_mutation'))
        for step in ('reserve_bdm', 'attach', 'detach', 'interface_attach',
                     'interface_detach', 'swap', 'snapshot_create',
                     'snapshot_delete', 'share_allow', 'share_deny'):
            self.client.reset_mock()
            self.api.execute_device_mutation(
                mock.sentinel.context, self.instance, uuids.token, 3, step
            )
            self.client.prepare.assert_called_once_with(server='compute1',
                                                        version='6.7')
            method = (self.client.call if step in (
                'reserve_bdm', 'interface_attach') else self.client.cast)
            method.assert_called_once_with(
                mock.sentinel.context,
                'execute_device_mutation',
                instance=self.instance,
                token_id=uuids.token,
                handoff_generation=3,
                step=step,
            )

    def test_old_rpc_refuses_without_prepare_or_send(self):
        self.assertTrue(hasattr(self.api, 'execute_device_mutation'))
        self.client.can_send_version.return_value = False
        self.assertRaises(
            exception.DeviceMutationUnsupported,
            self.api.execute_device_mutation,
            mock.sentinel.context,
            self.instance,
            uuids.token,
            3,
            'attach',
        )
        self.client.prepare.assert_not_called()

    def test_unknown_steps_and_bool_generation_never_send(self):
        self.assertTrue(hasattr(self.api, 'execute_device_mutation'))
        for generation, step in ((True, 'attach'), (3, 'reboot_instance')):
            self.assertRaises(
                exception.DeviceMutationConflict,
                self.api.execute_device_mutation,
                mock.sentinel.context,
                self.instance,
                uuids.token,
                generation,
                step,
            )
        self.client.prepare.assert_not_called()

    def test_pvs_advertisement_requires_extension_signature_contract(self):
        from nova.compute import device_mutation_wire as wire
        from nova.virt.libvirt import driver
        from nova.virt.libvirt import storage_adapters
        self.flags(device_mutation_enabled=True, group='compute')
        compute = SimpleNamespace(driver=object.__new__(driver.LibvirtDriver))
        self.patch(wire.repository, 'require_pvs', lambda context: 1)
        self.patch(storage_adapters, 'qualify_extension', mock.Mock(
            side_effect=exception.DeviceMutationUnsupported()))
        self.assertRaises(exception.DeviceMutationUnsupported,
            wire.qualify, compute, mock.sentinel.context, 'pvs', 1)


class SerializedComputeWire:
    """Actual compute receiver/OVO; transport is the only replacement."""

    def __init__(self, compute):
        from nova.objects import base
        self.compute = compute
        self.serializer = base.NovaObjectSerializer()
        self.queue = []
        self.deliveries = []

    def client(self, context):
        return self

    def can_send_version(self, version):
        return version == '6.7'

    def prepare(self, **kwargs):
        if kwargs != dict(server=self.compute.host, version='6.7'):
            raise AssertionError(kwargs)
        return self

    def packet(self, context, method, kwargs):
        from oslo_serialization import jsonutils
        return (jsonutils.dumps(context.to_dict()), method, jsonutils.dumps(
            self.serializer.serialize_entity(context, kwargs)))

    def deliver(self, packet):
        from oslo_serialization import jsonutils
        from nova import context as nova_context
        from nova.db.main import api as db
        ctx, method, args = packet
        context = nova_context.RequestContext.from_dict(jsonutils.loads(ctx))
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            arguments = self.serializer.deserialize_entity(
                context, jsonutils.loads(args))
            self.deliveries.append((method, arguments.get('step')))
            result = getattr(self.compute, method)(context, **arguments)
            response = jsonutils.dumps(self.serializer.serialize_entity(
                context, result))
            return self.serializer.deserialize_entity(
                context, jsonutils.loads(response)
            )

    def call(self, context, method, **kwargs):
        return self.deliver(self.packet(context, method, kwargs))

    def cast(self, context, method, **kwargs):
        self.queue.append(self.packet(context, method, kwargs))


def install_wire(testcase, api, compute, *attributes, queue=None):
    testcase.flags(device_mutation_enabled=True, group='compute')
    wire = SerializedComputeWire(compute)
    testcase.patch(rpcapi.ComputeAPI, 'router', property(lambda rpc: wire))
    api.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)
    if queue is not None:
        original = wire.cast

        def cast(context, method, **kwargs):
            original(context, method, **kwargs)
            queue.append((kwargs['token_id'], kwargs['handoff_generation'],
                          kwargs['step']))
        wire.cast = cast
    for attribute in attributes:
        if hasattr(api, attribute):
            delattr(api, attribute)
    return wire
