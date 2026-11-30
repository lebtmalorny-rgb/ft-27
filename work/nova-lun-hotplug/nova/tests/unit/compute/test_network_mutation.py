# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

import copy
from types import SimpleNamespace
from unittest import mock

import fixtures
from testtools import content
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils

from nova.compute import api as compute_api
from nova.compute import device_mutation_repository as repository
from nova.compute import manager
from nova.compute import network_mutation
from nova.conductor import rpcapi as conductor_rpcapi
from nova import context
from nova.db.main import api as db
from nova.db.main import lun_hotplug
from nova.db.main import models
from nova import exception
from nova import objects
from nova.network import model as network_model
from nova.network import neutron
from nova import test
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
from nova.virt.libvirt import driver as libvirt_driver


class NetworkMutationTest(test.TestCase):
    def setUp(self):
        super().setUp()
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(self.context, dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', node='node1', vm_state='active', task_state=None,
            launched_at=timeutils.utcnow()))
        db.instance_info_cache_update(self.context, uuids.instance,
                                      {'network_info': '[]'})

        class CheckedWire(ConductorWire):
            def call(peer, *args, **kwargs):
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                    return super().call(*args, **kwargs)

        self.wire = CheckedWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance)
        self.api = object.__new__(compute_api.API)
        self.api._record_action_start = mock.Mock()
        self.api.compute_rpcapi = mock.Mock()
        self.api.network_api = mock.Mock()
        self.vif = dict(id=uuids.port)
        self.deliveries = []

        def send(context, instance, token_id, generation, step, *, wait):
            record = repository.get(context, token_id,
                instance_uuid=instance.uuid, project_id=instance.project_id)
            self.assertEqual('open', record['status'])
            self.assertIsNone(record['owner_id'])
            self.assertEqual(step, record['handoff']['next_step'])
            self.assertEqual(generation, record['handoff']['generation'])
            self.assertFalse(self.wire.active)
            self.deliveries.append((record, wait))
            return self.vif if wait else None

        self.transport = SimpleNamespace(
            require_network_contract=lambda context, host, version: version,
            execute_network_mutation=send)
        self.api._network_mutation_transport = self.transport

    def rows(self):
        with db.get_context_manager(self.context).reader.using(self.context):
            return self.context.session.query(models.InstanceDeviceMutation
                                              ).all()

    def lun(self):
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            return lun_hotplug.admit(context.get_admin_context(),
                uuids.instance, 'project', uuids.volume, 'attach', {},
                uuids.key, 'compute1', 'volume_hotplug')

    def invoke(self, kind):
        if kind == 'interface_attach':
            return self.api.attach_interface(self.context, self.instance,
                uuids.network, None, '192.0.2.8', tag='test')
        if kind == 'interface_detach':
            return self.api.detach_interface(self.context, self.instance,
                                             uuids.port)
        if kind == 'fixed_ip_add':
            return self.api.add_fixed_ip(self.context, self.instance,
                                         uuids.network)
        return self.api.remove_fixed_ip(self.context, self.instance,
                                       '2001:db8::8')

    def test_actual_producers_admit_before_call_or_cast(self):
        kinds = ('interface_attach', 'interface_detach', 'fixed_ip_add',
                 'fixed_ip_remove')
        for kind in kinds:
            result = self.invoke(kind)
            self.assertEqual(len(self.deliveries), len(self.rows()))
            self.assertTrue(self.deliveries, 'producer bypassed admission')
            row, wait = self.deliveries[-1]
            self.assertEqual(kind, row['kind'])
            self.assertEqual(kind == 'interface_attach', wait)
            self.assertEqual(self.vif if wait else None, result)
            self.assertRaises(exception.LunHotplugConflict, self.lun)
        self.assertFalse(self.api.compute_rpcapi.mock_calls)
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))

    def test_first_lun_wins_before_network_producer_effect(self):
        self.lun()
        for kind in ('interface_attach', 'interface_detach', 'fixed_ip_add',
                     'fixed_ip_remove'):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.invoke, kind)
        self.assertEqual([], self.deliveries)
        self.assertFalse(self.api.compute_rpcapi.mock_calls)
        self.assertEqual([], self.rows())

    def test_old_network_receiver_refuses_before_begin(self):
        self.transport.require_network_contract = lambda *args: 0
        self.assertRaises(exception.DeviceMutationUnsupported,
                          self.invoke, 'interface_attach')
        self.assertEqual([], self.rows())
        self.assertEqual([], self.deliveries)

    def fixed_ip_peer(self, error=None):
        self.port = dict(id=uuids.port, network_id=uuids.network,
            mac_address='fa:16:3e:00:00:08', device_id=uuids.instance,
            **{'binding:host_id': 'compute1', 'binding:vnic_type': 'normal',
               'binding:profile': {}, 'fixed_ips': [
                   dict(subnet_id=uuids.subnet, ip_address='2001:db8::8')]})
        self.updates = []

        def info(*args, **kwargs):
            subnet = network_model.Subnet(cidr='2001:db8::/64')
            for ip in self.port['fixed_ips']:
                subnet.add_ip(network_model.FixedIP(address=ip['ip_address']))
            net = network_model.Network(id=uuids.network, subnets=[subnet])
            return network_model.NetworkInfo([network_model.VIF(
                id=uuids.port, address=self.port['mac_address'],
                network=net, vnic_type='normal', type='ovs')])

        db.instance_info_cache_update(self.context, uuids.instance,
            {'network_info': info().json()})

        def update(port_id, body):
            self.assertFalse(self.wire.active)
            self.updates.append(copy.deepcopy((port_id, body)))
            self.assertRaises(exception.LunHotplugConflict, self.lun)
            if error:
                raise error
            self.port['fixed_ips'] = [dict(ip, ip_address=ip.get(
                'ip_address', '2001:db8::9')) for ip in body['port'][
                    'fixed_ips']]
            return {'port': copy.deepcopy(self.port)}

        self.client = SimpleNamespace(
            list_subnets=lambda **kw: {'subnets': [{'id': uuids.subnet}]},
            list_ports=lambda **kw: {'ports': [copy.deepcopy(self.port)]},
            update_port=update)
        self.stub_out('nova.network.neutron.get_client',
                      lambda context, admin=False: self.client)
        network = neutron.API()
        network._get_instance_nw_info = info
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.network_api = network
        compute._notify_about_instance_usage = mock.Mock()
        compute.driver = object.__new__(libvirt_driver.LibvirtDriver)
        xml = '<domain><uuid>%s</uuid><devices/></domain>' % uuids.instance
        compute.driver._host = SimpleNamespace(get_guest=lambda instance:
            SimpleNamespace(get_power_state=lambda host: 1,
                            get_xml_desc=lambda **kw: xml))
        self.compute = compute
        self.instance = objects.Instance.get_by_uuid(self.context,
            uuids.instance)

        def send(context, instance, token_id, generation, step, *, wait):
            # Deliver the cast now; production timing remains asynchronous.
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                return network_mutation.receive(compute, context, instance,
                    token_id, generation, step)
        self.transport.execute_network_mutation = send

    def test_fixed_ip_actual_helper_cache_and_noop_injection(self):
        self.fixed_ip_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.invoke('fixed_ip_add')
        self.assertEqual(1, len(self.updates))
        row = self.rows()[0]
        record = repository.get(self.context, row.id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('succeeded', record['status'])
        self.assertIn('cache_updated', record['phases'][
            'compute_fixed_ip_add']['local_receipts'])
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance)
        self.assertIn('2001:db8::9', actual.info_cache.network_info.json())
        self.assertEqual(
            2, self.compute._notify_about_instance_usage.call_count)

    def test_fixed_ip_timeout_never_tries_next_candidate_or_saves_cache(self):
        self.fixed_ip_peer(error=TimeoutError('lost update'))
        before = self.instance.info_cache.network_info.json()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.assertRaises(TimeoutError, self.invoke, 'fixed_ip_add')
        self.assertEqual(1, len(self.updates))
        row = self.rows()[0]
        record = repository.get(self.context, row.id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', record['phases'][
            'compute_fixed_ip_add']['state'])
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance)
        self.assertEqual(before, actual.info_cache.network_info.json())
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_fixed_ip_remove_success_and_failed_update_cannot_be_swallowed(
        self):
        self.fixed_ip_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.invoke('fixed_ip_remove')
        self.assertEqual([], self.port['fixed_ips'])
        self.assertEqual('succeeded', self.rows()[0].status)

    def test_fixed_ip_remove_timeout_is_unknown_without_cache_write(self):
        self.fixed_ip_peer(error=TimeoutError('lost remove'))
        before = self.instance.info_cache.network_info.json()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.assertRaises(TimeoutError, self.invoke, 'fixed_ip_remove')
        self.assertEqual(1, len(self.updates))
        self.assertEqual(before, objects.Instance.get_by_uuid(
            self.context, uuids.instance).info_cache.network_info.json())
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_fixed_ip_add_definite_rejection_uses_fresh_second_payload(self):
        from neutronclient.common import exceptions as neutron_exc
        self.fixed_ip_peer()
        original = self.client.update_port
        requests = []

        def update(port_id, payload):
            requests.append(copy.deepcopy(payload))
            if len(requests) == 1:
                raise neutron_exc.Conflict(status_code=409)
            return original(port_id, payload)
        self.client.update_port = update
        self.client.list_subnets = lambda **kw: {'subnets': [
            {'id': uuids.subnet2}, {'id': uuids.subnet}]}
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.invoke('fixed_ip_add')
        self.assertEqual(2, len(requests))
        self.assertNotIn({'subnet_id': uuids.subnet2},
                         requests[1]['port']['fixed_ips'])
        self.assertEqual('succeeded', self.rows()[0].status)

    def test_fixed_ip_cache_reply_replay_commits_once(self):
        from oslo_serialization import jsonutils
        self.fixed_ip_peer()
        replies = []

        def after(context_data, method, request, response):
            if jsonutils.loads(request).get(
                'objmethod') == 'write_network_cache':
                replies.append(self.wire.deliver(context_data, method,
                    request))
                self.assertEqual(jsonutils.loads(response),
                                 jsonutils.loads(replies[-1]))
        self.wire.after = after
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.invoke('fixed_ip_add')
        self.assertEqual(1, len(replies))
        record = repository.get(self.context, self.rows()[0].id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertEqual(1, len(record['phases']['compute_fixed_ip_add'][
            'local_receipts']))

    def test_fixed_ip_cache_and_receipt_roll_back_together(self):
        from nova.db.main import device_mutation as local
        self.fixed_ip_peer()
        before = self.instance.info_cache.network_info.json()
        original = local._cas

        def fail(context, row, changes):
            state = changes.get('phases', {}).get('compute_fixed_ip_add', {})
            if (state.get('state') == 'DISPATCHED' and
                    state.get('local_receipts')):
                raise RuntimeError('local receipt commit failed')
            return original(context, row, changes)
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch.object(
                            local, '_cas', side_effect=fail):
            self.assertRaises(RuntimeError, self.invoke, 'fixed_ip_add')
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance)
        self.assertEqual(before, actual.info_cache.network_info.json())
        record = repository.get(self.context, self.rows()[0].id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertNotIn('local_receipts',
            record['phases']['compute_fixed_ip_add'])

    def test_managed_fixed_ip_keeps_topology_revision(self):
        from oslo_serialization import jsonutils
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.virt.libvirt import device_mutation as descriptors
        self.fixed_ip_peer()
        xml = fixture.XML.replace(fixture.UUID, uuids.instance)
        snap = descriptors.snapshot(xml)
        machine = dict(snap['machine'],
            pci_controllers=snap['pci_controllers'],
            usb_controllers=snap['usb_controllers'])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(
                instance_uuid=uuids.instance, revision=7,
                machine=jsonutils.dumps(machine),
                controllers='[]', allocations='{}',
                preserved_devices=jsonutils.dumps(list(snap[
                    'devices'].values())),
                active_operation_id=None))
        self.compute.driver._host = SimpleNamespace(get_guest=lambda instance:
            SimpleNamespace(get_power_state=lambda host: 1,
                            get_xml_desc=lambda **kw: xml))
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.invoke('fixed_ip_add')
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance)
        self.assertEqual(7, topology.revision)
        self.assertEqual('succeeded', self.rows()[0].status)

    def test_fixed_ip_stale_remote_candidate_refuses_before_update(self):
        self.fixed_ip_peer()
        count = []
        original = self.client.list_ports

        def ports(**kwargs):
            count.append(1)
            result = original(**kwargs)
            if len(count) > 1:
                result['ports'][0]['mac_address'] = 'fa:16:3e:00:00:09'
            return result
        self.client.list_ports = ports
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.invoke, 'fixed_ip_add')
        self.assertEqual([], self.updates)

    def test_fixed_ip_wrong_payload_refuses_before_remote_update(self):
        self.fixed_ip_peer()
        original = network_mutation._NetworkInvocation.update_fixed_ip

        def wrong(scope, client, before, payload, subnet_id=None):
            return original(scope, client, before, [], subnet_id)

        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch.object(
                network_mutation._NetworkInvocation, 'update_fixed_ip', wrong):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.invoke, 'fixed_ip_add')
        self.assertEqual([], self.updates)

    def interface_peer(self):
        from lxml import etree
        from nova.virt.libvirt import config as vconfig
        from nova.virt.libvirt import vif as vif_driver
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.tests.unit.virt.libvirt.test_network_mutation import NIC
        self.stub_out('nova.virt.libvirt.driver.libvirt', fakelibvirt)
        save_metadata = (
            network_mutation._NetworkInvocation.save_interface_metadata)

        def metadata(scope, instance, before):
            self.addDetail('metadata-instance-fields', content.text_content(
                repr(sorted(instance.obj_what_changed()))))
            self.addDetail('metadata-flavor-fields', content.text_content(
                repr(sorted(instance.flavor.obj_what_changed()))))
            return save_metadata(scope, instance, before)
        self.useFixture(fixtures.MockPatchObject(
            network_mutation._NetworkInvocation, 'save_interface_metadata',
                metadata))
        self.fixed_ip_peer()
        db.instance_info_cache_update(self.context, uuids.instance,
                                      {'network_info': '[]'})
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        instance.flavor = objects.Flavor(name='test', memory_mb=512,
            vcpus=1, root_gb=1, ephemeral_gb=0, swap=0, extra_specs={})
        instance.old_flavor = instance.new_flavor = None
        instance.pci_requests = objects.InstancePCIRequests(
            requests=[], instance_uuid=instance.uuid)
        instance.save()
        self.instance = instance
        self.events = []
        self.xml = fixture.XML.replace(fixture.UUID, uuids.instance)
        driver = self.compute.driver
        driver.capabilities = dict(supports_attach_interface=True,
                                  supports_tagged_attach_interface=True)
        driver.network_binding_host_id = lambda *args: 'compute1'
        driver._sev_enabled = lambda *args: False
        driver.get_instance_driver_metadata = lambda *args: None
        driver._get_guest_config_meta = lambda *args: None
        vifs = object.__new__(vif_driver.LibvirtGenericVIFDriver)
        cfg = vconfig.LibvirtConfigGuestInterface()
        cfg.parse_dom(etree.fromstring(NIC))
        vifs.get_config = lambda *args: cfg
        vifs.plug = lambda *args: self.events.append('plug')
        vifs.unplug = lambda *args: self.events.append('unplug')
        driver.vif_driver = vifs

        def attach(config, **kwargs):
            self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(
                self.context, uuids.port))
            actual = objects.Instance.get_by_uuid(self.context, uuids.instance)
            self.assertEqual(uuids.port, actual.get_network_info()[0]['id'])
            self.events.append('native_attach')
            native = config.to_xml().replace('</interface>',
                '<address type="pci" domain="0x0000" bus="0x00" slot="0x07" '
                'function="0x0"/></interface>')
            self.xml = self.xml.replace('</devices>', native + '</devices>')

        driver._host = SimpleNamespace(get_guest=lambda instance:
            SimpleNamespace(get_power_state=lambda host: 1,
                get_xml_desc=lambda **kw: self.xml, attach_device=attach,
                set_metadata=lambda *args: self.events.append(
                    'guest_metadata')))
        network = self.compute.network_api
        network.create_resource_requests = lambda *args, **kwargs: (
            None, [], objects.RequestLevelParams())
        network._validate_requested_port_ids = lambda c, i, n, requests: (
            {}, list(requests))
        network._validate_requested_network_ids = lambda *args: {
            uuids.network: dict(id=uuids.network, subnets=[uuids.subnet],
                                port_security_enabled=False)}
        network._process_security_groups = lambda *args: []
        network._populate_neutron_extension_values = (
            lambda *args, **kwargs: None)
        network._populate_pci_mac_address = lambda *args: None
        network._update_port_dns_name = lambda *args: None
        network._has_resource_request = lambda *args: False
        self.client.create_port = lambda body: self._created_interface(body)
        self.client.update_port = lambda port_id, body: {'port': copy.deepcopy(
            self.port)}
        self.client.delete_port = lambda *args: self.events.append('delete')

    def _created_interface(self, body):
        self.events.append('create_port')
        self.assertEqual(uuids.instance, body['port']['device_id'])
        return {'port': copy.deepcopy(self.port)}

    def test_public_wire_interface_attach_returns_vif(self):
        from nova.compute import rpcapi
        from nova.tests.unit.compute.test_device_mutation_wire import (
            SerializedComputeWire)
        self.interface_peer()
        self.flags(device_mutation_enabled=True, group='compute')
        wire = SerializedComputeWire(self.compute)
        self.patch(rpcapi.ComputeAPI, 'router', property(lambda rpc: wire))
        self.api.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)
        del self.api._network_mutation_transport
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
                'nova.compute.utils.notify_about_instance_action'):
            result = self.api.attach_interface(
                self.context,
                self.instance,
                uuids.network,
                None,
                '2001:db8::8',
                tag='nic-role',
            )
        self.assertEqual(uuids.port, result['id'])
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertIn(('execute_device_mutation', 'interface_attach'),
                      wire.deliveries)
        self.assertEqual([], wire.queue)

    def test_actual_interface_attach_vif_cache_native_and_metadata(self):
        self.interface_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            result = self.api.attach_interface(self.context, self.instance,
                uuids.network, None, '2001:db8::8', tag='nic-role')
        self.assertEqual(uuids.port, result['id'])
        self.assertEqual(['create_port', 'plug', 'native_attach',
            'guest_metadata'],
                         self.events)
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance,
                                              expected_attrs=[
                                                  'device_metadata'])
        self.assertEqual('nic-role', actual.device_metadata.devices[0].tags[0])

    def detach_peer(self, lost=False, setup=None, prepare=None):
        from lxml import etree
        from nova.virt.libvirt import event as libvirt_event
        (setup or self.interface_peer)()
        if prepare:
            prepare()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port if setup else None,
                '2001:db8::8', tag='nic-role')
        self.events = []
        self.xml = self.xml.replace('<mac address="fa:16:3e:00:00:08"',
            '<alias name="net1"/><mac address="fa:16:3e:00:00:08"')
        self.client.show_port = lambda *args, **kwargs: {
            'port': copy.deepcopy(self.port)}
        self.client.show_network = lambda *args, **kwargs: {
            'network': dict(id=uuids.network, dns_domain='')}
        original_info = self.compute.network_api._get_instance_nw_info
        self.gone = False
        self.compute.network_api._get_instance_nw_info = (
            lambda *args, **kwargs: (
            network_model.NetworkInfo([]) if self.gone else original_info(
                *args,
                **kwargs)))
        self.compute.network_api.has_extended_resource_request_extension = (
            lambda *args: False)

        def delete(port):
            self.events.append('delete_port')
            self.gone = True
        self.client.delete_port = delete

        def detach(config, **kwargs):
            self.events.append('native_detach')
            root = etree.fromstring(self.xml.encode())
            for node in root.findall('./devices/interface'):
                if node.find('mac').get('address') == self.port['mac_address']:
                    root.find('devices').remove(node)
            self.xml = etree.tostring(root).decode()
            if lost:
                raise TimeoutError('native reply lost')
        guest = self.compute.driver._host.get_guest(self.instance)
        guest.detach_device = detach
        guest.has_persistent_configuration = lambda: True
        self.compute.driver._host = SimpleNamespace(get_guest=lambda i: guest)
        self.compute.driver._device_event_handler = SimpleNamespace(
            create_waiter=lambda *args: 'waiter',
                delete_waiter=lambda *args: None,
            wait=lambda *args, **kwargs: libvirt_event.DeviceRemovedEvent(
                uuids.instance, 'net1'))

    def test_actual_interface_detach_native_before_neutron_and_local_release(
        self):
        self.detach_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
        self.assertEqual(['native_detach', 'unplug', 'guest_metadata',
            'delete_port'],
                         self.events)
        self.assertIsNone(objects.VirtualInterface.get_by_uuid(self.context,
                                                               uuids.port))
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance,
                                              expected_attrs=[
                                                  'device_metadata'])
        self.assertEqual([], list(actual.get_network_info()))
        self.assertEqual([], actual.device_metadata.devices)
        self.assertTrue(all(row.status == 'succeeded' for row in self.rows()))

    def test_public_wire_interface_detach_is_delayed_and_idempotent(self):
        from nova.tests.unit.compute.test_device_mutation_wire import (
            install_wire,
        )

        self.detach_peer()
        wire = install_wire(self, self.api, self.compute,
                            '_network_mutation_transport')
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
                'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
            self.assertEqual([], self.events)
            self.assertEqual(1, len(wire.queue))
            self.flags(device_mutation_enabled=False, enable_lun_hotplug=False,
                       group='compute')
            self.assertRaises(exception.DeviceMutationConflict,
                self.compute._process_instance_vif_deleted_event,
                self.context, self.instance, uuids.port)
            self.assertEqual([], self.events)
            wire.deliver(wire.queue[0])
            before = list(self.events)
            wire.deliver(wire.queue[0])
        self.assertEqual(before, self.events)
        self.assertIsNone(objects.VirtualInterface.get_by_uuid(
            self.context, uuids.port))
        self.assertTrue(all(row.status == 'succeeded' for row in self.rows()))

    def test_native_interface_detach_loss_never_unplugs_or_deletes(self):
        self.detach_peer(lost=True)
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.detach_interface,
                              self.context, self.instance, uuids.port)
        self.assertEqual(['native_detach'], self.events)
        self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(self.context,
                                                                  uuids.port))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_created_binding_failure_never_deletes_under_attach_grant(self):
        self.interface_peer()
        self.port['binding:vif_type'] = 'binding_failed'
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(exception.PortBindingFailed,
                self.api.attach_interface, self.context, self.instance,
                uuids.network, None, '2001:db8::8', tag='nic-role')
        self.assertEqual(['create_port'], self.events)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_detach_delete_not_found_is_uncertain_not_local_release(self):
        from neutronclient.common import exceptions as neutron_exc
        self.detach_peer()

        def delete(port):
            self.events.append('delete_port')
            self.gone = True
            raise neutron_exc.NotFound(status_code=404)
        self.client.delete_port = delete
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(neutron_exc.NotFound, self.api.detach_interface,
                              self.context, self.instance, uuids.port)
        self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(self.context,
                                                                  uuids.port))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_queued_native_ovs_timeout_retains_worker_and_blocks_late_send(
        self):
        from eventlet import patcher
        from ovsdbapp import exceptions as ovs_exc
        from nova.virt.libvirt import network_adapters
        native = patcher.original('threading')
        self.interface_peer()
        scopes, queued, errors = [], [], []
        original = network_adapters.driver_for_interface

        def own(driver, scope):
            scopes.append(scope)
            result = original(driver, scope)

            def plug(*args):
                transaction = network_adapters.NativeTransaction(
                    SimpleNamespace(), SimpleNamespace(timeout=0.001,
                        queue_txn=lambda value: queued.append(value)), scope)
                transaction.commands = [mock.Mock()]
                transaction.commit()
            result.vif_driver._helper.plug = plug
            return result
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), \
                mock.patch.object(network_adapters, 'driver_for_interface',
                                  side_effect=own):
            self.assertRaises(ovs_exc.TimeoutException,
                self.api.attach_interface, self.context, self.instance,
                uuids.network, None, '2001:db8::8', tag='nic-role')
        self.assertEqual(1, len(queued))
        self.assertEqual(1, scopes[0]._workers)
        self.assertTrue(scopes[0].uncertain)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

        def late():
            try:
                queued[0].do_commit()
            except BaseException as ex:
                errors.append(ex)
        worker = native.Thread(target=late, daemon=True)
        worker.start()
        worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertIsInstance(errors[0], exception.DeviceMutationConflict)
        self.assertEqual(0, scopes[0]._workers)
        queued[0].commands[0].run_idl.assert_not_called()
        self.assertEqual(['create_port'], self.events)
        self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(self.context,
                                                                  uuids.port))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_native_ovs_worker_ack_and_callbacks_finish_actual_attach(self):
        from eventlet import patcher
        from ovs.db import idl
        from nova.virt.libvirt import network_adapters
        native = patcher.original('threading')
        self.interface_peer()
        threads, scopes, calls = [], [], []
        original = network_adapters.driver_for_interface

        def own(driver, scope):
            scopes.append(scope)
            result = original(driver, scope)

            def queue(transaction):
                def consume():
                    calls.append(('worker', native.get_ident()))
                    before = len(self.wire.calls)
                    self.assertRaises(exception.DeviceMutationConflict,
                        scope._checkpoint, 'write_network_cache')
                    self.assertEqual(before, len(self.wire.calls))
                    transaction.results.put(transaction.do_commit())
                worker = native.Thread(target=consume, daemon=True)
                threads.append(worker)
                worker.start()
                worker.join(2)
                self.assertFalse(worker.is_alive())

            def plug(*args):
                api = SimpleNamespace(idl=SimpleNamespace(
                    run=lambda: calls.append(('ack', native.get_ident()))),
                    _ovs=SimpleNamespace(cur_cfg=2,
                        increment=lambda name: None))
                txn = network_adapters.NativeTransaction(api,
                    SimpleNamespace(timeout=1, queue_txn=queue), scope)
                txn.commands = [SimpleNamespace(result='done',
                    run_idl=lambda t: calls.append(('command',
                        native.get_ident())),
                    post_commit=lambda t: calls.append(('callback',
                        native.get_ident())))]
                with mock.patch.object(idl, 'Transaction',
                    return_value=transaction):
                    self.assertEqual(['done'], txn.commit())
            result.vif_driver._helper.plug = plug
            return result
        transaction = SimpleNamespace(SUCCESS='success', UNCHANGED='unchanged',
            commit_block=mock.Mock(return_value='success'), abort=mock.Mock(),
            get_increment_new_value=lambda: 2)
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), \
                mock.patch.object(network_adapters, 'driver_for_interface',
                    side_effect=own):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, None, '2001:db8::8', tag='nic-role')
        self.assertEqual(['worker', 'command', 'callback', 'ack'],
            [x[0] for x in calls])
        self.assertTrue(all(x[1] != native.get_ident() for x in calls))
        self.assertEqual(0, scopes[0]._workers)
        self.assertFalse(scopes[0].uncertain)
        self.assertEqual('succeeded', self.rows()[0].status)
        transaction.abort.assert_not_called()

    def test_privsep_timeout_keeps_unknown_after_remote_helper_finishes(self):
        from eventlet import patcher
        from nova.privsep import network_mutation as privileged
        from nova.virt.libvirt import network_adapters
        native = patcher.original('threading')
        self.interface_peer()
        scopes, threads, errors = [], [], []
        resume, entered = native.Event(), native.Event()
        boundary = privileged.network_helper.args[0]
        original = network_adapters.driver_for_interface
        peer = mock.MagicMock()
        peer.__enter__.return_value = peer
        peer.link_lookup.side_effect = [[], [7]]

        def remote(*args, **kwargs):
            def consume():
                entered.set()
                if not resume.wait(2):
                    errors.append(RuntimeError('remote peer was not resumed'))
                    return
                try:
                    boundary(*args, **kwargs)
                except BaseException as error:
                    errors.append(error)
            worker = native.Thread(target=consume, daemon=True)
            threads.append(worker)
            worker.start()
            self.assertTrue(entered.wait(1))
            raise TimeoutError(
                'caller lost privsep reply; remote still active')

        def own(driver, scope):
            scopes.append(scope)
            result = original(driver, scope)
            result.vif_driver._helper.plug = (
                lambda *args: privileged.network_helper(
                'ovs', 'ensure_bridge', ('br-test',), {}))
            return result
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), \
                mock.patch.object(network_adapters, 'driver_for_interface',
                    side_effect=own), \
                mock.patch.object(privileged, 'network_helper',
                    side_effect=remote), \
                mock.patch.object(privileged.impl_pyroute2.iproute,
                    'IPRoute', return_value=peer), \
                mock.patch.object(privileged.ovs_net.os.path, 'exists',
                    return_value=False):
            try:
                self.assertRaises(TimeoutError, self.api.attach_interface,
                    self.context, self.instance, uuids.network, None,
                    '2001:db8::8', tag='nic-role')
                self.assertEqual(0, scopes[0]._workers)
                self.assertTrue(threads[0].is_alive())
                self.assertTrue(scopes[0].uncertain)
                self.assertRaises(exception.LunHotplugConflict, self.lun)
            finally:
                resume.set()
                for worker in threads:
                    worker.join(2)
            self.assertEqual([], errors)
            self.assertEqual(['add', 'set'],
                [c.args[0] for c in peer.link.call_args_list])
        self.assertEqual(['create_port'], self.events)
        self.assertEqual('needs_reconciliation', self.rows()[0].status)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def placement_peer(self, lost=False):
        from openstack.placement.v1 import _proxy
        from keystoneauth1 import session as ks_session
        from nova.tests.unit.network.test_mutation_adapters import (
            assert_sdk_deprecation)
        from oslo_serialization import jsonutils
        from requests import Response
        from nova.scheduler.client import report
        self.interface_peer()
        db.service_create(self.context, dict(host='compute1',
            binary='nova-compute',
                                            topic='compute', version=70))
        db.compute_node_create(self.context, dict(uuid=uuids.node,
            host='compute1', hypervisor_hostname='node1', vcpus=8,
                memory_mb=8192,
            local_gb=100, vcpus_used=0, memory_mb_used=0, local_gb_used=0,
            hypervisor_type='QEMU', hypervisor_version=8000000, cpu_info='{}'))
        self.port['device_id'] = ''
        self.port['binding:host_id'] = ''
        self.port['resource_request'] = dict(resources={
            'NET_BW_EGR_KILOBIT_PER_SEC': 3}, required=[])
        self.client.show_port = lambda *args, **kwargs: {
            'port': copy.deepcopy(self.port)}
        network = self.compute.network_api
        del network.create_resource_requests
        network.has_dns_extension = lambda *args, **kwargs: False
        del network._populate_neutron_extension_values
        self.api.network_api = network
        network._get_physnet_tunneled_info = lambda *args: ('physnet1', False)
        network.has_extended_resource_request_extension = lambda *args: False
        del network._has_resource_request
        network._validate_requested_port_ids = lambda c, i, n, requests: (
            {uuids.port: copy.deepcopy(self.port)}, list(requests))
        original_info = network._get_instance_nw_info

        def info(*args, **kwargs):
            result = original_info(*args, **kwargs)
            for vif in result:
                vif.update(profile=copy.deepcopy(self.port['binding:profile']),
                           preserve_on_delete=True)
            return result
        network._get_instance_nw_info = info

        def bind(port_id, body):
            self.events.append('bind_port')
            self.port.update(body['port'])
            return {'port': copy.deepcopy(self.port)}
        self.client.update_port = bind
        session = ks_session.Session()
        session.request = mock.Mock()
        session.get_project_id = mock.Mock(return_value='project')
        proxy = _proxy.Proxy(session=session, service_type='placement',
            endpoint_override='http://placement.invalid')
        assert_sdk_deprecation(self, proxy)
        proxy._connection = SimpleNamespace(cache_enabled=False,
            _global_request_id=None, _api_cache_keys=set())
        self.compute.reportclient = report.SchedulerReportClient(adapter=proxy)
        resources = {uuids.provider: {'resources': {
            'NET_BW_EGR_KILOBIT_PER_SEC': 3}}}
        self.compute.reportclient.get_allocation_candidates = lambda *args: (
            [dict(allocations=resources,
                mappings={uuids.port: [uuids.provider]})], {}, '1.28')
        self.allocations = dict(allocations={}, consumer_generation=5,
                               project_id='project', user_id='user')

        def io(url, method, **kwargs):
            self.assertFalse(self.wire.active)
            response = Response()
            if method == 'PUT':
                self.events.append('placement_put')
                self.assertEqual(0, kwargs['connect_retries'])
                self.assertEqual(0, kwargs['status_code_retries'])
                self.allocations = copy.deepcopy(kwargs['json'])
                if lost:
                    raise TimeoutError('lost allocation PUT')
                response.status_code = 204
                response._content = b''
            else:
                response.status_code = 200
                response._content = jsonutils.dumps(self.allocations).encode()
            return response
        session.request.side_effect = io
        self.placement_session = session

    def test_actual_preexisting_qos_interface_placement_before_bind(self):
        self.placement_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            result = self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual(uuids.port, result['id'])
        self.assertEqual(['placement_put', 'bind_port', 'plug',
            'native_attach',
                          'guest_metadata'], self.events)
        self.assertEqual('succeeded', self.rows()[0].status)

        record = repository.get(self.context, self.rows()[0].id,
            instance_uuid=uuids.instance, project_id='project')
        output = network_mutation.common.output(record,
            'compute_interface_attach')
        self.assertEqual(uuids.instance, output['placement']['consumer'])

    def test_qos_detach_unbinds_then_releases_exact_allocation(self):
        self.detach_peer(setup=self.placement_peer)
        original = self.client.update_port

        def unbind(*args):
            result = original(*args)
            self.gone = True
            return result
        self.client.update_port = unbind
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
        self.assertEqual(['native_detach', 'unplug', 'guest_metadata',
                          'bind_port', 'placement_put'], self.events)
        self.assertEqual({}, self.allocations['allocations'])
        self.assertEqual('', self.port['device_id'])
        self.assertIsNone(self.port['binding:host_id'])
        record = repository.get(self.context, self.rows()[-1].id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertFalse(network_mutation.common.output(record,
            'compute_interface_detach')['placement']['adding'])

    def test_lost_placement_put_never_binds_or_retries(self):
        self.placement_peer(lost=True)
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.attach_interface,
                self.context, self.instance, uuids.network, uuids.port,
                '2001:db8::8', tag='nic-role')
        self.assertEqual(['placement_put'], self.events)
        self.assertEqual(2, self.placement_session.request.call_count)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def pci_peer(self, parent=False, sibling=False, physical=False):
        from oslo_serialization import jsonutils
        from nova.compute import resource_tracker
        from nova.pci import manager as pci_manager
        self.placement_peer()
        self.port['resource_request'] = {}
        self.port['binding:vnic_type'] = (
            'direct-physical' if physical else 'direct')
        self.flags(device_spec=[jsonutils.dumps(dict(vendor_id='8086',
            product_id='10ed', physical_network='physnet1'))], group='pci')
        node = objects.ComputeNode.get_by_nodename(self.context, 'node1')
        self.pci_address = '0000:81:00.1'
        db.pci_device_update(self.context, node.id, self.pci_address, dict(
            uuid=uuids.pci, compute_node_id=node.id, address=self.pci_address,
            vendor_id='8086', product_id='10ed',
            dev_type='type-PF' if physical else 'type-VF',
            label='nic', status='available', extra_info='{}',
            parent_addr='0000:81:00.0' if parent else None))
        if parent:
            db.pci_device_update(self.context, node.id, '0000:81:00.0', dict(
                uuid=uuids.parent_pci, compute_node_id=node.id,
                address='0000:81:00.0', vendor_id='8086', product_id='10ed',
                dev_type='type-PF', label='parent', status='available',
                extra_info='{}'))
        if sibling:
            db.pci_device_update(self.context, node.id, '0000:81:00.2', dict(
                uuid=uuids.sibling_pci, compute_node_id=node.id,
                address='0000:81:00.2', vendor_id='8086', product_id='10ed',
                dev_type='type-VF', label='sibling', status='available',
                parent_addr='0000:81:00.0' if parent else None,
                    extra_info='{}'))
        tracker = pci_manager.PciDevTracker(self.context, node)
        self.compute.rt = object.__new__(resource_tracker.ResourceTracker)
        self.compute.rt.pci_tracker = tracker
        network = self.compute.network_api
        network.pci_whitelist = tracker.dev_filter
        network.has_dns_extension = lambda *args, **kwargs: False
        network._validate_requested_port_ids = lambda c, i, n, requests: (
            {self.port['id']: copy.deepcopy(self.port)}, list(requests))
        original_info = network._get_instance_nw_info

        def info(*args, **kwargs):
            result = original_info(*args, **kwargs)
            for vif in result:
                vif.update(id=self.port['id'],
                    address=self.port['mac_address'],
                    vnic_type=self.port['binding:vnic_type'],
                    type='hostdev_physical' if physical else 'hw_veb',
                    profile=copy.deepcopy(self.port['binding:profile']),
                    details={'vlan': 0}, preserve_on_delete=True)
            return result
        network._get_instance_nw_info = info
        vifs = self.compute.driver.vif_driver
        del vifs.get_config

    def test_actual_sriov_claim_and_allocation_have_typed_receipts(self):
        self.pci_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            result = self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual(uuids.port, result['id'])
        record = repository.get(self.context, self.rows()[0].id,
            instance_uuid=uuids.instance, project_id='project')
        receipts = record['phases']['compute_interface_attach'][
            'local_receipts']
        self.assertIn('pci_claimed', receipts)
        self.assertIn('pci_allocated', receipts)
        requests = objects.InstancePCIRequests.get_by_instance_uuid(
            self.context, uuids.instance)
        self.assertEqual(1, len(requests.requests))
        device = objects.PciDevice.get_by_dev_addr(self.context,
            self.compute.rt.pci_tracker.node_id, self.pci_address)
        self.assertEqual('allocated', device.status)
        self.assertEqual(requests.requests[0].request_id, device.request_id)

    def test_actual_sriov_detach_frees_exact_device_and_request(self):
        self.detach_peer(setup=self.pci_peer)
        original = self.client.update_port

        def unbind(*args):
            result = original(*args)
            self.gone = True
            return result
        self.client.update_port = unbind
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
        self.assertEqual(['native_detach', 'unplug', 'guest_metadata',
            'bind_port'],
                         self.events)
        device = objects.PciDevice.get_by_dev_addr(self.context,
            self.compute.rt.pci_tracker.node_id, self.pci_address)
        self.assertEqual('available', device.status)
        self.assertIsNone(device.instance_uuid)
        self.assertIsNone(device.request_id)
        requests = objects.InstancePCIRequests.get_by_instance_uuid(
            self.context, uuids.instance)
        self.assertEqual([], requests.requests)
        record = repository.get(self.context, self.rows()[-1].id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertIn('pci_freed',
            record['phases']['compute_interface_detach'][
            'local_receipts'])
        self.assertEqual('succeeded', record['status'])

    def test_pci_finish_rechecks_selected_device_and_request(self):
        self.pci_peer()
        original = network_mutation._action

        def action(context, record, method, **kwargs):
            if method == 'finish':
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
                    db.pci_device_update(context,
                        self.compute.rt.pci_tracker.node_id, self.pci_address,
                        {'request_id': uuids.other_request})
            return original(context, record, method, **kwargs)

        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), \
                mock.patch.object(
                                network_mutation, '_action',
                                    side_effect=action):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.attach_interface, self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual('open', self.rows()[0].status)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_pci_parent_transitions_preserve_unrelated_dirty_fields(self):
        self.pci_peer(parent=True)
        tracker = self.compute.rt.pci_tracker
        parent = next(d for d in tracker.pci_devs if d.dev_type == 'type-PF')
        device = next(d for d in tracker.pci_devs if d.dev_type == 'type-VF')
        parent.label = 'pending-parent-refresh'
        device.extra_info = {'pending': 'refresh'}
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertIn('label', parent.obj_what_changed())
        self.assertIn('extra_info', device.obj_what_changed())
        self.assertNotIn('status', device.obj_what_changed())
        stored_parent = objects.PciDevice.get_by_dev_addr(self.context,
            tracker.node_id, parent.address)
        stored_device = objects.PciDevice.get_by_dev_addr(self.context,
            tracker.node_id, device.address)
        self.assertEqual('parent', stored_parent.label)
        self.assertEqual({}, stored_device.extra_info)
        self.assertEqual(parent.status, stored_parent.status)
        self.assertEqual('allocated', stored_device.status)

    def storage_peer(self):
        from nova.compute import storage_mutation
        from nova.tests.unit.virt.libvirt import (
            test_device_mutation as fixture)
        from nova.virt.libvirt import storage_adapters
        db.instance_update(self.context, uuids.instance,
                           {'root_device_name': '/dev/vda'})
        self.instance.root_device_name = '/dev/vda'
        compute = copy.copy(self.compute)
        driver = copy.copy(compute.driver)
        compute.driver = driver
        driver.capabilities = dict(supports_multiattach=True,
                                  supports_tagged_attach_volume=True)

        def fallback(*args):
            raise NotImplementedError()
        driver.get_device_name_for_instance = fallback
        driver.get_volume_connector = lambda instance: {'host': 'compute1'}

        def attach(context, ci, instance, mountpoint, **kwargs):
            self.assertFalse(self.wire.active)
            self.events.append('disk_native')
            ci['data']['device_path'] = '/dev/sdb'
            disk = fixture.DISK.replace('type="file"', 'type="block"').replace(
                'file="/fake/volume"', 'dev="/dev/sdb"').replace(
                'domain="0" bus="0" slot="7" function="0"',
                'domain="0x0000" bus="0x00" slot="0x08" function="0x0"')
            self.xml = self.xml.replace('</devices>', disk + '</devices>')
            before = instance.device_metadata
            if self.storage_interleave:
                self.storage_interleave()
            instance.device_metadata = objects.InstanceDeviceMetadata(devices=[
                objects.DiskMetadata(serial=uuids.volume, tags=['data'],
                    bus=objects.PCIDeviceBus(address='0000:00:08.0'))])
            driver._test_scope.save_device_metadata(instance, before)
        driver.attach_volume = attach
        self.storage_interleave = None
        self.storage_queue = []

        def created(*args):
            self.assertRaises(exception.LunHotplugConflict, self.lun)
            return {'id': uuids.attachment}
        compute.volume_api = SimpleNamespace(
            check_availability_zone=lambda *args, **kwargs: None,
            get=lambda *args, **kw: dict(id=uuids.volume, size=4,
                                       multiattach=False),
            attachment_create_once=created,
            attachment_update_once=lambda *args: {'connection_info': dict(
                driver_volume_type='iscsi', serial=uuids.volume, data={})},
            attachment_complete_once=lambda *args: None)
        api = object.__new__(compute_api.API)
        api.volume_api = compute.volume_api
        api._record_action_start = lambda *args: None
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda c, h, v: v,
            reserve=compute._reserve_device_mutation,
            cast=lambda c, i, *args: self.storage_queue.append(args))

        def owned(underlying, scope):
            driver._test_scope = scope
            return driver
        self.useFixture(fixtures.MockPatchObject(storage_adapters,
            'driver_for_attach', side_effect=owned))
        self.useFixture(fixtures.MockPatch(
            'nova.compute.utils.notify_about_volume_attach_detach'))
        self.storage_api = api

        def receive():
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                return storage_mutation.receive(compute, self.context,
                    self.instance, *self.storage_queue[0])
        self.storage_receive = receive

    def _storage_network_interleave(self, storage_first, drift=False):
        self.interface_peer()
        self.storage_peer()
        network_receive = self.transport.execute_network_mutation
        network_queue = []
        self.transport.execute_network_mutation = lambda c, i, *args, **kw: (
            network_queue.append((args, kw)) or self.vif)
        self.storage_api._attach_volume(self.context, self.instance,
            dict(id=uuids.volume, multiattach=False), None, None, None,
                tag='data')
        self.api.attach_interface(self.context, self.instance, uuids.network,
                                  None, '2001:db8::8', tag='nic-role')
        self.assertEqual(2, len(repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project')))

        def network():
            args, kwargs = network_queue[0]
            return network_receive(self.context, self.instance, *args,
                **kwargs)

        def inner(call):
            self.assertRaises(exception.LunHotplugConflict, self.lun)
            if drift:
                self.xml = self.xml.replace('/dev/sdb', '/dev/wrong-target')
            result = call()
            self.assertEqual('succeeded', result['status'])
            self.assertEqual(1, len(repository.list_open(self.context,
                instance_uuid=uuids.instance, project_id='project')))
            self.assertRaises(exception.LunHotplugConflict, self.lun)

        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            if storage_first:
                self.storage_interleave = lambda: inner(network)
                if drift:
                    self.assertRaises(exception.DeviceMutationConflict,
                                      self.storage_receive)
                    self.assertRaises(exception.LunHotplugConflict, self.lun)
                    self.assertEqual(1, len(repository.list_open(self.context,
                        instance_uuid=uuids.instance, project_id='project')))
                    self.assertEqual('succeeded', self.rows()[1].status)
                    return
                result = self.storage_receive()
            else:
                guest = self.compute.driver._host.get_guest(self.instance)
                original = guest.attach_device

                def attach(*args, **kwargs):
                    inner(self.storage_receive)
                    return original(*args, **kwargs)
                guest.attach_device = attach
                # Both drivers share this guest's actual native XML peer.
                self.compute.driver._host.get_guest = lambda instance: guest
                result = network()
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['device_metadata', 'info_cache'])
        self.assertEqual([uuids.port],
            [v['id'] for v in actual.get_network_info()])
        self.assertEqual({'DiskMetadata', 'NetworkInterfaceMetadata'},
            {d.obj_name() for d in actual.device_metadata.devices})
        self.assertIn('/dev/sdb', self.xml)
        self.assertIn(self.port['mac_address'], self.xml)
        self.assertIsNotNone(self.lun())

    def test_actual_storage_finishes_while_independent_nic_is_open(self):
        self._storage_network_interleave(False)

    def test_actual_nic_finishes_while_independent_storage_is_open(self):
        self._storage_network_interleave(True)

    def test_actual_nic_completion_cannot_hide_storage_target_drift(self):
        self._storage_network_interleave(True, drift=True)

    def managed_peer(self, state=1, anchor=None):
        from oslo_serialization import jsonutils
        from nova.virt.libvirt import device_mutation as descriptors
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': {1: 'active', 3: 'paused',
                               4: 'stopped'}[state]})
        self.instance.vm_state = {1: 'active', 3: 'paused',
            4: 'stopped'}[state]
        snap = descriptors.snapshot(self.xml)
        machine = dict(snap['machine'],
            pci_controllers=snap['pci_controllers'],
                       usb_controllers=snap['usb_controllers'])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(
                instance_uuid=uuids.instance, revision=7,
                boot_policy_anchor=jsonutils.dumps(anchor) if anchor else None,
                machine=jsonutils.dumps(machine), controllers='[]',
                allocations='{}', active_operation_id=None,
                preserved_devices=jsonutils.dumps(list(snap[
                    'devices'].values()))))
        guest = self.compute.driver._host.get_guest(self.instance)
        guest.get_power_state = lambda host: state
        self.compute.driver._host.get_guest = lambda instance: guest

    def _managed_roundtrip(self, state, anchor=None):
        self.detach_peer(prepare=lambda: self.managed_peer(state, anchor))
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance)
        self.assertEqual(9, topology.revision)
        self.assertEqual(anchor, topology.boot_policy_anchor)
        self.assertNotIn('interface:' + self.port['mac_address'],
                         [d['identity'] for d in topology.preserved_devices])
        for row in self.rows():
            record = repository.get(self.context, row.id,
                instance_uuid=uuids.instance, project_id='project')
            output = network_mutation.common.output(record,
                network_mutation.network_contract.phase(record['kind']))
            self.assertEqual(['config'] if state == 4 else ['live', 'config'],
                             output['verification']['scopes'])

        from nova.tests.unit.compute.test_lun_startup import (
            assert_completed_descriptor_startup)
        assert_completed_descriptor_startup(
            self, self.context, self.instance, self.xml)

    def test_actual_descriptor_writers_preserve_consumed_anchor(self):
        from nova.tests.unit.compute.test_lun_boot_inputs import anchor
        # Fixture represents future terminal publication, not native evidence.
        self._managed_roundtrip(1, anchor=anchor())

    def test_managed_running_interface_roundtrip(self):
        self._managed_roundtrip(1)

    def test_managed_paused_interface_roundtrip(self):
        self._managed_roundtrip(3)

    def test_managed_stopped_interface_roundtrip(self):
        self._managed_roundtrip(4)

    def test_untracked_managed_attach_stops_before_neutron(self):
        self.interface_peer()
        self.managed_peer()
        with mock.patch('nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(exception.DeviceMutationConflict,
                self.compute._attach_interface, self.context, self.instance,
                uuids.network, None, '2001:db8::8', 'nic-role')
        self.assertEqual([], self.events)

    def test_forged_removal_proof_cannot_delete_local_vif(self):
        from oslo_serialization import jsonutils
        self.detach_peer()

        def forged(method, request):
            value = jsonutils.loads(request)
            if value.get('objmethod') == 'delete_network_vif':
                value['kwargs']['verification']['config_hash'] = 'a' * 64
            return jsonutils.dumps(value)
        self.wire.before = forged
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.detach_interface, self.context, self.instance,
                    uuids.port)
        self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(
            self.context, uuids.port))

    def test_cache_cannot_change_created_port_provenance(self):
        from oslo_serialization import jsonutils
        self.interface_peer()

        def forged(method, request):
            value = jsonutils.loads(request)
            if value.get('objmethod') == 'write_network_cache':
                value['kwargs']['target']['preserve_on_delete'] = True
            return jsonutils.dumps(value)
        self.wire.before = forged
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.attach_interface, self.context, self.instance,
                uuids.network, None, '2001:db8::8', tag='nic-role')
        self.assertEqual(['create_port'], self.events)

    def test_detach_rejects_wrong_remote_delete_target_before_send(self):
        self.detach_peer()
        original = neutron.API._delete_ports

        def wrong(api, client, instance, ports, **kwargs):
            return original(api, client, instance, [uuids.other_port],
                **kwargs)

        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), \
                mock.patch.object(
                                neutron.API, '_delete_ports', wrong):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.detach_interface, self.context, self.instance,
                    uuids.port)
        self.assertNotIn('delete_port', self.events)
        self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(
            self.context, uuids.port))

    def test_detach_missing_release_ack_keeps_local_vif(self):
        self.detach_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), \
                mock.patch.object(
                                neutron.API, '_delete_ports',
                                    return_value=None):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.detach_interface, self.context, self.instance,
                    uuids.port)
        self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(
            self.context, uuids.port))

    def test_independent_pci_nics_merge_cache_metadata_and_tracker_claims(
        self):
        self.pci_peer(parent=True, sibling=True)
        outer = self.port
        second = dict(copy.deepcopy(outer), id=uuids.port2,
                      mac_address='fa:16:3e:00:00:09')
        original_bind = self.client.update_port
        started = []

        def bind(port_id, body):
            if not started:
                started.append(True)
                tracker = self.compute.rt.pci_tracker
                outer_claim = tracker.claims[uuids.instance][0]
                self.port = second
                try:
                    self.api.attach_interface(self.context, self.instance,
                        uuids.network, uuids.port2, '2001:db8::8',
                            tag='second')
                finally:
                    self.port = outer
                self.assertEqual([outer_claim], tracker.claims[uuids.instance])
                self.assertEqual(1, len(tracker.allocations[uuids.instance]))
                self.assertRaises(exception.LunHotplugConflict, self.lun)
            return original_bind(port_id, body)
        self.client.update_port = bind
        guest = self.compute.driver._host.get_guest(self.instance)

        def attach(config, **kwargs):
            slot = '07' if config.mac_addr == outer['mac_address'] else '09'
            xml = config.to_xml().replace('</interface>',
                '<address type="pci" domain="0x0000" bus="0x00" slot="0x%s" '
                'function="0x0"/></interface>' % slot)
            self.xml = self.xml.replace('</devices>', xml + '</devices>')
        guest.attach_device = attach
        self.compute.driver._host.get_guest = lambda instance: guest
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='first')
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['info_cache', 'device_metadata', 'pci_requests'])
        self.assertEqual({uuids.port, uuids.port2},
                         {v['id'] for v in actual.get_network_info()})
        self.assertEqual({outer['mac_address'], second['mac_address']},
                         {d.mac for d in actual.device_metadata.devices})
        self.assertEqual({uuids.port, uuids.port2},
                         {
            r.requester_id for r in actual.pci_requests.requests})
        tracker = self.compute.rt.pci_tracker
        self.assertEqual([], tracker.claims[uuids.instance])
        self.assertEqual(2, len(tracker.allocations[uuids.instance]))
        self.assertTrue(all(r.status == 'succeeded' for r in self.rows()))

    def test_managed_direct_physical_refuses_before_any_effect(self):
        self.pci_peer()
        self.managed_peer()
        self.port['binding:vnic_type'] = 'direct-physical'
        self.port['binding:vif_type'] = 'unbound'
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(exception.DeviceMutationUnsupported,
                self.api.attach_interface, self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual([], self.events)
        record = repository.get(self.context, self.rows()[0].id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertEqual({}, record['phases'])
        device = objects.PciDevice.get_by_dev_addr(self.context,
            self.compute.rt.pci_tracker.node_id, self.pci_address)
        self.assertEqual('available', device.status)

    def test_managed_direct_hw_veb_remains_supported(self):
        self.pci_peer()
        self.managed_peer()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual(8, objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance).revision)

    def test_unmanaged_direct_physical_keeps_native_hostdev_success(self):
        self.pci_peer(physical=True)
        guest = self.compute.driver._host.get_guest(self.instance)

        def attach(config, **kwargs):
            xml = config.to_xml().replace('</hostdev>',
                '<address type="pci" domain="0x0000" bus="0x00" slot="0x07" '
                'function="0x0"/></hostdev>')
            self.xml = self.xml.replace('</devices>', xml + '</devices>')
        guest.attach_device = attach
        self.compute.driver._host.get_guest = lambda instance: guest
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), mock.patch(
                                'nova.pci.utils.get_mac_by_pci_address',
                                return_value=self.port['mac_address']):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='physical')
        self.assertEqual('succeeded', self.rows()[0].status)
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance,
                                             expected_attrs=[
                                                 'device_metadata'])
        self.assertEqual(['physical'], actual.device_metadata.devices[0].tags)

    def test_all_pci_network_checkpoints_replay_exactly_on_conductor(self):
        from oslo_serialization import jsonutils
        self.pci_peer()
        replies = []
        writers = {'write_network_pci', 'write_network_vif',
                   'write_network_cache', 'write_network_metadata'}

        def replay(context_data, method, request, response):
            value = jsonutils.loads(request)
            if value.get('objmethod') in writers:
                self.assertEqual(jsonutils.loads(response), jsonutils.loads(
                    self.wire.deliver(context_data, method, request)))
                replies.append(value['objmethod'])
        self.wire.after = replay
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual(5, len(replies))
        self.assertEqual(2, replies.count('write_network_pci'))

    def _checkpoint_rollback(self, checkpoint, detach=False):
        from nova.db.main import device_mutation as local
        if detach:
            self.detach_peer(setup=self.pci_peer)
            original_unbind = self.client.update_port

            def unbind(*args):
                result = original_unbind(*args)
                self.gone = True
                return result
            self.client.update_port = unbind
        else:
            self.pci_peer()
        original = local._cas
        phase = ('compute_interface_detach' if detach else
                 'compute_interface_attach')

        def fail(context, row, changes):
            state = changes.get('phases', {}).get(phase, {})
            if state.get(
                'state') == 'DISPATCHED' and checkpoint in state.get(
                    'local_receipts', {}):
                raise RuntimeError('atomic checkpoint failed')
            return original(context, row, changes)
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'), \
                mock.patch.object(local, '_cas', side_effect=fail):
            if detach:
                self.assertRaises(RuntimeError, self.api.detach_interface,
                    self.context, self.instance, uuids.port)
            else:
                self.assertRaises(RuntimeError, self.api.attach_interface,
                    self.context, self.instance, uuids.network, uuids.port,
                    '2001:db8::8', tag='nic-role')
        record = repository.get(self.context, self.rows()[-1].id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertNotIn(checkpoint,
            record['phases'][phase].get('local_receipts', {}))
        device = objects.PciDevice.get_by_dev_addr(self.context,
            self.compute.rt.pci_tracker.node_id, self.pci_address)
        self.assertEqual('allocated' if detach else (
            'available' if checkpoint == 'pci_claimed' else 'claimed'),
                device.status)
        vif_exists = objects.VirtualInterface.get_by_uuid(self.context,
            uuids.port) is not None
        self.assertEqual(
            checkpoint == 'vif_deleted' if detach else checkpoint not in (
            'pci_claimed', 'vif_created'), vif_exists)
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['info_cache', 'device_metadata'])
        self.assertEqual(
            checkpoint != 'pci_freed' if detach else checkpoint in (
            'metadata_updated', 'pci_allocated'),
                bool(actual.get_network_info()))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_pci_claim_receipt_rolls_back(self):
        self._checkpoint_rollback('pci_claimed')

    def test_vif_creation_receipt_rolls_back(self):
        self._checkpoint_rollback('vif_created')

    def test_nic_cache_receipt_rolls_back(self):
        self._checkpoint_rollback('cache_updated')

    def test_nic_metadata_receipt_rolls_back(self):
        self._checkpoint_rollback('metadata_updated')

    def test_pci_allocation_receipt_rolls_back(self):
        self._checkpoint_rollback('pci_allocated')

    def test_vif_deletion_receipt_rolls_back(self):
        self._checkpoint_rollback('vif_deleted', detach=True)

    def test_nic_cache_removal_receipt_rolls_back(self):
        self._checkpoint_rollback('cache_updated', detach=True)

    def test_pci_free_receipt_rolls_back(self):
        self._checkpoint_rollback('pci_freed', detach=True)
        tracker = self.compute.rt.pci_tracker
        selected = next(d for d in tracker.pci_devs
                        if d.address == self.pci_address)
        self.assertEqual('allocated', selected.status)
        self.assertIn(selected, tracker.allocations[uuids.instance])
        self.assertNotIn(selected, tracker.stats.get_free_devs())

    def test_overlapping_pending_port_requests_have_one_effectful_winner(self):
        self.placement_peer()
        self.port['resource_request'] = {}
        deliver = self.transport.execute_network_mutation
        queued = []
        self.transport.execute_network_mutation = lambda c, i, *args, **kw: (
            queued.append((args, kw)) or self.vif)
        for unused in range(2):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            args, kwargs = queued[0]
            first = deliver(self.context, self.instance, *args, **kwargs)
            self.assertEqual('succeeded', first['status'])
            before = self.events[:]
            args, kwargs = queued[1]
            self.assertRaises(exception.DeviceMutationConflict, deliver,
                self.context, self.instance, *args, **kwargs)
        self.assertEqual(before, self.events)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_lost_create_reply_never_replays_or_creates_local_vif(self):
        self.interface_peer()

        def create(body):
            self.events.append('create_port')
            raise TimeoutError('created remotely, reply lost before port ID')
        self.client.create_port = create
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.attach_interface,
                self.context, self.instance, uuids.network, None,
                '2001:db8::8', tag='nic-role')
            row = self.rows()[0]
            record = repository.get(self.context, row.id,
                instance_uuid=uuids.instance, project_id='project')
            self.assertEqual(record, network_mutation.receive(self.compute,
                self.context, self.instance, row.id,
                    record['owner_generation'],
                'interface_attach'))
        self.assertEqual(['create_port'], self.events)
        self.assertIsNone(objects.VirtualInterface.get_by_uuid(
            self.context, uuids.port))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_lost_cache_reply_retains_receipt_without_native_or_replay(self):
        from oslo_serialization import jsonutils
        self.interface_peer()

        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get(
                'objmethod') == 'write_network_cache':
                self.wire.after = None
                raise TimeoutError('cache committed, reply lost')
        self.wire.after = lose
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.attach_interface,
                self.context, self.instance, uuids.network, None,
                '2001:db8::8', tag='nic-role')
            record = repository.get(self.context, self.rows()[0].id,
                instance_uuid=uuids.instance, project_id='project')
            self.assertEqual(record, network_mutation.receive(self.compute,
                self.context, self.instance, record['id'],
                    record['owner_generation'],
                'interface_attach'))
        self.assertIn('cache_updated',
            record['phases']['compute_interface_attach']['local_receipts'])
        self.assertEqual(['create_port'], self.events)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_lost_finish_reply_replays_saved_result_without_effect(self):
        from oslo_serialization import jsonutils
        self.interface_peer()

        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'finish':
                self.wire.after = None
                raise TimeoutError('finish committed, reply lost')
        self.wire.after = lose
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.attach_interface,
                self.context, self.instance, uuids.network, None,
                '2001:db8::8', tag='nic-role')
            record = repository.get(self.context, self.rows()[0].id,
                instance_uuid=uuids.instance, project_id='project')
            before = self.events[:]
            self.assertEqual(record, network_mutation.receive(self.compute,
                self.context, self.instance, record['id'],
                    record['owner_generation'],
                'interface_attach'))
        self.assertEqual('succeeded', record['status'])
        self.assertEqual(before, self.events)
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))

    def test_revoked_pending_sender_cannot_dispatch(self):
        self.interface_peer()
        queued = []
        self.transport.execute_network_mutation = lambda c, i, *args, **kw: (
            queued.append(args) or self.vif)
        self.api.attach_interface(self.context, self.instance,
            uuids.network, None, '2001:db8::8', tag='nic-role')
        record = repository.get(self.context, queued[0][0],
            instance_uuid=uuids.instance, project_id='project')
        cancelled = repository.revoke_no_inflight(self.context, record['id'],
            expected_revision=record['revision'],
            expected_owner=network_mutation.mutation.owner(record),
                action_key=uuids.revoke)
        self.assertEqual('cancelled', cancelled['status'])
        self.assertIsNotNone(self.lun())
        self.assertRaises(exception.DeviceMutationConflict,
            network_mutation.receive,
            self.compute, self.context, self.instance, *queued[0])
        self.assertEqual([], self.events)

    def test_forged_instance_save_fields_refuse_metadata_checkpoint(self):
        self.interface_peer()
        original = self.compute.driver._build_device_metadata

        def forged(context, instance):
            result = original(context, instance)
            instance.display_name = 'unrelated-forged-write'
            return result
        self.compute.driver._build_device_metadata = forged
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.attach_interface, self.context, self.instance,
                uuids.network, None, '2001:db8::8', tag='nic-role')
        self.assertNotIn('guest_metadata', self.events)
        actual = objects.Instance.get_by_uuid(self.context, uuids.instance)
        self.assertNotEqual('unrelated-forged-write', actual.display_name)

    def test_checkpoint_rejects_stale_owner_revision_and_pci_identity(self):
        from oslo_serialization import jsonutils
        self.pci_peer()
        checked = []

        def before(method, request):
            value = jsonutils.loads(request)
            if value.get('objmethod') == 'write_network_pci':
                for field in ('owner', 'revision', 'device', 'request'):
                    forged = copy.deepcopy(value)
                    kwargs = forged['kwargs']
                    if field == 'owner':
                        kwargs['owner']['id'] = uuids.wrong_owner
                    elif field == 'revision':
                        kwargs['expected_revision'] -= 1
                    elif field == 'device':
                        kwargs['pci']['device']['uuid'] = uuids.wrong_pci
                    else:
                        kwargs['pci']['request'][
                            'requester_id'] = uuids.wrong_port
                    self.assertRaises(exception.DeviceMutationConflict,
                        self.wire.deliver,
                            jsonutils.dumps(self.context.to_dict()),
                        method, jsonutils.dumps(forged))
                    checked.append(field)
            return request
        self.wire.before = before
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual(8, len(checked))

    def _detach_uncertainty(self, stage):
        self.detach_peer(
            setup=self.placement_peer if stage != 'delete' else None)
        original = self.client.update_port

        def update(port_id, body):
            result = original(port_id, body)
            if stage == 'unbind' or (stage == 'dns' and
                'dns_name' in body['port']):
                raise TimeoutError('remote %s reply lost' % stage)
            self.gone = True
            return result
        self.client.update_port = update
        if stage == 'dns':
            self.compute.network_api.has_dns_extension = lambda *a, **kw: True
            self.client.show_network = lambda *a, **kw: {
                'network': {'id': uuids.network, 'dns_domain': 'example.org'}}
        elif stage == 'delete':
            def delete(port_id):
                self.events.append('delete_port')
                raise TimeoutError('delete completed, reply lost')
            self.client.delete_port = delete
        elif stage == 'placement':
            io = self.placement_session.request.side_effect

            def lost(url, method, **kwargs):
                result = io(url, method, **kwargs)
                if method == 'PUT':
                    raise TimeoutError('allocation release reply lost')
                return result
            self.placement_session.request.side_effect = lost
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.detach_interface,
                self.context, self.instance, uuids.port)
        self.assertEqual(1, self.events.count('native_detach'))
        if stage != 'placement':
            self.assertIsNotNone(objects.VirtualInterface.get_by_uuid(
                self.context, uuids.port))
            self.assertNotIn('placement_put', self.events)
        else:
            self.assertEqual(1, self.events.count('placement_put'))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_lost_delete_retains_local_resources(self):
        self._detach_uncertainty('delete')

    def test_lost_unbind_retains_local_resources(self):
        self._detach_uncertainty('unbind')

    def test_lost_dns_reset_retains_local_resources(self):
        self._detach_uncertainty('dns')

    def test_lost_placement_release_does_not_repeat_put(self):
        self._detach_uncertainty('placement')

    def test_guest_metadata_failure_never_compensates_native_attach(self):
        self.interface_peer()
        guest = self.compute.driver._host.get_guest(self.instance)
        guest.set_metadata = mock.Mock(side_effect=TimeoutError(
            'guest metadata reply lost'))
        self.compute.driver._host.get_guest = lambda instance: guest
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.attach_interface,
                self.context, self.instance, uuids.network, None,
                '2001:db8::8', tag='nic-role')
        self.assertEqual(['create_port', 'plug', 'native_attach'], self.events)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_dispatched_token_blocks_node_change_before_cache_checkpoint(self):
        from oslo_serialization import jsonutils
        self.fixed_ip_peer()
        original_cache = objects.InstanceInfoCache.get_by_instance_uuid(
            self.context, uuids.instance).network_info.json()

        def before(method, request):
            if jsonutils.loads(request).get(
                'objmethod') == 'write_network_cache':
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
                    db.instance_update(self.context, uuids.instance,
                                       {'node': 'other-node'})
            return request
        self.wire.before = before
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.add_fixed_ip, self.context, self.instance,
                    uuids.network)
        self.assertEqual(original_cache,
            objects.InstanceInfoCache.get_by_instance_uuid(
                self.context, uuids.instance).network_info.json())
        self.assertEqual(1, len(self.updates))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_fixed_ip_remove_updates_only_first_matching_port(self):
        self.fixed_ip_peer()
        second = dict(copy.deepcopy(self.port), id=uuids.second_port,
                      mac_address='fa:16:3e:00:00:09')
        self.client.list_ports = lambda **kw: {
            'ports': [copy.deepcopy(self.port), copy.deepcopy(second)]}
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.api.remove_fixed_ip(self.context, self.instance,
                '2001:db8::8')
        self.assertEqual([uuids.port], [port for port, body in self.updates])
        self.assertEqual('2001:db8::8', second['fixed_ips'][0]['ip_address'])

    def test_detach_receipts_replay_and_wait_retains_exclusive_target_grant(
        self):
        from oslo_serialization import jsonutils
        self.detach_peer(setup=self.pci_peer)
        original_update = self.client.update_port
        original_wait = self.compute.driver._device_event_handler.wait
        replies, waits = [], []

        def unbind(*args):
            result = original_update(*args)
            self.gone = True
            return result

        def replay(context_data, method, request, response):
            name = jsonutils.loads(request).get('objmethod')
            if name in ('delete_network_vif', 'write_network_cache',
                        'write_network_pci'):
                self.assertEqual(jsonutils.loads(response), jsonutils.loads(
                    self.wire.deliver(context_data, method, request)))
                replies.append(name)

        def wait(*args, **kwargs):
            record = repository.list_open(self.context,
                instance_uuid=uuids.instance, project_id='project')[0]
            owner = network_mutation.mutation.owner(record)
            self.assertRaises(exception.LunHotplugConflict, self.lun)
            self.assertRaises(exception.DeviceMutationConflict,
                repository.revoke_no_inflight, self.context, record['id'],
                expected_revision=record['revision'], expected_owner=owner,
                action_key=uuids.revoke)
            self.assertRaises(exception.DeviceMutationConflict,
                repository.handoff, self.context, record['id'],
                expected_revision=record['revision'], owner=owner,
                next_role='compute', next_host='compute1',
                next_step='interface_detach')
            before = list(self.events)
            duplicate = network_mutation.receive(self.compute, self.context,
                self.instance, record['id'], owner['generation'],
                'interface_detach')
            self.assertEqual(record, duplicate)
            self.assertEqual(before, self.events)
            waits.append(record['id'])
            return original_wait(*args, **kwargs)
        self.client.update_port = unbind
        self.compute.driver._device_event_handler.wait = wait
        self.wire.after = replay
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
        self.assertEqual(1, len(waits))
        self.assertEqual(['delete_network_vif', 'write_network_cache',
                          'write_network_pci'], replies)
        self.assertTrue(all(row.status == 'succeeded' for row in self.rows()))
        self.assertIsNotNone(self.lun())

    def _unmanaged_roundtrip(self, state):
        def prepare():
            value = {3: 'paused', 4: 'stopped'}[state]
            db.instance_update(self.context, uuids.instance,
                {'vm_state': value})
            self.instance.vm_state = value
            guest = self.compute.driver._host.get_guest(self.instance)
            guest.get_power_state = lambda host: state
            original = guest.attach_device

            def attach(config, **kwargs):
                self.assertEqual(state != 4, kwargs['live'])
                self.assertTrue(kwargs['persistent'])
                return original(config, **kwargs)
            guest.attach_device = attach
            self.compute.driver._host.get_guest = lambda instance: guest
        self.detach_peer(prepare=prepare)
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
        self.assertRaises(exception.LunHotplugNotFound,
            objects.InstanceLunTopology.get_by_instance_uuid,
            self.context, uuids.instance)
        for row in self.rows():
            record = repository.get(self.context, row.id,
                instance_uuid=uuids.instance, project_id='project')
            output = network_mutation.common.output(record,
                network_mutation.network_contract.phase(record['kind']))
            self.assertEqual(['config'] if state == 4 else ['live', 'config'],
                             output['verification']['scopes'])

    def test_unmanaged_paused_roundtrip(self):
        self._unmanaged_roundtrip(3)

    def test_unmanaged_stopped_roundtrip(self):
        self._unmanaged_roundtrip(4)

    def test_lost_pci_free_receipt_retains_tracker_allocation(self):
        from oslo_serialization import jsonutils
        self.detach_peer(setup=lambda: self.pci_peer(parent=True))
        original = self.client.update_port

        def unbind(*args):
            result = original(*args)
            self.gone = True
            return result

        def lost(context_data, method, request, response):
            value = jsonutils.loads(request)
            if (value.get('objmethod') == 'write_network_pci' and
                    value['kwargs']['stage'] == 'freed'):
                raise TimeoutError('PCI free committed, receipt lost')
        self.client.update_port = unbind
        self.wire.after = lost
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(TimeoutError, self.api.detach_interface,
                self.context, self.instance, uuids.port)
        tracker = self.compute.rt.pci_tracker
        selected = next(d for d in tracker.pci_devs
                        if d.address == self.pci_address)
        self.assertEqual('allocated', selected.status)
        self.assertIn(selected, tracker.allocations[uuids.instance])
        self.assertNotIn(selected, tracker.stats.get_free_devs())
        self.assertNotIn(selected.parent_device, tracker.stats.get_free_devs())
        actual = objects.PciDevice.get_by_dev_addr(self.context,
            tracker.node_id, self.pci_address)
        self.assertEqual('available', actual.status)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def _distinct_neutron_views(self):
        from neutronclient.common import exceptions as neutron_exc
        admin = self.client
        tenant = copy.copy(admin)
        self.auth_reads = []
        self.context = context.RequestContext(
            user_id='user', project_id='project', roles=['member'],
            auth_token='tenant-token', is_admin=False)

        def show(port_id, **kwargs):
            self.auth_reads.append('tenant')
            if getattr(self, 'deny_tenant_port', False):
                raise neutron_exc.Unauthorized()
            port = copy.deepcopy(self.port)
            port.pop('resource_request', None)
            return {'port': port}

        def admin_show(port_id, **kwargs):
            self.auth_reads.append('admin')
            port = copy.deepcopy(self.port)
            if getattr(self, 'drift_admin_port', False) and (
                    self.auth_reads.count('admin') > 1):
                port['resource_request']['resources'][
                    'NET_BW_EGR_KILOBIT_PER_SEC'] += 1
            return {'port': port}
        tenant.show_port = show
        admin.show_port = admin_show

        def client(context, admin=False):
            return self.client if admin else tenant
        self.stub_out('nova.network.neutron.get_client', client)
        return lambda context, scope, admin=False: client(context, admin)

    def test_tenant_qos_attach_seals_admin_projection_after_tenant_read(self):
        self.placement_peer()
        client = self._distinct_neutron_views()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        side_effect=client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            result = self.api.attach_interface(self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual(uuids.port, result['id'])
        self.assertEqual('tenant', self.auth_reads[0])
        self.assertIn('admin', self.auth_reads)
        self.assertEqual(['placement_put', 'bind_port', 'plug',
            'native_attach',
                          'guest_metadata'], self.events)

    def test_tenant_qos_detach_seals_admin_projection_and_unbinds(self):
        self.detach_peer(setup=self.placement_peer)
        original = self.client.update_port

        def unbind(*args):
            result = original(*args)
            self.gone = True
            return result
        self.client.update_port = unbind
        client = self._distinct_neutron_views()
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        side_effect=client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.api.detach_interface(self.context, self.instance, uuids.port)
        self.assertEqual('tenant', self.auth_reads[0])
        self.assertEqual({}, self.allocations['allocations'])
        self.assertEqual(['native_detach', 'unplug', 'guest_metadata',
                          'bind_port', 'placement_put'], self.events)

    def test_tenant_port_denial_precedes_admin_or_protected_effects(self):
        self.placement_peer()
        self._distinct_neutron_views()
        self.deny_tenant_port = True
        self.assertRaises(exception.Forbidden, self.api.attach_interface,
            self.context, self.instance, uuids.network, uuids.port,
            '2001:db8::8', tag='nic-role')
        self.assertEqual(['tenant'], self.auth_reads)
        self.assertEqual([], self.events)
        self.assertEqual([], self.rows())

    def test_admin_projection_drift_refuses_before_placement_or_native(self):
        self.placement_peer()
        client = self._distinct_neutron_views()
        self.drift_admin_port = True
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        side_effect=client), mock.patch(
            'nova.compute.utils.notify_about_instance_action'):
            self.assertRaises(exception.DeviceMutationConflict,
                self.api.attach_interface, self.context, self.instance,
                uuids.network, uuids.port, '2001:db8::8', tag='nic-role')
        self.assertEqual([], self.events)
        self.assertEqual(2, self.auth_reads.count('admin'))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_deleted_event_uses_native_and_receipts_without_neutron_mutation(
            self):
        from nova.compute import pvs_events
        self.detach_peer()
        self.compute._pvs_mutation_transport = SimpleNamespace(
            require_pvs_contract=lambda *args: 1,
            wake_pvs_events=lambda *args: None)
        self.compute.volume_api = mock.Mock()
        self.client.delete_port = mock.Mock()
        self.client.update_port = mock.Mock()
        with mock.patch.object(pvs_events, 'cell_identity',
                               return_value=uuids.cell), mock.patch(
                'nova.compute.utils.notify_about_instance_action'):
            queued = self.compute._process_instance_vif_deleted_event(
                self.context, self.instance, uuids.port)
            result = pvs_events.receive(self.compute, self.context,
                                        self.instance, queued['id'])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['native_detach', 'unplug',
                         'guest_metadata'], self.events)
        self.client.delete_port.assert_not_called()
        self.client.update_port.assert_not_called()
        self.assertIsNone(objects.VirtualInterface.get_by_uuid(self.context,
                                                               uuids.port))
        self.assertEqual([], list(objects.Instance.get_by_uuid(self.context,
            self.instance.uuid).get_network_info()))

    def deleted_event(self):
        from nova.compute import pvs_events
        self.compute._pvs_mutation_transport = SimpleNamespace(
            require_pvs_contract=lambda *args: 1,
            wake_pvs_events=lambda *args: None,
        )
        self.client.delete_port = mock.Mock()
        self.client.update_port = mock.Mock()
        with mock.patch.object(
            pvs_events, 'cell_identity', return_value=uuids.cell
        ):
            return self.compute._process_instance_vif_deleted_event(
                self.context, self.instance, uuids.port)

    def receive_deleted(self, queued):
        from nova.compute import pvs_events

        with (
            mock.patch.object(
                pvs_events, 'cell_identity', return_value=uuids.cell
            ),
            mock.patch('nova.compute.utils.notify_about_instance_action'),
        ):
            return pvs_events.receive(
                self.compute,
                self.context,
                self.instance,
                queued['id'])

    def test_deleted_qos_event_releases_exact_retained_allocation(self):
        self.detach_peer(setup=self.placement_peer)
        result = self.receive_deleted(self.deleted_event())
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['native_detach', 'unplug', 'guest_metadata',
                          'placement_put'], self.events)
        self.assertEqual({}, self.allocations['allocations'])
        self.client.delete_port.assert_not_called()
        self.client.update_port.assert_not_called()

    def test_deleted_pci_event_frees_exact_device_and_request(self):
        self.detach_peer(setup=self.pci_peer)
        result = self.receive_deleted(self.deleted_event())
        self.assertEqual('succeeded', result['status'])
        device = objects.PciDevice.get_by_dev_addr(self.context,
            self.compute.rt.pci_tracker.node_id, self.pci_address)
        self.assertEqual('available', device.status)
        self.assertIsNone(device.instance_uuid)
        self.client.delete_port.assert_not_called()
        self.client.update_port.assert_not_called()

    def test_deleted_event_native_timeout_preserves_cache_and_never_replays(
            self):
        self.detach_peer(lost=True)
        queued = self.deleted_event()
        self.assertRaises(TimeoutError, self.receive_deleted, queued)
        observed = self.receive_deleted(queued)
        self.assertEqual(
            'UNKNOWN',
            observed['phases']['compute_network_vif_deleted']['state'])
        self.assertEqual(['native_detach'], self.events)
        self.assertIsNotNone(
            objects.VirtualInterface.get_by_uuid(self.context, uuids.port))
        self.assertEqual(1, len(objects.Instance.get_by_uuid(self.context,
            self.instance.uuid).get_network_info()))
        self.client.delete_port.assert_not_called()
        self.client.update_port.assert_not_called()

    def test_deleted_event_cache_change_before_admission_is_stale(self):
        self.detach_peer()
        queued = self.deleted_event()
        db.instance_info_cache_update(
            self.context, self.instance.uuid, {'network_info': '[]'})
        result = self.receive_deleted(queued)
        self.assertEqual('stale', result['status'])
        self.assertEqual([], self.events)
        self.assertIsNotNone(
            objects.VirtualInterface.get_by_uuid(self.context, uuids.port))

    def test_deleted_event_on_completed_topology_updates_exact_nic_only(self):
        self.detach_peer(prepare=lambda: self.managed_peer())
        before = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, self.instance.uuid)
        result = self.receive_deleted(self.deleted_event())
        after = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, self.instance.uuid)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(before.revision + 1, after.revision)
        identity = 'interface:' + self.port['mac_address']
        self.assertEqual(
            [d for d in before.preserved_devices if d['identity'] != identity],
            after.preserved_devices,
        )
        self.assertEqual(before.allocations, after.allocations)

    def independent_extension_peer(self):
        """Share real manager/driver with NIC and disk deterministic I/O."""
        from lxml import etree
        from nova.tests.unit.compute.test_pvs_mutation import PvsMutationTest
        self.detach_peer()
        compute = self.compute
        native = compute.driver._host.get_guest(self.instance)
        PvsMutationTest.extension_peer(self, enqueue=False)
        extended = self.compute.driver._host.get_guest(self.instance)
        disk = etree.fromstring(self.extension_xml.encode()).find(
            './devices/disk/target[@dev="sdb"]/..')
        self.xml = self.xml.replace(
            '</devices>', etree.tostring(disk).decode() + '</devices>'
        )
        compute.volume_api = self.compute.volume_api
        compute.driver._volume_api = compute.volume_api
        compute.driver.volume_drivers = {}
        compute.driver.capabilities['supports_extend_volume'] = True
        compute._pvs_mutation_transport = self.compute._pvs_mutation_transport
        native.get_block_device = extended.get_block_device
        native.get_all_disks = extended.get_all_disks
        self.compute = compute

    def complete_independent_nic_and_extension(self, deleted, extension_first):
        import eventlet
        from nova.compute import pvs_events
        from nova.compute import storage_mutation
        self.independent_extension_peer()
        extension = pvs_events.enqueue_direct(
            self.compute,
            self.context,
            self.instance,
            'volume-extended',
            uuids.volume,
        )
        nic = self.deleted_event() if deleted else None
        completed = []

        def extend():
            result = pvs_events.receive(self.compute, self.context,
                                        self.instance, extension['id'])
            self.assertEqual('succeeded', result['status'])
            completed.append('extension')

        def detach():
            if deleted:
                result = pvs_events.receive(self.compute, self.context,
                                            self.instance, nic['id'])
                self.assertEqual('succeeded', result['status'])
            else:
                self.api.detach_interface(self.context, self.instance,
                                          uuids.port)
            completed.append('nic')

        # Interleave on the owner thread after the outer native helper returns
        # but before its typed proof/receipt. Both rows remain admitted here;
        # all actual admission, helpers, observation and receipt paths run.
        module = network_mutation if extension_first else storage_mutation
        method = 'observations' if extension_first else '_observations'
        original = getattr(module, method)
        calls = []

        def observe(*args):
            calls.append(None)
            if len(calls) == 2:
                (extend if extension_first else detach)()
            return original(*args)

        with (
            mock.patch.object(module, method, side_effect=observe),
            mock.patch(
                'nova.network.mutation_adapters.neutron_client',
                return_value=self.client,
            ),
            mock.patch('nova.compute.utils.notify_about_instance_action'),
            eventlet.Timeout(3, RuntimeError('independent helper blocked')),
        ):
            (detach if extension_first else extend)()
        self.assertEqual(['extension', 'nic'] if extension_first else
                         ['nic', 'extension'], completed)
        self.assertEqual([('sdb', 2 * 1024 ** 3)], self.resizes)
        self.assertEqual(1, self.events.count('native_detach'))
        self.assertEqual(
            2,
            objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.volume, self.instance.uuid
            ).volume_size,
        )
        self.assertIsNone(objects.VirtualInterface.get_by_uuid(
            self.context, uuids.port))
        for row in self.rows():
            self.assertEqual('succeeded', row.status)
        record = repository.get(
            self.context,
            extension['id'],
            instance_uuid=self.instance.uuid,
            project_id='project',
        )
        baseline = record['phases']['compute_volume_extended']['intent'][
            'arguments']['baseline']
        self.assertEqual(
            'target_v1', baseline['snapshot']['ordinary']['proof_mode'])

    def test_extension_completes_before_ordinary_nic_receipt(self):
        self.complete_independent_nic_and_extension(False, True)

    def test_ordinary_nic_completes_before_extension_receipt(self):
        self.complete_independent_nic_and_extension(False, False)

    def test_extension_completes_before_deleted_nic_receipt(self):
        self.complete_independent_nic_and_extension(True, True)

    def test_deleted_nic_completes_before_extension_receipt(self):
        self.complete_independent_nic_and_extension(True, False)

    def ordinary_port_claim(self, kind, **request):
        from oslo_utils import uuidutils
        from nova.tests.unit.db.main import test_device_mutation as fixture
        return repository.begin(
            self.context,
            uuidutils.generate_uuid(),
            instance_uuid=self.instance.uuid,
            project_id='project',
            kind=kind,
            request=dict(version=1, **request),
            admitted_host='compute1',
            initial_owner=fixture.API_OWNER,
        )[0]

    def admit_deleted(self, queued):
        return objects.InstanceDeviceMutation.admit_pvs_event(
            self.context, queued['id'], queued['revision'],
            dict(id=uuids.receiver, host=self.instance.host), uuids.cell)

    def test_deleted_port_claims_are_symmetric_and_exact(self):
        self.detach_peer()
        queued = self.deleted_event()
        first = self.ordinary_port_claim(
            'interface_detach', port_id=uuids.port2)
        self.assertTrue(self.admit_deleted(queued)[1])
        second = self.ordinary_port_claim(
            'interface_detach', port_id=uuids.port3)
        self.assertNotEqual(first['id'], second['id'])
        self.assertRaises(
            exception.DeviceMutationConflict,
            self.ordinary_port_claim,
            'interface_detach',
            port_id=uuids.port,
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            self.ordinary_port_claim,
            'fixed_ip_add',
            network_id=uuids.network,
        )

    def test_unresolved_fixed_ip_claim_blocks_deleted_event(self):
        self.detach_peer()
        queued = self.deleted_event()
        self.ordinary_port_claim('fixed_ip_add', network_id=uuids.network)
        observed, won = self.admit_deleted(queued)
        self.assertFalse(won)
        self.assertEqual('waiting', observed['status'])

    def test_same_port_ordinary_claim_blocks_deleted_event(self):
        self.detach_peer()
        queued = self.deleted_event()
        self.ordinary_port_claim('interface_detach', port_id=uuids.port)
        self.assertFalse(self.admit_deleted(queued)[1])

    def test_deleted_event_respects_all_sealed_fixed_ip_candidates(self):
        self.fixed_ip_peer(error=TimeoutError('pending remote mutation'))
        second = dict(self.port, id=uuids.port2,
                      mac_address='fa:16:3e:00:00:09')
        self.client.list_ports = lambda **kw: {'ports': [self.port, second]}
        with mock.patch('nova.network.mutation_adapters.neutron_client',
                        return_value=self.client):
            self.assertRaises(TimeoutError, self.invoke, 'fixed_ip_add')
        row = repository.get(
            self.context,
            self.rows()[0].id,
            instance_uuid=self.instance.uuid,
            project_id='project',
        )
        ports = row['phases']['compute_fixed_ip_add']['intent']['arguments'][
            'ports']
        self.assertEqual({uuids.port, uuids.port2}, {p['id'] for p in ports})
        from nova.compute import pvs_events
        self.compute._pvs_mutation_transport = SimpleNamespace(
            require_pvs_contract=lambda *args: 1,
            wake_pvs_events=lambda *args: None)
        with mock.patch.object(pvs_events, 'cell_identity',
                               return_value=uuids.cell):
            for port in (uuids.port, uuids.port2):
                queued = pvs_events.enqueue_direct(
                    self.compute,
                    self.context,
                    self.instance,
                    'network-vif-deleted',
                    port,
                )
                self.assertFalse(self.admit_deleted(queued)[1])
            other = pvs_events.enqueue_direct(
                self.compute,
                self.context,
                self.instance,
                'network-vif-deleted',
                uuids.port3,
            )
        self.assertTrue(self.admit_deleted(other)[1])
