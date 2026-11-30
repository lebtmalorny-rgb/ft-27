# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Ordinary API-to-native tests, with no topology producer or managed fixture."""
import copy
import os
from unittest import mock

import fixtures
from lxml import etree
from oslo_serialization import jsonutils
from oslo_utils import timeutils

from nova import exception
from nova import objects
from nova.compute import api
from nova.compute import manager
from nova.compute import rpcapi
from nova.db.main import api as db
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
from nova.tests.unit.virt.libvirt import test_driver
from nova.virt import fake
from nova.virt.libvirt import driver as libvirt_driver
from nova.virt.libvirt import guest
from nova.virt.libvirt import utils as libvirt_utils
from nova.virt.libvirt import vif as libvirt_vif

# Preserve actual consumers before LibvirtFixture's deliberately inert network
# patch. Only the named network fixture restores them, with external I/O leaves.
_CACHE_WRITE = db.instance_info_cache_update
_TOPOLOGY_GET = objects.InstanceLunTopology.get_by_instance_uuid


_VIF_CONSUMERS = {name: getattr(libvirt_vif.LibvirtGenericVIFDriver, name)
                  for name in ('_plug_os_vif', '_unplug_os_vif')}


class OrdinaryDomain:
    def __init__(self, xml, effects):
        self.xml, self.effects = xml, effects
        self.raw, self.run_id, self.saved = 5, None, False

    def UUIDString(self):
        return etree.fromstring(self.xml.encode()).findtext('uuid')

    def ID(self):
        return self.run_id if self.run_id is not None else -1

    def XMLDesc(self, flags=0):
        root = etree.fromstring(self.xml.encode())
        if self.run_id is not None and flags == 0:
            root.set('id', str(self.run_id))
            if hasattr(self, 'cpu_response'):
                self.cpu_response(root)
        return etree.tostring(root, encoding='unicode')

    def info(self):
        return self.raw, 0, 0, 0, 0

    def isActive(self):
        return int(self.raw in (1, 3))

    def isPersistent(self):
        return 1

    def hasManagedSaveImage(self, flags):
        return int(self.saved)

    def managedSaveRemove(self, flags):
        self.effects.append('save_remove')
        self.saved = False
        return 0

    def destroy(self):
        self.effects.append('destroy')
        self.raw, self.run_id = 5, None
        return 0

    def createWithFlags(self, flags):
        paused = bool(flags & libvirt_driver.libvirt.VIR_DOMAIN_START_PAUSED)
        self.effects.append('launch_paused' if paused else 'launch')
        self.raw, self.run_id = (3 if paused else 1), 23
        return 0

    def resume(self):
        self.effects.append('resume')
        self.raw = 1
        return 0


class OrdinaryLocalRootTest(test_driver.LibvirtConnTestCase):
    USES_DB = True

    def setUp(self):
        super().setUp()
        self.flags(host='compute1')
        self.flags(device_mutation_enabled=True, group='compute')
        self.flags(images_type='flat', virt_type='kvm', group='libvirt')
        self.flags(enabled=False, group='serial_console')
        self.test_instance.update(host='compute1', node='node1',
            ephemeral_gb=0, root_gb=1, architecture='x86_64',
            root_device_name='/dev/vda')
        prototype = objects.Instance(**copy.deepcopy(self.test_instance))
        prototype.flavor = objects.Flavor(id=1, name='ordinary', memory_mb=512,
            vcpus=1, root_gb=1, ephemeral_gb=0, swap=0, extra_specs={})
        data = {k: prototype.get(k) for k in (
            'uuid', 'project_id', 'user_id', 'host', 'node', 'image_ref',
            'kernel_id', 'ramdisk_id', 'os_type', 'vm_mode', 'config_drive',
            'root_gb', 'ephemeral_gb', 'architecture', 'root_device_name')}
        data.update(vm_state='stopped', power_state=4, task_state=None,
                    launched_at=timeutils.utcnow())
        db.instance_create(self.context, data)
        db.instance_extra_update_by_uuid(self.context, prototype.uuid, dict(
            flavor=jsonutils.dumps(dict(cur=prototype.flavor.obj_to_primitive(),
                                        old=None, new=None))))
        db.instance_system_metadata_update(self.context, prototype.uuid,
            dict(image_hw_machine_type='pc-i440fx-2.11'), False)
        db.service_create(self.context, dict(host='compute1',
            binary='nova-compute', topic='compute',
            version=objects.service.SERVICE_VERSION))
        bind_test_cell(self, prototype.uuid)
        self.instance = objects.Instance.get_by_uuid(self.context,
            prototype.uuid, expected_attrs=['flavor', 'system_metadata'])
        path = libvirt_utils.get_instance_path(self.instance)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, 'disk'), 'w'):
            pass
        self.stub_out('nova.virt.libvirt.imagebackend.images.qemu_img_info',
                      lambda *a: mock.Mock(file_format='raw'))
        self.driver = libvirt_driver.LibvirtDriver(fake.FakeVirtAPI(), True)
        self.driver._disk_cachemode = 'writeback'
        self.domains, self.effects, self.deliveries = [], [], []
        connection = self.driver._host.get_connection()
        connection.defineXML = self.define
        self.driver._host.get_connection = lambda: connection
        self.selected_cpu_peer()
        self.driver._host.get_guest = self.lookup
        self.compute = object.__new__(manager.ComputeManager)
        self.compute.host, self.compute.driver = 'compute1', self.driver
        self.compute.network_api = mock.Mock(get_instance_nw_info=lambda *a: [])
        client = mock.Mock()
        client.can_send_version.return_value = True
        client.prepare.return_value = client
        client.call.side_effect = client.cast.side_effect = self.deliver
        router = mock.Mock()
        router.client.return_value = client
        self.stub_out('nova.compute.rpcapi._ROUTER', router)
        self.producer = object.__new__(api.API)
        self.producer.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)

    def define(self, xml):
        self.effects.append('define')
        domain = OrdinaryDomain(xml, self.effects)
        domain.cpu_response = self.cpu_response
        self.domains.append(domain)
        return domain

    def selected_cpu_peer(self):
        """Selected libvirt leaves, distinct from the generic host CPU cache."""
        connection = self.driver._host.get_connection()
        self.cpu_queries = []

        def capabilities(emulator, arch, machine, virt_type, flags):
            self.cpu_queries.append(('caps', emulator, arch, machine, virt_type))
            self.assertEqual(0, flags)
            return ("<domainCapabilities><path>%s</path><domain>%s</domain>"
                "<machine>%s</machine><arch>%s</arch><cpu>"
                "<mode name='host-model' supported='yes'>"
                "<model fallback='forbid'>Penryn</model><vendor>Intel</vendor>"
                "<feature policy='require' name='pcid'/></mode>"
                "<mode name='custom' supported='yes'>"
                "<model usable='yes' vendor='Intel'>Penryn</model></mode>"
                "<mode name='host-passthrough' supported='yes'>"
                "<enum name='hostPassthroughMigratable'><value>on</value>"
                "<value>off</value></enum></mode>"
                "</cpu></domainCapabilities>" %
                (emulator or '/usr/bin/qemu-system-x86_64', virt_type, machine, arch))

        def baseline(emulator, arch, machine, virt_type, cpus, flags):
            self.cpu_queries.append(('baseline', emulator, arch, machine, virt_type))
            self.assertEqual(1, flags)
            self.assertEqual(1, len(cpus))
            cpu = etree.fromstring(cpus[0].encode())
            self.assertEqual('Penryn', cpu.findtext('model'))
            if cpu.find('vendor') is None:
                etree.SubElement(cpu, 'vendor').text = 'Intel'
            for name in ('apic', 'sse4.1'):
                etree.SubElement(cpu, 'feature', name=name, policy='require')
            return etree.tostring(cpu, encoding='unicode')

        def realized(root):
            cpu = root.find('cpu')
            if cpu is None or cpu.get('mode') != 'host-model':
                return
            cpu.set('mode', 'custom')
            cpu.set('match', 'exact')
            cpu.set('check', 'full')
            model = cpu.find('model')
            if model is None:
                model = etree.SubElement(cpu, 'model')
            model.text = 'Penryn'
            model.set('fallback', 'forbid')
            etree.SubElement(cpu, 'vendor').text = 'Intel'
            if not cpu.xpath("feature[@name='pcid']"):
                etree.SubElement(cpu, 'feature', name='pcid', policy='require')

        connection.getDomainCapabilities = capabilities
        connection.baselineHypervisorCPU = baseline
        self.cpu_response = realized
        return capabilities

    def test_selected_host_model_expansion_and_overrides_are_bound(self):
        self.flags(cpu_model_extra_flags=['-pcid'], group='libvirt')
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        self.assertEqual('succeeded', record['status'])
        selected = record['action_receipts']['start']['cpu']['selected']
        self.assertEqual('pc-i440fx-2.11', selected['machine'])
        self.assertEqual('x86_64', selected['arch'])
        self.assertTrue(any(query[0] == 'baseline' for query in self.cpu_queries))
        live = etree.fromstring(self.domains[-1].XMLDesc().encode())
        self.assertEqual('disable', live.find("./cpu/feature[@name='pcid']").get('policy'))
        self.assertEqual(['define', 'launch'], self.effects)

    def default_cpu_query_peer(self, argument='Penryn'):
        self.flags(cpu_mode='none', group='libvirt')
        self.default_cpu_queries = []

        def query(format, xml, flags):
            self.assertEqual(('qemu-argv', 0), (format, flags))
            root = etree.fromstring(xml.encode())
            self.assertEqual({'name', 'uuid', 'memory', 'vcpu', 'os', 'devices'},
                             {node.tag for node in root})
            self.assertEqual(['emulator'], [node.tag for node in root.find('devices')])
            self.assertEqual(['type'], [node.tag for node in root.find('os')])
            self.default_cpu_queries.append(xml)
            return '/usr/bin/qemu-system-x86_64 -name cpu-query -cpu ' + argument
        self.driver._host.get_connection().domainXMLToNative = query

    def test_actual_unresolved_cpu_default_uses_minimal_selected_producer(self):
        self.default_cpu_query_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual('Penryn', root.findtext('./cpu/model'))
        self.assertIsNotNone(root.find('./cpu/topology'))
        self.assertTrue(self.default_cpu_queries)
        self.assertEqual('query', self.record()['action_receipts']['start'][
            'cpu_default']['source'])

    def test_unresolved_cpu_unknown_default_property_refuses_before_effect(self):
        self.default_cpu_query_peer('Penryn,unknown-default=on')
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_cpu_query_resource_injection_refuses_before_libvirt_call(self):
        from nova.compute import ordinary_cpu
        self.default_cpu_query_peer()
        query = ordinary_cpu.query_xml

        def injected(*args):
            root = etree.fromstring(query(*args).encode())
            etree.SubElement(root.find('devices'), 'disk', type='file')
            return etree.tostring(root, encoding='unicode')
        self.stub_out('nova.compute.ordinary_cpu.query_xml', injected)
        leaf = mock.Mock(return_value='/usr/bin/qemu-system-x86_64 -cpu Penryn')
        self.driver._host.get_connection().domainXMLToNative = leaf
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        leaf.assert_not_called()
        self.assertEqual([], self.effects)

    def test_cpu_query_duplicate_argument_refuses_before_effect(self):
        self.default_cpu_query_peer('Penryn -cpu Penryn')
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_default_cpu_hard_retains_original_resolved_model(self):
        self.default_cpu_query_peer()
        self.producer.start(self.context, self.instance)
        self.effects.clear()
        self.default_cpu_queries.clear()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual([], self.default_cpu_queries)
        self.assertEqual('original', self.record()['action_receipts']['start'][
            'cpu_default']['source'])
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def test_default_cpu_changed_query_refuses_before_start_effects(self):
        self.default_cpu_query_peer()
        connection = self.driver._host.get_connection()
        query = connection.domainXMLToNative

        def changed(*args):
            result = query(*args)
            return result if len(self.default_cpu_queries) == 1 else result.replace('Penryn', 'host')
        connection.domainXMLToNative = changed
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_default_host_cpu_preserves_requested_topology_and_feature(self):
        from nova.virt.libvirt import config
        self.default_cpu_query_peer('host,migratable=on')
        build = self.driver._get_guest_cpu_config

        def requested(*args):
            cpu = build(*args)
            feature = config.LibvirtConfigGuestCPUFeature('vmx')
            feature.policy = 'disable'
            cpu.features.add(feature)
            return cpu
        self.driver._get_guest_cpu_config = requested
        self.producer.start(self.context, self.instance)
        cpu = etree.fromstring(self.domains[-1].xml.encode()).find('cpu')
        self.assertEqual('host-passthrough', cpu.get('mode'))
        self.assertEqual('on', cpu.get('migratable'))
        self.assertIsNone(cpu.get('match'))
        self.assertEqual('disable', cpu.find("feature[@name='vmx']").get('policy'))
        self.assertIsNotNone(cpu.find('topology'))

    def test_default_cpu_duplicate_property_refuses_before_effect(self):
        self.default_cpu_query_peer('host,migratable=on,migratable=on')
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_selected_host_model_cannot_gain_unsealed_feature(self):
        response = self.cpu_response

        def changed(root):
            response(root)
            etree.SubElement(root.find('cpu'), 'feature', name='vmx', policy='require')
        self.cpu_response = changed
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_observe']['state'])

    def ordinary_cpu_formatter_peer(self, mode, replacement=None):
        self.flags(cpu_mode=mode, group='libvirt')

        def defined(xml):
            root = etree.fromstring(xml.encode())
            cpu = root.find('cpu')
            if replacement is None:
                cpu.attrib.pop('match', None)
            else:
                cpu.set('match', replacement)
            return self.define(etree.tostring(root, encoding='unicode'))
        self.driver._host.get_connection().defineXML = defined

    def test_host_model_native_formatter_omits_nova_exact_match(self):
        self.ordinary_cpu_formatter_peer('host-model')
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertIsNone(etree.fromstring(self.domains[-1].xml.encode()).find(
            'cpu').get('match'))

    def test_host_passthrough_native_formatter_omits_nova_exact_match(self):
        self.ordinary_cpu_formatter_peer('host-passthrough')
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])

    def test_host_cpu_formatter_cannot_substitute_match(self):
        self.ordinary_cpu_formatter_peer('host-model', replacement='minimum')
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual(['define'], self.effects)

    def test_selected_cpu_caps_wrong_tuple_refuses_before_effects(self):
        connection = self.driver._host.get_connection()
        capabilities = connection.getDomainCapabilities

        def wrong(*args, **kwargs):
            return capabilities(*args, **kwargs).replace(
                '<arch>x86_64</arch>', '<arch>i686</arch>')
        connection.getDomainCapabilities = wrong
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_selected_cpu_drift_refuses_before_hard_stop(self):
        current = self.start_ordinary()
        connection = self.driver._host.get_connection()
        capabilities = connection.getDomainCapabilities
        calls = []

        def changed(emulator, *args, **kwargs):
            value = capabilities(emulator, *args, **kwargs)
            if emulator is not None:
                calls.append(True)
                if len(calls) > 1:
                    value = value.replace("name='pcid'", "name='vmx'")
            return value
        connection.getDomainCapabilities = changed
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual(2, len(calls))

    def test_selected_custom_cpu_uses_exact_model_expansion(self):
        self.flags(cpu_mode='custom', cpu_models=['Penryn'],
                   cpu_model_extra_flags=['-pcid'], group='libvirt')

        def realized(root):
            cpu = root.find('cpu')
            self.assertEqual('custom', cpu.get('mode'))
            cpu.set('check', 'full')
            cpu.find('model').set('fallback', 'forbid')
            for name in ('apic', 'sse4.1'):
                etree.SubElement(cpu, 'feature', name=name, policy='require')
        self.cpu_response = realized
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertTrue(any(query[0] == 'baseline' for query in self.cpu_queries))

    def test_selected_passthrough_defaults_use_actual_capabilities(self):
        self.flags(cpu_mode='host-passthrough',
                   cpu_model_extra_flags=['-pcid'], group='libvirt')

        def defined(xml):
            root = etree.fromstring(xml.encode())
            cpu = root.find('cpu')
            cpu.set('check', 'none')
            cpu.set('migratable', 'on')
            return self.define(etree.tostring(root, encoding='unicode'))
        self.driver._host.get_connection().defineXML = defined
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertFalse(any(query[0] == 'baseline' for query in self.cpu_queries))

    def ordinary_ovs_network_peer(self, active=True, event_status='completed',
                                  deliver_events=False):
        from types import SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from vif_plug_ovs import ovs
        from nova.db.main import models
        from nova.network import model
        for name, body in _VIF_CONSUMERS.items():
            self.stub_out('nova.virt.libvirt.vif.LibvirtGenericVIFDriver.' + name,
                          body)
        network = model.NetworkInfo([model.VIF(id=uuids.port,
            address='fa:16:3e:00:00:08', type='ovs', vnic_type='normal',
            active=active, details={'port_filter': False},
            network=model.Network(id=uuids.network, bridge='br-test',
                                  label='ordinary-network', subnets=[]))])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceInfoCache).filter_by(
                instance_uuid=self.instance.uuid).update(
                    {'network_info': network.json()})
        self.assertEqual(network.json(), db.instance_info_cache_get(
            self.context, self.instance.uuid).network_info)
        self.compute.network_api.get_instance_nw_info = lambda *args: network
        plugin = ovs.OvsPlugin(SimpleNamespace(ovs_vsctl_timeout=1,
            ovsdb_connection=None, ovsdb_interface='vsctl',
            per_port_bridge=False, default_qos_type='linux-noop'))
        self.stub_out('os_vif._EXT_MANAGER', {'ovs': SimpleNamespace(obj=plugin)})
        self.ovs_commands = []

        def command(args):
            self.ovs_commands.append(args)
            return ''
        self.stub_out('vif_plug_ovs.ovsdb.impl_vsctl._run_vsctl', command)
        self.netlink_peer = mock.MagicMock()
        self.netlink_peer.__enter__.return_value = self.netlink_peer
        self.netlink_peer.link_lookup.return_value = []
        self.stub_out('os_vif.internal.ip.linux.impl_pyroute2.iproute.IPRoute',
                      lambda: self.netlink_peer)
        self.stub_out('nova.privsep.sys_admin_pctxt.client_mode', False)
        self.compute.instance_events = manager.InstanceEvents()
        self.compute.reportclient = mock.Mock()
        self.driver.virtapi = manager.ComputeVirtAPI(self.compute)
        if not active:
            self.flags(wait_for_vif_plugged_event_during_hard_reboot=['normal'],
                       group='workarounds')
        if not active or deliver_events:
            def define(xml):
                domain = self.define(xml)
                launch = domain.createWithFlags

                def create(flags):
                    result = launch(flags)
                    if not flags & guest.libvirt.VIR_DOMAIN_START_PAUSED:
                        return result
                    if event_status == 'timeout':
                        import eventlet
                        waiter = self.compute.instance_events.prepare_for_instance_event(
                            self.instance, 'network-vif-plugged', uuids.port)

                        def timeout():
                            raise eventlet.timeout.Timeout()
                        waiter.wait = timeout
                        return result
                    event = objects.InstanceExternalEvent(
                        instance_uuid=self.instance.uuid,
                        name='network-vif-plugged', tag=uuids.port,
                        status=event_status, data={})
                    waiter = self.compute.instance_events.pop_instance_event(
                        self.instance, event)
                    self.assertIsNotNone(waiter)
                    waiter.send(event)
                    return result
                domain.createWithFlags = create
                return domain
            self.driver._host.get_connection().defineXML = define
        return network

    def test_actual_ovs_start_uses_owned_unplug_plug(self):
        self.ordinary_ovs_network_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertEqual(3, len(self.ovs_commands))
        self.assertIn('del-port', self.ovs_commands[0])
        self.assertIn('find', self.ovs_commands[1])
        self.assertIn('add-br', self.ovs_commands[2])

    def ordinary_neutron_cache_peer(self):
        from nova.network import neutron
        network = self.ordinary_ovs_network_peer()
        network[0]['network']['label'] = 'refreshed-network'
        network_api = neutron.API()
        self.compute.network_api = network_api
        # Actual refresh lock/read/hydrate and fixed owned cache action; only
        # the external Neutron model construction is substituted.
        self.stub_out('nova.network.neutron.API._build_network_info_model',
                      lambda *args, **kwargs: network)
        self.stub_out('nova.db.main.api.instance_info_cache_update',
                      _CACHE_WRITE)
        return network

    def test_actual_neutron_cache_refresh_precedes_ordinary_snapshot(self):
        network = self.ordinary_neutron_cache_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        captured = self.record()['action_receipts']['ordinary_inputs']
        self.assertEqual(network.json(), captured['network_cache'])
        current = objects.InstanceInfoCache.get_by_instance_uuid(
            self.context, self.instance.uuid)
        self.assertEqual(network, current.network_info)

    def test_owned_cache_same_duplicate_has_no_new_revision(self):
        from nova.compute import lun_local_power
        self.ordinary_neutron_cache_peer()
        save = lun_local_power.OrdinaryCacheScope.save_cache

        def twice(scope, instance, network):
            save(scope, instance, network)
            before = copy.deepcopy(scope.session.record)
            save(scope, instance, network)
            self.assertEqual(before, scope.session.record)
        self.stub_out('nova.compute.lun_local_power.OrdinaryCacheScope.save_cache', twice)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])

    def test_owned_cache_changed_duplicate_refuses(self):
        from nova.compute import lun_local_power
        from nova.network import model
        network = self.ordinary_neutron_cache_peer()
        save = lun_local_power.OrdinaryCacheScope.save_cache

        def changed(scope, instance, info):
            save(scope, instance, info)
            other = model.NetworkInfo.hydrate(info.json())
            other[0]['network']['label'] = 'changed-duplicate'
            save(scope, instance, other)
        self.stub_out('nova.compute.lun_local_power.OrdinaryCacheScope.save_cache', changed)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        current = objects.InstanceInfoCache.get_by_instance_uuid(
            self.context, self.instance.uuid)
        self.assertEqual(network, current.network_info)

    def test_owned_cache_before_image_drift_refuses(self):
        from nova.compute import lun_local_power
        from nova.network import model
        self.ordinary_neutron_cache_peer()
        save = lun_local_power.OrdinaryCacheScope.save_cache

        def changed(scope, instance, info):
            foreign = objects.InstanceInfoCache.new(self.context, instance.uuid)
            foreign.network_info = model.NetworkInfo()
            foreign.save()
            save(scope, instance, info)
        self.stub_out('nova.compute.lun_local_power.OrdinaryCacheScope.save_cache', changed)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_owned_cache_late_save_cannot_write(self):
        from nova.compute import lun_local_power
        network = self.ordinary_neutron_cache_peer()
        save = lun_local_power.OrdinaryCacheScope.save_cache
        captured = []

        def remember(scope, instance, info):
            captured.append((scope, instance))
            save(scope, instance, info)
        self.stub_out('nova.compute.lun_local_power.OrdinaryCacheScope.save_cache', remember)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        before = copy.deepcopy(self.record())
        self.assertRaises(exception.DeviceMutationConflict, save,
                          *captured[0], network)
        self.assertEqual(before, self.record())

    def test_owned_cache_explicit_absent_row_creation(self):
        from nova.db.main import models
        network = self.ordinary_neutron_cache_peer()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceInfoCache).filter_by(
                instance_uuid=self.instance.uuid).delete()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        receipt = self.record()['action_receipts']['network_cache']
        self.assertFalse(receipt['existed'])
        self.assertIsNone(receipt['before'])
        self.assertEqual(network.json(), receipt['after'])

    def owned_cache_guard_failure(self, mode):
        from nova.compute import lun_local_power
        from oslo_utils.fixture import uuidsentinel as uuids
        self.ordinary_neutron_cache_peer()
        save = lun_local_power.OrdinaryCacheScope.save_cache
        if mode == 'cell':
            other_cell = objects.CellMapping(self.context, uuid=uuids.other_cell,
                name='ordinary-other-cell', transport_url='fake://other',
                database_connection=self.cell_mappings['cell1'].database_connection)
            other_cell.create()

        def changed(scope, instance, info):
            if mode == 'owner':
                scope.session.owner = dict(scope.session.owner, generation=999)
            elif mode == 'revision':
                scope.session.record['revision'] -= 1
            elif mode == 'cell':
                mapping = objects.InstanceMapping.get_by_instance_uuid(
                    self.context, instance.uuid)
                mapping.cell_mapping = other_cell
                mapping.save()
            save(scope, instance, info)
        self.stub_out('nova.compute.lun_local_power.OrdinaryCacheScope.save_cache', changed)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_owned_cache_wrong_owner_refuses(self):
        self.owned_cache_guard_failure('owner')

    def test_owned_cache_stale_revision_refuses(self):
        self.owned_cache_guard_failure('revision')

    def test_owned_cache_changed_serving_cell_refuses(self):
        self.owned_cache_guard_failure('cell')

    def test_unscoped_actual_neutron_cache_save_remains_legacy(self):
        network = self.ordinary_neutron_cache_peer()
        self.install_conductor_without_compute_sql()
        result = self.compute.network_api.get_instance_nw_info(
            self.context, self.instance)
        self.assertEqual(network, result)
        current = objects.InstanceInfoCache.get_by_instance_uuid(
            self.context, self.instance.uuid)
        self.assertEqual(network, current.network_info)
        self.assertFalse(hasattr(self.compute.network_api, '_ordinary_cache_scope'))

    def test_owned_cache_actual_hard_refresh(self):
        self.ordinary_neutron_cache_peer()
        current = self.start_ordinary()
        self.effects.clear()
        self.install_conductor_without_compute_sql()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual('succeeded', self.record()['status'])
        self.assertIn('network_cache', self.record()['action_receipts'])
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def test_owned_cache_later_foreign_write_refuses_before_effect(self):
        from nova.compute import lun_local_power
        from nova.network import model
        self.ordinary_neutron_cache_peer()
        save = lun_local_power.OrdinaryCacheScope.save_cache

        def changed(scope, instance, info):
            save(scope, instance, info)
            foreign = objects.InstanceInfoCache.new(self.context, instance.uuid)
            foreign.network_info = model.NetworkInfo()
            foreign.save()
        self.stub_out('nova.compute.lun_local_power.OrdinaryCacheScope.save_cache', changed)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_start_default_does_not_wait_for_inactive_vif_event(self):
        self.ordinary_ovs_network_peer(active=False)
        self.flags(wait_for_vif_plugged_event_during_hard_reboot=[],
                   group='workarounds')
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertEqual([], self.record()['action_receipts']['start'][
            'network']['events'])

    def test_hard_default_does_not_wait_for_inactive_vif_event(self):
        self.ordinary_ovs_network_peer(active=False)
        self.flags(wait_for_vif_plugged_event_during_hard_reboot=[],
                   group='workarounds')
        current = self.start_ordinary()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual([], self.record()['action_receipts']['start'][
            'network']['events'])

    def test_hard_workaround_waits_for_active_selected_vnic(self):
        self.ordinary_ovs_network_peer(deliver_events=True)
        self.flags(wait_for_vif_plugged_event_during_hard_reboot=['normal'],
                   group='workarounds')
        current = self.start_ordinary()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch_paused', 'resume'],
                         self.effects)
        self.assertEqual('completed', self.record()['phase_results'][
            'ordinary_events_wait']['output']['outcome'])

    def test_actual_ovs_live_interface_alias_remains_bound_to_backend(self):
        self.ordinary_ovs_network_peer()
        respond = self.cpu_response

        def output(root):
            respond(root)
            node = root.find('./devices/interface')
            self.assertEqual('bridge', node.get('type'))
            etree.SubElement(node, 'alias', name='net0')
        self.cpu_response = output
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertEqual(3, len(self.ovs_commands))

    def test_actual_network_event_paused_launch_then_owned_resume(self):
        self.ordinary_ovs_network_peer(active=False)
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch_paused', 'resume'], self.effects)
        record = self.record()
        self.assertEqual(3, record['phase_results']['ordinary_launch']['output']['raw'])
        self.assertEqual('completed', record['phase_results'][
            'ordinary_events_wait']['output']['outcome'])
        self.assertEqual('succeeded', record['status'])

    def test_fatal_network_event_retains_confirmed_paused_guest(self):
        self.ordinary_ovs_network_peer(active=False, event_status='failed')
        self.flags(vif_plugging_is_fatal=True)
        self.assertRaises(exception.VirtualInterfaceCreateException,
                          self.producer.start, self.context, self.instance)
        self.assertEqual(['define', 'launch_paused'], self.effects)

        self.assertEqual(3, self.domains[-1].raw)
        record = self.record()
        self.assertEqual('needs_reconciliation', record['status'])
        self.assertEqual('CONFIRMED', record['phases']['ordinary_events_wait']['state'])
        self.assertEqual('fatal_failure', record['phase_results'][
            'ordinary_events_wait']['output']['outcome'])
        self.assertNotIn('ordinary_resume', record['phases'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['define', 'launch_paused'], self.effects)

    def test_ovs_unplug_lookup_error_cannot_become_bridge_absence(self):
        from pyroute2.netlink.exceptions import NetlinkError
        self.ordinary_ovs_network_peer()
        self.netlink_peer.link_lookup.side_effect = NetlinkError(13)
        self.assertRaises(NetlinkError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual([], self.ovs_commands)
        self.assertEqual([], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_unplug']['state'])

    def test_nonfatal_network_event_failure_allows_owned_resume(self):
        self.ordinary_ovs_network_peer(active=False, event_status='failed')
        self.flags(vif_plugging_is_fatal=False)
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch_paused', 'resume'], self.effects)
        self.assertEqual('nonfatal_failure', self.record()['phase_results'][
            'ordinary_events_wait']['output']['outcome'])
        self.assertEqual('succeeded', self.record()['status'])

    def test_completed_network_event_cannot_settle_unknown_paused_launch(self):
        self.ordinary_ovs_network_peer(active=False)
        connection = self.driver._host.get_connection()
        defined = connection.defineXML

        def define(xml):
            domain = defined(xml)
            launch = domain.createWithFlags

            def lost(flags):
                launch(flags)
                raise TimeoutError('synthetic lost launch reply')
            domain.createWithFlags = lost
            return domain
        connection.defineXML = define
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['ordinary_launch']['state'])
        self.assertNotIn('ordinary_events_wait', record['phases'])
        self.assertEqual('needs_reconciliation', record['status'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['define', 'launch_paused'], self.effects)

    def test_unknown_resume_cannot_publish_running_or_replay(self):
        self.ordinary_ovs_network_peer(active=False)
        connection = self.driver._host.get_connection()
        defined = connection.defineXML

        def define(xml):
            domain = defined(xml)
            resume = domain.resume

            def lost():
                resume()
                raise TimeoutError('synthetic lost resume reply')
            domain.resume = lost
            return domain
        connection.defineXML = define
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['ordinary_resume']['state'])
        self.assertNotIn('ordinary_observe', record['phases'])
        self.assertEqual('needs_reconciliation', record['status'])
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertNotEqual('active', current.vm_state)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['define', 'launch_paused', 'resume'], self.effects)

    def test_nonfatal_event_timeout_resumes_only_confirmed_paused_guest(self):
        self.ordinary_ovs_network_peer(active=False, event_status='timeout')
        self.flags(vif_plugging_is_fatal=False)
        self.producer.start(self.context, self.instance)
        self.assertEqual('nonfatal_timeout', self.record()['phase_results'][
            'ordinary_events_wait']['output']['outcome'])
        self.assertEqual(['define', 'launch_paused', 'resume'], self.effects)
        self.assertEqual('succeeded', self.record()['status'])

    def test_fatal_event_timeout_retains_paused_owner_without_cleanup(self):
        self.ordinary_ovs_network_peer(active=False, event_status='timeout')
        self.flags(vif_plugging_is_fatal=True)
        self.assertRaises(exception.VirtualInterfaceCreateException,
                          self.producer.start, self.context, self.instance)
        record = self.record()
        self.assertEqual('fatal_timeout', record['phase_results'][
            'ordinary_events_wait']['output']['outcome'])
        self.assertEqual('needs_reconciliation', record['status'])
        self.assertEqual(['define', 'launch_paused'], self.effects)
        self.assertEqual(3, len(self.ovs_commands))

    def ordinary_legacy_network_peer(self, kind):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.db.main import models
        from nova.network import model
        network = model.NetworkInfo([model.VIF(id=uuids.port,
            address='fa:16:3e:00:00:08', type=kind, vnic_type='normal',
            active=True, details={}, devname='tap-ordinary',
            network=model.Network(id=uuids.network, bridge=None,
                                  subnets=[], mtu=1500))])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceInfoCache).filter_by(
                instance_uuid=self.instance.uuid).update(
                    {'network_info': network.json()})
        self.compute.network_api.get_instance_nw_info = lambda *args: network
        self.stub_out('nova.privsep.sys_admin_pctxt.client_mode', False)
        exists = os.path.exists
        present = [True]
        self.stub_out('nova.privsep.linux_net.os.path.exists',
            lambda path: present[0] if str(path).startswith('/sys/class/net/')
            else exists(path))
        self.network_commands = []

        def command(*args, **kwargs):
            self.network_commands.append(args)
            self.assertEqual(1, kwargs['attempts'])
            if 'delete' in args:
                present[0] = False
            if args[:2] == ('ip', 'tuntap'):
                present[0] = True
            return '', ''
        self.stub_out('oslo_concurrency.processutils.execute', command)

    def ordinary_noop_network_peer(self, kind):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.db.main import models
        from nova.network import model
        network = model.NetworkInfo([model.VIF(id=uuids.port,
            address='fa:16:3e:00:00:08', type=kind, vnic_type='direct',
            active=True, profile={'pci_slot': '0000:41:00.1'},
            details={'profileid': 'ordinary-profile'},
            qbg_params=dict(managerid='3', typeid='7', typeidversion='1',
                            instanceid=uuids.qbg_instance),
            network=model.Network(id=uuids.network, bridge=None, subnets=[],
                                  meta={'interface': 'eth-ordinary'}))])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceInfoCache).filter_by(
                instance_uuid=self.instance.uuid).update(
                    {'network_info': network.json()})
        self.compute.network_api.get_instance_nw_info = lambda *args: network
        return network

    def test_actual_ordinary_802qbg_noop_network(self):
        self.ordinary_noop_network_peer('802.1qbg')
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        interface = root.find('./devices/interface')
        self.assertEqual('802.1Qbg', interface.find('virtualport').get('type'))
        self.assertEqual('eth-ordinary', interface.find('source').get('dev'))
        self.assertEqual('succeeded', self.record()['status'])

    def test_actual_ordinary_802qbh_noop_network(self):
        self.ordinary_noop_network_peer('802.1qbh')
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        interface = root.find('./devices/interface')
        self.assertEqual('hostdev', interface.get('type'))
        self.assertEqual('802.1Qbh', interface.find('virtualport').get('type'))
        self.assertEqual('succeeded', self.record()['status'])

    def test_actual_ordinary_hostdev_noop_network(self):
        self.ordinary_noop_network_peer('hostdev_physical')
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual('0x41', root.find('./devices/hostdev/source/address').get('bus'))
        self.assertEqual('succeeded', self.record()['status'])

    def test_actual_ordinary_802qbh_hard_conductor(self):
        self.ordinary_noop_network_peer('802.1qbh')
        current = self.start_ordinary()
        self.effects.clear()
        self.install_conductor_without_compute_sql()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual('succeeded', self.record()['status'])
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def test_ordinary_hostdev_live_backend_drift_refuses_success(self):
        self.ordinary_noop_network_peer('hostdev_physical')

        def changed(root):
            root.find('./devices/hostdev/source/address').set('bus', '0x42')
        self.cpu_response = changed
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertNotEqual('succeeded', self.record()['status'])

    def test_actual_ordinary_legacy_tap_repair(self):
        self.ordinary_legacy_network_peer('tap')
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertTrue(any('delete' in args for args in self.network_commands))
        self.assertEqual(1, sum(args[:2] == ('ip', 'tuntap')
                              for args in self.network_commands))
        self.assertFalse(any(args[0] == 'tunctl' for args in self.network_commands))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_ordinary_midonet_repair(self):
        self.ordinary_legacy_network_peer('midonet')
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertTrue(any('--bind-port' in args for args in self.network_commands))
        self.assertTrue(any('--unbind-port' in args for args in self.network_commands))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_ordinary_noop_vhostuser_preserves_socket_projection(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.db.main import models
        from nova.network import model
        from nova.virt.libvirt import network_adapters
        for name, body in _VIF_CONSUMERS.items():
            self.stub_out('nova.virt.libvirt.vif.LibvirtGenericVIFDriver.' + name,
                          body)
        network = model.NetworkInfo([model.VIF(id=uuids.port,
            address='fa:16:3e:00:00:08', type='vhostuser', vnic_type='normal',
            active=True, details={'vhostuser_socket': '/run/ordinary-vhost.sock',
                                  'vhostuser_mode': 'client'},
            network=model.Network(id=uuids.network, bridge=None, subnets=[]))])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceInfoCache).filter_by(
                instance_uuid=self.instance.uuid).update(
                    {'network_info': network.json()})
        self.compute.network_api.get_instance_nw_info = lambda *args: network
        self.assertRaises(exception.DeviceMutationUnsupported,
                          network_adapters.qualify_network, network)
        self.producer.start(self.context, self.instance)
        interface = etree.fromstring(self.domains[-1].xml.encode()).find(
            './devices/interface')
        self.assertEqual('vhostuser', interface.get('type'))
        self.assertEqual('/run/ordinary-vhost.sock', interface.find('source').get('path'))
        self.assertEqual('client', interface.find('source').get('mode'))
        self.assertEqual('succeeded', self.record()['status'])
        self.assertEqual(['define', 'launch'], self.effects)

    def lookup(self, instance):
        if not self.domains:
            raise exception.InstanceNotFound(instance_id=instance.uuid)
        return guest.Guest(self.domains[-1])

    def deliver(self, context, method, **kwargs):
        self.deliveries.append((method, kwargs))
        return getattr(self.compute, method)(context, **kwargs)

    def ordinary_generated_disk_alias_peer(self, alias='virtio-disk0', change_source=False):
        respond = self.cpu_response

        def output(root):
            respond(root)
            disk = root.find('./devices/disk')
            etree.SubElement(disk, 'alias', name=alias)
            if change_source:
                disk.find('source').set('file', '/run/unrelated-root')
        self.cpu_response = output

    def test_hard_preserves_original_explicit_user_alias(self):
        current = self.start_ordinary()
        root = etree.fromstring(self.domains[-1].xml.encode())
        etree.SubElement(root.find('./devices/disk'), 'alias', name='ua-root-disk')
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual('ua-root-disk', etree.fromstring(
            self.domains[-1].xml.encode()).find('./devices/disk/alias').get('name'))

    def test_confirmed_define_config_cannot_lose_generated_alias_before_launch(self):
        def define(xml):
            root = etree.fromstring(xml.encode())
            etree.SubElement(root.find('./devices/serial'), 'alias', name='serial0')
            domain = self.define(etree.tostring(root, encoding='unicode'))
            description = domain.XMLDesc
            reads = []

            def output(flags=0):
                result = description(flags)
                if flags == guest.libvirt.VIR_DOMAIN_XML_INACTIVE:
                    reads.append(flags)
                    if len(reads) == 1:
                        changed = etree.fromstring(domain.xml.encode())
                        node = changed.find('./devices/serial/alias')
                        node.getparent().remove(node)
                        domain.xml = etree.tostring(changed, encoding='unicode')
                return result
            domain.XMLDesc = output
            return domain
        self.driver._host.get_connection().defineXML = define
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual(['define'], self.effects)

    def test_actual_ordinary_live_serial_and_balloon_aliases(self):
        respond = self.cpu_response

        def output(root):
            respond(root)
            serial = root.find('./devices/serial')
            self.assertIsNotNone(serial)
            etree.SubElement(serial, 'alias', name='serial0')
            balloon = root.find('./devices/memballoon')
            self.assertIsNotNone(balloon)
            etree.SubElement(balloon, 'alias', name='balloon0')
        self.cpu_response = output
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])

    def test_actual_ordinary_video_input_rng_usb_aliases(self):
        respond = self.cpu_response

        def output(root):
            respond(root)
            for query, alias in (('video', 'video0'), ('input', 'input0'),
                                  ('rng', 'rng0'), ('controller', 'usb')):
                node = root.find('./devices/' + query)
                self.assertIsNotNone(node)
                etree.SubElement(node, 'alias', name=alias)
        self.cpu_response = output
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])

    def test_actual_ordinary_live_generated_disk_alias(self):
        self.ordinary_generated_disk_alias_peer()
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        self.assertIsNone(etree.fromstring(self.domains[-1].xml.encode()).find(
            './devices/disk/alias'))

    def test_generated_disk_alias_does_not_authorize_other_alias(self):
        self.ordinary_generated_disk_alias_peer(alias='virtio-disk7')
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertNotEqual('succeeded', self.record()['status'])

    def test_generated_disk_alias_does_not_hide_changed_backend(self):
        self.ordinary_generated_disk_alias_peer(change_source=True)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertNotEqual('succeeded', self.record()['status'])

    def ordinary_serial_peer(self, bind_error=None, close_error=None):
        from nova.console import serial
        self.flags(enabled=True, port_range='10000:10002',
                   proxyclient_address='127.0.0.1', group='serial_console')
        self.stub_out('nova.console.serial.ALLOCATED_PORTS', set())
        self.stub_out('nova.console.serial.OWNED_PORTS', {})
        self.stub_out('nova.virt.libvirt.lifecycle_serial._PENDING', {})
        self.serial_calls = []
        testcase = self

        class Socket:
            def bind(self, address):
                testcase.serial_calls.append(('bind', address))
                if bind_error:
                    raise bind_error

            def close(self):
                testcase.serial_calls.append(('close',))
                if close_error:
                    raise close_error

        self.stub_out('nova.virt.libvirt.lifecycle_serial.socket_factory', Socket)
        self.stub_out('nova.console.serial.acquire_port',
            mock.Mock(side_effect=AssertionError('unowned serial allocator')))
        return serial

    def test_actual_ordinary_serial_start_and_hard_reuses_owned_port(self):
        serial = self.ordinary_serial_peer()
        current = self.start_ordinary()
        self.assertEqual({('127.0.0.1', 10000)}, serial.ALLOCATED_PORTS)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual('succeeded', self.record()['status'])
        self.assertEqual({('127.0.0.1', 10000)}, serial.ALLOCATED_PORTS)
        self.assertEqual(2, self.serial_calls.count(('close',)))
        source = etree.fromstring(self.domains[-1].xml.encode()).find(
            "./devices/serial[@type='tcp']/source")
        self.assertEqual('10000', source.get('service'))

    def test_actual_ordinary_unknown_serial_close_never_defines(self):
        self.ordinary_serial_peer(close_error=RuntimeError('lost serial close'))
        self.assertRaises(RuntimeError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual([], self.effects)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['ordinary_serial:0']['state'])
        self.assertEqual('needs_reconciliation', record['status'])

    def test_actual_ordinary_unknown_serial_bind_retains_without_close(self):
        import errno
        from nova.virt.libvirt import lifecycle_serial
        self.ordinary_serial_peer(bind_error=OSError(errno.EACCES, 'denied'))
        self.assertRaises(OSError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual([], self.effects)
        self.assertNotIn(('close',), self.serial_calls)
        self.assertEqual(1, len(lifecycle_serial._PENDING))
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_serial:0']['state'])

    def test_actual_ordinary_serial_config_drift_prevents_define(self):
        from nova.virt.libvirt import lifecycle_serial
        self.ordinary_serial_peer()
        original = lifecycle_serial.acquire

        def changed(scope, entry):
            port = original(scope, entry)
            self.flags(port_range='20000:20002', group='serial_console')
            return port
        with mock.patch.object(lifecycle_serial, 'acquire', side_effect=changed):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        self.assertEqual('CONFIRMED', self.record()['phases'][
            'ordinary_serial:0']['state'])

    def test_actual_ordinary_serial_reservation_loss_prevents_define(self):
        from nova.virt.libvirt import lifecycle_serial
        serial = self.ordinary_serial_peer()
        original = lifecycle_serial.acquire

        def changed(scope, entry):
            port = original(scope, entry)
            serial.OWNED_PORTS.clear()
            return port
        with mock.patch.object(lifecycle_serial, 'acquire', side_effect=changed):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_actual_ordinary_local_root_start(self):
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertEqual(('active', 1, None),
            (current.vm_state, current.power_state, current.task_state))
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertRaises(exception.LunHotplugNotFound,
            objects.InstanceLunTopology.get_by_instance_uuid,
            self.context, self.instance.uuid)

    def start_ordinary(self):
        self.producer.start(self.context, self.instance)
        self.effects.clear()
        return objects.Instance.get_by_uuid(self.context, self.instance.uuid,
            expected_attrs=['system_metadata'])

    def test_actual_ordinary_local_root_hard(self):
        current = self.start_ordinary()
        self.producer.reboot(self.context, current, 'HARD')
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertEqual(('active', 1, None),
            (current.vm_state, current.power_state, current.task_state))
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def ordinary_tagged_root(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        db.block_device_mapping_create(self.context, dict(uuid=uuids.tagged_root,
            instance_uuid=self.instance.uuid, device_name='/dev/vda',
            source_type='image', destination_type='local',
            image_id=self.instance.image_ref, device_type='disk',
            boot_index=0, tag='ordinary-root', delete_on_termination=True), legacy=False)

    def test_actual_ordinary_terminal_tagged_disk_metadata(self):
        self.ordinary_tagged_root()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                                               expected_attrs=['device_metadata'])
        self.assertIsNotNone(current.device_metadata)
        self.assertEqual(1, len(current.device_metadata.devices))
        disk = current.device_metadata.devices[0]
        self.assertIsInstance(disk, objects.DiskMetadata)
        self.assertEqual(['ordinary-root'], disk.tags)
        self.assertIsNone(disk.serial)

    def test_actual_ordinary_terminal_tagged_nic_metadata(self):
        network = self.ordinary_ovs_network_peer()
        db.virtual_interface_create(self.context, dict(uuid=network[0]['id'],
            instance_uuid=self.instance.uuid, address=network[0]['address'],
            tag='ordinary-network'))
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                                               expected_attrs=['device_metadata'])
        device = current.device_metadata.devices[0]
        self.assertIsInstance(device, objects.NetworkInterfaceMetadata)
        self.assertEqual(['ordinary-network'], device.tags)
        self.assertEqual(network[0]['address'], device.mac)
        self.assertFalse(device.vf_trusted)

    def test_actual_nic_vlan_and_trusted_metadata_from_protected_cache(self):
        from nova.db.main import models
        network = self.ordinary_ovs_network_peer()
        network[0]['details']['vlan'] = 317
        network[0]['profile'] = {'trusted': 'true'}
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceInfoCache).filter_by(
                instance_uuid=self.instance.uuid).update({'network_info': network.json()})
        db.virtual_interface_create(self.context, dict(uuid=network[0]['id'],
            instance_uuid=self.instance.uuid, address=network[0]['address'], tag=None))
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                                               expected_attrs=['device_metadata'])
        device = current.device_metadata.devices[0]
        self.assertEqual(317, device.vlan)
        self.assertTrue(device.vf_trusted)
        self.assertFalse(device.obj_attr_is_set('tags'))

    def test_current_empty_metadata_clears_previous_value_at_terminal(self):
        previous = objects.InstanceDeviceMetadata(devices=[objects.DiskMetadata(
            tags=['previous'], serial=None)])._to_json()
        db.instance_extra_update_by_uuid(self.context, self.instance.uuid,
                                         dict(device_metadata=previous))
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                                               expected_attrs=['device_metadata'])
        self.assertIsNone(current.device_metadata)
        self.assertEqual('succeeded', self.record()['status'])

    def test_metadata_unknown_retains_previous_value_and_no_replay(self):
        from nova.virt.libvirt import ordinary_power
        self.ordinary_tagged_root()
        previous = objects.InstanceDeviceMetadata(devices=[objects.DiskMetadata(
            tags=['previous'], serial=None)])._to_json()
        db.instance_extra_update_by_uuid(self.context, self.instance.uuid,
                                         dict(device_metadata=previous))
        build = ordinary_power.Start.metadata

        def lost(native, scope):
            build(native, scope)
            raise TimeoutError('metadata observation reply lost')
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.metadata', lost)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_metadata']['state'])
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                                               expected_attrs=['device_metadata'])
        self.assertEqual(['previous'], current.device_metadata.devices[0].tags)
        self.assertEqual('needs_reconciliation', self.record()['status'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_metadata_injected_tag_cannot_reach_terminal_writer(self):
        from nova.virt.libvirt import ordinary_power
        self.ordinary_tagged_root()
        build = ordinary_power.Start.metadata

        def corrupt(native, scope):
            value = build(native, scope)
            value['device_metadata'] = value['device_metadata'].replace(
                'ordinary-root', 'unrelated-tag')
            return value
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.metadata', corrupt)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                                               expected_attrs=['device_metadata'])
        self.assertIsNone(current.device_metadata)
        self.assertNotEqual('succeeded', self.record()['status'])

    def ordinary_pci_peer(self, managed='true'):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.objects import fields
        node = db.compute_node_create(self.context, dict(host='compute1',
            hypervisor_hostname='node1', vcpus=2, memory_mb=1024, local_gb=10,
            vcpus_used=1, memory_mb_used=512, local_gb_used=1,
            hypervisor_type='QEMU', hypervisor_version=6000000, cpu_info='{}'))
        value = dict(uuid=uuids.ordinary_pci, compute_node_id=node['id'],
            address='0000:41:00.1', vendor_id='10de', product_id='1eb8',
            numa_node=0, dev_type=fields.PciDeviceType.STANDARD,
            dev_id='pci_0000_41_00_1', extra_info=jsonutils.dumps(
                dict(managed=managed)), label='ordinary-pci',
            status=fields.PciDeviceStatus.ALLOCATED,
            instance_uuid=self.instance.uuid, request_id=uuids.ordinary_pci_req)
        db.pci_device_update(self.context, node['id'], value['address'], value)
        requests = [dict(count=1, spec=[dict(vendor_id='10de', product_id='1eb8')],
            alias_name='ordinary-pci', request_id=uuids.ordinary_pci_req)]
        db.instance_extra_update_by_uuid(self.context, self.instance.uuid,
            dict(pci_requests=jsonutils.dumps(requests)))
        return value

    def test_actual_ordinary_pci_projection_start_and_hard(self):
        self.ordinary_pci_peer()
        current = self.start_ordinary()
        self.producer.reboot(self.context, current, 'HARD')
        root = etree.fromstring(self.domains[-1].xml.encode())
        device = root.find('./devices/hostdev')
        self.assertEqual(('pci', 'yes'), (device.get('type'), device.get('managed')))
        self.assertEqual(dict(domain='0x0000', bus='0x41', slot='0x00',
                              function='0x1'), dict(device.find('source/address').attrib))
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def test_actual_ordinary_pci_unmanaged_projection_is_preserved(self):
        self.ordinary_pci_peer(managed='false')
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual('no', root.find('./devices/hostdev').get('managed'))

    def test_ordinary_pci_foreign_compute_node_refuses_before_effects(self):
        value = self.ordinary_pci_peer()
        db.compute_node_update(self.context, value['compute_node_id'],
                               dict(host='compute-other'))
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_ordinary_pci_row_drift_refuses_before_hard_stop(self):
        from nova.virt.libvirt import ordinary_power
        value = self.ordinary_pci_peer()
        current = self.start_ordinary()
        prepare = ordinary_power.Start.prepare

        def changed(native, *args):
            prepare(native, *args)
            db.pci_device_update(self.context, value['compute_node_id'],
                value['address'], dict(product_id='ffff'))
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.prepare', changed)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_actual_ordinary_pci_conductor_with_compute_sql_disabled(self):
        self.ordinary_pci_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertEqual('succeeded', self.record()['status'])

    def test_ordinary_pci_native_address_change_cannot_publish_success(self):
        self.ordinary_pci_peer()
        respond = self.cpu_response

        def output(root):
            respond(root)
            root.find('./devices/hostdev/source/address').set('bus', '0x42')
        self.cpu_response = output
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertNotEqual('succeeded', self.record()['status'])

    def ordinary_pci_metadata_peer(self, denied=False):
        import builtins
        from oslo_utils.fixture import uuidsentinel as uuids
        self.ordinary_pci_peer()
        db.virtual_interface_create(self.context, dict(uuid=uuids.pci_metadata_vif,
            instance_uuid=self.instance.uuid, address='fa:16:3e:00:00:33',
            tag='pci-network'))
        directory = self.useFixture(fixtures.TempDir()).path
        peer_file = os.path.join(directory, 'address')
        with open(peer_file, 'w') as stream:
            stream.write('fa:16:3e:00:00:33\n')
        path = '/sys/bus/pci/devices/0000:41:00.1/physfn/net'
        listdir, stat, opened = os.listdir, os.stat, builtins.open

        def listing(value):
            if value != path:
                return listdir(value)
            if denied:
                raise PermissionError('synthetic sysfs permission refusal')
            return ['ordinary-nic']

        def read(value, *args, **kwargs):
            return opened(peer_file if value == path + '/ordinary-nic/address'
                          else value, *args, **kwargs)

        def observed(value, *args, **kwargs):
            return stat(peer_file if value == path + '/ordinary-nic/address'
                        else value, *args, **kwargs)
        self.stub_out('nova.virt.libvirt.ordinary_power.os.listdir', listing)
        self.stub_out('builtins.open', read)
        self.stub_out('nova.virt.libvirt.ordinary_power.os.stat', observed)
        self.stub_out('nova.pci.utils.get_mac_by_pci_address',
                      lambda *a, **kw: self.fail('legacy permissive MAC reader'))

    def test_actual_pci_metadata_uses_owned_strict_mac_observation(self):
        self.ordinary_pci_metadata_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                                               expected_attrs=['device_metadata'])
        device = current.device_metadata.devices[0]
        self.assertEqual('fa:16:3e:00:00:33', device.mac)
        self.assertEqual(['pci-network'], device.tags)
        self.assertEqual('0000:41:00.1', device.bus.address)

    def test_pci_metadata_permission_error_is_not_absence(self):
        self.ordinary_pci_metadata_peer(denied=True)
        self.assertRaises(PermissionError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_metadata']['state'])
        self.assertNotEqual('succeeded', self.record()['status'])

    def ordinary_retained_mdev_peer(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.virt.libvirt import config
        current = self.start_ordinary()
        device = config.LibvirtConfigGuestHostdevMDEV()
        device.uuid = uuids.ordinary_mdev
        root = etree.fromstring(self.domains[-1].xml.encode())
        root.find('devices').append(device.format_dom())
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        flavor = self.instance.flavor.obj_clone()
        flavor.extra_specs = {'resources:VGPU': '1'}
        db.instance_extra_update_by_uuid(self.context, current.uuid,
            dict(flavor=jsonutils.dumps(dict(cur=flavor.obj_to_primitive(),
                                            old=None, new=None))))
        current = objects.Instance.get_by_uuid(self.context, current.uuid,
            expected_attrs=['flavor', 'system_metadata'])
        name = libvirt_utils.mdev_uuid2name(uuids.ordinary_mdev)
        xml = ("<device><name>%s</name><parent>pci_0000_41_00_0</parent>"
               "<capability type='mdev'><type id='nvidia-442'/><uuid>%s</uuid>"
               "<iommuGroup number='57'/></capability></device>" %
               (name, uuids.ordinary_mdev))
        node = mock.Mock(XMLDesc=mock.Mock(return_value=xml),
                         isActive=mock.Mock(return_value=1))

        def lookup(name_arg):
            self.assertEqual(name, name_arg)
            return node
        self.driver._host.device_lookup_by_name = lookup
        self.driver._host.device_create = mock.Mock(
            side_effect=AssertionError('no mdev create for retained device'))
        return current, uuids.ordinary_mdev, node

    def test_actual_ordinary_hard_retains_existing_mdev_without_create(self):
        current, uuid, node = self.ordinary_retained_mdev_peer()
        self.producer.reboot(self.context, current, 'HARD')
        hostdev = etree.fromstring(self.domains[-1].xml.encode()).find(
            './devices/hostdev')
        self.assertEqual('mdev', hostdev.get('type'))
        self.assertEqual(uuid, hostdev.find('./source/address').get('uuid'))
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertGreater(node.XMLDesc.call_count, 1)
        node.isActive.assert_called()

    def test_actual_ordinary_start_retains_stopped_domain_mdev(self):
        current, uuid, node = self.ordinary_retained_mdev_peer()
        self.domains[-1].raw, self.domains[-1].run_id = 5, None
        db.instance_update(self.context, current.uuid,
                           dict(vm_state='stopped', power_state=4))
        current = objects.Instance.get_by_uuid(self.context, current.uuid)
        self.producer.start(self.context, current)
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertEqual(uuid, self.record()['action_receipts']['start'][
            'mdevs'][0]['uuid'])

    def test_retained_mdev_parent_drift_refuses_before_hard_stop(self):
        from nova.virt.libvirt import ordinary_power
        current, uuid, node = self.ordinary_retained_mdev_peer()
        prepare = ordinary_power.Start.prepare

        def changed(native, *args):
            prepare(native, *args)
            node.XMLDesc.return_value = node.XMLDesc.return_value.replace(
                'pci_0000_41_00_0', 'pci_0000_42_00_0')
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.prepare', changed)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_retained_mdev_inactive_refuses_before_hard_stop(self):
        current, uuid, node = self.ordinary_retained_mdev_peer()
        node.isActive.return_value = 0
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def ordinary_cpu_power_peer(self, strategy='cpu_state'):
        """Actual CPU API/privsep bodies; only sysfs is an external fake."""
        from nova.tests import fixtures as nova_fixtures
        self.flags(cpu_power_management=True,
                   cpu_power_management_strategy=strategy, group='libvirt')
        self.flags(cpu_dedicated_set='1', group='compute')
        numa = objects.InstanceNUMATopology(self.context,
            instance_uuid=self.instance.uuid, cells=[objects.InstanceNUMACell(
                id=0, cpuset=set(), pcpuset={0}, memory=512,
                cpu_pinning_raw={'0': '1'}, cpuset_reserved=set())])
        numa.create()
        self.useFixture(nova_fixtures.PrivsepFixture())
        values = {'online': '1', 'cpufreq/scaling_governor': 'performance'}

        def read(path):
            if path == '/sys/devices/system/cpu/present':
                return '0-2'
            self.assertTrue(path.startswith('/sys/devices/system/cpu/cpu1/'))
            return values[path.split('/cpu1/')[1]]

        def write(path, data):
            self.assertTrue(path.startswith('/sys/devices/system/cpu/cpu1/'))
            self.effects.append(('cpu', data))
            values[path.split('/cpu1/')[1]] = data

        self.stub_out('nova.filesystem.read_sys', read)
        self.stub_out('nova.filesystem.write_sys', write)
        return values

    def test_ordinary_cpu_state_hard_has_owned_down_and_up(self):
        self.ordinary_cpu_power_peer()
        current = self.start_ordinary()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', ('cpu', '0'), ('cpu', '1'),
                          'define', 'launch'], self.effects)

    def test_ordinary_cpu_governor_hard_has_owned_low_and_high(self):
        self.ordinary_cpu_power_peer('governor')
        current = self.start_ordinary()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', ('cpu', 'powersave'),
                          ('cpu', 'performance'), 'define', 'launch'], self.effects)

    def test_cpu_power_policy_drift_refuses_before_hard_stop(self):
        from nova.virt.libvirt import ordinary_power
        self.ordinary_cpu_power_peer()
        current = self.start_ordinary()
        prepare = ordinary_power.Start.prepare

        def changed(native, *args):
            prepare(native, *args)
            self.flags(cpu_power_management_strategy='governor', group='libvirt')
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.prepare', changed)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_cpu_power_unknown_retains_owner_without_up_or_replay(self):
        from nova import filesystem
        self.ordinary_cpu_power_peer()
        current = self.start_ordinary()
        write = filesystem.write_sys

        def lost(path, data):
            write(path, data)
            raise TimeoutError('CPU write reply lost')
        self.stub_out('nova.filesystem.write_sys', lost)
        self.assertRaises(TimeoutError, self.producer.reboot,
                          self.context, current, 'HARD')
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['ordinary_cpu_down']['state'])
        self.assertEqual('needs_reconciliation', record['status'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['destroy', ('cpu', '0')], self.effects)

    def test_live_only_source_drift_refuses_before_hard_destroy(self):
        current = self.start_ordinary()
        domain = self.domains[-1]
        description = domain.XMLDesc
        reads = []

        def changed(flags=0):
            xml = description(flags)
            if not flags:
                reads.append(True)
                if len(reads) > 1:
                    root = etree.fromstring(xml.encode())
                    root.find('./devices/disk/source').set('file', '/unrelated')
                    return etree.tostring(root, encoding='unicode')
            return xml
        domain.XMLDesc = changed
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_suspended_hard_discards_original_save(self):
        current = self.start_ordinary()
        db.instance_update(self.context, current.uuid,
                           dict(vm_state='suspended', power_state=4))
        self.domains[-1].raw, self.domains[-1].run_id = 5, None
        self.domains[-1].saved = True
        current = objects.Instance.get_by_uuid(self.context, current.uuid)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['save_remove', 'define', 'launch'], self.effects)

    def record(self):
        from nova.compute import device_mutation_repository as repository
        token = self.deliveries[-1][1]['token_id']
        return repository.get(self.context, token,
            instance_uuid=self.instance.uuid, project_id=self.instance.project_id)

    def test_destroy_unknown_retains_owner_and_duplicate_does_not_replay(self):
        current = self.start_ordinary()
        domain = self.domains[-1]
        destroy = domain.destroy

        def lost_reply():
            destroy()
            raise TimeoutError('destroy reply lost')
        domain.destroy = lost_reply
        self.assertRaises(TimeoutError, self.producer.reboot,
                          self.context, current, 'HARD')
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['ordinary_stop']['state'])
        self.assertEqual('needs_reconciliation', record['status'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['destroy'], self.effects)
        from nova.db.main import lun_hotplug
        from oslo_utils.fixture import uuidsentinel as uuids
        self.assertRaises(exception.LunHotplugConflict, lun_hotplug.admit,
            self.context, current.uuid, current.project_id, uuids.volume,
            'attach', {}, uuids.key, 'compute1', 'volume_hotplug')
        self.assertIsNotNone(objects.Instance.get_by_uuid(
            self.context, current.uuid).task_state)

    def install_conductor_without_compute_sql(self, allow_stop_owner=False):
        from nova.conductor import rpcapi as conductor_rpc
        from nova.compute import lun_local_power
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        wire = ConductorWire(self)
        owned = []
        original = lun_local_power.LocalPowerSession.instance

        def instance(session):
            value = original(session)
            owned.append(value)
            return value
        self.stub_out('nova.compute.lun_local_power.LocalPowerSession.instance',
                      instance)

        def outside_native(method, request):
            for value in owned:
                scope = getattr(value, '_startup_invocation', None)
                permitted = scope is None or scope._workers == 0
                if allow_stop_owner and scope is not None:
                    from nova.compute import lun_startup, mutation_native
                    permitted = permitted or (type(scope) is lun_startup.Invocation and
                        scope.session.record['kind'] == 'lifecycle_stop' and
                        scope._owner_thread == mutation_native.patcher.original('_thread').get_ident() and
                        scope._workers == 1 and scope._started and not scope._settled and not scope.uncertain)
                self.assertTrue(permitted)
            return request
        wire.before = outside_native
        with mock.patch('nova.rpc.get_client', return_value=wire):
            conductor = conductor_rpc.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', conductor)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        return wire, owned

    def test_actual_start_with_real_conductor_compute_sql_disabled(self):
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_terminal_defaults_cannot_be_injected_into_plan(self):
        from nova.virt.libvirt import ordinary_power
        original = ordinary_power.OrdinaryPreparedGuest.__init__

        def corrupt(prepared, *args):
            original(prepared, *args)
            prepared.outputs['default_swap_device'] = '/dev/unrelated'
        with mock.patch.object(ordinary_power.OrdinaryPreparedGuest,
                               '__init__', corrupt):
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_hard_preserves_original_disk_and_controller_addresses(self):
        current = self.start_ordinary()
        root = etree.fromstring(self.domains[-1].xml.encode())
        for index, node in enumerate(root.findall('./devices/disk') +
                                     root.findall('./devices/controller')):
            etree.SubElement(node, 'address', type='pci', domain='0x0000',
                bus='0x00', slot=hex(index + 7), function='0x0')
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        expected = [etree.tostring(n) for n in root.findall(
            './devices/disk/address') + root.findall('./devices/controller/address')]
        self.producer.reboot(self.context, current, 'HARD')
        actual = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual(expected, [etree.tostring(n) for n in actual.findall(
            './devices/disk/address') + actual.findall('./devices/controller/address')])

    def test_unsupported_feature_on_host_refuses_before_admission(self):
        self.flags(virt_type='qemu', group='libvirt')
        self.assertRaises(exception.DeviceMutationUnsupported,
            self.producer.start, self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertIsNone(current.task_state)
        self.assertEqual([], self.effects)

    def test_d1_readiness_reply_refuses_before_admission(self):
        original = self.compute.require_local_start
        self.compute.require_local_start = lambda context: 1
        self.addCleanup(setattr, self.compute, 'require_local_start', original)
        self.assertRaises(exception.DeviceMutationUnsupported,
            self.producer.start, self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertIsNone(current.task_state)
        self.assertEqual([], self.effects)

    def missing_backing_peer(self):
        from nova import utils as nova_utils
        from nova.virt import images
        from nova.virt.libvirt import driver as driver_module
        from types import SimpleNamespace
        self.flags(images_type='qcow2', group='libvirt')
        self.context.auth_token = 'ordinary-unit-token'
        cache = os.path.join(driver_module.CONF.instances_path,
                             driver_module.CONF.image_cache.subdirectory_name)
        os.makedirs(cache)
        backing = os.path.join(cache, nova_utils.get_hash_str(
            self.instance.image_ref))
        root_path = os.path.join(libvirt_utils.get_instance_path(self.instance),
                                'disk')

        def image_info(path, *args, **kwargs):
            return SimpleNamespace(file_format='qcow2' if path == root_path else
                'raw', backing_file=backing if path == root_path else None,
                virtual_size=4096, disk_size=4096, format_specific=None)
        self.stub_out('nova.virt.libvirt.imagebackend.images.qemu_img_info',
                      image_info)
        self.stub_out('nova.virt.images.IMAGE_API.get', lambda *a: dict(
            id=self.instance.image_ref, disk_format='raw', size=4096))

        def download(context, image_id, data=None, **kwargs):
            self.effects.append('download')
            self.assertIsNotNone(data)
            self.assertNotIn('dest_path', kwargs)
            data.write(b'\0' * 4096)
        self.stub_out('nova.virt.images.IMAGE_API.download', download)
        self.stub_out('nova.privsep.path.utime', lambda path: None)
        return backing

    def test_missing_qcow_backing_is_repaired_before_define(self):
        backing = self.missing_backing_peer()
        original_define = self.define

        def define_after_repair(xml):
            self.assertTrue(os.path.isfile(backing))
            return original_define(xml)
        self.driver._host.get_connection().defineXML = define_after_repair
        self.producer.start(self.context, self.instance)
        self.assertEqual(['download', 'define', 'launch'], self.effects)
        with open(backing, 'rb') as stream:
            self.assertEqual(b'\0' * 4096, stream.read())


    def test_unknown_backing_download_retains_stage_and_exclusion(self):
        from nova.virt import images
        self.missing_backing_peer()
        download = images.IMAGE_API.download

        def lost_reply(*args, **kwargs):
            download(*args, **kwargs)
            raise TimeoutError('download reply lost')
        self.stub_out('nova.virt.images.IMAGE_API.download', lost_reply)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][
            'ordinary_image_fetch:disk']['state'])
        stage = record['action_receipts']['start']['disks'][0]['repair']['stage']
        self.assertTrue(os.path.isfile(stage))
        self.assertEqual(['download'], self.effects)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['download'], self.effects)

    def test_unknown_backing_publication_never_defines_or_replays(self):
        self.missing_backing_peer()
        link = os.link

        def lost_reply(*args, **kwargs):
            link(*args, **kwargs)
            raise TimeoutError('publication reply lost')
        with mock.patch('nova.virt.libvirt.ordinary_power.os.link', lost_reply):
            self.assertRaises(TimeoutError, self.producer.start,
                              self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][
            'ordinary_image_publish:disk']['state'])
        repair = record['action_receipts']['start']['disks'][0]['repair']
        self.assertTrue(os.path.isfile(repair['stage']))
        self.assertTrue(os.path.isfile(repair['target']))
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['download'], self.effects)

    def test_concurrent_identical_backing_is_validated_without_overwrite(self):
        backing = self.missing_backing_peer()
        link = os.link
        existing_inode = []

        def concurrent_publish(source, target, **kwargs):
            with open(target, 'xb') as stream:
                stream.write(b'\0' * 4096)
            existing_inode.append(os.stat(target).st_ino)
            return link(source, target, **kwargs)
        with mock.patch('nova.virt.libvirt.ordinary_power.os.link',
                        concurrent_publish):
            self.producer.start(self.context, self.instance)
        self.assertEqual(existing_inode[0], os.stat(backing).st_ino)
        self.assertEqual(['download', 'define', 'launch'], self.effects)


    def test_backing_repair_real_conductor_has_no_native_closure_rpc(self):
        self.missing_backing_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['download', 'define', 'launch'], self.effects)

    def test_missing_kernel_and_ramdisk_are_repaired(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from types import SimpleNamespace
        self.context.auth_token = 'ordinary-unit-token'
        db.instance_update(self.context, self.instance.uuid,
            dict(kernel_id=uuids.kernel, ramdisk_id=uuids.ramdisk))
        self.instance = objects.Instance.get_by_uuid(self.context,
            self.instance.uuid, expected_attrs=['system_metadata'])
        self.stub_out('nova.virt.images.IMAGE_API.get', lambda context, ident:
            dict(id=ident, disk_format='aki', size=4096))
        self.stub_out('nova.virt.images.qemu_img_info', lambda *a, **kw:
            SimpleNamespace(file_format='raw', backing_file=None,
                virtual_size=4096, disk_size=4096, format_specific=None))
        self.stub_out('nova.privsep.path.utime', lambda path: None)

        def download(context, image_id, data=None, **kwargs):
            self.effects.append('download:' + image_id)
            data.write(b'\0' * 4096)
        self.stub_out('nova.virt.images.IMAGE_API.download', download)
        self.producer.start(self.context, self.instance)
        self.assertEqual(['download:' + uuids.kernel,
                          'download:' + uuids.ramdisk, 'define', 'launch'],
                         self.effects)
        for name in ('kernel', 'ramdisk'):
            self.assertTrue(os.path.isfile(os.path.join(
                libvirt_utils.get_instance_path(self.instance), name)))

    def test_actual_ordinary_rbd_network_disk_retains_native_transport(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = dict(driver_volume_type='rbd', serial=uuids.volume,
            data=dict(name='ordinary-pool/ordinary-volume',
                hosts=['192.0.2.1'], ports=['6789'], auth_enabled=False,
                secret_type='ceph'))
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm,
            instance_uuid=self.instance.uuid, volume_id=uuids.volume,
            attachment_id=uuids.attachment, device_name='/dev/vdb',
            device_type='disk', disk_bus='virtio', source_type='volume',
            destination_type='volume', delete_on_termination=False,
            boot_index=-1, connection_info=jsonutils.dumps(ci)), legacy=False)
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *a:
            dict(id=uuids.attachment, volume_id=uuids.volume,
                 instance=self.instance.uuid, status='attached',
                 connection_info=copy.deepcopy(ci)))
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        sources = root.findall('./devices/disk/source')
        network = next(source for source in sources
                       if source.get('protocol') == 'rbd')
        self.assertEqual('ordinary-pool/ordinary-volume', network.get('name'))
        self.assertEqual('192.0.2.1', network.find('host').get('name'))
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertEqual('same_owner_retained', self.record()['phase_results'][
            'ordinary_volume:' + uuids.bdm]['output']['outcome'])

    def test_required_signature_prerequisite_precedes_original_stop(self):
        self.instance = self.start_ordinary()
        self.missing_backing_peer()
        self.flags(verify_glance_signatures=True, group='glance')
        verifier_service = mock.Mock()
        verifier_service._get_verifier.side_effect = (
            exception.CertificateValidationFailed('missing trusted certificate'))
        self.stub_out('nova.virt.images.IMAGE_API._get_session_and_image_id',
            lambda context, ident: (verifier_service, ident))
        self.assertRaises(exception.CertificateValidationFailed,
            self.producer.reboot, self.context, self.instance, 'HARD')
        self.assertEqual([], self.effects)
        verifier_service._get_verifier.assert_called_once_with(
            self.context, self.instance.image_ref, None)

    def test_no_auth_token_preserves_no_download_branch(self):
        self.missing_backing_peer()
        self.context.auth_token = None
        with mock.patch('nova.virt.images.IMAGE_API.get') as metadata:
            self.producer.start(self.context, self.instance)
        metadata.assert_not_called()
        self.assertEqual(['define', 'launch'], self.effects)

    def test_existing_backing_does_not_require_deleted_glance_image(self):
        backing = self.missing_backing_peer()
        with open(backing, 'xb') as stream:
            stream.write(b'\0' * 4096)
        with mock.patch('nova.virt.images.IMAGE_API.get',
                        side_effect=exception.ImageNotFound(image_id='gone')):
            self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_symlink_cache_directory_cannot_authorize_backing_publication(self):
        backing = self.missing_backing_peer()
        cache = os.path.dirname(backing)
        outside = self.useFixture(fixtures.TempDir()).path
        os.rmdir(cache)
        os.symlink(outside, cache)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        self.assertEqual([], os.listdir(outside))

    def legacy_backing_peer(self):
        from nova.virt import images
        from types import SimpleNamespace
        import shutil
        base = self.missing_backing_peer()
        target = base + '_1'
        root_path = os.path.join(libvirt_utils.get_instance_path(self.instance),
                                'disk')
        sizes = {}

        def info(path, *args, **kwargs):
            return SimpleNamespace(file_format='qcow2' if path == root_path
                else 'raw', backing_file=target if path == root_path else None,
                virtual_size=sizes.get(path, 4096), disk_size=4096,
                format_specific=None)

        def command(*args, **kwargs):
            if args[:2] == ('cp', '-r'):
                self.effects.append('copy')
                shutil.copyfile(args[2], args[3])
            elif args[:4] == ('qemu-img', 'resize', '-f', 'raw'):
                self.effects.append('extend')
                self.assertNotEqual(base, args[4])
                self.assertNotEqual(target, args[4])
                sizes[args[4]] = args[5]
            else:
                self.fail('unexpected native command %r' % (args,))
            return '', ''
        self.stub_out('nova.virt.images.qemu_img_info', info)
        self.stub_out('oslo_concurrency.processutils.execute', command)
        return base, target

    def test_missing_legacy_raw_backing_uses_private_copy_and_extend(self):
        base, target = self.legacy_backing_peer()
        self.producer.start(self.context, self.instance)
        self.assertTrue(os.path.isfile(base))
        self.assertTrue(os.path.isfile(target))
        self.assertEqual(['download', 'copy', 'extend', 'define', 'launch'],
                         self.effects)

    def test_retained_base_legacy_repair_does_not_download(self):
        base, target = self.legacy_backing_peer()
        with open(base, 'xb') as stream:
            stream.write(b'\0' * 4096)
        with mock.patch('nova.virt.images.IMAGE_API.get',
                        side_effect=exception.ImageNotFound(image_id='gone')):
            self.producer.start(self.context, self.instance)
        self.assertTrue(os.path.isfile(target))
        self.assertEqual(['copy', 'extend', 'define', 'launch'], self.effects)

    def qcow_download_peer(self):
        from types import SimpleNamespace
        from nova.virt import images
        base = self.missing_backing_peer()
        root_path = os.path.join(libvirt_utils.get_instance_path(self.instance),
                                'disk')
        header = bytearray(4096)
        header[0:4], header[7], header[30] = b'QFI\xfb', 3, 16
        self.stub_out('nova.virt.images.IMAGE_API.get', lambda *a: dict(
            id=self.instance.image_ref, disk_format='qcow2', size=4096))

        def download(context, ident, data=None, **kwargs):
            self.effects.append('download')
            data.write(header)

        def info(path, *args, **kwargs):
            return SimpleNamespace(file_format='qcow2' if path == root_path or
                path.endswith('.stage') else 'raw',
                backing_file=base if path == root_path else None,
                virtual_size=4096, disk_size=4096, format_specific=None)

        def convert(*args, **kwargs):
            self.assertEqual(('qemu-img', 'convert', '-t', 'writeback', '-O',
                              'raw', '-f', 'qcow2'), args[:8])
            self.effects.append('convert')
            with open(args[-1], 'wb') as stream:
                stream.write(b'\0' * 4096)
            return '', ''
        self.stub_out('nova.virt.images.IMAGE_API.download', download)
        self.stub_out('nova.virt.images.qemu_img_info', info)
        self.stub_out('nova.privsep.utils.supports_direct_io', lambda path: False)
        self.stub_out('oslo_concurrency.processutils.execute', convert)
        return base

    def test_actual_deep_inspection_then_qcow_conversion(self):
        base = self.qcow_download_peer()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['download', 'convert', 'define', 'launch'],
                         self.effects)
        with open(base, 'rb') as stream:
            self.assertEqual(b'\0' * 4096, stream.read())

    def test_unknown_conversion_retains_stage_and_does_not_publish(self):
        from oslo_concurrency import processutils
        base = self.qcow_download_peer()
        convert = processutils.execute

        def lost_reply(*args, **kwargs):
            convert(*args, **kwargs)
            raise TimeoutError('convert reply lost')
        self.stub_out('oslo_concurrency.processutils.execute', lost_reply)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][
            'ordinary_image_convert:disk']['state'])
        stage = record['action_receipts']['start']['repairs'][0]['stage']
        self.assertTrue(os.path.isfile(stage + '.converted'))
        self.assertFalse(os.path.exists(base))
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['download', 'convert'], self.effects)

    def test_unknown_legacy_resize_retains_private_copy_without_publication(self):
        from oslo_concurrency import processutils
        base, target = self.legacy_backing_peer()
        command = processutils.execute

        def lost_reply(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[0] == 'qemu-img':
                raise TimeoutError('resize reply lost')
            return result
        self.stub_out('oslo_concurrency.processutils.execute', lost_reply)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][
            'ordinary_legacy_extend:disk']['state'])
        self.assertTrue(os.path.isfile(base))
        self.assertFalse(os.path.exists(target))
        stage = record['action_receipts']['start']['legacy'][0]['stage']
        self.assertTrue(os.path.isfile(stage))
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['download', 'copy', 'extend'], self.effects)

    def bound_ordinary_volume(self, ci):
        from oslo_utils.fixture import uuidsentinel as uuids
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm,
            instance_uuid=self.instance.uuid, volume_id=uuids.volume,
            attachment_id=uuids.attachment, device_name='/dev/vdb',
            device_type='disk', disk_bus='virtio', source_type='volume',
            destination_type='volume', delete_on_termination=False,
            boot_index=-1, connection_info=jsonutils.dumps(ci)), legacy=False)
        attached_ci = copy.deepcopy(ci)
        attached_ci['data'].pop('device_path', None)
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *a:
            dict(id=uuids.attachment, volume_id=uuids.volume,
                 instance=self.instance.uuid, status='attached',
                 connection_info=attached_ci))
        return uuids.bdm

    def nfs_volume_peer(self):
        from nova.privsep import ordinary_nfs_graph
        from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsPinnedABI
        self.nfs_abi = self.useFixture(NfsPinnedABI())
        self.stub_out('nova.privsep.ordinary_nfs_graph.observe', ordinary_nfs_graph._observe)
        import io
        from nova import utils as nova_utils
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.virt.libvirt.volume import mount
        manager = mount._HostMountStateManager()
        manager.bind_reservations(self.context, self.instance.host)
        manager.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.nfs_manager = manager
        self.stub_out('nova.virt.libvirt.volume.mount.get_manager',
                      lambda: manager)
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__', manager)
        mount_base = self.useFixture(fixtures.TempDir()).path
        self.flags(nfs_mount_point_base=mount_base, group='libvirt')
        export = '192.0.2.55:/ordinary-volume-export'
        mountpoint = os.path.join(mount_base, nova_utils.get_hash_str(export))
        os.mkdir(mountpoint)
        self.nfs_abi.mount(mountpoint, export)
        filename = 'volume-' + uuids.volume
        path = os.path.join(mountpoint, filename)
        with open(path, 'wb') as stream:
            stream.write(b'ordinary-volume')
        ci = dict(driver_volume_type='nfs', serial=uuids.volume,
            data=dict(export=export, name=filename, device_path=path))
        self.bound_ordinary_volume(ci)
        self.nfs_mount_rows = '10 1 0:42 / %s rw - nfs %s rw\n' % (
            mountpoint, export)
        self.useFixture(fixtures.MockPatch(
            'nova.virt.libvirt.volume.mount.open',
            new=lambda *a, **kw: io.StringIO(self.nfs_mount_rows), create=True))
        return ci

    def test_actual_nfs_volume_retains_verified_export_and_file(self):
        ci = self.nfs_volume_peer()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertIn(ci['data']['device_path'], [d.get('file') for d in
            root.findall('./devices/disk/source')])
        volume = self.record()['action_receipts']['start']['volumes'][0]
        self.assertEqual('nfs_file', volume['kind'])
        self.assertEqual(ci['data']['export'], volume['evidence']['mount'][
            'export'])

    def test_existing_nfs_file_with_wrong_export_is_not_retention_proof(self):
        ci = self.nfs_volume_peer()
        self.nfs_mount_rows = self.nfs_mount_rows.replace(ci['data']['export'], '192.0.2.99:/foreign')
        self.stub_out('nova.privsep.fs.mount',
                      lambda *a: self.fail('foreign mounted export cannot become needed mount'))
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)


    def missing_nfs_mount_peer(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.nfs_volume_peer()
        rows = self.nfs_mount_rows
        self.nfs_mount_rows = ''
        before = copy.deepcopy(ci)
        before['data'].pop('device_path')
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(before)
        bdm.save()

        def mounted(fstype, export, mountpoint, options):
            self.assertEqual('nfs', fstype)
            self.assertEqual(ci['data']['export'], export)
            self.assertEqual(os.path.dirname(ci['data']['device_path']),
                             mountpoint)
            self.effects.append('mount')
            self.nfs_mount_rows = rows
            return '', ''
        self.stub_out('nova.privsep.fs.mount', mounted)
        return ci

    def test_missing_nfs_mount_has_owned_effect_and_finite_ci_write(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.missing_nfs_mount_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        self.assertEqual(ci, jsonutils.loads(current.connection_info))
        self.assertEqual(['mount', 'define', 'launch'], self.effects)
        phase = self.record()['phases']['ordinary_mount:' + uuids.bdm]
        self.assertEqual('CONFIRMED', phase['state'])

    def test_unknown_nfs_mount_restores_shared_exclusion_without_retry(self):
        from nova.privsep import fs
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.virt.libvirt.volume import mount
        self.missing_nfs_mount_peer()
        mounted = fs.mount

        def lost_reply(*args):
            mounted(*args)
            raise TimeoutError('mount reply lost')
        self.stub_out('nova.privsep.fs.mount', lost_reply)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][
            'ordinary_mount:' + uuids.bdm]['state'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['mount'], self.effects)
        references = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')
        restored = mount._HostMountStateManager()
        restored.restore_lifecycle(references['current'], references['pending'],
                                   'compute1')
        restored.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual(1, len(restored.pending_resources()))
        with restored.get_state() as state:
            self.assertRaises(exception.DeviceMutationConflict,
                state._require_settled,
                restored.pending_resources()[0]['reference']['mountpoint'])

    def ordinary_share_peer(self):
        from nova.virt.libvirt import share_mount
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        mapping = objects.ShareMapping(self.context, uuid=uuids.mapping,
            instance_uuid=self.instance.uuid, share_id=uuids.share, status='inactive',
            tag='ordinary-data', export_location='server:/share', share_proto='NFS')
        mapping.create()
        intent = share_mount.prepare(self.driver, self.instance, mapping, 'mount')
        self.share_mount_table = None
        singleton = mount._HostMountStateManager()
        singleton.bind_reservations(self.context, self.instance.host)
        singleton.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__', singleton)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path: self.share_mount_table)
        self.stub_out('nova.virt.libvirt.volume.mount.fileutils.ensure_tree', lambda *args: None)
        def mounted(*args):
            self.assertEqual(('nfs', 'server:/share', intent['mountpoint']), args[:3])
            self.effects.append('mount')
            self.share_mount_table = share_mount.expected_mount(intent)
        self.stub_out('nova.privsep.fs.mount', mounted)
        return mapping, singleton, intent

    def test_ordinary_share_start_and_hard_retain_mount_and_finish_status(self):
        mapping, singleton, intent = self.ordinary_share_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['mount', 'define', 'launch'], self.effects)
        root = etree.fromstring(self.domains[-1].xml.encode())
        filesystem = root.find('./devices/filesystem')
        self.assertEqual(intent['mountpoint'], filesystem.find('source').get('dir'))
        self.assertEqual('ordinary-data', filesystem.find('target').get('dir'))
        self.assertEqual('active', objects.ShareMapping.get_by_instance_uuid_and_share_id(
            self.context, self.instance.uuid, mapping.share_id).status)
        self.assertEqual([], singleton.pending_resources())
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual([], singleton.pending_resources())
        self.assertEqual(1, len(singleton.state.mountpoints[intent['mountpoint']].references))
        self.assertIsNone(self.record()['action_receipts']['local_power']['topology'])

    def test_ordinary_share_unknown_mount_prevents_define_and_status_write(self):
        from nova.privsep import fs
        mapping, singleton, intent = self.ordinary_share_peer()
        actual = fs.mount
        def lost(*args):
            actual(*args)
            raise TimeoutError('share mount reply lost')
        self.stub_out('nova.privsep.fs.mount', lost)
        self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        self.assertEqual(['mount'], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases']['mount:' + mapping.uuid]['state'])
        self.assertEqual('inactive', objects.ShareMapping.get_by_instance_uuid_and_share_id(
            self.context, self.instance.uuid, mapping.share_id).status)
        self.assertEqual(1, len(singleton.pending_resources()))
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['mount'], self.effects)

    def test_ordinary_share_wrong_mount_refuses_before_hard_stop(self):
        mapping, singleton, intent = self.ordinary_share_peer()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        self.share_mount_table = dict(self.share_mount_table, export='server:/foreign')
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual(1, self.domains[-1].raw)

    def test_ordinary_share_xml_tag_tamper_refuses_before_mount(self):
        self.ordinary_share_peer()
        actual = self.driver._guest_add_virtiofs_for_share
        def changed(guest, instance, shares):
            actual(guest, instance, shares)
            filesystem = next(device for device in guest.devices if device.root_name == 'filesystem')
            filesystem.target_dir = 'foreign-tag'
        self.driver._guest_add_virtiofs_for_share = changed
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_ordinary_share_terminal_failure_rolls_back_mapping_and_instance(self):
        from nova.db.main import pvs_mutation
        mapping, singleton, intent = self.ordinary_share_peer()
        actual = pvs_mutation.write_lifecycle_mount_status
        def fail(context, instance, intent, result):
            actual(context, instance, intent, result)
            raise RuntimeError('terminal transaction failed')
        self.stub_out('nova.db.main.pvs_mutation.write_lifecycle_mount_status', fail)
        self.assertRaises(RuntimeError, self.producer.start, self.context, self.instance)
        self.assertEqual(['mount', 'define', 'launch'], self.effects)
        self.assertEqual('inactive', objects.ShareMapping.get_by_instance_uuid_and_share_id(
            self.context, self.instance.uuid, mapping.share_id).status)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertEqual('stopped', current.vm_state)
        self.assertNotEqual('succeeded', self.record()['status'])
        self.assertEqual([], singleton.pending_resources())
        self.assertEqual(1, len(singleton.state.mountpoints[intent['mountpoint']].references))

    def nfs_removal_peer(self, live=False, share=False):
        from types import SimpleNamespace
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.nfs_volume_peer()
        if share:
            objects.ShareMapping(self.context, uuid=uuids.mapping,
                instance_uuid=self.instance.uuid, share_id=uuids.share, status='inactive',
                tag='coexisting-share', export_location=ci['data']['export'], share_proto='NFS').create()
        self.producer.start(self.context, self.instance)
        domain = self.domains[-1]
        domain.raw, domain.run_id = (1, 23) if live else (5, None)
        root = etree.fromstring(domain.xml.encode())
        disk = root.xpath("./devices/disk[target/@dev='vdb']")[0]
        etree.SubElement(disk, 'address', type='pci', domain='0x0000', bus='0x00', slot='0x07', function='0x0')
        if live:
            etree.SubElement(disk, 'alias', name='ua-nfs')
        domain.xml = etree.tostring(root, encoding='unicode')
        live_xml = [domain.xml]
        if live:
            from nova.virt.libvirt import event as libvirt_event
            self.driver._device_event_handler = libvirt_driver.AsyncDeviceEventsHandler()
            self.flags(device_detach_timeout=1, device_detach_attempts=3, group='libvirt')
            domain.XMLDesc = lambda flags=0: domain.xml if flags & libvirt_driver.libvirt.VIR_DOMAIN_XML_INACTIVE else live_xml[0]
        def detach(xml, flags):
            persistent = bool(flags & libvirt_driver.libvirt.VIR_DOMAIN_AFFECT_CONFIG)
            root = etree.fromstring((domain.xml if persistent else live_xml[0]).encode())
            disk = root.xpath("./devices/disk[target/@dev='vdb']")[0]
            disk.getparent().remove(disk)
            result = etree.tostring(root, encoding='unicode')
            if persistent:
                domain.xml = result
            else:
                live_xml[0] = result
            self.effects.append(('detach-config' if persistent else 'detach-live') if live else 'detach')
            if live and not persistent:
                self.assertTrue(self.driver._device_event_handler.notify_waiters(
                    libvirt_event.DeviceRemovedEvent(self.instance.uuid, 'ua-nfs')))
        domain.detachDeviceFlags = detach
        self.effects.clear()
        def unmount(path):
            self.assertEqual(os.path.dirname(ci['data']['device_path']), path)
            self.effects.append('umount')
            self.nfs_mount_rows = ''
        self.stub_out('nova.privsep.fs.umount_once', unmount)
        self.compute.volume_api = SimpleNamespace(
            get=lambda *a, **k: dict(id=uuids.volume, size=1, multiattach=False),
            begin_detaching_once=lambda *a: None,
            attachment_delete_once=lambda *a: self.effects.append('cinder_delete'))
        self.driver._volume_api = self.compute.volume_api
        self.producer.volume_api = self.compute.volume_api
        self.producer._record_action_start = lambda *a: None
        self.compute._notify_volume_usage_detach = lambda *a: None
        self.compute._notify_about_instance_usage = lambda *a, **k: None
        self.stub_out('nova.compute.utils.notify_about_volume_attach_detach', lambda *a, **k: None)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        current.vm_state, current.power_state = ('active', 1) if live else ('stopped', 4)
        current.save()
        self.install_conductor_without_compute_sql()
        return current, storage_mutation.selected_transport(self.producer)

    def test_actual_nfs_detach_refreshes_shared_reservations_before_guest_effect(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.nfs_removal_peer(live=True)
        with mock.patch.object(self.nfs_manager, 'refresh_reservations',
                side_effect=exception.DeviceMutationConflict()) as refresh:
            self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
                self.producer, self.context, current, dict(id=uuids.volume,
                    attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        refresh.assert_called_once()
        self.assertEqual([], self.effects)

    def test_actual_stopped_nfs_later_detach_removes_only_owned_last_user(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.nfs_removal_peer()
        storage_mutation.detach(self.producer, self.context, current, dict(id=uuids.volume,
            attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach', 'umount', 'cinder_delete'], self.effects)
        self.assertEqual({}, self.nfs_manager.state.mountpoints)

    def test_actual_nfs_bdm_detach_preserves_coexisting_ordinary_share(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.nfs_removal_peer(live=True, share=True)
        path = next(iter(self.nfs_manager.state.mountpoints))
        self.assertEqual(2, len(self.nfs_manager.state.mountpoints[path].references))
        storage_mutation.detach(self.producer, self.context, current, dict(id=uuids.volume,
            attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach-config', 'detach-live', 'cinder_delete'], self.effects)
        point = self.nfs_manager.state.mountpoints[path]
        self.assertEqual({('share', uuids.mapping, current.uuid)}, set(point.references))
        self.assertEqual('retained', self.record()['phase_results']['compute_volume_detach'][
            'output']['ordinary_nfs_mount']['outcome'])
        self.assertEqual([], self.nfs_manager.pending_resources())
        self.assertEqual('active', objects.ShareMapping.get_by_instance_uuid_and_share_id(
            self.context, current.uuid, uuids.share).status)

    def test_ordinary_share_mapping_drift_refuses_before_mount(self):
        from nova.compute import lun_local_power
        mapping, singleton, intent = self.ordinary_share_peer()
        original = lun_local_power.LocalPowerSession.action
        def changed(session, name, *args):
            if name == 'prepare_start':
                current = objects.ShareMapping.get_by_instance_uuid_and_share_id(
                    self.context, self.instance.uuid, mapping.share_id)
                current.tag = 'changed-tag'
                current.save()
            return original(session, name, *args)
        self.stub_out('nova.compute.lun_local_power.LocalPowerSession.action', changed)
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        self.assertEqual([], singleton.pending_resources())

    def test_ordinary_share_plan_binds_complete_filesystem_shape(self):
        from nova.compute import ordinary_power_contract
        self.ordinary_share_peer()
        self.producer.start(self.context, self.instance)
        record = self.record()
        original = record['action_receipts']['start']
        changes = [lambda fs: fs.set('accessmode', 'mapped'),
            lambda fs: fs.find('driver').set('queue', '512'),
            lambda fs: fs.find('source').set('dir', '/foreign'),
            lambda fs: fs.append(etree.Element('readonly')),
            lambda fs: fs.getparent().append(copy.deepcopy(fs))]
        for change in changes:
            plan = copy.deepcopy(original)
            root = etree.fromstring(plan['frontend'].encode())
            change(root.find('./devices/filesystem'))
            plan['frontend'] = etree.tostring(root, encoding='unicode')
            self.assertRaises(exception.DeviceMutationConflict, ordinary_power_contract.validate, record, plan)

    def test_actual_active_nfs_later_detach_owns_config_live_and_unmount(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.nfs_removal_peer(live=True)
        storage_mutation.detach(self.producer, self.context, current, dict(id=uuids.volume,
            attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach-config', 'detach-live', 'umount', 'cinder_delete'], self.effects)
        self.assertEqual('unmounted', self.record()['phase_results']['compute_volume_detach'][
            'output']['ordinary_nfs_mount']['outcome'])

    def test_unknown_nfs_later_unmount_restores_even_after_bdm_deletion(self):
        from nova.compute import storage_mutation
        from nova.privsep import fs
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.nfs_removal_peer()
        unmount = fs.umount_once
        def lost(path):
            unmount(path)
            raise TimeoutError('unmount result lost')
        self.stub_out('nova.privsep.fs.umount_once', lost)
        self.assertRaises((TimeoutError, exception.DeviceMutationConflict), storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach', 'umount'], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases']['compute_volume_detach']['state'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['detach', 'umount'], self.effects)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, current.uuid)
        bdm.destroy()
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, current.host)
        self.assertEqual(1, len(refs['pending']))
        self.assertEqual('umount', refs['pending'][0]['reference']['action'])
        restored = mount._HostMountStateManager()
        restored.restore_lifecycle(refs['current'], refs['pending'], current.host)
        restored.host_up(mock.Mock(list_guests=lambda **kw: []))
        path = refs['pending'][0]['reference']['mountpoint']
        self.assertRaises(exception.DeviceMutationConflict, restored.state._require_settled, path)
        self.assertEqual(1, len(restored.state.mountpoints[path].references))

    def lost_nfs_removal_confirmation(self, committed, retained=False):
        from nova.compute import device_mutation_repository as repository
        from nova.compute import storage_mutation
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.nfs_removal_peer(live=True)
        path = next(iter(self.nfs_manager.state.mountpoints))
        if retained:
            self.nfs_manager.state.mountpoints[path].add_attachment('other-volume', uuids.other)
        original = repository.confirm
        def confirm(context, token_id, **kwargs):
            if kwargs['grant']['phase'] == 'compute_volume_detach':
                if committed:
                    original(context, token_id, **kwargs)
                raise TimeoutError('NFS detach confirmation reply lost')
            return original(context, token_id, **kwargs)
        self.stub_out('nova.compute.device_mutation_repository.confirm', confirm)
        self.assertRaises(TimeoutError, storage_mutation.detach, self.producer,
            self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        expected = ['detach-config', 'detach-live'] + ([] if retained else ['umount']) + ['cinder_delete']
        self.assertEqual(expected, self.effects)
        self.assertEqual(1, len(self.nfs_manager.pending_resources()))
        self.assertEqual(1, len(self.nfs_manager.state.mountpoints[path].references))
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, current.host)
        self.assertEqual(0 if committed else 1, len(refs['pending']))
        self.assertEqual([], refs['current'])
        self.nfs_manager.host_down()
        self.nfs_manager.restore_lifecycle(refs['current'], refs['pending'], current.host)
        self.nfs_manager.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertRaises(exception.DeviceMutationConflict, self.nfs_manager.state._require_settled, path)
        fresh = mount._HostMountStateManager()
        fresh.restore_lifecycle(refs['current'], refs['pending'], current.host)
        fresh.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual(0 if committed else 1, len(fresh.pending_resources()))
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(expected, self.effects)

    def test_nfs_removal_confirm_failure_retains_local_and_durable_exclusion(self):
        self.lost_nfs_removal_confirmation(False)

    def test_nfs_removal_committed_lost_confirm_retains_only_local_quarantine(self):
        self.lost_nfs_removal_confirmation(True)

    def test_nfs_retained_user_lost_confirm_keeps_reference_without_umount(self):
        self.lost_nfs_removal_confirmation(False, retained=True)

    def lost_nfs_mount_confirmation(self, committed):
        from nova.compute import lun_local_power
        ci = self.nfs_volume_peer()
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            if name == 'confirm' and args[0]['phase'].startswith('ordinary_mount:'):
                if committed:
                    original(session, name, *args)
                raise TimeoutError('mount confirmation reply lost')
            return original(session, name, *args)
        self.stub_out('nova.compute.lun_local_power.LocalPowerSession.action', action)
        self.install_conductor_without_compute_sql()
        self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        path = os.path.dirname(ci['data']['device_path'])
        self.assertEqual(1, len(self.nfs_manager.pending_resources()))
        self.assertEqual(1, len(self.nfs_manager.state.mountpoints[path].references))
        self.nfs_manager.host_down()
        self.nfs_manager.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertRaises(exception.DeviceMutationConflict, self.nfs_manager.state._require_settled, path)
        self.assertEqual([], self.effects)

    def test_nfs_mount_confirm_failure_keeps_local_quarantine(self):
        self.lost_nfs_mount_confirmation(False)

    def test_nfs_mount_committed_lost_reply_keeps_local_quarantine(self):
        self.lost_nfs_mount_confirmation(True)

    def test_confirmed_nfs_reference_restore_and_replacement_filter(self):
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        self.nfs_volume_peer()
        self.producer.start(self.context, self.instance)
        references = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')
        self.assertEqual(1, len(references['current']))
        singleton = mount._HostMountStateManager()
        singleton.restore_lifecycle(references['current'], [], 'compute1')
        intent, result = references['current'][0]
        self.assertEqual({('ordinary_bdm', uuids.bdm, self.instance.uuid)},
                         set(singleton.owned_mounts[intent['mountpoint']].references))
        self.assertRaises(exception.DeviceMutationConflict,
            mount._HostMountStateManager().restore_lifecycle,
            references['current'], [], 'another-host')
        invalid = copy.deepcopy(intent)
        invalid['mapping_before'] = {}
        self.assertRaises(exception.DeviceMutationConflict,
            mount._HostMountStateManager().restore_lifecycle,
            [(invalid, result)], [], 'compute1')
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.attachment_id = uuids.replacement_attachment
        bdm.save()
        current = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')
        self.assertEqual([], current['current'])

    def test_nfs_ci_drift_cannot_publish_connection_result(self):
        from nova.compute import lun_local_power
        from oslo_utils.fixture import uuidsentinel as uuids
        self.missing_nfs_mount_peer()
        action = lun_local_power.LocalPowerSession.action

        def changed_before_confirm(session, name, *args):
            if name == 'confirm' and args[0]['phase'].startswith(
                    'ordinary_volume:'):
                bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
                    self.context, uuids.volume, self.instance.uuid)
                bdm.connection_info = jsonutils.dumps(dict(
                    driver_volume_type='nfs', data=dict(export='other:/export',
                        name='other')))
                bdm.save()
            return action(session, name, *args)
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action',
                               changed_before_confirm):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.producer.start, self.context, self.instance)
        self.assertEqual(['mount'], self.effects)
        self.assertEqual('DISPATCHED', self.record()['phases'][
            'ordinary_volume:' + uuids.bdm]['state'])

    def nvme_namespace_peer(self):
        import stat
        from types import SimpleNamespace
        from os_brick.initiator.connectors import nvmeof
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume, data=dict(
            target_nqn='nqn.2014-08.org.nvmexpress:ordinary-volume',
            host_nqn='nqn.2014-08.org.nvmexpress:ordinary-host',
            vol_uuid=uuids.namespace, portals=[['192.0.2.70', '4420', 'tcp']],
            device_path='/dev/nvme4n2'))
        self.bound_ordinary_volume(ci)
        controller = nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme4'
        namespace = controller + '/nvme4n2'
        self.nvme_sysfs = {
            (controller, 'subsysnqn'): ci['data']['target_nqn'],
            (controller, 'hostnqn'): ci['data']['host_nqn'],
            (controller, 'transport'): 'tcp',
            (controller, 'address'): 'traddr=192.0.2.70,trsvcid=4420',
            (controller, 'state'): 'live',
            (namespace, 'uuid'): uuids.namespace,
            ('/sys/class/block/nvme4n2', 'dev'): '25:2'}
        actual_glob = __import__('glob').glob

        def globbed(pattern, *args, **kwargs):
            if pattern == nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*':
                return [controller]
            if pattern == controller + '/nvme*':
                return [namespace]
            return actual_glob(pattern, *args, **kwargs)
        self.stub_out('os_brick.initiator.connectors.nvmeof.glob.glob', globbed)
        self.stub_out('os_brick.initiator.connectors.nvmeof.sysfs_property',
            lambda prop, path: self.nvme_sysfs.get((path, prop)))
        actual_stat = os.stat
        self.nvme_device_present = True

        def statted(path, *args, **kwargs):
            if path == '/dev/nvme4n2':
                if not self.nvme_device_present:
                    raise FileNotFoundError(path)
                return SimpleNamespace(st_mode=stat.S_IFBLK,
                                       st_rdev=os.makedev(25, 2))
            return actual_stat(path, *args, **kwargs)
        self.stub_out('os.stat', statted)
        self.stub_out('os_brick.utils.get_host_nqn',
            lambda: self.fail('retention may not create missing host NQN'))
        return ci, controller

    def nvme_md_peer(self):
        from nova.compute import ordinary_md_runtime
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', ordinary_md_runtime.State())
        import stat
        from types import SimpleNamespace
        from os_brick.initiator.connectors import nvmeof
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_md
        from nova.tests.unit.virt.libvirt.test_ordinary_md import ArrayTest
        selected, attrs, listings, members, namespace = ArrayTest.fixture(self)
        targets = [dict(target_nqn='nqn.2014-08.org.nvmexpress:replica-' + str(i),
            host_nqn='nqn.2014-08.org.nvmexpress:ordinary-host',
            vol_uuid=ident, portals=[['192.0.2.' + str(70 + i), '4420', 'tcp']])
            for i, ident in enumerate((uuids.namespace, uuids.second_namespace))]
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume,
            data=dict(volume_replicas=targets, replica_count=2, vol_uuid=uuids.volume,
                      alias='array', device_path='/dev/md/array'))
        self.bound_ordinary_volume(ci)
        for item in selected:
            attrs['/sys/dev/block/%s:%s/dev' % (item['block']['major'], item['block']['minor'])] = '%s:%s' % (item['block']['major'], item['block']['minor'])
        table, patterns = {}, {}
        for i, target in enumerate(targets):
            controller = nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme' + str(4 + i)
            ns = controller + '/nvme' + str(4 + i) + 'n2'
            patterns[controller + '/nvme*'] = [ns]
            table.update({(controller, 'subsysnqn'): target['target_nqn'],
                (controller, 'hostnqn'): target['host_nqn'], (controller, 'state'): 'live',
                (controller, 'transport'): 'tcp',
                (controller, 'address'): 'traddr=%s,trsvcid=4420' % target['portals'][0][0],
                (ns, 'uuid'): target['vol_uuid'],
                ('/sys/class/block/' + ns.rsplit('/', 1)[1], 'dev'): '25:' + str(2 + i)})
        patterns[nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*'] = [
            nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme4', nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme5']
        original_glob, original_stat = nvmeof.glob.glob, os.stat
        self.stub_out('os_brick.initiator.connectors.nvmeof.glob.glob',
            lambda pattern, *args, **kw: patterns[pattern] if pattern in patterns else original_glob(pattern, *args, **kw))
        self.stub_out('os_brick.initiator.connectors.nvmeof.sysfs_property', lambda key, path: table.get((path, key)))
        def statted(path, *args, **kwargs):
            if path in ('/dev/md0', '/dev/md/array'):
                return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(9, 0))
            for item in selected:
                if path == item['path']:
                    return SimpleNamespace(st_mode=stat.S_IFBLK,
                        st_rdev=os.makedev(item['block']['major'], item['block']['minor']))
            return original_stat(path, *args, **kwargs)
        self.stub_out('os.stat', statted)
        self.stub_out('nova.privsep.ordinary_md._text', attrs.__getitem__)
        self.stub_out('nova.privsep.ordinary_md._entries', listings.__getitem__)
        self.stub_out('nova.privsep.ordinary_md._sysfs_inode', lambda path: dict(dev=7, ino=80))
        self.stub_out('nova.privsep.ordinary_md.namespace', namespace)
        self.stub_out('nova.privsep.ordinary_md.inspect', ordinary_md.observe)
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.connect_volume',
                      lambda *args: self.fail('retention cannot call generic NVMe connector'))
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.run_mdadm',
                      lambda *args: self.fail('retention cannot assemble/create/stop MD'))
        self.install_nvme_md_alias_peer()
        self.nvme_md_maps = table, patterns, listings
        return ci, attrs, members

    def install_nvme_md_alias_peer(self):
        import contextlib
        from nova.privsep import ordinary_md_alias as alias_native
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        observed = observation(True, True)
        observed['link']['target'] = '../md0'
        @contextlib.contextmanager
        def opened(alias, name):
            self.assertEqual(('array', 'md0'), (alias, name))
            yield dict(base=20, directory=21, link=22), observed
        self.stub_out('nova.privsep.sys_admin_pctxt.client_mode', False)
        self.stub_out('nova.privsep.ordinary_md_alias._opened', opened)
        self.stub_out('nova.privsep.ordinary_md_alias._capture', lambda alias, name: copy.deepcopy(observed))
        return observed

    def two_retained_md_missing_parent_peer(self):
        """Two independent real proof graphs; only native filesystem leaves fake."""
        import contextlib
        import stat
        from types import SimpleNamespace
        from os_brick.initiator.connectors import nvmeof
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import node, observation
        ci, attrs, members = self.nvme_md_peer()
        table, patterns, listings = self.nvme_md_maps
        second = copy.deepcopy(ci)
        second['serial'] = second['data']['vol_uuid'] = uuids.second_volume
        second['data'].update(alias='second-array', device_path='/dev/md1')
        for i, replica in enumerate(second['data']['volume_replicas']):
            replica['target_nqn'] += '-second'
            replica['vol_uuid'] = (uuids.third_namespace, uuids.fourth_namespace)[i]
        db.block_device_mapping_create(self.context, dict(uuid=uuids.second_bdm,
            instance_uuid=self.instance.uuid, volume_id=uuids.second_volume,
            attachment_id=uuids.second_attachment, device_name='/dev/vdc',
            device_type='disk', disk_bus='virtio', source_type='volume',
            destination_type='volume', delete_on_termination=False,
            boot_index=-1, connection_info=jsonutils.dumps(second)), legacy=False)
        def attachment(api, context, identifier):
            value = ci if identifier == uuids.attachment else second
            self.assertIn(identifier, (uuids.attachment, uuids.second_attachment))
            public = copy.deepcopy(value); public['data'].pop('device_path')
            return dict(id=identifier, volume_id=value['serial'], instance=self.instance.uuid,
                        status='attached', connection_info=public)
        self.stub_out('nova.volume.cinder.API.attachment_get', attachment)
        def remap(value):
            if isinstance(value, str):
                return value.replace('md0', 'md1').replace('nvme4', 'nvme6').replace('nvme5', 'nvme7').replace('25:2', '25:4').replace('25:3', '25:5').replace('9:0', '9:1').replace('61616161-6161-6161-6161-616161616161', '62626262-6262-6262-6262-626262626262')
            return value
        attrs.update({remap(k): remap(v) for k, v in list(attrs.items())})
        listings.update({remap(k): [remap(v) for v in vals] for k, vals in list(listings.items())})
        for i, old in enumerate(list(members)):
            value = copy.deepcopy(old)
            value['path'] = remap(value['path']); value['block']['minor'] += 2
            value['inode'].update(ino=20 + i, rdev=os.makedev(25, 4 + i))
            value['public']['metadata']['identity']['array_uuid'] = '62' * 16
            value['public']['bitmap']['identity']['array_uuid'] = '62' * 16
            members.append(value)
        for i, target in enumerate(second['data']['volume_replicas']):
            controller = nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme' + str(6 + i)
            ns = controller + '/nvme' + str(6 + i) + 'n2'
            patterns[controller + '/nvme*'] = [ns]
            patterns[nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*'].append(controller)
            table.update({(controller, 'subsysnqn'): target['target_nqn'],
                (controller, 'hostnqn'): target['host_nqn'], (controller, 'state'): 'live',
                (controller, 'transport'): 'tcp',
                (controller, 'address'): 'traddr=%s,trsvcid=4420' % target['portals'][0][0],
                (ns, 'uuid'): target['vol_uuid'],
                ('/sys/class/block/' + ns.rsplit('/', 1)[1], 'dev'): '25:' + str(4 + i)})
        fs, effects = dict(directory=None, links={}), []
        names = {'array': 'md0', 'second-array': 'md1'}
        def capture(alias, name):
            self.assertEqual(names[alias], name)
            value = observation(False)
            value['directory'] = copy.deepcopy(fs['directory'])
            value['link'] = copy.deepcopy(fs['links'].get(alias))
            if fs['directory'] is not None: value['credentials'] = None
            return value
        @contextlib.contextmanager
        def opened(alias, name, select_name=False):
            if select_name and alias not in fs['links']: names[alias] = name
            yield dict(base=20, directory=21 if fs['directory'] else None,
                       link=22 if alias in fs['links'] else None), capture(alias, name)
        self.stub_out('nova.privsep.ordinary_md_alias._capture', capture)
        self.stub_out('nova.privsep.ordinary_md_alias._opened', opened)
        self.stub_out('nova.privsep.ordinary_md_alias.credentials',
            lambda: dict(uid=[0, 0, 0, 0], gid=[0, 0, 0, 0], umask=0o022))
        original_stat, original_mkdir, original_symlink = os.stat, os.mkdir, os.symlink
        def stat_(path, *args, **kw):
            aliases = {'/dev/md/array': 0, '/dev/md/second-array': 1}
            if path in aliases:
                if path.rsplit('/', 1)[1] not in fs['links']: raise FileNotFoundError()
                return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(9, aliases[path]))
            if path == '/dev/md1': return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(9, 1))
            for member in members[2:]:
                if path == member['path']: return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=member['inode']['rdev'])
            return original_stat(path, *args, **kw)
        def mkdir(path, mode=0o777, *, dir_fd=None):
            if dir_fd != 20: return original_mkdir(path, mode, dir_fd=dir_fd)
            self.assertEqual(('md', 0o755), (path, mode)); self.assertIsNone(fs['directory'])
            fs['directory'] = node(2); effects.append('mkdir')
        def symlink(target, path, *, dir_fd=None):
            if dir_fd != 21: return original_symlink(target, path, dir_fd=dir_fd)
            self.assertNotIn(path, fs['links'])
            self.assertEqual('../' + names[path], target)
            fs['links'][path] = dict(identity=node(3 + len(fs['links']), stat.S_IFLNK | 0o777), target=target)
            effects.append('symlink:' + path)
        self.stub_out('os.stat', stat_); self.stub_out('os.mkdir', mkdir); self.stub_out('os.symlink', symlink)
        self.two_md_peer = dict(attrs=attrs, members=members, listings=listings, names=names, fs=fs)
        return effects, fs

    def two_absent_md_missing_parent_peer(self):
        """Two existing member sets, no active array or alias-parent initially."""
        import stat
        from types import SimpleNamespace
        from nova.tests.unit.virt.libvirt.test_ordinary_md import member, checksum, CAPACITY
        from nova.tests.unit.privsep.test_ordinary_md_profile import candidate_fixture
        effects, fs = self.two_retained_md_missing_parent_peer()
        peer = self.two_md_peer
        attrs, members, names = peer['attrs'], peer['members'], peer['names']
        full = copy.deepcopy(attrs)
        lists = {'/sys/class/block': []}
        states = {alias: dict(allocated=False, started=False, index=i)
                  for i, alias in enumerate(names)}
        for i in range(4): lists['/sys/dev/block/25:%s/holders' % (i + 2)] = []
        def template(path):
            for alias, name in names.items():
                path = path.replace('/' + name + '/', '/md' + str(states[alias]['index']) + '/')
                if path.endswith('/' + name): path = path[:-len(name)] + 'md' + str(states[alias]['index'])
            return path
        def entries(path):
            values = lists[path] if path in lists else lists[template(path)]
            return list(values)
        self.stub_out('nova.privsep.ordinary_md._entries', entries)
        self.stub_out('nova.privsep.ordinary_md._text', lambda path: attrs[template(path)])
        self.stub_out('nova.privsep.ordinary_md._sysfs_inode',
            lambda path: dict(dev=7, ino=80 + (1 if '/md1' in template(path) else 0)))
        original_stat = os.stat
        def stat_(path, *args, **kwargs):
            for alias, name in names.items():
                state = states[alias]
                if path in ('/dev/' + name, '/dev/md' + str(state['index']), '/dev/md/' + alias):
                    if not state['allocated'] or path == '/dev/md/' + alias and alias not in fs['links']:
                        raise FileNotFoundError()
                    return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(9, state['index']))
            return original_stat(path, *args, **kwargs)
        self.stub_out('os.stat', stat_)
        def namespace(path, block, callback):
            index = block['minor'] - 2
            raw, bitmap = member(index % 2)
            if index >= 2:
                raw[16:32] = b'b' * 16
                bitmap[8:24] = b'b' * 16
                raw = checksum(raw)
            ranges = {4096: bytes(raw), 8192: bytes(bitmap)}
            def read(size, offset):
                for start, data in ranges.items():
                    if start <= offset and offset + size <= start + len(data):
                        return data[offset - start:offset - start + size]
                return bytes(size)
            return dict(members[index], public=callback(read, CAPACITY))
        self.stub_out('nova.privsep.ordinary_md._namespace', namespace)
        profile = candidate_fixture(); profile['context']['namespace'] = dict(dev=4, ino=5)
        self.stub_out('nova.privsep.ordinary_md_profile.capture', lambda: copy.deepcopy(profile))
        def selected(name):
            matches = [a for a, n in names.items() if n == name]
            self.assertEqual(1, len(matches))
            alias = matches[0]
            return alias, states[alias], '/sys/class/block/md%s/md/' % states[alias]['index']
        def allocate(name, module_inode):
            alias, state, base = selected(name)
            self.assertFalse(state['allocated'])
            state['allocated'] = True; effects.append('allocate:' + alias)
            lists['/sys/class/block'].append(name)
            lists[base.rstrip('/')] = []
            attrs.update({base + 'metadata_version': 'none', base + 'level': '', base + 'raid_disks': '',
                base + 'component_size': '0', base + 'chunk_size': '0',
                base + 'uuid': '00000000-0000-0000-0000-000000000000',
                base + 'array_state': 'clear', base.removesuffix('md/') + 'size': '0'})
            return len(name) + 1
        def write(identity, leaf, payload):
            alias, state, base = selected(identity['name'])
            text = payload.decode().strip()
            effects.append(alias + ':' + leaf + ':' + text)
            if leaf == 'metadata_version': attrs[base + leaf] = text
            elif leaf == 'new_dev':
                minor = int(text.split(':')[1]); index = minor - 2
                self.assertEqual(state['index'], index // 2)
                device = 'dev-nvme%sn2' % (index + 4)
                lists[base.rstrip('/')].append(device)
                lists['/sys/dev/block/25:%s/holders' % minor] = [identity['name']]
                attrs.update({base + device + '/slot': 'none', base + device + '/state': 'spare',
                    base + 'component_size': '4096', base + 'array_state': 'inactive'})
            elif leaf == 'array_state':
                self.assertEqual('active', text)
                prefix = base.removesuffix('md/')
                attrs.update({k: v for k, v in full.items() if k.startswith(prefix)})
                state['started'] = True
            else: self.fail('unexpected MD write')
            return len(payload)
        self.stub_out('nova.privsep.ordinary_md._write_allocate', allocate)
        self.stub_out('nova.privsep.ordinary_md._write_setup', write)
        return effects, fs, states

    def test_actual_two_absent_md_arrays_complete_own_setup_and_share_confirmed_parent(self):
        effects, fs, states = self.two_absent_md_missing_parent_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        plans = [v['md_plan'] for v in self.record()['action_receipts']['start']['volumes']]
        self.assertEqual(2, len(plans))
        self.assertTrue(all(state['started'] for state in states.values()))
        self.assertEqual(1, effects.count('mkdir'))
        self.assertEqual(2, len([v for v in effects if v.startswith('allocate:')]))
        self.assertTrue(all(p['alias']['before']['directory'] is None for p in plans))
        self.assertEqual({'array', 'second-array'}, set(fs['links']))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_two_absent_md_lost_first_start_confirm_blocks_alias_and_second_setup(self):
        from nova.compute import lun_local_power, ordinary_md_runtime
        effects, fs, states = self.two_absent_md_missing_parent_peer()
        self.install_conductor_without_compute_sql()
        original = lun_local_power.LocalPowerSession.action
        def lost(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'].startswith('ordinary_md_start:'):
                raise TimeoutError('first MD start confirmation reply lost')
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', lost):
            self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        self.assertEqual(1, len([v for v in effects if v.startswith('allocate:')]))
        self.assertEqual(1, sum(v['started'] for v in states.values()))
        self.assertIsNone(fs['directory'])
        self.assertTrue(ordinary_md_runtime.STATE.pending)
        self.assertEqual([], self.effects)
        record = self.record()
        confirmed = [v for k, v in record['phases'].items() if k.startswith('ordinary_md_start:')]
        self.assertEqual(['CONFIRMED'], [v['state'] for v in confirmed])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(1, len([v for v in effects if v.startswith('allocate:')]))
        self.assertIsNone(fs['directory'])

    def test_actual_two_md_bdms_share_only_confirmed_created_parent(self):
        effects, fs = self.two_retained_md_missing_parent_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        plans = [v['md_plan'] for v in record['action_receipts']['start']['volumes']]
        self.assertEqual(2, len(plans))
        self.assertTrue(all(plan['alias']['before']['directory'] is None for plan in plans))
        self.assertEqual(1, effects.count('mkdir'))
        self.assertEqual({'symlink:array', 'symlink:second-array'}, set(effects) - {'mkdir'})
        outputs = [record['phase_results']['ordinary_md_directory:' + p['bdm_uuid']]['output'] for p in plans]
        self.assertEqual(['created', 'retained'], [value['outcome'] for value in outputs])
        self.assertEqual(outputs[0]['observation']['directory'], outputs[1]['observation']['directory'])
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_two_md_bdms_lost_parent_confirm_blocks_sibling_and_reentry(self):
        from nova.compute import lun_local_power
        from nova.compute import ordinary_md_reservations, ordinary_md_runtime
        effects, fs = self.two_retained_md_missing_parent_peer()
        self.install_conductor_without_compute_sql()
        original = lun_local_power.LocalPowerSession.action
        def lost(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'].startswith('ordinary_md_directory:'):
                raise TimeoutError('shared parent confirmation reply lost')
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', lost):
            self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        record = self.record()
        self.assertEqual(['mkdir'], effects)
        self.assertEqual(1, sum(name.startswith('ordinary_md_directory:') for name in record['phases']))
        self.assertFalse(any(name.startswith('ordinary_md_alias:') for name in record['phases']))
        self.assertRaises(exception.DeviceMutationConflict, ordinary_md_runtime.STATE.require_available,
                          'compute1', ordinary_md_reservations.pending(record))
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['mkdir'], effects)
        self.assertEqual([], self.effects)

    def test_actual_retained_md_uses_confirmed_alias_children_and_publishes_alias_ci(self):
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        volume = record['action_receipts']['start']['volumes'][0]
        self.assertEqual('/dev/md/array', volume['connection_info']['data']['device_path'])
        for action in ('ordinary_md_directory', 'ordinary_md_alias'):
            phase = action + ':' + volume['bdm_uuid']
            self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
            self.assertEqual('retained', record['phase_results'][phase]['output']['outcome'])
        self.assertEqual(['define', 'launch'], self.effects)

    def test_md_publication_current_guard_refuses_before_start_plan_or_native_effect(self):
        from nova.db.main import ordinary_md_reservations
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        with mock.patch.object(ordinary_md_reservations, 'check',
                               side_effect=exception.DeviceMutationConflict()) as guard:
            self.assertRaises(exception.DeviceMutationConflict, self.producer.start,
                              self.context, self.instance)
            guard.assert_called_once()
        self.assertEqual([], self.effects)
        self.assertNotIn('start', self.record()['action_receipts'])

    def test_md_directory_committed_lost_confirm_keeps_actual_local_quarantine(self):
        from nova.compute import lun_local_power
        from nova.compute import ordinary_md_runtime as runtime
        from nova.compute import ordinary_md_reservations as reservations
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        original = lun_local_power.LocalPowerSession.action
        state = runtime.State()
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'].startswith('ordinary_md_directory:'):
                raise TimeoutError('MD confirmation reply lost')
            return result
        with mock.patch.object(runtime, 'STATE', state), \
                mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
            record = self.record()
            phase = next(name for name in record['phases'] if name.startswith('ordinary_md_directory:'))
            self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
            self.assertRaises(exception.DeviceMutationConflict, state.require_available,
                              'compute1', reservations.pending(record))
        self.assertEqual([], self.effects)

    def nvme_md_restore_peer(self, missing_directory=False):
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_md as native
        from nova.tests.unit.virt.libvirt.test_ordinary_md import member, CAPACITY
        from nova.tests.unit.privsep.test_ordinary_md_profile import candidate_fixture
        ci, attrs, members = self.nvme_md_peer()
        full = copy.deepcopy(attrs)
        lists = {'/sys/class/block': [], '/sys/class/block/md0/md': []}
        for i in range(2):
            lists['/sys/dev/block/25:%s/holders' % (i + 2)] = []
            attrs['/sys/dev/block/25:%s/dev' % (i + 2)] = '25:%s' % (i + 2)
        effects, state = [], dict(started=False, allocated=False, name='md0')
        def entries(path):
            values = lists[path.replace(state['name'], 'md0')]
            return [v.replace('md0', state['name']) for v in values]
        self.stub_out('nova.privsep.ordinary_md._entries', entries)
        self.stub_out('nova.privsep.ordinary_md._text', lambda path: attrs[path.replace(state['name'], 'md0')])
        original_stat = os.stat
        def stat_(path, *args, **kwargs):
            if path in ('/dev/' + state['name'], '/dev/md/array'):
                if not state['allocated'] or path == '/dev/md/array' and observed['link'] is None: raise FileNotFoundError()
                return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(9, 0))
            return original_stat(path, *args, **kwargs)
        self.stub_out('os.stat', stat_)
        def namespace(path, block, callback):
            index = block['minor'] - 2
            raw, bitmap = member(index)
            ranges = {4096: bytes(raw), 8192: bytes(bitmap)}
            def read(size, offset):
                for start, data in ranges.items():
                    if start <= offset and offset + size <= start + len(data):
                        return data[offset - start:offset - start + size]
                return bytes(size)
            return dict(members[index], public=callback(read, CAPACITY))
        self.stub_out('nova.privsep.ordinary_md._namespace', namespace)
        profile = candidate_fixture()
        profile['context']['namespace'] = dict(dev=4, ino=5)
        self.stub_out('nova.privsep.ordinary_md_profile.capture', lambda: copy.deepcopy(profile))
        # Same exact readonly alias selection as the fixed native select body;
        # the fake pinned-directory leaf accepts its finite selection switch.
        import contextlib
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        observed = observation(not missing_directory, not missing_directory)
        if observed['link'] is not None: observed['link']['target'] = '../md0'
        def capture(alias, name): return copy.deepcopy(observed)
        self.stub_out('nova.privsep.ordinary_md_alias._capture', capture)
        self.stub_out('nova.privsep.ordinary_md_alias.credentials',
            lambda: dict(uid=[0, 0, 0, 0], gid=[0, 0, 0, 0], umask=0o022))
        if missing_directory:
            from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import node
            original_mkdir, original_symlink = os.mkdir, os.symlink
            def mkdir(path, mode=0o777, *, dir_fd=None):
                if dir_fd == 20:
                    self.assertEqual(('md', 0o755), (path, mode))
                    self.assertIsNone(observed['directory'])
                    observed['directory'], observed['credentials'] = node(2), None
                    effects.append('mkdir')
                    return
                return original_mkdir(path, mode, dir_fd=dir_fd)
            def symlink(target, path, *, dir_fd=None):
                if dir_fd == 21:
                    self.assertEqual(('../' + state['name'], 'array'), (target, path))
                    self.assertIsNone(observed['link'])
                    observed['link'] = dict(identity=node(3, stat.S_IFLNK | 0o777), target=target)
                    effects.append('symlink')
                    return
                return original_symlink(target, path, dir_fd=dir_fd)
            self.stub_out('os.mkdir', mkdir)
            self.stub_out('os.symlink', symlink)
        @contextlib.contextmanager
        def opened(alias, name, select_name=False):
            if select_name and observed['link'] is None: state['name'] = name
            yield dict(base=20, directory=21 if observed['directory'] else None, link=22 if observed['link'] else None), copy.deepcopy(observed)
        self.stub_out('nova.privsep.ordinary_md_alias._opened', opened)
        def allocate(name, module_inode):
            self.assertEqual(state['name'], name)
            effects.append('allocate'); state['allocated'] = True
            lists['/sys/class/block'] = ['md0']
            attrs.update({'/sys/class/block/md0/md/metadata_version': 'none',
                '/sys/class/block/md0/md/level': '', '/sys/class/block/md0/md/raid_disks': '',
                '/sys/class/block/md0/md/component_size': '0', '/sys/class/block/md0/md/chunk_size': '0',
                '/sys/class/block/md0/md/uuid': '00000000-0000-0000-0000-000000000000',
                '/sys/class/block/md0/md/array_state': 'clear', '/sys/class/block/md0/size': '0'})
            return len(name) + 1
        def write(identity, leaf, payload):
            self.assertEqual(state['name'], identity['name'])
            effects.append(leaf + ':' + payload.decode().strip())
            base = '/sys/class/block/md0/md/'
            if leaf == 'metadata_version': attrs[base + leaf] = payload.decode().strip()
            elif leaf == 'new_dev':
                index = int(payload.decode().strip().split(':')[1]) - 2
                device = 'dev-nvme%s' % (index + 4) + 'n2'
                lists[base.rstrip('/')] .append(device)
                lists['/sys/dev/block/25:%s/holders' % (index + 2)] = ['md0']
                attrs.update({base + device + '/slot': 'none', base + device + '/state': 'spare',
                    base + 'component_size': '4096', base + 'array_state': 'inactive'})
            elif leaf == 'array_state':
                self.assertEqual(b'active\n', payload)
                attrs.update(full); state['started'] = True
            else: self.fail('unexpected MD write')
            return len(payload)
        self.stub_out('nova.privsep.ordinary_md._write_allocate', allocate)
        self.stub_out('nova.privsep.ordinary_md._write_setup', write)
        return effects, state

    def missing_md_transport_peer(self):
        from os_brick.initiator.connectors import nvmeof
        from oslo_utils.fixture import uuidsentinel as uuids
        effects, state = self.nvme_md_restore_peer()
        ci = jsonutils.loads(objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid).connection_info)
        table, patterns, unused = self.nvme_md_maps
        pattern = nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*'
        controllers = list(patterns[pattern])
        patterns[pattern] = []
        backend = self.driver._get_volume_driver(ci)
        def execute(*args, **kwargs):
            self.assertEqual(('nvme', 'connect'), args[:2])
            target = next(value for value in ci['data']['volume_replicas']
                          if value['target_nqn'] == args[args.index('-n') + 1])
            index = ci['data']['volume_replicas'].index(target)
            self.assertEqual(('nvme', 'connect', '-a', target['portals'][0][0],
                '-s', '4420', '-t', 'tcp', '-n', target['target_nqn'],
                '-Q', '128', '-l', '-1', '-q', target['host_nqn']), args)
            self.assertNotIn(controllers[index], patterns[pattern])
            patterns[pattern].append(controllers[index])
            effects.append('connect:' + str(index))
            return '', ''
        backend.connector._execute = execute
        return effects, state, backend

    def test_actual_deferred_md_transport_classifies_only_after_both_owned_connections(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        effects, state, backend = self.missing_md_transport_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['connect:0', 'connect:1', 'allocate', 'metadata_version:1.2',
                          'new_dev:25:2', 'new_dev:25:3', 'array_state:active'], effects)
        record = self.record()
        volume = record['action_receipts']['start']['volumes'][0]
        self.assertIsNone(volume['md_plan']['setup']['classified'])
        for phase in ('ordinary_connect:' + uuids.bdm + ':0',
                      'ordinary_connect:' + uuids.bdm + ':1',
                      'ordinary_md_classify:' + uuids.bdm,
                      'ordinary_md_allocate:' + uuids.bdm):
            self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_partial_md_transport_preserves_known_member_and_publishes_discovered_keys(self):
        from os_brick.initiator.connectors import nvmeof
        from nova.compute import lun_local_power, ordinary_md_reservations
        effects, state, backend = self.missing_md_transport_peer()
        self.nvme_md_maps[1][nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*'] = [
            nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme4']
        self.install_conductor_without_compute_sql()
        original = lun_local_power.LocalPowerSession.action
        seen = []
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'dispatch' and args[0].startswith(('ordinary_connect:', 'ordinary_md_allocate:')):
                record = session.record
                projection = ordinary_md_reservations.pending(record)[0]
                keys = set(map(tuple, projection['keys']))
                self.assertIn(('block', '25:2'), keys)
                self.assertEqual(2, len([key for key in keys if key[0] == 'nqn']))
                discovered = args[0].startswith('ordinary_md_allocate:')
                self.assertEqual(discovered, any(key[0] == 'array_uuid' for key in keys))
                self.assertEqual(discovered, ('block', '25:3') in keys)
                seen.append(discovered)
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.producer.start(self.context, self.instance)
        self.assertEqual([False, True], seen)
        self.assertEqual(['connect:1', 'allocate', 'metadata_version:1.2',
                          'new_dev:25:2', 'new_dev:25:3', 'array_state:active'], effects)

    def test_actual_deferred_md_hard_revalidates_missing_members_before_destroy(self):
        current = self.start_ordinary()
        effects, state, backend = self.missing_md_transport_peer()
        self.install_conductor_without_compute_sql()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual(['connect:0', 'connect:1', 'allocate', 'metadata_version:1.2',
                          'new_dev:25:2', 'new_dev:25:3', 'array_state:active'], effects)

    def test_actual_deferred_md_connect_loss_never_classifies_or_allocates(self):
        from nova.compute import ordinary_md_reservations
        effects, state, backend = self.missing_md_transport_peer()
        original = backend.connector._execute
        def lost(*args, **kwargs):
            original(*args, **kwargs)
            raise TimeoutError('owned connect reply lost')
        backend.connector._execute = lost
        self.install_conductor_without_compute_sql()
        self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        record = self.record()
        self.assertEqual(['connect:0'], effects)
        self.assertEqual([], self.effects)
        self.assertFalse(any(phase.startswith('ordinary_md_') for phase in record['phases']))
        projection = ordinary_md_reservations.pending(record)[0]
        self.assertEqual(2, len([key for key in projection['keys'] if key[0] == 'nqn']))
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['connect:0'], effects)

    def test_actual_deferred_md_classification_confirm_loss_keeps_discovered_exclusion(self):
        from nova.compute import lun_local_power, ordinary_md_runtime, ordinary_md_reservations
        effects, state, backend = self.missing_md_transport_peer()
        self.install_conductor_without_compute_sql()
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'].startswith('ordinary_md_classify:'):
                raise TimeoutError('classification confirmation reply lost')
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        self.assertEqual(['connect:0', 'connect:1'], effects)
        self.assertEqual([], self.effects)
        record = self.record()
        projection = ordinary_md_reservations.pending(record)[0]
        self.assertTrue(any(key[0] == 'array_uuid' for key in projection['keys']))
        self.assertTrue(ordinary_md_runtime.STATE.pending)
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_md_runtime.STATE.require_available, 'compute1', [projection])
        self.assertFalse(any(phase.startswith('ordinary_md_allocate:') for phase in record['phases']))

    def test_actual_partial_md_known_namespace_drift_before_hard_never_destroys(self):
        from os_brick.initiator.connectors import nvmeof
        from nova.compute import lun_local_power
        current = self.start_ordinary()
        effects, state, backend = self.missing_md_transport_peer()
        table, patterns, unused = self.nvme_md_maps
        controller = nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme4'
        patterns[nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*'] = [controller]
        self.install_conductor_without_compute_sql()
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'dispatch' and args[0] == 'ordinary_stop':
                table[controller + '/nvme4n2', 'uuid'] = 'foreign-namespace'
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], effects)
        self.assertEqual([], self.effects)

    def test_actual_deferred_md_namespace_drift_after_classification_never_allocates(self):
        from os_brick.initiator.connectors import nvmeof
        from nova.compute import lun_local_power
        effects, state, backend = self.missing_md_transport_peer()
        self.install_conductor_without_compute_sql()
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'].startswith('ordinary_md_classify:'):
                self.nvme_md_maps[0][nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme4/nvme4n2', 'uuid'] = 'foreign-namespace'
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.start, self.context, self.instance)
        self.assertEqual(['connect:0', 'connect:1'], effects)
        self.assertEqual([], self.effects)
        self.assertFalse(state['allocated'])

    def test_actual_deferred_md_classification_read_loss_never_allocates_or_retries(self):
        from nova.privsep import ordinary_md
        effects, state, backend = self.missing_md_transport_peer()
        self.install_conductor_without_compute_sql()
        original = ordinary_md.classify_existing
        calls = []
        def lost(*args):
            original(*args)
            calls.append(True)
            raise TimeoutError('classification reply lost')
        with mock.patch.object(ordinary_md, 'classify_existing', lost):
            self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
            method, kwargs = self.deliveries[-1]
            getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual([True], calls)
        self.assertEqual(['connect:0', 'connect:1'], effects)
        self.assertEqual([], self.effects)
        record = self.record()
        phase = next(key for key in record['phases'] if key.startswith('ordinary_md_classify:'))
        self.assertEqual('UNKNOWN', record['phases'][phase]['state'])
        self.assertFalse(state['allocated'])

    def test_actual_deferred_md_existing_selected_name_refuses_before_transport(self):
        from nova.privsep import ordinary_md
        effects, state, backend = self.missing_md_transport_peer()
        self.install_conductor_without_compute_sql()
        foreign = dict(name='md0', block=dict(major=9, minor=19),
            sysfs_inode=dict(dev=7, ino=119), array_uuid='f' * 32, members=[])
        with mock.patch.object(ordinary_md, 'inventory', return_value=[foreign]):
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.start, self.context, self.instance)
        self.assertEqual([], effects)
        self.assertEqual([], self.effects)

    def test_actual_absent_md_restores_existing_members_with_separate_confirmed_children(self):
        effects, state = self.nvme_md_restore_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['allocate', 'metadata_version:1.2', 'new_dev:25:2',
                          'new_dev:25:3', 'array_state:active'], effects)
        record = self.record()
        volume = record['action_receipts']['start']['volumes'][0]
        self.assertEqual('nvme_md_restore', volume['kind'])
        self.assertEqual('/dev/md/array', volume['connection_info']['data']['device_path'])
        self.assertTrue(all(value['state'] == 'CONFIRMED' for phase, value in record['phases'].items()
                            if phase.startswith('ordinary_md_')))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_running_nvme_startup_finishes_without_unused_resume_reservation(self):
        from nova.compute import lun_startup, ordinary_nvme_consumer
        self.flags(resume_guests_state_on_host_boot=True)
        self.nvme_md_peer()
        self.stub_out('nova.objects.Instance.get_network_info', lambda instance: [])
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        records, original = [], lun_startup.Session.finish
        def finished(session, metadata=None):
            value = original(session, metadata)
            records.append(copy.deepcopy(session.record))
            return value
        with mock.patch.object(lun_startup.Session, 'finish', finished):
            self.assertTrue(lun_startup.initialize(self.compute, self.context, current))
        self.assertEqual('succeeded', records[0]['status'])
        self.assertEqual({'plug_vifs'}, set(records[0]['phases']))
        self.assertNotIn('md_consumers', records[0]['action_receipts'])
        self.assertEqual([], ordinary_nvme_consumer.pending(records[0]))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_ineligible_nvme_resume_finishes_without_native_phase(self):
        from nova.compute import lun_startup, ordinary_nvme_consumer
        self.flags(resume_guests_state_on_host_boot=False)
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        records, original = [], lun_startup.Session.finish
        def finished(session, metadata=None):
            value = original(session, metadata)
            records.append(copy.deepcopy(session.record))
            return value
        with mock.patch.object(lun_startup.Session, 'finish', finished):
            self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
        self.assertEqual('succeeded', records[0]['status'])
        self.assertEqual({}, records[0]['phases'])
        self.assertNotIn('md_consumers', records[0]['action_receipts'])
        self.assertEqual([], ordinary_nvme_consumer.pending(records[0]))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_published_nvme_resume_plan_cannot_finish_before_native_dispatch(self):
        from nova.compute import lun_startup
        self.flags(resume_guests_state_on_host_boot=True)
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        original, checked = lun_startup.Session.action, []
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'prepare_md_consumers':
                self.assertNotIn('resume', session.record['phases'])
                self.assertRaises(exception.DeviceMutationConflict, session.finish)
                checked.append(session.record['id'])
            return result
        with mock.patch.object(lun_startup.Session, 'action', action):
            self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
        self.assertEqual(1, len(checked))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_owned_resume_foreign_owner_cannot_query_or_publish(self):
        from nova.compute import lun_startup
        self.flags(resume_guests_state_on_host_boot=True)
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        session = lun_startup.Session(self.context, current, 'compute1', 'resume')
        owned = session.instance()
        session._owner_thread = -1
        with mock.patch.object(objects.InstanceDeviceMutation, 'require_ordinary_nvme_contract',
                               side_effect=AssertionError('foreign worker RPC')) as query:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                lun_startup.prepare_resume, self.driver, owned, session, [], [], {})
        query.assert_not_called()
        self.assertNotIn('md_consumers', session.record['action_receipts'])

    def test_owned_resume_requires_current_capability_before_selected_publication(self):
        from nova.compute import lun_startup
        self.flags(resume_guests_state_on_host_boot=True)
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        original, actions = lun_startup.Session.action, []
        def action(session, name, *args):
            actions.append(name)
            return original(session, name, *args)
        with mock.patch.object(lun_startup.Session, 'action', action), mock.patch.object(
                objects.InstanceDeviceMutation, 'require_ordinary_nvme_contract',
                side_effect=AttributeError('old conductor')):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                lun_startup.resume, self.compute, self.context, current, [])
        self.assertNotIn('prepare_md_consumers', actions)
        self.assertNotIn('dispatch', actions)
        self.assertEqual([], self.effects)

    def test_actual_ordinary_nvme_resume_publishes_selected_set_and_settles_exact_boundary(self):
        from nova.compute import lun_startup
        from nova.compute import ordinary_md_runtime
        self.flags(resume_guests_state_on_host_boot=True)
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        original, completed = lun_startup.Session.finish, []
        def finish(session, *args):
            result = original(session, *args)
            completed.append(copy.deepcopy(session.record))
            return result
        with mock.patch.object(lun_startup.Session, 'finish', finish):
            self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
        record = completed[0]
        self.assertEqual(record['request']['bindings'], record['action_receipts']['md_consumers']['bindings'])
        self.assertEqual('CONFIRMED', record['phases']['resume']['state'])
        self.assertEqual({}, ordinary_md_runtime.STATE.pending)
        self.assertEqual([], self.effects)

    def test_actual_ordinary_nvme_resume_committed_lost_reply_keeps_local_exclusion(self):
        from nova.compute import lun_startup
        from nova.compute import ordinary_md_runtime
        self.flags(resume_guests_state_on_host_boot=True)
        self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        action, saved = lun_startup.Session.action, []
        def lost(session, name, *args):
            value = action(session, name, *args)
            if name == 'confirm' and args[0]['phase'] == 'resume':
                saved.append(copy.deepcopy(session.record))
                raise TimeoutError('resume confirm reply lost')
            return value
        with mock.patch.object(lun_startup.Session, 'action', lost):
            self.assertRaises(TimeoutError, lun_startup.resume, self.compute, self.context, current, [])
        self.assertEqual('CONFIRMED', saved[0]['phases']['resume']['state'])
        reader = ordinary_md_runtime.Reader(self.context, 'compute1')
        reader.refresh()
        self.assertEqual([], reader.values)
        self.assertTrue(ordinary_md_runtime.STATE.pending)
        probe = dict(version=1, keys=[['name', 'md_different']], parent_pending=False, parent={}, context={})
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_md_runtime.STATE.require_available, 'compute1', [probe])
        self.assertEqual([], self.effects)

    def test_owned_resume_nvme_consumer_rejects_foreign_ci_before_encryptor_or_connector(self):
        from nova.compute import lun_startup
        self.flags(resume_guests_state_on_host_boot=True)
        ci, unused_attrs, unused_members = self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.domains[-1].raw, self.domains[-1].run_id = 5, None
        calls = []
        backend = self.driver._get_volume_driver(ci)
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._detach_encryptor', lambda *a, **kw: calls.append('crypto'))
        backend.connector.disconnect_volume = lambda *a, **kw: calls.append('disconnect')
        foreign = copy.deepcopy(ci)
        foreign['data']['volume_replicas'][0]['target_nqn'] += ':foreign'
        def bounded_bridge(driver, context, instance, *args):
            # This isolates the actual upper-driver/volume-driver consumers;
            # the full legacy repair body is deliberately not asserted here.
            self.assertRaises(exception.DeviceMutationConflict, self.driver._disconnect_volume,
                              context, foreign, instance)
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._hard_reboot', bounded_bridge)
        self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
        self.assertEqual([], calls)

    def nvme_empty_secret_lookup(self, calls=None):
        def lookup(*args):
            if calls is not None:
                calls.append('secret_lookup')
            raise test_driver.fakelibvirt.make_libvirtError(
                test_driver.fakelibvirt.libvirtError, 'absent synthetic secret',
                error_code=test_driver.fakelibvirt.VIR_ERR_NO_SECRET)
        self.driver._host.get_connection().secretLookupByUsage = lookup

    def test_owned_resume_nvme_consumers_use_private_permit_without_native_worker_rpc(self):
        from nova.compute import lun_startup
        from os_brick.initiator.connectors import nvmeof
        original_connect = nvmeof.NVMeOFConnector.connect_volume
        original_mdadm = nvmeof.NVMeOFConnector.run_mdadm
        from nova.compute import ordinary_md_runtime
        self.flags(resume_guests_state_on_host_boot=True)
        ci, unused_attrs, unused_members = self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.domains[-1].raw, self.domains[-1].run_id = 5, None
        calls = []
        backend = self.driver._get_volume_driver(ci)
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.connect_volume', original_connect)
        backend.connector._connect_target = lambda target: '/dev/nvme4n2'
        backend.connector._handle_replicated_volume = lambda *a: calls.append('connect') or '/dev/md/array'
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.run_mdadm', original_mdadm)
        def execute(*args, **kwargs):
            self.assertEqual(('mdadm', '/dev/md/array'), (args[0], args[2]))
            self.assertIn(args[1], ('--detail', '--stop', '--remove'))
            self.assertEqual(1, kwargs['attempts'])
            self.assertIs(True, kwargs['raise_timeout'])
            calls.append(args[1])
            return ('/dev/md/array:\n', '') if args[1] == '--detail' else ('', '')
        backend.connector._execute = execute
        def unlink(path):
            self.assertEqual('/dev/md/array', path)
            calls.append('unlink')
        self.stub_out('os.remove', unlink)
        self.stub_out('os_brick.initiator.connectors.nvmeof.Portal.can_disconnect', lambda portal: False)
        self.nvme_empty_secret_lookup(calls)
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._attach_encryptor', lambda *a, **kw: self.fail('legacy attach crypto'))
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._detach_encryptor', lambda *a, **kw: self.fail('legacy detach crypto'))
        saved = []
        def bounded_bridge(driver, context, instance, *args):
            scope = instance._startup_invocation
            self.assertIsNotNone(getattr(scope, '_ordinary_nvme_permit', None))
            saved.append(scope._ordinary_nvme_permit)
            self.driver._disconnect_volume(context, copy.deepcopy(ci), instance)
            self.driver._connect_volume(context, copy.deepcopy(ci), instance)
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._hard_reboot', bounded_bridge)
        self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
        self.assertEqual(['secret_lookup', '--detail', '--stop', '--remove', 'unlink', 'connect', 'secret_lookup'], calls)
        self.assertEqual({}, ordinary_md_runtime.STATE.pending)
        self.assertRaises(exception.DeviceMutationConflict, saved[0].check,
                          self.driver._host, current, ci, 'connect')

    def actual_resume_upper_crypto(self, lost=False):
        from nova.compute import lun_startup, ordinary_md_runtime
        from os_brick.initiator.connectors import nvmeof
        original = nvmeof.NVMeOFConnector.connect_volume
        self.flags(resume_guests_state_on_host_boot=True)
        ci, unused_attrs, unused_members = self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.domains[-1].raw, self.domains[-1].run_id = 5, None
        calls, sessions = [], []
        backend = self.driver._get_volume_driver(ci)
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.connect_volume', original)
        backend.connector._connect_target = lambda target: '/dev/nvme4n2'
        backend.connector._handle_replicated_volume = lambda *a: calls.append('connect') or '/dev/md/array'
        connection = self.driver._host.get_connection()
        original_lookup = connection.secretLookupByUsage
        def lookup(*args):
            calls.append('secret_lookup')
            if lost: raise RuntimeError('PRIVATE-NVME-UPPER-CANARY')
            secret = original_lookup(*args)
            if secret is None:
                raise test_driver.fakelibvirt.make_libvirtError(
                    test_driver.fakelibvirt.libvirtError, 'absent synthetic secret',
                    error_code=test_driver.fakelibvirt.VIR_ERR_NO_SECRET)
            return secret
        connection.secretLookupByUsage = lookup
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._attach_encryptor',
                      lambda *a, **kw: self.fail('unowned legacy crypto'))
        def bridge(driver, context, instance, *args):
            sessions.append(instance._startup_invocation.session)
            self.driver._connect_volume(context, copy.deepcopy(ci), instance)
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._hard_reboot', bridge)
        if lost:
            error = self.assertRaises(exception.DeviceMutationConflict, lun_startup.resume,
                self.compute, self.context, current, [])
            self.assertNotIn('CANARY', str(error))
            self.assertEqual('UNKNOWN', sessions[0].record['phases']['resume']['state'])
            self.assertTrue(ordinary_md_runtime.STATE.pending)
            self.assertRaises(exception.DeviceMutationConflict, lun_startup.resume,
                self.compute, self.context, current, [])
        else:
            self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
            self.assertEqual('CONFIRMED', sessions[0].record['phases']['resume']['state'])
            self.assertEqual({}, ordinary_md_runtime.STATE.pending)
        self.assertEqual(['connect', 'secret_lookup'], calls)

    def test_actual_resume_upper_empty_metadata_completes_without_legacy_crypto(self):
        self.actual_resume_upper_crypto()

    def test_actual_resume_upper_unknown_retains_durable_and_local_exclusion(self):
        self.actual_resume_upper_crypto(lost=True)

    def test_owned_resume_actual_md_disconnect_timeout_keeps_durable_exclusion(self):
        from types import SimpleNamespace
        from oslo_privsep import comm
        from os_brick.initiator.connectors import nvmeof
        from nova.compute import lun_startup, ordinary_md_runtime
        original_mdadm = nvmeof.NVMeOFConnector.run_mdadm
        self.flags(resume_guests_state_on_host_boot=True)
        ci, unused_attrs, unused_members = self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.domains[-1].raw, self.domains[-1].run_id = 5, None
        backend = self.driver._get_volume_driver(ci)
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.run_mdadm', original_mdadm)
        self.nvme_empty_secret_lookup()
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._detach_encryptor', lambda *a, **kw: self.fail('legacy detach crypto'))
        calls, records, late = [], [], []
        def execute(*args, **kw):
            calls.append(args)
            self.assertEqual(1, kw['attempts'])
            self.assertIs(True, kw['raise_timeout'])
            if '--detail' in args: return '/dev/md/array:\n', ''
            late.append(lambda: None)
            raise comm.PrivsepTimeout('PRIVATE-NVME-CANARY')
        backend.connector._execute = execute
        def bounded_bridge(driver, context, instance, *args):
            records.append(instance._startup_invocation.session)
            self.driver._disconnect_volume(context, copy.deepcopy(ci), instance, force=True)
        self.stub_out('nova.virt.libvirt.driver.LibvirtDriver._hard_reboot', bounded_bridge)
        with mock.patch.object(nvmeof, 'time', SimpleNamespace(sleep=mock.Mock(side_effect=AssertionError('retry after unknown')))):
            error = self.assertRaises(exception.DeviceMutationConflict, lun_startup.resume,
                                      self.compute, self.context, current, [])
        self.assertNotIn('PRIVATE-NVME-CANARY', str(error))
        self.assertEqual([('mdadm', '--detail', '/dev/md/array'), ('mdadm', '--stop', '/dev/md/array')], calls)
        self.assertEqual('UNKNOWN', records[0].record['phases']['resume']['state'])
        self.assertTrue(ordinary_md_runtime.STATE.pending)
        late[0]()
        self.assertTrue(ordinary_md_runtime.STATE.pending)
        self.assertRaises(exception.DeviceMutationConflict, lun_startup.resume,
                          self.compute, self.context, current, [])
        self.assertEqual(2, len(calls))

    def test_actual_md_restore_creates_missing_directory_and_alias_as_confirmed_children(self):
        effects, state = self.nvme_md_restore_peer(missing_directory=True)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['allocate', 'metadata_version:1.2', 'new_dev:25:2',
                          'new_dev:25:3', 'array_state:active', 'mkdir', 'symlink'], effects)
        record = self.record()
        volume = record['action_receipts']['start']['volumes'][0]
        self.assertIsNone(volume['md_plan']['alias']['before']['directory'])
        for prefix in ('ordinary_md_directory:', 'ordinary_md_alias:'):
            phase = prefix + volume['bdm_uuid']
            self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
            self.assertEqual('created', record['phase_results'][phase]['output']['outcome'])
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_absent_md_hard_revalidates_then_restores_existing_array(self):
        current = self.start_ordinary()
        effects, state = self.nvme_md_restore_peer()
        self.install_conductor_without_compute_sql()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual(['allocate', 'metadata_version:1.2', 'new_dev:25:2',
                          'new_dev:25:3', 'array_state:active'], effects)

    def test_actual_absent_md_profile_drift_before_hard_stop_never_destroys(self):
        from nova.compute import lun_local_power
        from nova.privsep import ordinary_md_profile
        current = self.start_ordinary()
        effects, state = self.nvme_md_restore_peer()
        self.install_conductor_without_compute_sql()
        original, capture = lun_local_power.LocalPowerSession.action, ordinary_md_profile.capture
        changed = []
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'dispatch' and args[0] == 'ordinary_stop': changed.append(True)
            return result
        def observed():
            value = capture()
            if changed: value['context']['namespace']['ino'] += 1
            return value
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action), \
                mock.patch.object(ordinary_md_profile, 'capture', observed):
            self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot,
                              self.context, current, 'HARD')
        self.assertEqual([], effects)
        self.assertEqual([], self.effects)

    def test_actual_absent_md_profile_drift_at_start_never_sends_start(self):
        from nova.compute import lun_local_power
        from nova.privsep import ordinary_md_profile
        effects, state = self.nvme_md_restore_peer()
        self.install_conductor_without_compute_sql()
        original, capture = lun_local_power.LocalPowerSession.action, ordinary_md_profile.capture
        changed = []
        def action(session, name, *args):
            result = original(session, name, *args)
            if name == 'dispatch' and args[0].startswith('ordinary_md_start:'): changed.append(True)
            return result
        def observed():
            value = capture()
            if changed: value['loader']['binary']['ino'] += 1
            return value
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action), \
                mock.patch.object(ordinary_md_profile, 'capture', observed):
            self.assertRaises(exception.DeviceMutationConflict, self.producer.start,
                              self.context, self.instance)
        self.assertEqual(['allocate', 'metadata_version:1.2', 'new_dev:25:2', 'new_dev:25:3'], effects)
        self.assertEqual([], self.effects)

    def test_actual_md_restore_revalidates_namespace_before_member_claim(self):
        from nova.compute import lun_local_power
        from nova.virt.libvirt import ordinary_storage
        effects, state = self.nvme_md_restore_peer()
        self.install_conductor_without_compute_sql()
        action, reference = lun_local_power.LocalPowerSession.action, ordinary_storage.nvme_reference
        changed = []
        def dispatch(session, name, *args):
            result = action(session, name, *args)
            if name == 'dispatch' and args[0].startswith('ordinary_md_member:'):
                changed.append(True)
            return result
        def observed(*args, **kwargs):
            value = reference(*args, **kwargs)
            if changed:
                value['nqn'] = 'nqn.2014-08.org.nvmexpress:foreign'
            return value
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', dispatch), \
                mock.patch.object(ordinary_storage, 'nvme_reference', observed):
            self.assertRaises(exception.DeviceMutationConflict, self.producer.start,
                              self.context, self.instance)
        self.assertEqual(['allocate', 'metadata_version:1.2'], effects)
        self.assertEqual([], self.effects)

    def test_actual_md_restore_lost_member_write_never_starts_or_replays(self):
        from nova.privsep import ordinary_md as native
        from nova.compute import ordinary_md_runtime as runtime
        from nova.compute import ordinary_md_reservations as reservations
        effects, state = self.nvme_md_restore_peer()
        self.install_conductor_without_compute_sql()
        write = native._write_setup
        def lost(*args):
            result = write(*args)
            if args[1] == 'new_dev':
                raise TimeoutError('member claim result lost')
            return result
        with mock.patch.object(native, '_write_setup', lost):
            self.assertRaises(exception.DeviceMutationConflict, self.producer.start,
                              self.context, self.instance)
        record = self.record()
        phase = next(p for p in record['phases'] if p.startswith('ordinary_md_member:'))
        self.assertEqual('UNKNOWN', record['phases'][phase]['state'])
        self.assertEqual(['allocate', 'metadata_version:1.2', 'new_dev:25:2'], effects)
        self.assertEqual([], self.effects)
        self.assertTrue(reservations.pending(record))
        self.assertRaises(exception.DeviceMutationConflict, runtime.STATE.require_available,
                          'compute1', reservations.pending(record))
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start,
                          self.context, self.instance)
        self.assertEqual(3, len(effects))

    def test_actual_nvme_md_start_hard_retains_healthy_internal_bitmap_array(self):
        ci, attrs, members = self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        plan = self.record()['action_receipts']['start']['volumes'][0]
        self.assertEqual('nvme_md', plan['kind'])
        self.assertEqual('/dev/md/array', plan['connection_info']['data']['device_path'])
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        attrs['/sys/class/block/md0/md/array_state'] = 'clean'
        for member in members:
            member['public']['metadata']['state']['events'] += 1
            member['public']['bitmap']['state']['events'] += 1
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def test_actual_nvme_md_foreign_live_uuid_refuses_before_hard_stop(self):
        ci, attrs, members = self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        attrs['/sys/class/block/md0/md/uuid'] = '62626262-6262-6262-6262-626262626262'
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot,
                          self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_actual_nvme_md_drift_at_stop_dispatch_never_destroys(self):
        from nova.compute import lun_local_power
        ci, attrs, members = self.nvme_md_peer()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            if name == 'dispatch' and args[0] == 'ordinary_stop':
                attrs['/sys/class/block/md0/md/uuid'] = '62626262-6262-6262-6262-626262626262'
            return original(session, name, *args)
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot,
                              self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_actual_nvme_md_dynamic_counters_do_not_rewrite_sealed_identity(self):
        from nova.compute import lun_local_power, device_mutation_contract as common
        ci, attrs, members = self.nvme_md_peer()
        self.install_conductor_without_compute_sql()
        original, changed = lun_local_power.LocalPowerSession.action, []
        def action(session, name, *args):
            if name == 'dispatch' and args[0].startswith('ordinary_volume:'):
                changed.append(args[0])
                attrs['/sys/class/block/md0/md/array_state'] = 'active-idle'
                for member in members:
                    member['public']['metadata']['state']['events'] += 1
                    member['public']['bitmap']['state']['events'] += 1
            return original(session, name, *args)
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.producer.start(self.context, self.instance)
        self.assertEqual(1, len(changed))
        record = self.record()
        before = record['action_receipts']['start']['volumes'][0]['evidence']['array']
        after = common.output(record, changed[0])['evidence']['array']
        self.assertEqual('active', before['health']['state'])
        self.assertEqual('active-idle', after['health']['state'])
        self.assertEqual(90, before['members'][0]['public']['metadata']['state']['events'])
        self.assertEqual(91, after['members'][0]['public']['metadata']['state']['events'])
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_nvme_namespace_retention_reads_fresh_target_identity(self):
        ci, unused_controller = self.nvme_namespace_peer()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        volume = self.record()['action_receipts']['start']['volumes'][0]
        self.assertEqual('nvme_namespace', volume['kind'])
        self.assertEqual(ci['data']['device_path'], volume['evidence']['path'])
        self.assertEqual(dict(major=25, minor=2), volume['evidence']['block'])

    def single_replica_raw_peer(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_md
        ci, controller = self.nvme_namespace_peer()
        self.producer.start(self.context, self.instance)
        replica = copy.deepcopy(ci['data'])
        replica.pop('device_path')
        ci['data'] = dict(volume_replicas=[replica], replica_count=1,
            vol_uuid=uuids.volume, alias='single', device_path='/dev/nvme4n2')
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        attached = copy.deepcopy(ci)
        attached['data'].pop('device_path')
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *a:
            dict(id=uuids.attachment, volume_id=uuids.volume,
                instance=self.instance.uuid, status='attached', connection_info=attached))
        self.raw_holders = []
        self.stub_out('nova.privsep.ordinary_md._text', lambda path: '25:2')
        self.stub_out('nova.privsep.ordinary_md._entries', lambda path: list(self.raw_holders))
        self.stub_out('nova.privsep.ordinary_md._sysfs_inode', lambda path: dict(dev=7, ino=81))
        self.stub_out('nova.privsep.ordinary_md.inspect_raw', ordinary_md.observe_raw)
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.connect_volume',
                      lambda *a: self.fail('retained raw cannot connect'))
        self.stub_out('nova.privsep.ordinary_md.inspect',
                      lambda *a: self.fail('retained raw cannot inspect MD metadata'))
        db.instance_update(self.context, self.instance.uuid, dict(vm_state='stopped', power_state=4))
        self.domains[-1].raw, self.domains[-1].run_id = 5, None
        self.effects.clear()
        return ci, objects.Instance.get_by_uuid(self.context, self.instance.uuid)

    def test_actual_single_replica_raw_retains_original_start_and_hard(self):
        ci, current = self.single_replica_raw_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, current)
        plan = self.record()['action_receipts']['start']['volumes'][0]
        self.assertEqual('nvme_replica_namespace', plan['kind'])
        self.assertEqual(ci, plan['connection_info'])
        self.assertEqual(['define', 'launch'], self.effects)
        self.effects.clear()
        current = objects.Instance.get_by_uuid(self.context, current.uuid)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def saved_replica_frontend(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.compute import device_mutation, storage_contract
        from nova.compute import ordinary_nvme_swap as swap
        ci, current = self.single_replica_raw_peer()
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, current.uuid)
        before = storage_contract.bdm_binding(bdm)
        cell = objects.HostMapping.get_by_host(self.context, 'compute1').cell_mapping.uuid
        request = dict(version=1, action='swap', source_cell_uuid=cell,
            consumer=dict(instance_uuid=current.uuid, project_id=current.project_id,
                old_volume_id=uuids.volume, new_volume_id=uuids.migration_volume, bdm_uuid=bdm.uuid),
            footprint=dict(version=1, keys=sorted([['all_host', '*'], ['md_parent', '/dev/md'],
                ['volume', uuids.volume], ['volume', uuids.migration_volume]])),
            arguments=dict(mountpoint=bdm.device_name, new_attachment_id=None,
                resize_to=0, is_cinder_migration=True))
        record = objects.InstanceDeviceMutation.ordinary_nvme_swap_publish(self.context,
            uuids.frontend_operation, 'compute1', cell, uuids.frontend_executor, request, before)
        front = dict(version=1, instance_uuid=current.uuid, bdm_uuid=bdm.uuid,
            volume_id=uuids.volume, attachment_id=bdm.attachment_id,
            target=bdm.device_name, serial=uuids.original_frontend)
        output = dict(version=3, completed=True, disposition='swapped', old_protocol='nvmeof',
            new_protocol='nvmeof', save_volume_id=uuids.volume, nfs=None, frontend=front)
        ci['volume_id'] = ci['data']['volume_id'] = uuids.volume
        saved = objects.InstanceDeviceMutation.ordinary_nvme_swap_save(self.context,
            record['id'], 'compute1', cell, request['consumer'], record['revision'],
            device_mutation.owner(record), record['phases'][swap.PHASE]['grant'], before, output, ci)
        attached = copy.deepcopy(ci)
        attached['data'].pop('device_path')
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *a:
            dict(id=uuids.attachment, volume_id=uuids.volume,
                instance=current.uuid, status='attached', connection_info=attached))
        root = etree.fromstring(self.domains[-1].xml.encode())
        disk = next(d for d in root.findall('./devices/disk')
                    if d.find('target').get('dev') == bdm.device_name.removeprefix('/dev/'))
        disk.find('serial').text = uuids.original_frontend
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        return ci, current, saved, front

    def test_saved_swap_frontend_is_sealed_before_start_and_hard(self):
        ci, current, saved, front = self.saved_replica_frontend()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, current)
        plan = self.record()['action_receipts']['start']['volumes'][0]
        self.assertEqual(saved['id'], plan['frontend']['operation_id'])
        self.assertEqual(front, plan['frontend']['frontend'])
        self.assertEqual(front['serial'], etree.fromstring(plan['xml'].encode()).findtext('serial'))
        self.assertEqual(['define', 'launch'], self.effects)
        self.effects.clear()
        current = objects.Instance.get_by_uuid(self.context, current.uuid)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual(front, self.record()['action_receipts']['start']['volumes'][0]['frontend']['frontend'])

    def test_saved_swap_wrong_serial_before_hard_never_destroys(self):
        ci, current, saved, front = self.saved_replica_frontend()
        self.producer.start(self.context, current)
        self.effects.clear()
        current = objects.Instance.get_by_uuid(self.context, current.uuid)
        self.domains[-1].xml = self.domains[-1].xml.replace(front['serial'], front['volume_id'])
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual({}, self.record()['phases'])

    def test_saved_frontend_publication_rechecks_history_before_hard_stop(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.compute import lun_local_power, ordinary_nvme_swap as swap
        from nova.compute import device_mutation_contract as common
        from nova.db.main import device_mutation as journal, models
        ci, current, saved, front = self.saved_replica_frontend()
        self.producer.start(self.context, current)
        self.effects.clear()
        current = objects.Instance.get_by_uuid(self.context, current.uuid)
        original, reached = lun_local_power.LocalPowerSession.action, []
        def action(session, name, *args):
            if name == 'prepare_start':
                self.assertEqual(saved['id'], args[0]['volumes'][0]['frontend']['operation_id'])
                duplicate = copy.deepcopy(saved); duplicate['id'] = uuids.conflicting_frontend
                duplicate['phases'][swap.PHASE]['grant']['token_id'] = duplicate['id']
                receipt = duplicate['phase_results'][swap.PHASE]
                receipt['grant']['token_id'] = duplicate['id']
                receipt['output']['frontend']['serial'] = uuids.foreign_serial
                receipt['output_hash'] = common.digest(receipt['output'])
                swap.state(duplicate)
                for key in journal.JSON_FIELDS:
                    if duplicate[key] is not None:
                        duplicate[key] = jsonutils.dumps(duplicate[key])
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.add(models.InstanceDeviceMutation(**duplicate))
                reached.append(name)
            return original(session, name, *args)
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual(['prepare_start'], reached)
        self.assertEqual([], self.effects)
        self.assertEqual({}, self.record()['phases'])

    def test_single_replica_raw_foreign_holder_refuses_before_start(self):
        ci, current = self.single_replica_raw_peer()
        self.raw_holders.append('md9')
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, current)
        self.assertEqual([], self.effects)

    def test_single_replica_raw_md_original_refuses_before_start(self):
        ci, current = self.single_replica_raw_peer()
        root = etree.fromstring(self.domains[-1].xml.encode())
        disk = next(d for d in root.findall('./devices/disk') if d.find('target').get('dev') == 'vdb')
        disk.find('source').set('dev', '/dev/md0')
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, current)
        self.assertEqual([], self.effects)

    def test_single_replica_raw_missing_original_refuses_before_start(self):
        ci, current = self.single_replica_raw_peer()
        self.domains.clear()
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, current)
        self.assertEqual([], self.effects)

    def test_single_replica_raw_foreign_target_refuses_before_start(self):
        ci, current = self.single_replica_raw_peer()
        root = etree.fromstring(self.domains[-1].xml.encode())
        disk = next(d for d in root.findall('./devices/disk') if d.find('target').get('dev') == 'vdb')
        disk.find('target').set('dev', 'vdc')
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, current)
        self.assertEqual([], self.effects)

    def test_single_replica_raw_new_holder_before_stop_never_destroys(self):
        from nova.compute import lun_local_power
        ci, current = self.single_replica_raw_peer()
        self.producer.start(self.context, current)
        current = objects.Instance.get_by_uuid(self.context, current.uuid)
        self.effects.clear()
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            if name == 'dispatch' and args[0] == 'ordinary_stop':
                self.raw_holders.append('md9')
            return original(session, name, *args)
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', action):
            self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_nvme_path_with_wrong_subsystem_is_not_retention_proof(self):
        ci, controller = self.nvme_namespace_peer()
        self.nvme_sysfs[controller, 'subsysnqn'] = 'nqn.other'
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_nvme_retention_rebinds_changed_device_path_with_finite_ci(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, controller = self.nvme_namespace_peer()
        old = copy.deepcopy(ci)
        old['data']['device_path'] = '/dev/nvme99n1'
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(old)
        bdm.save()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        self.assertEqual(ci, jsonutils.loads(bdm.connection_info))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_nvme_missing_sysfs_host_nqn_does_not_accept_any_host(self):
        ci, controller = self.nvme_namespace_peer()
        self.nvme_sysfs.pop((controller, 'hostnqn'))
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)


    def missing_nvme_transport_peer(self):
        ci, controller = self.nvme_namespace_peer()
        table = self.nvme_sysfs
        self.nvme_sysfs = {}
        self.nvme_device_present = False
        backend = self.driver._get_volume_driver(ci)

        def execute(*args, **kwargs):
            self.assertEqual(('nvme', 'connect', '-a', '192.0.2.70', '-s',
                '4420', '-t', 'tcp', '-n', ci['data']['target_nqn'], '-Q',
                '128', '-l', '-1', '-q', ci['data']['host_nqn']), args)
            self.effects.append('nvme_connect')
            self.nvme_sysfs = table
            self.nvme_device_present = True
            return '', ''
        backend.connector._execute = execute
        return ci, backend

    def test_missing_nvme_transport_realizes_only_sealed_source(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, unused_backend = self.missing_nvme_transport_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['nvme_connect', 'define', 'launch'], self.effects)
        root = etree.fromstring(self.domains[-1].xml.encode())
        volume = next(d for d in root.findall('./devices/disk')
                      if d.find('target').get('dev') == 'vdb')
        self.assertEqual(ci['data']['device_path'],
                         volume.find('source').get('dev'))
        self.assertEqual('CONFIRMED', self.record()['phases'][
            'ordinary_connect:' + uuids.bdm + ':0']['state'])

    def test_unknown_nvme_connect_never_retries_or_disconnects(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, backend = self.missing_nvme_transport_peer()
        execute = backend.connector._execute

        def lost_reply(*args, **kwargs):
            execute(*args, **kwargs)
            raise TimeoutError('nvme connect reply lost')
        backend.connector._execute = lost_reply
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_connect:' + uuids.bdm + ':0']['state'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['nvme_connect'], self.effects)

    def test_legacy_nfs_bdm_uses_real_translated_cinder_attachment(self):
        from nova.volume import cinder
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.nfs_volume_peer()
        ci['multiattach'] = True
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.attachment_id = None
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        cinder_data = copy.deepcopy(ci['data'])
        cinder_data.pop('device_path')
        cinder_data['driver_volume_type'] = 'nfs'
        raw = dict(id=uuids.attachment, volume_id=uuids.volume,
            instance=self.instance.uuid, status='attached',
            connection_info=cinder_data, attached_at='2026-11-16T00:00:00',
            detached_at=None)
        self.stub_out('nova.volume.cinder.API.get', lambda *a:
            dict(id=uuids.volume, multiattach=True, attachments={
                self.instance.uuid: dict(attachment_id=uuids.attachment)}))
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *a:
            cinder._translate_attachment_ref(copy.deepcopy(raw)))
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        self.assertIsNone(current.attachment_id)
        self.assertTrue(jsonutils.loads(current.connection_info)['multiattach'])

    def ordinary_fc_peer(self):
        from pathlib import Path
        from types import SimpleNamespace
        from functools import partial
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.tests.unit.privsep import test_lun_hotplug as sysfs_fixture
        from nova.privsep import ordinary_storage
        root = Path(self.useFixture(fixtures.TempDir()).path).resolve()
        (root / 'bus/scsi').mkdir(parents=True)
        peer = SimpleNamespace(root=root, devices={})
        peer.write = partial(sysfs_fixture.IdentityTest.write, peer)
        peer.link = partial(sysfs_fixture.IdentityTest.link, peer)
        path, node = sysfs_fixture.IdentityTest.scsi(peer)
        peer.write(node / 'size', '8192')
        peer.write(node / 'device/wwid', 'vendor-ordinary-serial')
        actual_stat = os.stat
        self.stub_out('os.stat', lambda path, *a, **kw:
            peer.devices[str(path)] if str(path) in peer.devices else
            actual_stat(path, *a, **kw))
        self.stub_out('nova.privsep.ordinary_storage.inspect_scsi',
            lambda path, mapping, **kw: ordinary_storage._inspect_scsi(
                path, mapping, root, **kw))
        ci = dict(driver_volume_type='fibre_channel', serial=uuids.volume,
            data=dict(target_wwn=[sysfs_fixture.WWPN], target_lun=7,
                      device_path=path))
        self.bound_ordinary_volume(ci)
        connector = dict(host='compute1', ip='192.0.2.10',
            wwpns=['5006016843e00001'], wwnns=['5006016843e00002'])
        self.driver.get_lun_connector = lambda instance: connector
        attached = copy.deepcopy(ci)
        attached['data'].pop('device_path')
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *a:
            dict(id=uuids.attachment, volume_id=uuids.volume,
                instance=self.instance.uuid, status='attached',
                connection_info=attached, connector=connector))
        return ci, peer

    def test_actual_fc_ordinary_identifier_preserves_typed_transport(self):
        ci, peer = self.ordinary_fc_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        plan = self.record()['action_receipts']['start']['volumes'][0]
        self.assertEqual('scsi_block', plan['kind'])
        self.assertEqual('vendor-ordinary-serial',
                         plan['evidence']['graph']['identifier'])

    def ordinary_multipath_fc_peer(self):
        import stat
        import struct
        from types import SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.tests.unit.privsep import test_lun_hotplug as sysfs_fixture
        from nova.tests.unit.privsep.test_ordinary_dm import OrdinaryDmTableTest
        ci, peer = self.ordinary_fc_peer()
        node = peer.root / 'devices/virtual/block/dm-0'
        peer.write(node / 'dev', '5:0')
        peer.write(node / 'size', '4096')
        peer.write(node / 'dm/uuid', 'mpath-vendor-ordinary-serial')
        peer.link(node / 'slaves/sda', (peer.root / 'dev/block/8:0').resolve())
        unused, second = sysfs_fixture.IdentityTest.scsi(peer,
            name='sdb', minor=16, host=4)
        peer.write(second / 'size', '8192')
        peer.write(second / 'device/wwid', 'vendor-ordinary-serial')
        peer.link(node / 'slaves/sdb', second)
        peer.link(peer.root / 'dev/block/5:0', node)
        peer.devices['/dev/dm-0'] = SimpleNamespace(st_mode=stat.S_IFBLK,
                                                   st_rdev=os.makedev(5, 0))
        ci['data']['device_path'] = '/dev/dm-0'
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        real_open, real_close = os.open, os.close
        self.stub_out('os.open', lambda path, *args, **kwargs: -42
            if path == '/dev/mapper/control' else real_open(path, *args, **kwargs))
        self.stub_out('os.close', lambda fd: None if fd == -42 else real_close(fd))

        def response(fd, command, buffer, mutate):
            self.assertEqual((-42, 0xc138fd0c, True), (fd, command, mutate))
            OrdinaryDmTableTest.response(SimpleNamespace(
                UUID='mpath-vendor-ordinary-serial'), buffer,
                [('multipath', 0, 4096,
                  b'0 1 alua 1 1 service-time 0 2 2 8:0 1 100 8:16 1 50 ')])
            struct.pack_into('=Q', buffer, 40, 5 << 8)
        self.stub_out('nova.privsep.ordinary_dm.fcntl.ioctl', response)
        return peer

    def test_actual_ordinary_multipath_fc_conductor(self):
        self.ordinary_multipath_fc_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])
        graph = self.record()['action_receipts']['start']['volumes'][0][
            'evidence']['graph']
        self.assertEqual('multipath', graph['table']['segments'][0]['kind'])
        self.assertEqual(2, len(graph['slaves']))

    def missing_fc_transport_peer(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.virt.libvirt import storage_adapters
        ci, peer = self.ordinary_fc_peer()
        path = ci['data']['device_path']
        device = peer.devices.pop(path)
        bypath = ('/dev/disk/by-path/pci-0000:00:01.0-fc-0x' +
                  ci['data']['target_wwn'][0] + '-lun-7')
        actual_exists = os.path.exists
        self.stub_out('os.path.exists', lambda value:
            value in peer.devices if value == bypath else actual_exists(value))
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='os_brick')
        original_factory = storage_adapters.fc_connector

        def factory(*args, **kwargs):
            result = original_factory(*args, **kwargs)
            result._linuxfc._helper.get_fc_hbas_info = lambda: [dict(
                device_path='/sys/devices/pci0000:00/0000:00:01.0/host1/fc_host/host1',
                host_device='host1', port_name='5006016843e00001',
                node_name='5006016843e00002')]
            return result

        def execute(*args, **kwargs):
            self.assertEqual(1, kwargs['attempts'])
            self.assertTrue(kwargs['raise_timeout'])
            if args[0].startswith('grep -Gil '):
                return '/sys/class/fc_transport/target1:0:2/port_name\n', ''
            if args[0] == 'tee':
                self.assertEqual(('-a', '/sys/class/scsi_host/host1/scan'),
                                 args[1:])
                self.assertEqual('0 2 7', kwargs['process_input'])
                self.effects.append('fc_scan')
                peer.devices[path] = peer.devices[bypath] = device
                return '', ''
            if args[0] == 'dd':
                return '', ''
            if args[0] == '/lib/udev/scsi_id':
                return 'vendor-ordinary-serial', ''
            if args == ('multipathd', 'show', 'status'):
                return 'running', ''
            self.fail('unexpected native command: %r' % (args,))
        self.stub_out('nova.virt.libvirt.storage_adapters.fc_connector', factory)
        self.stub_out('nova.virt.libvirt.storage_adapters.rootwrap.execute',
                      execute)
        return bypath, peer, execute

    def test_missing_fc_transport_scans_once_and_realizes_owned_source(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        path, peer, unused_execute = self.missing_fc_transport_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['fc_scan', 'define', 'launch'], self.effects)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        self.assertEqual(path, jsonutils.loads(current.connection_info)[
            'data']['device_path'])
        self.assertEqual('CONFIRMED', self.record()['phases'][
            'ordinary_scsi_connect:' + uuids.bdm]['state'])

    def test_unknown_fc_scan_keeps_owner_without_retry_or_definition(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        path, peer, execute = self.missing_fc_transport_peer()

        def lost(*args, **kwargs):
            result = execute(*args, **kwargs)
            if args[0] == 'tee':
                raise TimeoutError('FC scan reply lost')
            return result
        self.stub_out('nova.virt.libvirt.storage_adapters.rootwrap.execute', lost)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_scsi_connect:' + uuids.bdm]['state'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['fc_scan'], self.effects)

    def test_fc_attachment_changed_access_mode_refuses_before_effect(self):
        from nova.volume import cinder
        self.ordinary_fc_peer()
        original = cinder.API().attachment_get

        def changed(*args):
            result = original(*args)
            result['connection_info']['data']['access_mode'] = 'ro'
            return result
        self.stub_out('nova.volume.cinder.API.attachment_get', changed)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_private_conversion_never_reaches_legacy_direct_io_probe(self):
        self.qcow_download_peer()
        # Independently cached host mode isolates the conversion boundary.
        self.driver._disk_cachemode = 'writeback'
        self.stub_out('nova.privsep.utils.supports_direct_io',
                      lambda *a: self.fail('unowned direct IO probe'))
        self.stub_out('nova.virt.images.convert_image',
                      lambda *a: self.fail('legacy converter reached'))
        self.producer.start(self.context, self.instance)
        self.assertEqual(['download', 'convert', 'define', 'launch'],
                         self.effects)

    def test_cold_driver_retains_exact_original_disk_cache_without_probe(self):
        self.driver._disk_cachemode = 'writeback'
        current = self.start_ordinary()
        self.driver._disk_cachemode = None
        self.stub_out('nova.privsep.utils.supports_direct_io',
                      lambda *a: self.fail('preplan cache probe'))
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual('writeback', root.find('./devices/disk/driver').get(
            'cache'))
        self.assertIsNone(self.driver._disk_cachemode)

    def unresolved_cache_peer(self):
        from nova.virt.libvirt import lifecycle_cache
        preparations = []
        original = lifecycle_cache.Preparation.__init__

        def retained(prepared, *args, **kwargs):
            original(prepared, *args, **kwargs)
            preparations.append(prepared)
        self.stub_out('nova.virt.libvirt.lifecycle_cache.Preparation.__init__',
                      retained)

        def cleanup_test_descriptors():
            for prepared in preparations:
                for field in ('create_fd', 'direct_fd', 'root_fd'):
                    value = getattr(prepared, field)
                    if value is not None:
                        os.close(value)
                        setattr(prepared, field, None)
                if prepared.buffer is not None:
                    prepared.buffer.close()
                    prepared.buffer = None
        self.addCleanup(cleanup_test_descriptors)
        self.driver._disk_cachemode = None
        self.stub_out('nova.privsep.utils.supports_direct_io',
                      lambda *a: self.fail('legacy unowned cache probe'))

        def opened(name, root_fd):
            self.assertEqual('DISPATCHED', preparations[-1].session.record[
                'phases']['guest_cache_write']['state'])
            self.effects.append('cache_open')
            # Fake O_DIRECT syscall leaf; the real owned probe body keeps its
            # file, descriptor, aligned buffer and close/unlink sequencing.
            return os.open(name, os.O_WRONLY | os.O_NOFOLLOW, dir_fd=root_fd)

        def written(fd, buffer):
            self.effects.append('cache_write')
            return os.write(fd, buffer)
        self.stub_out('nova.virt.libvirt.lifecycle_cache.direct_open', opened)
        self.stub_out('nova.virt.libvirt.lifecycle_cache.direct_write', written)
        return preparations

    def test_unresolved_cache_runs_owned_probe_before_single_assembly_effects(self):
        self.unresolved_cache_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['cache_open', 'cache_write', 'define', 'launch'],
                         self.effects)
        record = self.record()
        self.assertEqual('CONFIRMED', record['phases'][
            'guest_cache_unlink']['state'])
        probe = record['action_receipts']['start']['cache']['probe']
        self.assertFalse(os.path.exists(os.path.join(probe['root'], probe['name'])))
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual('none', root.find('./devices/disk/driver').get('cache'))
        self.assertIsNone(self.driver._disk_cachemode)

    def test_unknown_cache_probe_prevents_hard_destroy_and_cleanup(self):
        from nova.virt.libvirt import lifecycle_cache
        current = self.start_ordinary()
        # This source has no recorded cache choice, so a cold driver must probe.
        root = etree.fromstring(self.domains[-1].xml.encode())
        del root.find('./devices/disk/driver').attrib['cache']
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        preparations = self.unresolved_cache_peer()
        write = lifecycle_cache.direct_write

        def lost(fd, buffer):
            write(fd, buffer)
            raise TimeoutError('direct write reply lost')
        self.stub_out('nova.virt.libvirt.lifecycle_cache.direct_write', lost)
        self.assertRaises(TimeoutError, self.producer.reboot,
                          self.context, current, 'HARD')
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['guest_cache_write']['state'])
        self.assertNotIn('guest_cache_close', record['phases'])
        self.assertNotIn('ordinary_stop', record['phases'])
        probe = record['action_receipts']['start']['cache']['probe']
        self.assertTrue(os.path.isfile(os.path.join(probe['root'], probe['name'])))
        self.assertIsNotNone(preparations[-1].direct_fd)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['cache_open', 'cache_write'], self.effects)

    def test_settled_direct_open_unsupported_selects_writeback_threads(self):
        import errno
        self.flags(preallocate_images='space')
        self.unresolved_cache_peer()

        def unsupported(*args):
            self.effects.append('cache_unsupported')
            raise OSError(errno.EINVAL, 'O_DIRECT unsupported')
        self.stub_out('nova.virt.libvirt.lifecycle_cache.direct_open', unsupported)
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        disk = root.find('./devices/disk/driver')
        self.assertEqual(('writeback', 'threads'),
                         (disk.get('cache'), disk.get('io')))
        self.assertEqual(['cache_unsupported', 'define', 'launch'], self.effects)

    def test_non_direct_metadata_einval_cannot_select_cache_fallback(self):
        import errno
        from nova.virt.libvirt import lifecycle_cache
        self.unresolved_cache_peer()
        original = lifecycle_cache.Preparation._file

        def failed_observation(prepared, scope, fd):
            if fd == prepared.direct_fd:
                raise OSError(errno.EINVAL, 'identity observation failed')
            return original(prepared, scope, fd)
        self.stub_out('nova.virt.libvirt.lifecycle_cache.Preparation._file',
                      failed_observation)
        self.assertRaises(OSError, self.producer.start,
                          self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'guest_cache_write']['state'])
        self.assertEqual(['cache_open'], self.effects)

    def test_old_service_cannot_admit_new_shared_startup_contract(self):
        from nova.compute import lun_startup
        service = db.service_get_by_host_and_binary(self.context, 'compute1',
                                                   'nova-compute')
        db.service_update(self.context, service['id'], dict(version=81))
        before = db.instance_get_by_uuid(self.context, self.instance.uuid)[
            'device_admission_generation']
        self.assertRaises(exception.DeviceMutationConflict, lun_startup.Session,
            self.context, self.instance, 'compute1', 'startup')
        after = db.instance_get_by_uuid(self.context, self.instance.uuid)
        self.assertEqual(before, after['device_admission_generation'])
        self.assertEqual([], self.effects)

    def test_cache_realization_cannot_change_an_unsealed_disk_attribute(self):
        from nova.virt.libvirt import ordinary_power
        self.unresolved_cache_peer()
        actual = ordinary_power.Start.disk

        def changed(start, scope):
            output = actual(start, scope)
            root = etree.fromstring(output['xml'].encode())
            root.find('driver').set('discard', 'unmap')
            output['xml'] = etree.tostring(root, encoding='unicode')
            return output
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.disk', changed)
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start,
                          self.context, self.instance)
        self.assertEqual(['cache_open', 'cache_write'], self.effects)
        self.assertNotIn('ordinary_define', self.record()['phases'])

    def legacy_filesystem_peer(self):
        from oslo_concurrency import processutils
        base, target = self.legacy_backing_peer()
        self.flags(resize_fs_using_block_device=True)
        with open(base, 'xb') as stream:
            stream.write(b'\0' * 4096)
        actual = processutils.execute

        def command(*args, **kwargs):
            if args[0] in ('e2label', 'e2fsck', 'resize2fs'):
                self.assertEqual(1, kwargs['attempts'])
                self.assertTrue(kwargs['raise_timeout'])
                self.assertNotIn(args[-1], (base, target))
                self.effects.append(args[0])
                return 'ordinary-ext-label' if args[0] == 'e2label' else '', ''
            return actual(*args, **kwargs)
        self.stub_out('oslo_concurrency.processutils.execute', command)
        return base, target

    def test_true_legacy_filesystem_resize_uses_separate_owned_effects(self):
        base, target = self.legacy_filesystem_peer()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['copy', 'extend', 'e2label', 'e2fsck', 'resize2fs',
                          'define', 'launch'], self.effects)
        self.assertTrue(os.path.isfile(target))

    def test_unknown_legacy_fsck_never_resizes_or_publishes(self):
        from oslo_concurrency import processutils
        base, target = self.legacy_filesystem_peer()
        command = processutils.execute

        def lost(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[0] == 'e2fsck':
                raise TimeoutError('fsck reply lost')
            return result
        self.stub_out('oslo_concurrency.processutils.execute', lost)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        self.assertFalse(os.path.exists(target))
        self.assertEqual(['copy', 'extend', 'e2label', 'e2fsck'], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_legacy_fs_check:disk']['state'])

    def test_non_ext_primary_superblock_skips_filesystem_commands(self):
        from oslo_concurrency import processutils
        base, target = self.legacy_filesystem_peer()
        command = processutils.execute

        def no_ext(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[0] == 'e2label':
                raise processutils.ProcessExecutionError(exit_code=1)
            return result
        self.stub_out('oslo_concurrency.processutils.execute', no_ext)
        self.producer.start(self.context, self.instance)
        self.assertEqual(['copy', 'extend', 'e2label', 'define', 'launch'],
                         self.effects)
        proof = self.record()['phase_results'][
            'ordinary_legacy_fs_probe:disk']['output']['superblock']
        self.assertEqual('0000', proof['magic'])
        self.assertTrue(os.path.isfile(target))

    def test_failed_superblock_read_cannot_skip_filesystem_repair(self):
        import errno
        from oslo_concurrency import processutils
        base, target = self.legacy_filesystem_peer()
        command = processutils.execute

        def failed(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[0] == 'e2label':
                raise processutils.ProcessExecutionError(exit_code=1)
            return result
        self.stub_out('oslo_concurrency.processutils.execute', failed)
        self.stub_out('os.pread', mock.Mock(side_effect=OSError(errno.EIO,
                                                              'read failed')))
        self.assertRaises(OSError, self.producer.start,
                          self.context, self.instance)
        self.assertFalse(os.path.exists(target))
        self.assertEqual(['copy', 'extend', 'e2label'], self.effects)

    def test_settled_fsck_rejection_skips_resize_without_claiming_growth(self):
        from oslo_concurrency import processutils
        base, target = self.legacy_filesystem_peer()
        command = processutils.execute

        def rejected(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[0] == 'e2fsck':
                raise processutils.ProcessExecutionError(exit_code=4)
            return result
        self.stub_out('oslo_concurrency.processutils.execute', rejected)
        self.producer.start(self.context, self.instance)
        self.assertTrue(os.path.isfile(target))
        self.assertEqual(['copy', 'extend', 'e2label', 'e2fsck',
                          'define', 'launch'], self.effects)
        result = self.record()['phase_results'][
            'ordinary_legacy_fs_resize:disk']['output']
        self.assertFalse(result['sent'])
        self.assertIsNone(result['exit_code'])

    def qcow_legacy_filesystem_peer(self):
        from nova.virt import images
        from oslo_concurrency import processutils
        base, target = self.legacy_filesystem_peer()
        header = bytearray(4096)
        header[0:4], header[7], header[30] = b'QFI\xfb', 3, 16
        with open(base, 'wb') as stream:
            stream.write(header)
        command, original_info = processutils.execute, images.qemu_img_info
        sizes = {}

        def info(path, *args, **kwargs):
            result = original_info(path, *args, **kwargs)
            if path == base or '.legacy.stage' in path:
                with open(path, 'rb') as stream:
                    result.file_format = ('qcow2' if stream.read(4) == b'QFI\xfb'
                                          else 'raw')
                result.virtual_size = sizes.get(path, 4096)
            return result

        def native(*args, **kwargs):
            if args[:4] == ('qemu-img', 'resize', '-f', 'qcow2'):
                self.effects.append('extend')
                sizes[args[4]] = args[5]
                return '', ''
            if args[:2] == ('qemu-img', 'convert'):
                self.assertEqual(('-t', 'writeback', '-O'), args[2:5])
                self.assertEqual('-f', args[6])
                self.assertEqual(1, kwargs['attempts'])
                self.assertTrue(kwargs['raise_timeout'])
                source, output = args[-2:]
                self.effects.append('convert_' + args[5])
                with open(output, 'wb') as stream:
                    stream.write(header if args[5] == 'qcow2' else b'\0' * 4096)
                sizes[output] = sizes[source]
                return '', ''
            return command(*args, **kwargs)
        self.stub_out('nova.virt.images.qemu_img_info', info)
        self.stub_out('oslo_concurrency.processutils.execute', native)
        return base, target

    def test_true_qcow_filesystem_restores_original_format_before_publication(self):
        base, target = self.qcow_legacy_filesystem_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['copy', 'extend', 'convert_raw', 'e2label', 'e2fsck',
                          'resize2fs', 'convert_qcow2', 'define', 'launch'],
                         self.effects)
        with open(target, 'rb') as stream:
            self.assertEqual(b'QFI\xfb', stream.read(4))
        restored = self.record()['phase_results'][
            'ordinary_legacy_fs_restore:disk']['output']
        self.assertEqual(('qcow2', 1024 ** 3),
                         (restored['format'], restored['virtual_size']))

    def test_unknown_original_format_restoration_cannot_publish_raw_stage(self):
        from oslo_concurrency import processutils
        base, target = self.qcow_legacy_filesystem_peer()
        command = processutils.execute

        def lost(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[:6] == ('qemu-img', 'convert', '-t', 'writeback', '-O', 'qcow2'):
                raise TimeoutError('format restoration reply lost')
            return result
        self.stub_out('oslo_concurrency.processutils.execute', lost)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        self.assertFalse(os.path.exists(target))
        self.assertNotIn('define', self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_legacy_fs_restore:disk']['state'])

    def test_e2label_io_option_path_is_rejected_before_any_effect(self):
        root = os.path.join(self.useFixture(fixtures.TempDir()).path, 'disk?io')
        self.flags(instances_path=root)
        os.makedirs(libvirt_utils.get_instance_path(self.instance))
        self.legacy_filesystem_peer()
        self.assertRaises(exception.DeviceMutationUnsupported,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_fsck_corrected_exit_still_allows_legacy_resize(self):
        from oslo_concurrency import processutils
        base, target = self.legacy_filesystem_peer()
        command = processutils.execute

        def corrected(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[0] == 'e2fsck':
                self.assertEqual('-fp', args[1])
                raise processutils.ProcessExecutionError(exit_code=1)
            return result
        self.stub_out('oslo_concurrency.processutils.execute', corrected)
        self.producer.start(self.context, self.instance)
        self.assertIn('resize2fs', self.effects)
        self.assertTrue(os.path.isfile(target))

    def test_unknown_filesystem_resize_keeps_all_stages_without_publication(self):
        from oslo_concurrency import processutils
        base, target = self.qcow_legacy_filesystem_peer()
        command = processutils.execute

        def lost(*args, **kwargs):
            result = command(*args, **kwargs)
            if args[0] == 'resize2fs':
                raise TimeoutError('filesystem resize reply lost')
            return result
        self.stub_out('oslo_concurrency.processutils.execute', lost)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        self.assertFalse(os.path.exists(target))
        self.assertNotIn('convert_qcow2', self.effects)
        self.assertNotIn('define', self.effects)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['copy', 'extend', 'convert_raw', 'e2label', 'e2fsck',
                          'resize2fs'], self.effects)

    def test_ordinary_tpm_start_and_hard_own_secret_leaves(self):
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'value', 'undefine'], peer.calls)
        self.assertEqual([peer.key_id], peer.key_calls)
        self.assertEqual({}, peer.secrets)
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual(peer.key_id, root.find('./devices/tpm/backend/encryption').get('secret'))
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        peer.calls.clear()
        self.effects.clear()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['define', 'value', 'undefine'], peer.calls)
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual(peer.key_id, objects.Instance.get_by_uuid(self.context,
            current.uuid, expected_attrs=['system_metadata']).system_metadata['vtpm_secret_uuid'])
        self.assertNotIn(peer.value.decode(), jsonutils.dumps(self.record()))

    def test_ordinary_tpm_retained_secret_start_and_hard(self):
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        peer.retain()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['value', 'undefine'], peer.calls)
        self.assertEqual('retained', self.record()['action_receipts']['start']['tpm']['mode'])
        self.assertNotIn('ordinary_tpm_define', self.record()['phases'])
        peer.retain()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['value', 'undefine'], peer.calls)
        self.assertEqual({}, peer.secrets)

    def test_ordinary_tpm_unknown_null_key_identity_refuses_before_encoding(self):
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        key = mock.Mock(id=None, get_encoded=mock.Mock(return_value=peer.value))
        self.stub_out('nova.crypto._get_key_manager', lambda: mock.Mock(get=lambda *a: key))
        self.assertRaises(exception.DeviceMutationConflict,
            self.producer.start, self.context, self.instance)
        key.get_encoded.assert_not_called()
        self.assertEqual([], peer.calls)
        self.assertEqual([], self.effects)

    def test_ordinary_tpm_actual_fixed_key_backend(self):
        from nova.keymgr import conf_key_mgr
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        self.flags(fixed_key='11' * 32, group='key_manager')
        backend = conf_key_mgr.ConfKeyManager(None)
        peer.key_id, peer.value = backend.key_id, bytes.fromhex('11' * 32)
        self.instance.system_metadata['vtpm_secret_uuid'] = backend.key_id
        self.instance.save()
        self.stub_out('nova.crypto._get_key_manager', lambda: backend)
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'value', 'undefine'], peer.calls)

    def _ordinary_tpm_lost(self, leaf, phase):
        import traceback
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self, lost=leaf)
        self.install_conductor_without_compute_sql()
        expected = exception.DeviceMutationConflict if leaf == 'value' else TimeoutError
        try:
            self.producer.start(self.context, self.instance)
        except expected:
            displayed = traceback.format_exc()
        else:
            self.fail('entered TPM effect must retain uncertainty')
        self.assertNotIn(peer.value.decode(), displayed)
        self.assertNotIn(peer.value.decode(), jsonutils.dumps(self.record()))
        self.assertEqual('UNKNOWN', self.record()['phases'][phase]['state'])
        expected_calls = dict(define=['define'], value=['define', 'value'],
            launch=['define', 'value'], undefine=['define', 'value', 'undefine'])[leaf]
        self.assertEqual(expected_calls, peer.calls)
        self.assertEqual(leaf != 'undefine', peer.key_id in peer.secrets)
        before = list(self.effects)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(expected_calls, peer.calls)
        self.assertEqual(before, self.effects)
        self.assertNotIn('ordinary_metadata', self.record()['phases'])

    def test_ordinary_tpm_lost_define_no_value_or_cleanup(self):
        self._ordinary_tpm_lost('define', 'ordinary_tpm_define')

    def test_ordinary_tpm_lost_value_safe_error_no_cleanup(self):
        self._ordinary_tpm_lost('value', 'ordinary_tpm_value')

    def test_ordinary_tpm_lost_launch_no_cleanup(self):
        self._ordinary_tpm_lost('launch', 'ordinary_launch')

    def test_ordinary_tpm_lost_cleanup_no_terminal_or_replay(self):
        self._ordinary_tpm_lost('undefine', 'ordinary_tpm_release')

    def _ordinary_tpm_key_before_hard(self, kind):
        import traceback
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        self.producer.start(self.context, self.instance)
        peer.calls.clear()
        self.effects.clear()
        key = mock.Mock(id=(None if kind == 'null' else uuids.foreign_tpm_key),
                        get_encoded=mock.Mock(return_value=peer.value))
        def fetch(*args):
            if kind == 'missing':
                raise RuntimeError('TPM-key-canary-' + peer.value.decode())
            return key
        self.stub_out('nova.crypto._get_key_manager', lambda: mock.Mock(get=fetch))
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        try:
            self.producer.reboot(self.context, current, 'HARD')
        except exception.DeviceMutationConflict:
            displayed = traceback.format_exc()
        else:
            self.fail('unqualified TPM key must refuse before HARD stop')
        self.assertNotIn(peer.value.decode(), displayed)
        key.get_encoded.assert_not_called()
        self.assertEqual([], self.effects)
        self.assertEqual([], peer.calls)
        self.assertEqual({}, self.record()['phases'])

    def test_ordinary_tpm_foreign_key_pre_hard(self):
        self._ordinary_tpm_key_before_hard('foreign')

    def test_ordinary_tpm_null_key_pre_hard(self):
        self._ordinary_tpm_key_before_hard('null')

    def test_ordinary_tpm_unavailable_key_pre_hard_safe_error(self):
        self._ordinary_tpm_key_before_hard('missing')

    def _ordinary_tpm_substitution(self, field):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        self.producer.start(self.context, self.instance)
        secret = peer.retain()
        self.effects.clear()
        if field == 'uuid':
            secret.UUIDString = lambda: uuids.foreign_secret
        elif field == 'usage':
            secret.usageID = lambda: uuids.foreign_instance
        else:
            xml = secret.XMLDesc()
            secret.XMLDesc = lambda *a: xml.replace('private="yes"', 'private="no"')
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertRaises(exception.DeviceMutationConflict,
            self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual([], peer.calls)
        self.assertEqual({}, self.record()['phases'])

    def test_ordinary_tpm_uuid_substitution_pre_hard(self):
        self._ordinary_tpm_substitution('uuid')

    def test_ordinary_tpm_usage_substitution_pre_hard(self):
        self._ordinary_tpm_substitution('usage')

    def test_ordinary_tpm_flags_substitution_pre_hard(self):
        self._ordinary_tpm_substitution('flags')

    def test_ordinary_tpm_fatal_event_retains_initialized_secret(self):
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        self.ordinary_ovs_network_peer(active=False, event_status='failed')
        peer = OrdinaryTpmPeer(self)
        self.flags(vif_plugging_is_fatal=True)
        self.assertRaises(exception.VirtualInterfaceCreateException,
            self.producer.start, self.context, self.instance)
        self.assertEqual(['define', 'value'], peer.calls)
        self.assertIn(peer.key_id, peer.secrets)
        self.assertEqual(['define', 'launch_paused'], self.effects)
        self.assertNotIn('ordinary_tpm_release', self.record()['phases'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['define', 'value'], peer.calls)

    def test_ordinary_tpm_committed_value_reply_loss_does_not_launch_or_clean(self):
        from nova.compute import lun_local_power
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            value = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'] == 'ordinary_tpm_value':
                raise TimeoutError('TPM value confirmation reply lost')
            return value
        self.stub_out('nova.compute.lun_local_power.LocalPowerSession.action', action)
        self.install_conductor_without_compute_sql()
        self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        self.assertEqual('CONFIRMED', self.record()['phases']['ordinary_tpm_value']['state'])
        self.assertEqual(['define', 'value'], peer.calls)
        self.assertIn(peer.key_id, peer.secrets)
        self.assertEqual([], self.effects)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['define', 'value'], peer.calls)
        self.assertEqual([], self.effects)

    def test_ordinary_tpm_post_value_identity_substitution_holds_before_guest(self):
        from nova.compute import lun_startup
        from nova.tests.unit.virt.libvirt.ordinary_tpm_fixture import OrdinaryTpmPeer
        peer = OrdinaryTpmPeer(self)
        original = lun_startup.Session.native
        def native(session, phase, intent, helper, instance=None):
            value = original(session, phase, intent, helper, instance)
            if phase == 'ordinary_tpm_value':
                secret = peer.secrets[peer.key_id]
                xml = secret.XMLDesc()
                secret.XMLDesc = lambda *a: xml.replace('ephemeral="yes"', 'ephemeral="no"')
            return value
        self.stub_out('nova.compute.lun_startup.Session.native', native)
        self.assertRaises(exception.DeviceMutationConflict,
            self.producer.start, self.context, self.instance)
        self.assertEqual(['define', 'value'], peer.calls)
        self.assertEqual([], self.effects)
        self.assertIn(peer.key_id, peer.secrets)
        self.assertNotIn('ordinary_tpm_release', self.record()['phases'])

    def native_luks_new_peer(self, lost=None, ci=None):
        import struct
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_luks
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        peer = None
        if ci is None:
            ci, peer = self.ordinary_fc_peer()
        ci['data']['encrypted'] = True
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        from nova.volume import cinder
        original_attachment = cinder.API().attachment_get

        def attached(*args):
            value = original_attachment(*args)
            value['connection_info']['data']['encrypted'] = True
            return value
        self.stub_out('nova.volume.cinder.API.attachment_get', attached)
        self.encryption = dict(provider='luks', control_location='front-end',
            encryption_key_id=uuids.encryption_key, cipher='aes-xts-plain64', key_size=512)
        self.driver._volume_api.get_volume_encryption_metadata = lambda *args: dict(self.encryption)
        self.key_calls = []

        def key(context, identifier):
            self.key_calls.append(identifier)
            return mock.Mock(id=identifier, get_encoded=lambda: b'synthetic-unit-key')
        self.stub_out('nova.virt.libvirt.driver.key_manager.API',
                      lambda conf: mock.Mock(get=key))
        header = OrdinaryLuksTest.header(self)
        self.luks_header = header
        if peer is not None:
            path = ci['data']['device_path']
            identity = peer.devices[path]
            identity.st_dev, identity.st_ino, identity.st_size = 2, 3, 0
            original_open, original_close = os.open, os.close
            original_fstat, original_pread = os.fstat, os.pread
            self.stub_out('os.open', lambda name, *args, **kw:
                -47 if name == path else original_open(name, *args, **kw))
            self.stub_out('os.close', lambda fd: None if fd == -47 else original_close(fd))
            self.stub_out('os.fstat', lambda fd: identity if fd == -47 else original_fstat(fd))
            self.stub_out('os.pread', lambda fd, size, off:
                bytes(header[off:off + size]) if fd == -47 else original_pread(fd, size, off))

            def ioctl(fd, command, value, mutate):
                self.assertEqual((-47, 0x80081272, True), (fd, command, mutate))
                struct.pack_into('=Q', value, 0, 8192 * 512)
                return 0
            self.stub_out('nova.privsep.ordinary_luks.fcntl.ioctl', ioctl)
        elif ci['driver_volume_type'] == 'nfs':
            with open(ci['data']['device_path'], 'wb') as stream:
                stream.write(header)
                stream.truncate(8192 * 512)
        self.stub_out('nova.privsep.ordinary_luks.inspect', ordinary_luks._inspect)
        connection = self.driver._host.get_connection()
        self.native_secrets, self.secret_calls = {}, []
        testcase = self

        class Secret:
            def __init__(self, xml):
                self.xml = xml
                root = etree.fromstring(xml.encode())
                self.uuid = root.findtext('uuid')
                self.usage = root.findtext('./usage/volume')

            def UUIDString(self):
                return self.uuid

            def usageID(self):
                return self.usage

            def usageType(self):
                return test_driver.fakelibvirt.VIR_SECRET_USAGE_TYPE_VOLUME

            def XMLDesc(self, flags=0):
                return self.xml

            def setValue(self, value, flags=0):
                testcase.secret_calls.append('value')
                if lost == 'value':
                    raise RuntimeError('lost secret value ' + value)
                return 0

        def define(xml):
            self.secret_calls.append('define')
            secret = Secret(xml)
            self.native_secrets[secret.uuid] = secret
            if lost == 'define':
                raise RuntimeError('lost secret define acknowledgement')
            return secret
        connection.secretDefineXML = define
        def lookup(value):
            if value is None:
                raise test_driver.fakelibvirt.make_libvirtError(
                    test_driver.fakelibvirt.libvirtError, 'absent synthetic secret',
                    error_code=test_driver.fakelibvirt.VIR_ERR_NO_SECRET)
            return value
        connection.secretLookupByUsage = lambda kind, usage: lookup(next(
            (secret for secret in self.native_secrets.values() if secret.usage == usage), None))
        connection.secretLookupByUUIDString = lambda uuid: lookup(self.native_secrets.get(uuid))
        self.context.auth_token = None
        return ci

    def second_secret_binding(self, ci):
        from nova.volume import cinder
        from oslo_utils.fixture import uuidsentinel as uuids
        second = self.second_ordinary_instance()
        db.block_device_mapping_create(self.context, dict(uuid=uuids.second_bdm,
            instance_uuid=second.uuid, volume_id=uuids.volume,
            attachment_id=uuids.second_attachment, device_name='/dev/vdb',
            device_type='disk', disk_bus='virtio', source_type='volume',
            destination_type='volume', delete_on_termination=False,
            boot_index=-1, connection_info=jsonutils.dumps(ci)), legacy=False)
        original = cinder.API().attachment_get
        attachment = copy.deepcopy(ci)
        attachment['data'].pop('device_path')

        def get(*args):
            context, identifier = args[-2:]
            if identifier == uuids.second_attachment:
                return dict(id=identifier, volume_id=uuids.volume,
                    instance=second.uuid, status='attached', connection_info=attachment)
            return original(context, identifier)
        self.stub_out('nova.volume.cinder.API.attachment_get', get)
        return second

    def test_defined_secret_is_not_adopted_by_second_vm_before_value(self):
        from nova.compute import lun_startup
        ci = self.native_luks_new_peer()
        second = self.second_secret_binding(ci)
        native = lun_startup.Session.native
        rejected = []

        def after_define(session, phase, intent, helper, instance):
            result = native(session, phase, intent, helper, instance)
            if phase.startswith('ordinary_secret_define:'):
                self.assertEqual(['define'], self.secret_calls)
                self.assertRaises(exception.DeviceMutationConflict,
                                  self.producer.start, self.context, second)
                rejected.append(second.uuid)
            return result
        self.stub_out('nova.compute.lun_startup.Session.native', after_define)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual([second.uuid], rejected)
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_lost_secret_value_is_safe_error_and_blocks_fresh_other_vm(self):
        import traceback
        from nova.compute import device_mutation_repository as repository
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.native_luks_new_peer(lost='value')
        second = self.second_secret_binding(ci)
        self.install_conductor_without_compute_sql()
        try:
            self.producer.start(self.context, self.instance)
        except exception.DeviceMutationConflict:
            displayed = traceback.format_exc()
        else:
            self.fail('lost setValue must fail')
        self.assertNotIn(b'synthetic-unit-key'.hex(), displayed)
        first = self.record()
        self.assertEqual('UNKNOWN', first['phases'][
            'ordinary_secret_value:' + uuids.bdm]['state'])
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, second)
        fresh = repository.get(self.context, first['id'],
            instance_uuid=self.instance.uuid, project_id=self.instance.project_id)
        self.assertEqual(first['phases'], fresh['phases'])
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual([], self.effects)

    def test_secret_key_fetch_failure_never_exposes_key_or_stops_vm(self):
        import traceback
        self.native_luks_new_peer()

        def key(*args):
            raise RuntimeError('synthetic-secret-canary-key-fetch')
        self.stub_out('nova.virt.libvirt.driver.key_manager.API',
                      lambda conf: mock.Mock(get=key))
        try:
            self.producer.start(self.context, self.instance)
        except exception.DeviceMutationConflict:
            displayed = traceback.format_exc()
        else:
            self.fail('key fetch must fail')
        self.assertNotIn('synthetic-secret-canary-key-fetch', displayed)
        self.assertEqual([], self.secret_calls)
        self.assertEqual({}, self.record()['phases'])
        self.assertEqual([], self.effects)

    def test_foreign_returned_key_id_refuses_before_reading_key_bytes(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_new_peer()
        key = mock.Mock(id=uuids.foreign_key,
                        get_encoded=mock.Mock(return_value=b'synthetic-foreign'))
        self.stub_out('nova.virt.libvirt.driver.key_manager.API',
                      lambda conf: mock.Mock(get=lambda *args: key))
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        key.get_encoded.assert_not_called()
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.effects)

    def test_unknown_volume_key_backend_null_id_refuses_before_encoding(self):
        self.native_luks_new_peer()
        key = mock.Mock(id=None, get_encoded=mock.Mock(return_value=b'synthetic-key'))
        self.stub_out('nova.virt.libvirt.driver.key_manager.API',
            lambda conf: mock.Mock(get=lambda *args: key))
        self.assertRaises(exception.DeviceMutationConflict,
            self.producer.start, self.context, self.instance)
        key.get_encoded.assert_not_called()
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.effects)

    def test_actual_fixed_key_manager_retains_null_returned_id_semantics(self):
        from nova.keymgr import conf_key_mgr
        self.native_luks_new_peer()
        self.flags(fixed_key='11' * 32, group='key_manager')
        backend = conf_key_mgr.ConfKeyManager(None)
        self.encryption['encryption_key_id'] = backend.key_id
        self.stub_out('nova.virt.libvirt.driver.key_manager.API', lambda conf: backend)
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_secret_usage_collision_between_header_and_define_refuses(self):
        from nova.virt.libvirt import ordinary_secret
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_new_peer()
        connection = self.driver._host.get_connection()
        define = ordinary_secret.define

        def collide(conn, scope):
            connection.secretLookupByUsage = lambda *args: mock.Mock(
                UUIDString=lambda: uuids.foreign_secret)
            return define(conn, scope)
        self.stub_out('nova.virt.libvirt.ordinary_secret.define', collide)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.effects)

    def test_secret_uuid_collision_between_header_and_define_refuses(self):
        from nova.virt.libvirt import ordinary_secret
        self.native_luks_new_peer()
        connection = self.driver._host.get_connection()
        define = ordinary_secret.define

        def collide(conn, scope):
            connection.secretLookupByUUIDString = lambda *args: mock.Mock()
            return define(conn, scope)
        self.stub_out('nova.virt.libvirt.ordinary_secret.define', collide)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.effects)

    def test_existing_invalid_luks_header_refuses_hard_before_stop(self):
        self.native_luks_new_peer()
        self.producer.start(self.context, self.instance)
        self.native_secrets.clear()
        self.luks_header[0] = 0
        self.effects.clear()
        self.secret_calls.clear()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual([], self.secret_calls)

    def test_owned_generic_attach_refuses_inconsistent_multiattach_secret(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._storage_mutation_scope = object()
        driver._host = mock.Mock(find_secret=mock.Mock(return_value=object()))
        ci = dict(serial=uuids.volume, multiattach=True, data={})
        self.assertRaises(exception.DeviceMutationConflict,
            driver._attach_encryptor, self.context, ci, None)
        driver._host.create_secret.assert_not_called()

    def test_owned_generic_detach_refuses_inconsistent_multiattach_secret(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._storage_mutation_scope = object()
        driver._host = mock.Mock(find_secret=mock.Mock(return_value=object()))
        ci = dict(serial=uuids.volume, multiattach=True, data={})
        self.assertRaises(exception.DeviceMutationConflict,
            driver._detach_encryptor, self.context, ci, None)
        driver._host.delete_secret.assert_not_called()

    def owned_noop_detach_peer(self, encryption, secret=None):
        from oslo_utils.fixture import uuidsentinel as uuids
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        scope = mock.Mock()
        driver._storage_mutation_scope = scope
        driver._host = mock.Mock(find_secret=mock.Mock(return_value=secret))
        ci = dict(serial=uuids.volume, data=dict(device_path='/dev/fake-raw'))
        with mock.patch.object(libvirt_driver.key_manager, 'API') as keys:
            driver._detach_encryptor(self.context, ci, encryption)
        keys.return_value.get.assert_not_called()
        scope.native_call.assert_not_called()
        return driver, scope

    def test_owned_detach_known_noop_has_no_crypto_effect(self):
        driver, scope = self.owned_noop_detach_peer(dict(
            provider='NoOpEncryptor', control_location='FRONT-END'))
        driver._host.delete_secret.assert_not_called()
        scope.check_native.assert_called_once_with()

    def test_owned_detach_external_location_has_no_crypto_effect(self):
        driver, scope = self.owned_noop_detach_peer(dict(
            provider='luks2', control_location='back-end'))
        driver._host.delete_secret.assert_not_called()
        scope.check_native.assert_called_once_with()

    def test_owned_detach_noop_keeps_initialized_secret_precedence(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        driver, scope = self.owned_noop_detach_peer(dict(
            provider='NoOpEncryptor', control_location='front-end'), object())
        driver._host.delete_secret.assert_called_once_with('volume', uuids.volume)
        scope.check_native.assert_not_called()

    def test_owned_detach_unknown_frontend_provider_refused(self):
        self.assertRaises(exception.DeviceMutationUnsupported,
            self.owned_noop_detach_peer, dict(provider='example.Unknown',
                                             control_location='front-end'))

    def native_secret_owner_guard(self, mode):
        from nova.compute import lun_startup
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_new_peer()
        native = lun_startup.Session.native
        if mode == 'cell':
            other = objects.CellMapping(self.context, uuid=uuids.other_cell,
                name='secret-other-cell', transport_url='fake://other',
                database_connection=self.cell_mappings['cell1'].database_connection)
            other.create()

        def changed(session, phase, intent, helper, instance):
            if phase.startswith('ordinary_secret_define:'):
                if mode == 'owner':
                    session.owner = dict(session.owner, generation=999)
                else:
                    mapping = objects.InstanceMapping.get_by_instance_uuid(
                        self.context, instance.uuid)
                    mapping.cell_mapping = other
                    mapping.save()
            return native(session, phase, intent, helper, instance)
        self.stub_out('nova.compute.lun_startup.Session.native', changed)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.effects)

    def test_native_secret_stale_owner_refuses_before_define(self):
        self.native_secret_owner_guard('owner')

    def test_native_secret_changed_cell_refuses_before_define(self):
        self.native_secret_owner_guard('cell')

    def test_actual_new_native_luks_secret_has_distinct_owned_phases(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_new_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)
        record = self.record()
        for action in ('header', 'define', 'value'):
            self.assertEqual('CONFIRMED', record['phases'][
                'ordinary_secret_' + action + ':' + uuids.bdm]['state'])
        self.assertEqual([uuids.encryption_key], self.key_calls)
        self.assertNotIn('synthetic-unit-key', jsonutils.dumps(record))

    def test_actual_native_luks_file_has_distinct_public_header_binding(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.nfs_volume_peer()
        self.native_luks_new_peer(ci=ci)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        proof = record['phase_results']['ordinary_secret_header:' + uuids.bdm]['output']['header']
        self.assertEqual('file', proof['kind'])
        self.assertIsNone(proof['number'])
        self.assertEqual(ci['data']['device_path'], proof['source'])
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def pmem_retention_peer(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.db.main import api as db
        from nova.privsep import ordinary_pmem
        from nova.tests.unit.privsep.test_ordinary_pmem import StaticPmemPeer
        peer = StaticPmemPeer(self)
        root, dev, calls = peer.native_peer()
        metadata = objects.LibvirtVPMEMDevice(**peer.metadata())
        db.compute_node_create(self.context, dict(host=self.instance.host,
            uuid=uuids.pmem_node, hypervisor_hostname=self.instance.node,
            vcpus=8, memory_mb=8192, local_gb=100, vcpus_used=0,
            memory_mb_used=0, local_gb_used=0, hypervisor_type='QEMU',
            hypervisor_version=8002000, cpu_info='{}'))
        self.instance.resources = objects.ResourceList(objects=[objects.Resource(
            provider_uuid=uuids.pmem_node, resource_class='CUSTOM_PMEM_NAMESPACE_LARGE',
            identifier=metadata.name, metadata=metadata)])
        flavor = self.instance.flavor.obj_clone()
        flavor.extra_specs = dict(flavor.extra_specs, **{'hw:pmem': 'large'})
        self.instance.flavor = flavor
        self.instance.save()
        self.driver._vpmems_by_name = {metadata.name: metadata}
        self.flags(pmem_namespaces=['large:customer_namespace'], group='libvirt')
        self.stub_out('nova.privsep.ordinary_pmem.observe',
            lambda value: ordinary_pmem._observe(value, root, dev))
        self.stub_out('nova.privsep.libvirt.cleanup_vpmem',
            lambda *args: self.fail('start/HARD must retain PMEM contents'))
        self.pmem_peer, self.pmem_paths = peer, (root, dev)
        self.pmem_calls = calls
        return metadata

    def test_actual_pmem_start_and_hard_retain_contents(self):
        metadata = self.pmem_retention_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        self.assertEqual(1, len(record['action_receipts']['start']['pmem']))
        self.assertEqual('CONFIRMED', record['phases']['ordinary_pmem:0']['state'])
        xml = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual(metadata.devpath, xml.findtext('./devices/memory/source/path'))
        self.effects.clear()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertTrue(self.pmem_calls)
        self.assertTrue(all(argv[1:] in (['--version'], ['list', '-X'])
                            for argv in self.pmem_calls))

    def pmem_changed_before_native(self, phase, hard=False):
        from pathlib import Path
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.virt.libvirt import ordinary_power
        self.pmem_retention_peer()
        self.install_conductor_without_compute_sql()
        if hard:
            self.producer.start(self.context, self.instance)
            self.effects.clear()
        original = getattr(ordinary_power.Start, phase)
        def changed(start, scope):
            root, dev = self.pmem_paths
            ns = Path(root) / 'bus/nd/devices/namespace0.0/uuid'
            ns.write_text(uuids.changed_namespace + '\n')
            return original(start, scope)
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.' + phase, changed)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertRaises(exception.DeviceMutationConflict,
            self.producer.reboot if hard else self.producer.start,
            self.context, current, *(['HARD'] if hard else []))
        self.assertEqual(['define'] if phase == 'launch' else [], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_' + phase]['state'])
        if hard:
            self.assertTrue(self.domains[-1].isActive())

    def test_pmem_changed_after_stop_dispatch_preserves_running_guest(self):
        self.pmem_changed_before_native('stop', hard=True)

    def test_pmem_changed_after_define_dispatch_never_defines(self):
        self.pmem_changed_before_native('define')

    def test_pmem_changed_after_launch_dispatch_never_launches(self):
        self.pmem_changed_before_native('launch')

    def test_pmem_source_xml_mismatch_refuses_hard_before_stop(self):
        self.pmem_retention_peer()
        self.producer.start(self.context, self.instance)
        node = etree.fromstring(self.domains[-1].xml.encode())
        node.find('./devices/memory/source/path').text = '/dev/dax9.9'
        self.domains[-1].xml = etree.tostring(node, encoding='unicode')
        self.effects.clear()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertTrue(self.domains[-1].isActive())

    def test_pmem_lost_retention_receipt_never_defines_or_replays(self):
        from nova.virt.libvirt import ordinary_power
        from nova.compute import lun_local_power
        self.pmem_retention_peer()
        retain = ordinary_power.Start.retain_pmem
        count = []
        def lost(start, scope):
            retain(start, scope)
            count.append(True)
            raise RuntimeError('lost public PMEM observation')
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.retain_pmem', lost)
        self.install_conductor_without_compute_sql()
        self.assertRaises(RuntimeError, self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['ordinary_pmem:0']['state'])
        fresh = lun_local_power.LocalPowerSession(self.context, record)
        self.assertRaises(exception.DeviceMutationConflict,
            fresh.native, 'ordinary_pmem:0', record['action_receipts']['start']['pmem'][0],
            lambda scope: self.fail('UNKNOWN PMEM observation must not replay'), self.instance)
        self.assertEqual([True], count)

    def test_pmem_plan_rejects_provider_metadata_and_range_substitution(self):
        from nova.compute import ordinary_power_contract as contract
        from oslo_utils.fixture import uuidsentinel as uuids
        self.pmem_retention_peer()
        self.producer.start(self.context, self.instance)
        record = self.record()
        for change in ('provider', 'metadata', 'range'):
            plan = copy.deepcopy(record['action_receipts']['start'])
            entry = plan['pmem'][0]
            if change == 'provider':
                entry['binding']['provider_uuid'] = uuids.foreign_provider
            elif change == 'metadata':
                entry['binding']['metadata']['size'] += 2097152
            else:
                entry['proof']['resource']['mappings'][0]['page_offset'] += 1
            self.assertRaises(exception.DeviceMutationConflict, contract.validate, record, plan)

    def native_qcow_nfs_peer(self, deferred=False):
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        from nova.volume import cinder
        ci = self.missing_nfs_mount_peer() if deferred else self.nfs_volume_peer()
        ci['data']['format'] = 'qcow2'
        self.native_luks_new_peer(ci=ci)
        attached = cinder.API().attachment_get
        def attachment(*args):
            result = attached(*args)
            result['connection_info']['data']['format'] = 'qcow2'
            return result
        self.stub_out('nova.volume.cinder.API.attachment_get', attachment)
        with open(ci['data']['device_path'], 'wb') as stream:
            stream.write(OrdinaryLuksTest.qcow_header(self))
            stream.seek(65536)
            stream.write(self.luks_header)
            stream.truncate(35 * 65536)
        return ci

    def native_nfs_backing_peer(self):
        from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsGraphFiles
        from nova.volume import cinder
        ci = self.nfs_volume_peer()
        files = NfsGraphFiles(os.path.dirname(ci['data']['device_path']))
        ci['data'].update(name=files.active, device_path=os.path.join(files.directory, files.active),
                          format='qcow2')
        self.native_luks_new_peer(ci=ci)
        attached = cinder.API().attachment_get
        def attachment(*args):
            result = attached(*args)
            result['connection_info']['data'].update(name=files.active, format='qcow2')
            return result
        self.stub_out('nova.volume.cinder.API.attachment_get', attachment)
        files.chain()
        return ci, files

    def nfs_runtime_index_peer(self, include_config):
        self.native_nfs_backing_peer()
        self.runtime_index_delta = 0
        self.runtime_config_index_delta = 0
        original = self.define
        def define(xml):
            domain = original(xml)
            generation = len(self.domains)
            original_xml = domain.XMLDesc
            def observed(flags=0):
                root = etree.fromstring(original_xml(flags).encode())
                if domain.raw in (1, 3) and (include_config or not flags & libvirt_driver.libvirt.VIR_DOMAIN_XML_INACTIVE):
                    number = generation * 100 + self.runtime_index_delta
                    if flags & libvirt_driver.libvirt.VIR_DOMAIN_XML_INACTIVE:
                        number += self.runtime_config_index_delta
                    for disk in root.findall('./devices/disk'):
                        number += 17
                        disk.find('source').set('index', str(number))
                        backing = disk.find('backingStore')
                        while backing is not None and len(backing):
                            number += 17
                            backing.set('index', str(number))
                            backing = backing.find('backingStore')
                return etree.tostring(root, encoding='unicode')
            domain.XMLDesc = observed
            return domain
        self.driver._host.get_connection().defineXML = define

    def test_nfs_generated_live_indices_allow_persistent_omission(self):
        self.nfs_runtime_index_peer(False)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        value = self.record()['phase_results']['ordinary_launch']['output']['storage_ids']
        self.assertEqual([117, 134, 151, 168], [item['index'] for item in value['live']])
        self.assertEqual([], value['config'])
        self.assertEqual('succeeded', self.record()['status'])

    def test_nfs_runtime_indices_reset_between_hard_lifetimes(self):
        self.nfs_runtime_index_peer(True)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        first = self.record()['phase_results']['ordinary_launch']['output']['storage_ids']
        self.assertEqual(first['live'], first['config'])
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        self.producer.reboot(self.context, current, 'HARD')
        second = self.record()['phase_results']['ordinary_launch']['output']['storage_ids']
        self.assertEqual([217, 234, 251, 268], [item['index'] for item in second['live']])
        self.assertEqual(second['live'], second['config'])
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def runtime_index_drift(self, config_only):
        from nova.virt.libvirt import ordinary_power
        self.nfs_runtime_index_peer(True)
        original = ordinary_power.Start.observe
        def changed(start, scope):
            if config_only:
                self.runtime_config_index_delta = 1
            else:
                self.runtime_index_delta = 1
            return original(start, scope)
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.observe', changed)
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_observe']['state'])
        self.assertNotIn('ordinary_metadata', self.record()['phases'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_nfs_same_run_storage_index_change_cannot_complete(self):
        self.runtime_index_drift(False)

    def test_nfs_config_index_cannot_disagree_with_live_allocation(self):
        self.runtime_index_drift(True)

    def test_invalid_existing_storage_index_refuses_before_hard_stop(self):
        self.nfs_runtime_index_peer(True)
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        self.runtime_index_delta = -117  # first source ID becomes invalid zero
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual(1, self.domains[-1].raw)

    def test_actual_encrypted_nfs_snapshot_chain_has_explicit_secret_nodes(self):
        ci, files = self.native_nfs_backing_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        disk = etree.fromstring(self.domains[-1].xml.encode()).xpath("./devices/disk[target/@dev='vdb']")[0]
        secret = disk.find('./encryption/secret').get('uuid')
        backing = disk.find('backingStore')
        for name in (files.previous, files.base):
            self.assertEqual('file', backing.get('type'))
            self.assertEqual('qcow2', backing.find('format').get('type'))
            self.assertEqual(os.path.join(files.directory, name), backing.find('source').get('file'))
            self.assertEqual(secret, backing.find('./source/encryption/secret').get('uuid'))
            backing = backing.find('backingStore')
        self.assertEqual({}, dict(backing.attrib))
        self.assertEqual(0, len(backing))
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_nfs_backing_hard_retains_initialized_secret_and_full_graph(self):
        ci, files = self.native_nfs_backing_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.effects.clear()
        self.secret_calls.clear()
        self.key_calls.clear()
        self.driver._volume_api.get_volume_encryption_metadata = lambda *a: self.fail('retained secret metadata fetch')
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.producer.reboot(self.context, current, 'HARD')
        volume = self.record()['action_receipts']['start']['volumes'][0]
        self.assertEqual('native_retained', volume['crypto']['mode'])
        self.assertEqual(3, len(volume['nfs_graph']['before']['nodes']))
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.key_calls)
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def test_plaintext_nfs_backing_chain_has_no_crypto_or_key_phases(self):
        from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsGraphFiles
        from nova.volume import cinder
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.nfs_volume_peer()
        files = NfsGraphFiles(os.path.dirname(ci['data']['device_path']))
        path = files.chain(encrypted=False)
        ci['data'].update(name=files.active, device_path=path, format='qcow2')
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        attached = cinder.API().attachment_get
        def attachment(*args):
            value = attached(*args)
            value['connection_info']['data'].update(name=files.active, format='qcow2')
            return value
        self.stub_out('nova.volume.cinder.API.attachment_get', attachment)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        self.assertEqual(2, len(root.findall('./devices/disk/backingStore//source')))
        self.assertEqual([], root.findall('.//encryption'))
        self.assertFalse(any(name.startswith('ordinary_secret') for name in self.record()['phases']))

    def test_nfs_backing_member_drift_inside_define_blocks_native_effect(self):
        from nova.virt.libvirt import ordinary_power
        ci, files = self.native_nfs_backing_peer()
        define = ordinary_power.Start.define
        def replaced(start, scope):
            path = os.path.join(files.directory, files.base)
            os.rename(path, path + '.old')
            files.image(files.base)
            return define(start, scope)
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.define', replaced)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_define']['state'])

    def test_nfs_graph_lost_reply_holds_before_secret_and_replay(self):
        from nova.virt.libvirt import ordinary_power
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_nfs_backing_peer()
        observe = ordinary_power.Start.nfs_graph
        calls = []
        def lost(start, scope):
            observe(start, scope)
            calls.append('observed')
            raise TimeoutError('graph reply lost')
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.nfs_graph', lost)
        self.install_conductor_without_compute_sql()
        self.assertRaises(TimeoutError, self.producer.start, self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_nfs_graph:' + uuids.bdm]['state'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['observed'], calls)
        self.assertEqual([], self.effects)
        self.assertEqual([], self.secret_calls)

    def test_nfs_retained_secret_does_not_bypass_bad_backing_before_hard_stop(self):
        ci, files = self.native_nfs_backing_peer()
        self.producer.start(self.context, self.instance)
        with open(os.path.join(files.directory, files.previous), 'r+b') as stream:
            stream.seek(65536)
            stream.write(b'INVALID!')
        self.effects.clear()
        self.secret_calls.clear()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual([], self.secret_calls)
        self.assertTrue(self.domains[-1].isActive())

    def test_explicit_source_backing_disagrees_before_hard_stop(self):
        self.native_nfs_backing_peer()
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        root.find('./devices/disk/backingStore/source').set('file', '/foreign/snapshot')
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        self.effects.clear()
        self.secret_calls.clear()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual([], self.secret_calls)

    def test_nfs_native_new_uses_only_pinned_graph_header_reader(self):
        self.native_nfs_backing_peer()
        self.stub_out('nova.privsep.ordinary_luks.inspect',
                      lambda *args: self.fail('unqualified NFS pathname data open'))
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_actual_nfs_qcow2_native_secret_reads_embedded_public_header(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.native_qcow_nfs_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        crypto = record['action_receipts']['start']['volumes'][0]['crypto']
        self.assertEqual('file_qcow2_luks1', crypto['header_kind'])
        proof = record['phase_results']['ordinary_secret_header:' + uuids.bdm]['output']['header']
        self.assertEqual('qcow2', proof['format'])
        self.assertEqual(proof['header']['payload_sector'] * 512,
                         proof['container']['crypto_length'])
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_bad_qcow_embedded_header_refuses_hard_before_stop(self):
        ci = self.native_qcow_nfs_peer()
        self.producer.start(self.context, self.instance)
        self.native_secrets.clear()
        with open(ci['data']['device_path'], 'r+b') as stream:
            stream.seek(65536)
            stream.write(b'INVALID!')
        self.effects.clear()
        self.secret_calls.clear()
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertEqual([], self.secret_calls)

    def test_qcow_header_is_deferred_until_owned_nfs_mount(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_qcow_nfs_peer(deferred=True)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        self.assertIsNone(record['action_receipts']['start']['volumes'][0][
            'crypto']['header_before'])
        self.assertEqual('qcow2', record['phase_results'][
            'ordinary_secret_header:' + uuids.bdm]['output']['header']['format'])
        self.assertEqual(['mount', 'define', 'launch'], self.effects)
        self.assertEqual(['define', 'value'], self.secret_calls)

    def test_native_qcow_header_rewrite_between_phases_keeps_crypto_identity(self):
        import struct
        from nova.virt.libvirt import ordinary_power
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        ci = self.native_qcow_nfs_peer()
        define = ordinary_power.Start.secret_define
        def rewritten(start, scope):
            with open(ci['data']['device_path'], 'r+b') as stream:
                stream.seek(72)
                stream.write(struct.pack('>Q', 1))
                stream.seek(88)
                stream.write(struct.pack('>Q', 1))
                stream.seek(100)
                stream.write(struct.pack('>I', 112))
                stream.write(bytes(8))
                stream.write(OrdinaryLuksTest.qcow_header(self)[104:136])
                stream.truncate(36 * 65536)
            return define(start, scope)
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.secret_define', rewritten)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_qcow_file_replacement_between_header_and_define_refuses(self):
        from nova.virt.libvirt import ordinary_power
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.native_qcow_nfs_peer()
        define = ordinary_power.Start.secret_define
        def replaced(start, scope):
            path = ci['data']['device_path']
            with open(path, 'rb') as stream:
                content = stream.read()
            os.rename(path, path + '.old')
            with open(path, 'wb') as stream:
                stream.write(content)
            return define(start, scope)
        self.stub_out('nova.virt.libvirt.ordinary_power.Start.secret_define', replaced)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_secret_define:' + uuids.bdm]['state'])

    def test_qcow_native_contract_binds_format_resource_and_public_policy(self):
        from nova.compute import ordinary_power_contract as contract
        self.native_qcow_nfs_peer()
        self.producer.start(self.context, self.instance)
        volume = self.record()['action_receipts']['start']['volumes'][0]
        proof = volume['crypto']['header_before']
        for field in ('format', 'resource', 'policy', 'extent'):
            changed = copy.deepcopy(proof)
            if field == 'format':
                changed['format'] = 'raw'
            elif field == 'resource':
                changed['identity']['ino'] += 1
            elif field == 'policy':
                changed['header']['key_bytes'] = 32
            else:
                changed['physical_size'] = changed['container']['crypto_offset'] + 591
            self.assertRaises(exception.DeviceMutationConflict,
                contract.header_evidence, volume['kind'], volume['crypto'],
                changed, volume['evidence'])
        binding = copy.deepcopy(volume['binding'])
        binding['connection_info']['data']['format'] = 'raw'
        self.assertRaises(exception.DeviceMutationConflict, contract.crypto_intent,
                          volume['crypto'], binding)

    def test_actual_native_luks_network_does_not_claim_local_header(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = dict(driver_volume_type='rbd', serial=uuids.volume,
            data=dict(name='ordinary-pool/ordinary-volume',
                hosts=['192.0.2.1'], ports=['6789'], auth_enabled=False,
                secret_type='ceph'))
        self.bound_ordinary_volume(ci)
        self.native_luks_new_peer(ci=ci)
        self.stub_out('nova.privsep.ordinary_luks.inspect',
            lambda *args: self.fail('network has no local header'))
        self.producer.start(self.context, self.instance)
        record = self.record()
        self.assertIsNone(record['phase_results'][
            'ordinary_secret_header:' + uuids.bdm]['output']['header'])
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_native_luks_provider_precedes_back_end_location(self):
        self.native_luks_new_peer()
        self.encryption['control_location'] = 'back-end'
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'value'], self.secret_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def ordinary_noop_crypto_peer(self, encryption):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_new_peer()
        self.encryption.clear()
        self.encryption.update(encryption)
        self.producer.start(self.context, self.instance)
        record = self.record()
        self.assertEqual('external_noop', record['phase_results'][
            'ordinary_crypto:' + uuids.bdm]['output']['outcome'])
        self.assertEqual([], self.secret_calls)
        self.assertEqual([], self.key_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_known_noop_provider_never_fetches_key_or_creates_secret(self):
        self.ordinary_noop_crypto_peer(dict(provider='NoOpEncryptor',
                                           control_location='FRONT-END'))

    def test_external_back_end_location_preserves_noop_semantics(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.ordinary_noop_crypto_peer(dict(provider='luks2',
            control_location='back-end', encryption_key_id=uuids.encryption_key))

    def test_native_luks_file_header_is_deferred_until_owned_mount(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.missing_nfs_mount_peer()
        self.native_luks_new_peer(ci=ci)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        self.assertIsNone(record['action_receipts']['start']['volumes'][0][
            'crypto']['header_before'])
        self.assertEqual('CONFIRMED', record['phases'][
            'ordinary_secret_header:' + uuids.bdm]['state'])
        self.assertEqual(['mount', 'define', 'launch'], self.effects)
        self.assertEqual(['define', 'value'], self.secret_calls)

    def test_actual_lost_native_secret_define_never_sets_value_or_launches(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_new_peer(lost='define')
        self.assertRaises(RuntimeError, self.producer.start, self.context, self.instance)
        self.assertEqual(['define'], self.secret_calls)
        self.assertEqual([], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_secret_define:' + uuids.bdm]['state'])

    def native_luks_retained_peer(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.volume import cinder
        ci, peer = self.ordinary_fc_peer()
        ci['data']['encrypted'] = True
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        original = cinder.API().attachment_get

        def attached(*args):
            value = original(*args)
            value['connection_info']['data']['encrypted'] = True
            return value
        self.stub_out('nova.volume.cinder.API.attachment_get', attached)
        self.driver._volume_api.get_volume_encryption_metadata = mock.Mock(
            side_effect=AssertionError('retained native secret must not fetch key metadata'))
        secret = self.driver._host.create_secret('volume', uuids.volume,
            password='synthetic-existing-volume-key', uuid=uuids.retained_secret)
        self.context.auth_token = None
        return ci, secret

    def pending_secret_producer_row(self, volume_id, kind='volume_attach'):
        """Persist a historical interrupted producer for a distinct real VM."""
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.compute import device_mutation_contract as common
        from nova.db.main import models
        db.instance_create(self.context, dict(uuid=uuids.secret_other_instance,
            project_id=self.instance.project_id, user_id=self.instance.user_id,
            host='compute1', node='node1', vm_state='stopped', power_state=4))
        request = dict(volume_id=volume_id)
        phase = 'compute_volume_attach'
        intent = dict(arguments=dict(volume_id=volume_id, bdm_uuid=uuids.other_bdm,
                                      attachment_id=uuids.other_attachment))
        grant = dict(id=uuids.secret_grant, token_id=uuids.secret_producer,
            phase=phase, seal_hash=common.digest(intent), revision=1,
            owner_generation=1)
        row = models.InstanceDeviceMutation(id=uuids.secret_producer,
            instance_uuid=uuids.secret_other_instance,
            project_id=self.instance.project_id, kind=kind, flow_version=2,
            admitted_host='compute1', request=common.canonical(request),
            request_hash=common.digest(request), admission_generation=1,
            revision=1, owner_generation=1, owner_role='compute',
            owner_id=uuids.secret_owner, owner_host='compute1',
            status='needs_reconciliation', action_receipts='{}',
            phase_results='{}', phases=common.canonical({phase: dict(
                state='UNKNOWN', intent=intent, hash=common.digest(intent),
                grant=grant)}))
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(row)

    def test_pending_other_vm_attach_secret_blocks_actual_ordinary_start(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_retained_peer()
        self.pending_secret_producer_row(uuids.volume)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        self.assertEqual({}, self.record()['phases'])

    def test_pending_unrelated_volume_does_not_block_actual_ordinary_start(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_retained_peer()
        self.pending_secret_producer_row(uuids.unrelated_volume)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual('succeeded', self.record()['status'])

    def test_actual_ordinary_secret_phase_gate_spans_dispatch_and_confirmation(self):
        import contextlib
        from nova.compute import lun_startup
        from nova.compute import volume_secret_contract as secrets
        self.native_luks_retained_peer()
        self.install_conductor_without_compute_sql()
        entered = []

        @contextlib.contextmanager
        def gate(host, volumes):
            entered.append((host, volumes))
            try:
                yield
            finally:
                entered.pop()

        original = lun_startup.Session._native

        def native(session, phase, intent, helper, instance):
            required = secrets.dispatch_resources(session.record, phase, intent)
            if required:
                self.assertEqual([(session.record['admitted_host'], required)], entered)
            result = original(session, phase, intent, helper, instance)
            if required:
                self.assertEqual('CONFIRMED', session.record['phases'][phase]['state'])
                self.assertTrue(entered)
            return result
        with mock.patch.object(secrets, 'gate', create=True, side_effect=gate), \
                mock.patch.object(lun_startup.Session, '_native', native):
            self.producer.start(self.context, self.instance)
        self.assertEqual([], entered)

    def test_existing_native_luks_secret_is_retained_without_key_fetch(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.native_luks_retained_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        root = etree.fromstring(self.domains[-1].xml.encode())
        disk = next(node for node in root.findall('./devices/disk')
                    if node.find('target').get('dev') == 'vdb')
        self.assertEqual(uuids.retained_secret,
                         disk.find('./encryption/secret').get('uuid'))
        self.assertEqual('CONFIRMED', self.record()['phases'][
            'ordinary_crypto:' + uuids.bdm]['state'])

    def needed_external_crypto_peer(self, lost=False, raw_path=None, sector=512, kind='luks2'):
        import stat
        import struct
        from types import SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.compute import ordinary_crypt as public
        from nova.privsep import ordinary_crypt
        from nova.tests.unit.privsep.test_ordinary_crypt import OrdinaryCryptTest
        ci, peer = self.ordinary_fc_peer()
        if raw_path is not None:
            peer.devices[raw_path] = peer.devices[ci['data']['device_path']]
            ci['data']['device_path'] = raw_path
        self.native_luks_new_peer(ci=ci)
        self.encryption['provider'] = kind
        source = ci['data']['device_path']
        identity = peer.devices[source]
        identity.st_dev, identity.st_ino = 2, 3
        publication = public.publication(source)
        metadata = OrdinaryCryptTest.metadata(self)
        metadata['segments']['0'].update(offset='2097152', sector_size=sector)
        metadata['config']['keyslots_size'] = '2064384'
        header = ordinary_crypt.public_luks2(jsonutils.dumps(metadata),
            uuids.luks_header, 8192 * 512, self.encryption)
        proof = dict(kind='block', source=source, path=source,
            identity=dict(dev=2, ino=3, rdev=identity.st_rdev), number=[8, 0],
            capacity=8192 * 512, header=header)
        if kind == 'plain':
            proof.pop('header')
            proof['policy'] = dict(cipher='aes-xts-plain64', key_size=512,
                hash='ripemd160', offset=0, iv_offset=0, sector_size=512, sectors=8192)
        binary = dict(path='/usr/sbin/cryptsetup', dev=1, ino=2, size=3,
                      mtime_ns=4, ctime_ns=5, sha256='a' * 64)
        self.stub_out('nova.privsep.ordinary_crypt._supported', lambda: None)
        for name in ('inspect_link', 'unlink_raw_link', 'publish_link', 'mapping_absent',
                     'mapping_identity', 'plain_mapping', 'source_observation'):
            self.stub_out('nova.privsep.ordinary_crypt.' + name,
                          getattr(ordinary_crypt, name).args[0])
        self.stub_out('nova.privsep.ordinary_crypt._binary', lambda: binary)
        self.stub_out('nova.privsep.ordinary_crypt.profile', ordinary_crypt._profile)
        self.stub_out('nova.privsep.ordinary_crypt.observe',
                      lambda *args: copy.deepcopy(proof))
        self.stub_out('nova.privsep.ordinary_crypt._observe',
                      lambda *args: copy.deepcopy(proof))
        self.stub_out('nova.privsep.ordinary_crypt.open_mapping', ordinary_crypt._open)
        (peer.root / 'class/block').mkdir(parents=True, exist_ok=True)
        inventory = ordinary_crypt._mapping_inventory
        self.stub_out('nova.privsep.ordinary_crypt._mapping_inventory',
                      lambda root: inventory(peer.root))
        self.mapping_ready, self.crypto_link = False, None
        self.crypto_peer = peer
        self.crypto_calls = []
        dm_uuid = public.mapping_uuid(kind, publication['name'],
                                     uuids.luks_header if kind == 'luks2' else None)
        def execute(argv, value=b'', **kwargs):
            if argv[1:] == ['--help']:
                return (b'cryptsetup 2.7.0 flags: UDEV BLKID KEYRING\n'
                        b'\tplain: aes-cbc-essiv:sha256, Key: 256 bits, Password hashing: ripemd160\n')
            self.assertEqual('create' if kind == 'plain' else 'open', argv[1])
            if kind == 'plain':
                self.assertEqual(['--key-file=-', '--cipher', 'aes-xts-plain64',
                    '--key-size', '512', '--hash', 'ripemd160', '--batch-mode',
                    publication['name'], source], argv[2:])
            self.assertEqual(b'synthetic-unit-key'.hex().encode(), value)
            self.crypto_calls.append('open')
            node = peer.root / 'devices/virtual/block/dm-0'
            peer.write(node / 'dev', '5:0')
            peer.write(node / 'size', '8192' if kind == 'plain' else '4096')
            peer.write(node / 'dm/uuid', dm_uuid)
            peer.write(node / 'dm/name', publication['name'])
            peer.link(node / 'slaves/sda', peer.root / 'dev/block/8:0')
            peer.link(peer.root / 'dev/block/5:0', node)
            peer.link(peer.root / 'class/block/dm-0', node)
            peer.devices[publication['mapper']] = SimpleNamespace(
                st_mode=stat.S_IFBLK, st_rdev=os.makedev(5, 0), st_dev=2, st_ino=4)
            self.mapping_ready = True
            if lost:
                raise RuntimeError('lost open ' + value.decode())
            return b''
        self.stub_out('nova.privsep.ordinary_crypt.process.run', execute)
        def absent(*args):
            if self.mapping_ready:
                raise exception.DeviceMutationConflict()
            return True
        self.stub_out('nova.privsep.libvirt._encryption_mapping_absent', absent)
        original_open, original_close = os.open, os.close
        self.stub_out('os.open', lambda path, *a, **kw:
            -99 if path == '/dev/mapper/control' else original_open(path, *a, **kw))
        self.stub_out('os.close', lambda fd: None if fd == -99 else original_close(fd))
        def table(fd, command, buffer, mutate):
            self.assertEqual(-99, fd)
            payload = ('aes-xts-plain64 ' + 'ab' * 64 + ' 0 8:0 ' +
                       ('0' if kind == 'plain' else '4096') +
                       (' 1 sector_size:' + str(sector) if sector != 512 else '')).encode()
            end = 352 + len(payload) + 1
            struct.pack_into('=3I3IiI', buffer, 0, 4, 48, 0, end, 312, 1, 0,
                             (1 << 4) | (1 << 5) | (1 << 11))
            struct.pack_into('=I', buffer, 32, 42)
            struct.pack_into('=Q', buffer, 40, 5 << 8)
            struct.pack_into('=QQiI16s', buffer, 312, 0, 8192 if kind == 'plain' else 4096, 0,
                             ((end + 7) & ~7) - 312, b'crypt')
            buffer[352:end] = payload + b'\0'
        self.stub_out('nova.privsep.ordinary_dm.fcntl.ioctl', table)
        actual_lstat, actual_readlink, actual_symlink = os.lstat, os.readlink, os.symlink
        def lstat(path, *a, **kw):
            if path == publication['link']:
                if self.crypto_link is None:
                    raise FileNotFoundError()
                return SimpleNamespace(st_mode=stat.S_IFLNK, st_dev=2, st_ino=91)
            return actual_lstat(path, *a, **kw)
        def readlink(path, *a, **kw):
            return self.crypto_link if path == publication['link'] else actual_readlink(path, *a, **kw)
        def symlink(target, path, *a, **kw):
            if path != publication['link']:
                return actual_symlink(target, path, *a, **kw)
            if self.crypto_link is not None:
                raise FileExistsError()
            self.assertTrue(self.mapping_ready)
            self.assertEqual(publication['mapper'], target)
            self.crypto_calls.append('link')
            self.crypto_link = target
            peer.devices[path] = peer.devices[target]
        self.stub_out('os.lstat', lstat)
        self.stub_out('os.readlink', readlink)
        self.stub_out('os.symlink', symlink)
        return ci, publication

    def test_actual_plain_open_uses_discovered_hash_and_whole_raw_capacity(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, publication = self.needed_external_crypto_peer(kind='plain')
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        initial = record['action_receipts']['start']['volumes'][0]['crypto']['header_before']
        self.assertNotIn('header', initial)
        self.assertEqual('ripemd160', initial['policy']['hash'])
        result = record['phase_results']['ordinary_crypto_open:' + uuids.bdm]['output']
        self.assertEqual(8192, result['evidence']['graph']['sectors'])
        self.assertEqual(['open', 'link'], self.crypto_calls)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_plain_lost_create_retains_unknown_and_original_ci(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, publication = self.needed_external_crypto_peer(kind='plain', lost=True)
        self.install_conductor_without_compute_sql()
        error = self.assertRaises(exception.DeviceMutationConflict,
                                  self.producer.start, self.context, self.instance)
        self.assertNotIn(b'synthetic-unit-key'.hex(), str(error))
        self.assertEqual('UNKNOWN', self.record()['phases'][
            'ordinary_crypto_open:' + uuids.bdm]['state'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['open'], self.crypto_calls)
        self.assertIsNone(self.crypto_link)
        self.assertEqual([], self.effects)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        self.assertEqual(ci, jsonutils.loads(bdm.connection_info))

    def test_plain_missing_compiled_hash_refuses_before_hard_stop(self):
        from nova.privsep import ordinary_crypt
        current = self.start_ordinary()
        self.needed_external_crypto_peer(kind='plain')
        with mock.patch.object(ordinary_crypt.process, 'run',
                return_value=b'cryptsetup 2.7.0 flags: UDEV\n') as run:
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.reboot, self.context, current, 'HARD')
        run.assert_called_once_with(['/usr/sbin/cryptsetup', '--help'], limit=131072)
        self.assertEqual([], self.effects)
        self.assertEqual([], self.crypto_calls)

    def test_plain_detach_capture_binds_existing_graph_and_selected_source(self):
        from nova.compute import ordinary_crypt
        from nova.compute import storage_contract
        from nova.compute import storage_mutation
        from nova.virt.libvirt import device_mutation as descriptors
        from nova.virt.libvirt import ordinary_storage
        from oslo_utils.fixture import uuidsentinel as uuids
        self.needed_external_crypto_peer(kind='plain')
        self.producer.start(self.context, self.instance)
        root = etree.fromstring(self.domains[-1].xml.encode())
        selected = next(node for node in root.findall('./devices/disk')
                        if node.find('target').get('dev') == 'vdb')
        etree.SubElement(selected, 'address', type='pci', domain='0x0000',
                         bus='0x00', slot='0x07', function='0x0')
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        binding = storage_contract.bdm_binding(bdm)
        running, observed = storage_mutation._observations(self.driver, self.instance)
        baseline = descriptors.capture_disk_detach(self.instance.uuid, observed,
            storage_mutation._descriptor_binding(binding),
            storage_mutation._attachment_source(binding['connection_info']),
            running=running, topology=None, connection_info=binding['connection_info'])
        record = dict(id=uuids.removal, instance_uuid=self.instance.uuid,
                      request=dict(binding=binding))
        value = ordinary_storage.prepare_plain_detach(self.driver, self.context,
                                                      record, baseline)
        ordinary_crypt.plain_removal(value, record, baseline)
        self.assertEqual(1, value['version'])
        self.assertNotIn('synthetic-unit-key', repr(value))
        for field, changed in [('operation_id', uuids.other),
                               ('source_hash', '0' * 64),
                               ('encryption', dict(self.encryption, key_size=256))]:
            altered = dict(value, **{field: changed})
            self.assertRaises(exception.DeviceMutationConflict,
                              ordinary_crypt.plain_removal, altered, record, baseline)

    def plain_removal_peer(self, live=False):
        from types import MethodType, SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.compute import storage_mutation
        from nova.privsep import ordinary_crypt
        from nova.privsep import libvirt as privileged
        from nova.virt.libvirt import storage_adapters
        ci, publication = self.needed_external_crypto_peer(kind='plain')
        self.producer.start(self.context, self.instance)
        domain = self.domains[-1]
        domain.raw, domain.run_id = (1, 23) if live else (5, None)
        root = etree.fromstring(domain.xml.encode())
        selected = next(node for node in root.findall('./devices/disk')
                        if node.find('target').get('dev') == 'vdb')
        etree.SubElement(selected, 'address', type='pci', domain='0x0000',
                         bus='0x00', slot='0x07', function='0x0')
        if live:
            etree.SubElement(selected, 'alias', name='ua-plain')
        domain.xml = etree.tostring(root, encoding='unicode')
        live_xml = [domain.xml]
        if live:
            from nova.virt.libvirt import event as libvirt_event
            self.driver._device_event_handler = libvirt_driver.AsyncDeviceEventsHandler()
            self.flags(device_detach_timeout=1, device_detach_attempts=3, group='libvirt')
            domain.XMLDesc = lambda flags=0: (domain.xml if flags &
                libvirt_driver.libvirt.VIR_DOMAIN_XML_INACTIVE else live_xml[0])
        def detach(xml, flags):
            persistent = bool(flags & libvirt_driver.libvirt.VIR_DOMAIN_AFFECT_CONFIG)
            self.assertTrue(persistent or live)
            root = etree.fromstring((domain.xml if persistent else live_xml[0]).encode())
            disk = next(node for node in root.findall('./devices/disk')
                        if node.find('target').get('dev') == 'vdb')
            disk.getparent().remove(disk)
            result = etree.tostring(root, encoding='unicode')
            if persistent:
                domain.xml = result
            else:
                live_xml[0] = result
            self.effects.append(('detach-config' if persistent else 'detach-live')
                                if live else 'detach')
            if live and not persistent:
                self.assertTrue(self.driver._device_event_handler.notify_waiters(
                    libvirt_event.DeviceRemovedEvent(self.instance.uuid, 'ua-plain')))
        domain.detachDeviceFlags = detach
        self.effects.clear()
        self.crypto_calls.clear()
        self.remove_lost = False
        self.expected_remove_name = publication['name']
        self.expected_disconnect_path = publication['raw']
        self.before_plain_disconnect_complete = lambda: None
        self.detach_metadata_calls = []
        self.detach_scopes = []
        construct = storage_mutation._DetachInvocation.__init__
        def scope_init(scope, *args, **kwargs):
            construct(scope, *args, **kwargs)
            self.detach_scopes.append(scope)
        self.stub_out('nova.compute.storage_mutation._DetachInvocation.__init__', scope_init)
        original = ordinary_crypt.process.run
        def execute(argv, **kwargs):
            if argv[1] != 'remove':
                return original(argv, **kwargs)
            self.assertEqual(['/usr/sbin/cryptsetup', 'remove', self.expected_remove_name], argv)
            self.effects.append('remove')
            if self.remove_lost:
                raise TimeoutError('plain remove result lost')
            (self.crypto_peer.root / 'class/block/dm-0').unlink()
            return b''
        self.stub_out('nova.privsep.ordinary_crypt.process.run', execute)
        self.stub_out('nova.privsep.ordinary_crypt.remove_plain', ordinary_crypt._remove_plain)
        self.stub_out('nova.privsep.ordinary_crypt.unlink_plain', ordinary_crypt._unlink_plain)
        def disconnect(connector, connection_properties, device_info,
                       force=False, ignore_errors=False):
            self.assertEqual(self.expected_disconnect_path, connection_properties['device_path'])
            self.assertEqual(self.expected_disconnect_path, device_info['path'] if 'path' in device_info
                             else device_info['device_path'])
            self.assertFalse(connection_properties['encrypted'])
            self.assertEqual((['detach-config', 'detach-live'] if live else ['detach']) +
                             ['remove'], self.effects)
            connector._bind_disconnect({'sda'})
            self.effects.append('disconnect')
            self.before_plain_disconnect_complete()
            connector._complete_disconnect()
        self.stub_out('os_brick.initiator.connectors.fibre_channel.FibreChannelConnector.disconnect_volume',
                      disconnect)
        self.stub_out('nova.privsep.libvirt.inspect_connection_devices',
                      lambda path, names: dict(path=path, names=names))
        self.stub_out('nova.privsep.libvirt.connection_devices_absent', lambda proof: True)
        def unlink(path, **kwargs):
            self.assertEqual(publication['link'], path)
            self.assertFalse(kwargs.get('no_errors'))
            self.effects.append('unlink')
            self.crypto_link = None
        self.stub_out('nova.virt.libvirt.storage_adapters.rootwrap.unlink_root', unlink)
        actual_unlink = os.unlink
        self.stub_out('os.unlink', lambda path, *args, **kwargs:
            unlink(path, **kwargs) if str(path) == publication['link'] else
            actual_unlink(path, *args, **kwargs))
        def metadata(*args):
            self.assertTrue(all(scope._workers == 0 for scope in self.detach_scopes))
            self.detach_metadata_calls.append(True)
            return dict(self.encryption)
        self.compute.volume_api = SimpleNamespace(
            get=lambda *args, **kwargs: dict(id=uuids.volume, size=1, multiattach=False),
            get_volume_encryption_metadata=metadata,
            begin_detaching_once=lambda *args: None,
            attachment_delete_once=lambda *args: self.effects.append('cinder_delete'))
        self.driver._volume_api = self.compute.volume_api
        self.driver._get_volume_encryption = MethodType(
            libvirt_driver.LibvirtDriver._get_volume_encryption, self.driver)
        self.producer.volume_api = self.compute.volume_api
        self.producer._record_action_start = lambda *args: None
        self.compute._notify_volume_usage_detach = lambda *args: None
        self.compute._notify_about_instance_usage = lambda *args, **kwargs: None
        self.stub_out('nova.compute.utils.notify_about_volume_attach_detach', lambda *a, **k: None)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        current.vm_state, current.power_state = ('active', 1) if live else ('stopped', 4)
        current.save()
        self.install_conductor_without_compute_sql()
        return current, storage_mutation.selected_transport(self.producer)

    def legacy_plain_removal_peer(self, custom):
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_crypt
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, current.uuid)
        ci = jsonutils.loads(bdm.connection_info)
        publication = ordinary_crypt.contract.publication(ci['data']['device_path'])
        name = 'legacy-wwn'
        self.expected_remove_name = name
        self.crypto_peer.write(self.crypto_peer.root / 'class/block/dm-0/dm/name', name)
        self.crypto_peer.write(self.crypto_peer.root / 'class/block/dm-0/dm/uuid', 'CRYPT-PLAIN-' + name)
        self.crypto_link = '/dev/mapper/' + name
        self.crypto_peer.devices[self.crypto_link] = self.crypto_peer.devices[publication['mapper']]
        if not custom:
            source = '/dev/disk/by-path/legacy-volume'
            ci['data']['device_path'] = source
            bdm.connection_info = jsonutils.dumps(ci)
            bdm.save()
            root = etree.fromstring(self.domains[-1].xml.encode())
            node = next(d for d in root.findall('./devices/disk') if d.find('target').get('dev') == 'vdb')
            node.find('source').set('dev', source)
            self.domains[-1].xml = etree.tostring(root, encoding='unicode')
            self.crypto_peer.devices[source] = self.crypto_peer.devices[self.crypto_link]
            self.expected_disconnect_path = '/dev/block/8:0'
            self.crypto_peer.devices[self.expected_disconnect_path] = self.crypto_peer.devices[publication['raw']]
            actual_lstat, actual_readlink = os.lstat, os.readlink
            self.stub_out('os.lstat', lambda path, *a, **kw:
                SimpleNamespace(st_mode=stat.S_IFLNK, st_dev=2, st_ino=95)
                if path == source else actual_lstat(path, *a, **kw))
            self.stub_out('os.readlink', lambda path, *a, **kw:
                self.crypto_link if path == source else actual_readlink(path, *a, **kw))
        return current, transport

    def test_custom_plain_link_can_detach_current_legacy_wwn_name(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.legacy_plain_removal_peer(custom=True)
        storage_mutation.detach(self.producer, self.context, current,
            dict(id=uuids.volume, attachments={current.uuid: dict(attachment_id=uuids.attachment)}),
            transport)
        self.assertEqual(['detach', 'remove', 'disconnect', 'unlink', 'cinder_delete'], self.effects)

    def test_legacy_plain_link_uses_bound_raw_alias_without_udev_unlink(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.legacy_plain_removal_peer(custom=False)
        storage_mutation.detach(self.producer, self.context, current,
            dict(id=uuids.volume, attachments={current.uuid: dict(attachment_id=uuids.attachment)}),
            transport)
        self.assertEqual(['detach', 'remove', 'disconnect', 'cinder_delete'], self.effects)

    def test_plain_custom_link_replacement_is_not_unlinked_after_disconnect(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        self.before_plain_disconnect_complete = lambda: setattr(
            self, 'crypto_link', '/dev/mapper/unrelated')
        self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach', 'remove', 'disconnect'], self.effects)
        self.assertEqual('/dev/mapper/unrelated', self.crypto_link)

    def test_plain_direct_mapper_source_uses_same_bound_raw_disconnect(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.legacy_plain_removal_peer(custom=False)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, current.uuid)
        ci = jsonutils.loads(bdm.connection_info)
        source = '/dev/dm-0'
        ci['data']['device_path'] = source
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        root = etree.fromstring(self.domains[-1].xml.encode())
        node = next(d for d in root.findall('./devices/disk') if d.find('target').get('dev') == 'vdb')
        node.find('source').set('dev', source)
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        self.crypto_peer.devices[source] = self.crypto_peer.devices[self.crypto_link]
        actual_lstat = os.lstat
        self.stub_out('os.lstat', lambda path, *args, **kwargs:
            self.crypto_peer.devices[source] if path == source else actual_lstat(path, *args, **kwargs))
        storage_mutation.detach(self.producer, self.context, current,
            dict(id=uuids.volume, attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach', 'remove', 'disconnect', 'cinder_delete'], self.effects)

    def test_legacy_plain_missing_raw_alias_refuses_before_guest_detach(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.legacy_plain_removal_peer(custom=False)
        del self.crypto_peer.devices['/dev/block/8:0']
        self.assertRaises(FileNotFoundError, storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual([], self.effects)

    def test_legacy_plain_unknown_remove_never_projects_raw_disconnect(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.legacy_plain_removal_peer(custom=False)
        self.remove_lost = True
        self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach', 'remove'], self.effects)

    def test_plain_raw_graph_drift_after_dispatch_prevents_guest_effect(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.legacy_plain_removal_peer(custom=False)
        original = self.compute.volume_api.get_volume_encryption_metadata
        def metadata(*args):
            result = original(*args)
            if len(self.detach_metadata_calls) == 2:
                node = (self.crypto_peer.root / 'dev/block/8:0').resolve()
                self.crypto_peer.write(node / 'size', '16384')
            return result
        self.compute.volume_api.get_volume_encryption_metadata = metadata
        self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual([], self.effects)

    def test_plain_disconnect_needs_same_scope_confirmed_remove(self):
        from nova.compute import storage_mutation
        from nova.virt.libvirt import storage_adapters
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        with mock.patch.object(storage_adapters._PlainRemoval, 'detach_volume', return_value=None):
            self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
                self.producer, self.context, current, dict(id=uuids.volume,
                    attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach'], self.effects)

    def test_active_plain_unknown_remove_stops_after_config_and_live_detach(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer(live=True)
        self.remove_lost = True
        self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach-config', 'detach-live', 'remove'], self.effects)

    def test_plain_detach_preserves_existing_managed_lun_allocation(self):
        from nova.compute import storage_mutation
        from nova.db.main import models
        from nova.virt.libvirt import lun_topology
        from nova.virt.libvirt import device_mutation as descriptors
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        self.stub_out('nova.objects.InstanceLunTopology.get_by_instance_uuid',
                      lambda cls, context, uuid: _TOPOLOGY_GET(context, uuid))
        root = etree.fromstring(self.domains[-1].xml.encode())
        root_disk = next(d for d in root.findall('./devices/disk') if d.find('target').get('dev') == 'vda')
        etree.SubElement(root_disk, 'address', type='pci', domain='0x0000',
                         bus='0x00', slot='0x06', function='0x0')
        xml = etree.tostring(root, encoding='unicode')
        topology, allocation = lun_topology.plan(xml, xml,
            dict(instance_uuid=current.uuid, controllers=[], allocations={},
                 machine=None, preserved_devices=[]), uuids.managed_volume, uuids.managed_bdm)
        controller = topology['controllers'][0]
        devices = root.find('devices')
        node = etree.SubElement(devices, 'controller', type='scsi',
                                 index=str(controller['index']), model='virtio-scsi')
        etree.SubElement(node, 'alias', name=controller['alias'])
        etree.SubElement(node, 'address', type='pci',
            **{k: str(v) for k, v in controller['pci_address'].items()})
        disk = etree.SubElement(devices, 'disk', type='block', device='lun')
        etree.SubElement(disk, 'source', dev='/dev/disk/by-id/scsi-360000000000000000000000000000001')
        etree.SubElement(disk, 'target', dev='sda', bus='scsi')
        etree.SubElement(disk, 'alias', name=allocation['alias'])
        etree.SubElement(disk, 'address', type='drive',
            **{key: str(allocation[key]) for key in ('controller', 'bus', 'target', 'unit')})
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')
        observed = descriptors.snapshot(self.domains[-1].xml)
        topology['preserved_devices'] = list(observed['devices'].values())
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.add(models.InstanceLunTopology(
                    instance_uuid=current.uuid, schema_version=1, revision=7,
                    **{key: jsonutils.dumps(topology[key]) for key in
                       ('controllers', 'allocations', 'machine', 'preserved_devices')}))
        storage_mutation.detach(self.producer, self.context, current,
            dict(id=uuids.volume, attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        saved = objects.InstanceLunTopology.get_by_instance_uuid(self.context, current.uuid)
        self.assertEqual({uuids.managed_volume: allocation}, saved.allocations)
        self.assertEqual(8, saved.revision)
        self.assertIsNotNone(etree.fromstring(self.domains[-1].xml.encode()).find(
            './devices/disk[@device="lun"]'))

    def test_actual_plain_detach_seals_before_guest_and_disconnects_decoded_raw(self):
        from nova.compute import device_mutation_repository as repository
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        storage_mutation.detach(self.producer, self.context, current,
            dict(id=uuids.volume, attachments={current.uuid: dict(attachment_id=uuids.attachment)}),
            transport)
        self.assertEqual(['detach', 'remove', 'disconnect', 'unlink', 'cinder_delete'], self.effects)
        self.assertEqual(2, len(self.detach_metadata_calls))
        rows = repository.list_open(self.context, instance_uuid=current.uuid,
                                    project_id=current.project_id)
        self.assertEqual([], rows)
        self.assertRaises(exception.VolumeBDMNotFound,
            objects.BlockDeviceMapping.get_by_volume_and_instance,
            self.context, uuids.volume, current.uuid)

    def test_plain_detach_unknown_remove_prevents_disconnect_and_keeps_bdm(self):
        from nova.compute import device_mutation_repository as repository
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        self.remove_lost = True
        self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual(['detach', 'remove'], self.effects)
        row, = repository.list_open(self.context, instance_uuid=current.uuid,
                                     project_id=current.project_id)
        self.assertEqual('UNKNOWN', row['phases']['compute_volume_detach']['state'])
        self.assertEqual(uuids.bdm, objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, current.uuid).uuid)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['detach', 'remove'], self.effects)

    def test_actual_active_plain_detach_confirms_live_and_config_before_remove(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer(live=True)
        storage_mutation.detach(self.producer, self.context, current,
            dict(id=uuids.volume, attachments={current.uuid: dict(attachment_id=uuids.attachment)}),
            transport)
        self.assertEqual(['detach-config', 'detach-live', 'remove', 'disconnect',
                          'unlink', 'cinder_delete'], self.effects)

    def test_plain_detach_metadata_drift_after_dispatch_prevents_guest_effect(self):
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        original = self.compute.volume_api.get_volume_encryption_metadata
        def changed(*args):
            result = original(*args)
            if len(self.detach_metadata_calls) == 2:
                result['key_size'] = 256
            return result
        self.compute.volume_api.get_volume_encryption_metadata = changed
        self.assertRaises(exception.DeviceMutationConflict, storage_mutation.detach,
            self.producer, self.context, current, dict(id=uuids.volume,
                attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        self.assertEqual([], self.effects)

    def test_old_sealed_plain_detach_stays_immutable_without_guest_effect(self):
        from nova.compute import device_mutation as mutation
        from nova.compute import device_mutation_repository as repository
        from nova.compute import storage_mutation
        from oslo_utils.fixture import uuidsentinel as uuids
        current, transport = self.plain_removal_peer()
        original = storage_mutation._action
        def old_seal(context, record, name, **kwargs):
            if name == 'seal' and kwargs.get('phase') == 'compute_volume_detach':
                kwargs['intent'] = dict(kwargs['intent'])
                kwargs['intent'].pop('ordinary_plain_crypto')
                original(context, record, name, **kwargs)
                raise TimeoutError('old receiver stopped after seal before dispatch')
            return original(context, record, name, **kwargs)
        with mock.patch.object(storage_mutation, '_action', old_seal):
            self.assertRaises(TimeoutError, storage_mutation.detach,
                self.producer, self.context, current, dict(id=uuids.volume,
                    attachments={current.uuid: dict(attachment_id=uuids.attachment)}), transport)
        row, = repository.list_open(self.context, instance_uuid=current.uuid,
                                     project_id=current.project_id)
        before = copy.deepcopy(row['phases']['compute_volume_detach'])
        self.assertNotIn('ordinary_plain_crypto', before['intent']['arguments'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        after = repository.get(self.context, row['id'], instance_uuid=current.uuid,
                               project_id=current.project_id)
        self.assertEqual(before, after['phases']['compute_volume_detach'])
        self.assertEqual([], self.effects)
        dispatched, grant = repository.dispatch(self.context, row['id'],
            expected_revision=row['revision'], owner=mutation.owner(row),
            phase='compute_volume_detach', intent_hash=before['hash'])
        unknown = repository.mark_unknown(self.context, row['id'],
            expected_revision=dispatched['revision'], owner=mutation.owner(dispatched),
            grant=grant, reason_code='synthetic_old_receiver_lost')
        getattr(self.compute, method)(self.context, **kwargs)
        after = repository.get(self.context, row['id'], instance_uuid=current.uuid,
                               project_id=current.project_id)
        self.assertEqual(unknown['phases'], after['phases'])
        self.assertEqual([], self.effects)

    def test_actual_long_fc_name_preserves_native_bounded_uuid_and_large_sector(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        raw = '/dev/disk/by-path/pci-0000:41:00.0-fc-0x5006016843e00001-lun-0x0000000000000007'
        ci, publication = self.needed_external_crypto_peer(raw_path=raw, sector=4096)
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        output = self.record()['phase_results']['ordinary_crypto_open:' + uuids.bdm]['output']
        self.assertEqual(publication['name'], output['opened']['name'])
        self.assertEqual(128, len(output['opened']['uuid']))
        self.assertEqual(['sector_size:4096'],
                         output['evidence']['graph']['table']['segments'][0]['options'])
        self.assertEqual(['open', 'link'], self.crypto_calls)

    def test_external_uuid_collision_refuses_before_hard_stop(self):
        from nova.compute import ordinary_crypt
        from nova.privsep import ordinary_crypt as privileged
        from oslo_utils.fixture import uuidsentinel as uuids
        current = self.start_ordinary()
        ci, publication = self.needed_external_crypto_peer()
        node = self.crypto_peer.root / 'class/block/dm-1'
        self.crypto_peer.write(node / 'dm/name', 'another-full-name')
        self.crypto_peer.write(node / 'dm/uuid', ordinary_crypt.mapping_uuid(
            'luks2', publication['name'], uuids.luks_header))
        self.crypto_peer.write(node / 'dev', '253:1')
        with mock.patch.object(privileged, 'mapping_absent',
                               wraps=privileged.mapping_absent) as check:
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.reboot, self.context, current, 'HARD')
        check.assert_called_once()
        self.assertEqual([], self.effects)
        self.assertEqual([], self.crypto_calls)

    def test_external_open_result_binds_name_number_and_sector_options(self):
        from nova.compute import ordinary_crypt
        from oslo_utils.fixture import uuidsentinel as uuids
        self.needed_external_crypto_peer(sector=4096)
        self.producer.start(self.context, self.instance)
        record = self.record()
        intent = record['action_receipts']['start']['volumes'][0]['crypto']
        output = record['phase_results']['ordinary_crypto_open:' + uuids.bdm]['output']
        for field, value in [('name', 'other-full-name'), ('number', [253, 99])]:
            changed = copy.deepcopy(output)
            changed['opened'][field] = value
            self.assertRaises(exception.DeviceMutationConflict,
                              ordinary_crypt.opened, changed, intent)
        for options in ([], ['sector_size:4096', 'iv_large_sectors']):
            changed = copy.deepcopy(output)
            changed['evidence']['graph']['table']['segments'][0]['options'] = options
            self.assertRaises(exception.DeviceMutationConflict,
                              ordinary_crypt.opened, changed, intent)

    def test_external_plan_reserves_volume_until_all_publication_finishes(self):
        from nova.compute import lun_local_power
        from nova.compute import volume_secret_contract
        from oslo_utils.fixture import uuidsentinel as uuids
        self.needed_external_crypto_peer()
        action = lun_local_power.LocalPowerSession.action
        checkpoints = []
        def checked(session, name, *args):
            result = action(session, name, *args)
            if name == 'prepare_start' or name == 'confirm' and args[0]['phase'].startswith(
                    'ordinary_crypto_open:'):
                self.assertEqual({uuids.volume}, volume_secret_contract.pending(session.record))
                checkpoints.append(name)
            return result
        self.stub_out('nova.compute.lun_local_power.LocalPowerSession.action', checked)
        self.producer.start(self.context, self.instance)
        self.assertEqual(['prepare_start', 'confirm'], checkpoints)
        self.assertEqual(set(), volume_secret_contract.pending(self.record()))

    def test_actual_external_open_precedes_link_ci_define_and_launch(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, publication = self.needed_external_crypto_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['open', 'link'], self.crypto_calls)
        self.assertEqual(['define', 'launch'], self.effects)
        result = self.record()['phase_results']['ordinary_volume:' + uuids.bdm]['output']
        self.assertEqual(publication['link'], result['connection_info']['data']['device_path'])
        self.assertNotIn(b'synthetic-unit-key'.hex(), repr(self.record()))

    def test_actual_lost_external_open_keeps_unknown_without_link_or_ci(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, publication = self.needed_external_crypto_peer(lost=True)
        self.install_conductor_without_compute_sql()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual(['open'], self.crypto_calls)
        self.assertIsNone(self.crypto_link)
        self.assertEqual([], self.effects)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases']['ordinary_crypto_open:' + uuids.bdm]['state'])
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        self.assertEqual(ci, jsonutils.loads(bdm.connection_info))

    def external_luks_retained_peer(self):
        import stat
        import struct
        from types import SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_dm
        from nova.volume import cinder
        ci, peer = self.ordinary_fc_peer()
        node = peer.root / 'devices/virtual/block/dm-0'
        peer.write(node / 'dev', '5:0')
        peer.write(node / 'size', '4096')
        peer.write(node / 'dm/uuid', 'CRYPT-LUKS2-owned-volume')
        peer.link(node / 'slaves/sda', peer.root / 'dev/block/8:0')
        peer.link(peer.root / 'dev/block/5:0', node)
        peer.devices['/dev/mapper/crypt-volume'] = SimpleNamespace(
            st_mode=stat.S_IFBLK, st_rdev=os.makedev(5, 0))
        ci['data'].update(device_path='/dev/mapper/crypt-volume', encrypted=True)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        attached_ci = copy.deepcopy(ci)
        attached_ci['data'].pop('device_path')
        original_attachment = cinder.API().attachment_get
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *args:
            dict(original_attachment(*args), connection_info=attached_ci))
        original_open, original_close = os.open, os.close
        self.stub_out('os.open', lambda path, *args, **kwargs:
            987654 if path == '/dev/mapper/control' else
            original_open(path, *args, **kwargs))
        self.stub_out('os.close', lambda fd:
            None if fd == 987654 else original_close(fd))
        self.dm_offset = 2048

        def table(fd, command, buffer, flag):
            self.assertEqual((987654, 0xc138fd0c, True), (fd, command, flag))
            payload = ('aes-xts-plain64 :32:logon:SYNTHETIC-SECRET-DO-NOT-PERSIST '
                       '0 8:0 %d' % self.dm_offset).encode()
            end = 352 + len(payload) + 1
            struct.pack_into('=3I3IiI', buffer, 0, 4, 48, 0, end, 312, 1, 0,
                             (1 << 4) | (1 << 5) | (1 << 11))
            struct.pack_into('=I', buffer, 32, 42)
            struct.pack_into('=Q', buffer, 40, 5 << 8)
            struct.pack_into('=QQiI16s', buffer, 312, 0, 4096, 0,
                             ((end + 7) & ~7) - 312, b'crypt')
            buffer[352:end] = payload + b'\0'
        self.stub_out('nova.privsep.ordinary_dm.fcntl.ioctl', table)
        self.driver._volume_api.get_volume_encryption_metadata = mock.Mock(
            return_value=dict(provider='luks2', control_location='front-end',
                encryption_key_id=uuids.encryption_key, cipher='aes-xts-plain64',
                key_size=256))
        return ci, peer

    def test_existing_external_luks_mapping_retains_without_open_or_key(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.external_luks_retained_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        record = self.record()
        crypto = record['action_receipts']['start']['volumes'][0]['crypto']
        self.assertEqual('external_retained', crypto['mode'])
        self.assertEqual('CONFIRMED', record['phases'][
            'ordinary_crypto:' + uuids.bdm]['state'])
        self.assertNotIn('SYNTHETIC-SECRET-DO-NOT-PERSIST', jsonutils.dumps(record))
        disk = next(node for node in etree.fromstring(
            self.domains[-1].xml.encode()).findall('./devices/disk')
            if node.find('target').get('dev') == 'vdb')
        self.assertEqual('/dev/mapper/crypt-volume', disk.find('source').get('dev'))
        self.assertIsNone(disk.find('encryption'))

    def test_existing_plain_mapping_binds_observed_nullable_cipher_and_key_size(self):
        ci, peer = self.external_luks_retained_peer()
        peer.write(peer.root / 'devices/virtual/block/dm-0/dm/uuid',
                   'CRYPT-PLAIN-ordinary-volume')
        metadata = self.driver._volume_api.get_volume_encryption_metadata.return_value
        metadata.update(provider='plain', control_location='FRONT-END',
                        cipher=None, key_size=None)
        self.stub_out('nova.virt.libvirt.driver.key_manager.API',
            lambda *args: self.fail('retained plain must not fetch key'))
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        crypto = self.record()['action_receipts']['start']['volumes'][0]['crypto']
        self.assertEqual('external_retained', crypto['mode'])
        self.assertEqual(ci, crypto['connection_info'])
        self.assertEqual('aes-xts-plain64', crypto['evidence']['graph'][
            'table']['segments'][0]['cipher'])
        self.assertEqual(256, crypto['evidence']['graph']['table']['segments'][0]['key_size'])
        self.assertEqual(['define', 'launch'], self.effects)

    def test_external_crypto_metadata_is_outside_native_workers(self):
        from nova.compute import lun_startup
        self.external_luks_retained_peer()
        metadata = self.driver._volume_api.get_volume_encryption_metadata.return_value
        scopes = []
        original_run = lun_startup.Invocation.run

        def run(scope, helper):
            scopes.append(scope)
            return original_run(scope, helper)

        def cinder_metadata(*args):
            self.assertTrue(all(scope._workers == 0 for scope in scopes),
                            'Cinder encryption fetch inside native worker')
            return metadata
        self.driver._volume_api.get_volume_encryption_metadata.side_effect = cinder_metadata
        self.install_conductor_without_compute_sql()
        with mock.patch.object(lun_startup.Invocation, 'run', run):
            self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)

    def test_secret_lookup_error_cannot_mean_absent_crypto(self):
        self.ordinary_fc_peer()
        error = libvirt_driver.libvirt.libvirtError('synthetic lookup failure')
        error.err = [libvirt_driver.libvirt.VIR_ERR_INTERNAL_ERROR]
        self.driver._host.get_connection().secretLookupByUsage = mock.Mock(
            side_effect=error)
        self.assertRaises(libvirt_driver.libvirt.libvirtError,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)

    def test_external_crypto_mapping_change_keeps_owner_before_define(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.external_luks_retained_peer()
        metadata = self.driver._volume_api.get_volume_encryption_metadata.return_value
        calls = []

        def cinder_metadata(*args):
            calls.append(True)
            if len(calls) == 3:
                self.dm_offset = 4096
            return metadata
        self.driver._volume_api.get_volume_encryption_metadata.side_effect = cinder_metadata
        self.assertRaises(exception.DeviceMutationConflict, self.producer.start,
                          self.context, self.instance)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][
            'ordinary_crypto:' + uuids.bdm]['state'])
        self.assertEqual('needs_reconciliation', record['status'])
        self.assertEqual([], self.effects)
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual([], self.effects)

    def test_external_crypto_metadata_change_refuses_before_hard_stop(self):
        self.external_luks_retained_peer()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        metadata = self.driver._volume_api.get_volume_encryption_metadata.return_value
        self.driver._volume_api.get_volume_encryption_metadata.side_effect = [
            metadata, dict(metadata, cipher='aes-cbc-essiv:sha256')]
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot,
                          self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def ordinary_iscsi_peer(self):
        from pathlib import Path
        from types import SimpleNamespace
        from functools import partial
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.tests.unit.privsep import test_lun_hotplug as sysfs_fixture
        from nova.privsep import ordinary_storage
        root = Path(self.useFixture(fixtures.TempDir()).path).resolve()
        (root / 'bus/scsi').mkdir(parents=True)
        peer = SimpleNamespace(root=root, devices={})
        peer.write = partial(sysfs_fixture.IdentityTest.write, peer)
        peer.link = partial(sysfs_fixture.IdentityTest.link, peer)
        path, node = sysfs_fixture.IdentityTest.scsi(
            peer, protocol='iscsi', target=sysfs_fixture.IQN)
        peer.write(node / 'size', '8192')
        peer.write(node / 'device/wwid', 'ordinary-iscsi-unit-identifier')
        actual_stat = os.stat
        self.stub_out('os.stat', lambda path, *a, **kw:
            peer.devices[str(path)] if str(path) in peer.devices else
            actual_stat(path, *a, **kw))
        self.stub_out('nova.privsep.ordinary_storage.inspect_scsi',
            lambda path, mapping, **kw: ordinary_storage._inspect_scsi(
                path, mapping, root, **kw))
        ci = dict(driver_volume_type='iscsi', serial=uuids.volume,
            data=dict(target_iqn=sysfs_fixture.IQN, target_lun=7,
                      target_portal='192.0.2.20:3260', device_path=path))
        self.bound_ordinary_volume(ci)
        connector = dict(host='compute1', ip='192.0.2.10',
                         initiator='iqn.2000-01.example:compute1')
        self.driver.get_lun_connector = lambda instance: connector
        attached = copy.deepcopy(ci)
        attached['data'].pop('device_path')
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *a:
            dict(id=uuids.attachment, volume_id=uuids.volume,
                instance=self.instance.uuid, status='attached',
                connection_info=attached, connector=connector))
        return ci, peer

    def test_actual_iscsi_retained_transport_and_hard(self):
        ci, peer = self.ordinary_iscsi_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        record = self.record()
        evidence = record['action_receipts']['start']['volumes'][0]['evidence']
        self.assertEqual('iscsi', evidence['protocol'])
        self.assertEqual('ordinary-iscsi-unit-identifier',
                         evidence['graph']['identifier'])
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)

    def missing_iscsi_transport_peer(self):
        import glob
        from nova.virt.libvirt import storage_adapters
        ci, peer = self.ordinary_iscsi_peer()
        path = ci['data']['device_path']
        device = peer.devices.pop(path)
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='os_brick')
        original_glob = glob.glob

        def paths(pattern, *args, **kwargs):
            if pattern == '/sys/class/iscsi_host/host*/device/session5/target*':
                return ['/sys/class/iscsi_host/host3/device/session5/target3:0:2']
            if pattern == ('/sys/class/scsi_host/host3/device/session5/'
                           'target3:0:2/3:0:2:7/block/*'):
                return [pattern[:-1] + 'sda'] if path in peer.devices else []
            return original_glob(pattern, *args, **kwargs)
        self.stub_out('glob.glob', paths)
        original_factory = storage_adapters.iscsi_connector

        def factory(*args, **kwargs):
            result = original_factory(*args, **kwargs)
            result._linuxscsi._helper.get_sysfs_wwn = (
                lambda devices: 'ordinary-iscsi-unit-identifier')
            return result
        self.stub_out('nova.virt.libvirt.storage_adapters.iscsi_connector', factory)
        self.iscsi_logged_in = False

        def execute(*args, **kwargs):
            self.assertEqual(1, kwargs['attempts'])
            self.assertTrue(kwargs['raise_timeout'])
            if args == ('multipathd', 'show', 'status'):
                return 'running', ''
            if args[0] == 'iscsiadm':
                if args[1:] == ('-m', 'session'):
                    return (('tcp: [5] 192.0.2.20:3260,1 ' +
                             ci['data']['target_iqn'] + ' (non-flash)\n')
                            if self.iscsi_logged_in else '', '')
                self.assertIn(ci['data']['target_iqn'], args)
                self.assertIn(ci['data']['target_portal'], args)
                if '--login' in args:
                    self.effects.append('iscsi_login')
                    self.iscsi_logged_in = True
                elif '--op' in args:
                    self.assertIn('update', args)
                    self.effects.append('iscsi_update_' + args[args.index('-n') + 1])
                return '', ''
            if args[0] == 'tee':
                self.assertEqual(('-a', '/sys/class/scsi_host/host3/scan'), args[1:])
                self.assertEqual('0 2 7', kwargs['process_input'])
                self.effects.append('iscsi_scan')
                peer.devices[path] = device
                return '', ''
            self.fail('unexpected native command: %r' % (args,))
        self.stub_out('nova.virt.libvirt.storage_adapters.rootwrap.execute', execute)
        return peer, execute

    def test_missing_iscsi_session_connects_once_and_confirms_source(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.missing_iscsi_transport_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['iscsi_update_node.session.scan', 'iscsi_login',
            'iscsi_update_node.startup', 'iscsi_scan', 'define', 'launch'],
            self.effects)
        record = self.record()
        self.assertEqual('CONFIRMED', record['phases'][
            'ordinary_scsi_connect:' + uuids.bdm]['state'])
        self.assertEqual('same_owner_restored', record['phase_results'][
            'ordinary_volume:' + uuids.bdm]['output']['outcome'])

    def test_unknown_iscsi_login_does_not_repeat_or_cleanup(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        peer, execute = self.missing_iscsi_transport_peer()

        def unknown(*args, **kwargs):
            result = execute(*args, **kwargs)
            if '--login' in args:
                raise TimeoutError('synthetic lost iscsi login result')
            return result
        self.stub_out('nova.virt.libvirt.storage_adapters.rootwrap.execute', unknown)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual(['iscsi_update_node.session.scan', 'iscsi_login'],
                         self.effects)
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][
            'ordinary_scsi_connect:' + uuids.bdm]['state'])
        self.assertEqual('needs_reconciliation', record['status'])
        method, kwargs = self.deliveries[-1]
        getattr(self.compute, method)(self.context, **kwargs)
        self.assertEqual(['iscsi_update_node.session.scan', 'iscsi_login'],
                         self.effects)

    def ordinary_rbd_image_peer(self):
        from types import SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.storage import rbd_utils
        self.flags(images_type='rbd', images_rbd_pool='nova-pool',
                   rbd_user='nova-user', rbd_secret_uuid=uuids.ceph_secret,
                   images_rbd_ceph_conf='/etc/ceph/test.conf', group='libvirt')
        calls = []
        self.rbd_image_present = True

        class MissingImage(Exception):
            pass

        class Image:
            def close(self):
                calls.append('image_close')

        def image(ioctx, name, snapshot=None, read_only=False):
            self.assertEqual(self.instance.uuid + '_disk', name)
            self.assertTrue(read_only)
            calls.append('image_read')
            if not self.rbd_image_present:
                raise MissingImage()
            return Image()
        ioctx = SimpleNamespace(close=lambda: calls.append('ioctx_close'))
        client = SimpleNamespace(
            connect=lambda timeout=None: calls.append('rados_connect'),
            open_ioctx=lambda pool: ioctx,
            shutdown=lambda: calls.append('rados_shutdown'))
        self.stub_out('nova.storage.rbd_utils.rbd', SimpleNamespace(
            Image=image, ImageNotFound=MissingImage, Error=MissingImage))
        self.stub_out('nova.storage.rbd_utils.rados', SimpleNamespace(
            Rados=lambda **kwargs: client, Error=MissingImage))

        def execute(*args, **kwargs):
            self.assertEqual(('ceph', 'mon', 'dump', '--format=json', '--id',
                'nova-user', '--conf', '/etc/ceph/test.conf'), args)
            calls.append('mon_read')
            return jsonutils.dumps(dict(mons=[dict(addr='192.0.2.30:6789/0')])), ''
        self.stub_out('nova.storage.rbd_utils.processutils.execute', execute)
        return calls

    def test_existing_local_rbd_root_preserves_network_auth_and_monitor(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        calls = self.ordinary_rbd_image_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        disk = etree.fromstring(self.domains[-1].xml.encode()).find('./devices/disk')
        self.assertEqual('network', disk.get('type'))
        self.assertEqual('rbd', disk.find('source').get('protocol'))
        self.assertEqual('nova-pool/' + self.instance.uuid + '_disk',
                         disk.find('source').get('name'))
        self.assertEqual('192.0.2.30', disk.find('./source/host').get('name'))
        self.assertEqual('nova-user', disk.find('auth').get('username'))
        self.assertEqual(uuids.ceph_secret, disk.find('./auth/secret').get('uuid'))
        self.assertIn('image_read', calls)
        self.assertEqual(calls.count('image_read'), calls.count('image_close'))
        self.assertEqual(['define', 'launch'], self.effects)

    def test_missing_local_rbd_root_is_not_provisioning_authority(self):
        calls = self.ordinary_rbd_image_peer()
        self.rbd_image_present = False
        self.assertRaises(exception.DeviceMutationUnsupported,
                          self.producer.start, self.context, self.instance)
        self.assertEqual([], self.effects)
        self.assertEqual(['rados_connect', 'image_read', 'ioctx_close',
                          'rados_shutdown'], calls)

    def test_rbd_local_config_drive_fallback_is_retained(self):
        from nova.storage import rbd_utils
        self.ordinary_rbd_image_peer()
        remote_image = rbd_utils.rbd.Image

        def image(ioctx, name, **kwargs):
            if name == self.instance.uuid + '_disk.config':
                raise rbd_utils.rbd.ImageNotFound()
            return remote_image(ioctx, name, **kwargs)
        self.stub_out('nova.storage.rbd_utils.rbd.Image', image)
        self.instance.config_drive = 'True'
        self.instance.save()
        path = os.path.join(libvirt_utils.get_instance_path(self.instance),
                            'disk.config')
        with open(path, 'wb') as stream:
            stream.write(b'synthetic retained config drive')
        self.producer.start(self.context, self.instance)
        disks = etree.fromstring(self.domains[-1].xml.encode()).findall('./devices/disk')
        config = next(disk for disk in disks if disk.get('device') == 'cdrom')
        self.assertEqual(path, config.find('source').get('file'))
        self.assertEqual('file', config.get('type'))
        self.assertEqual(['define', 'launch'], self.effects)


    def second_ordinary_instance(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        data = {key: self.instance.get(key) for key in (
            'project_id', 'user_id', 'host', 'node', 'image_ref', 'kernel_id',
            'ramdisk_id', 'os_type', 'vm_mode', 'config_drive', 'root_gb',
            'ephemeral_gb', 'architecture', 'root_device_name')}
        data.update(uuid=uuids.second_instance, vm_state='stopped', power_state=4,
                    task_state=None, launched_at=timeutils.utcnow())
        db.instance_create(self.context, data)
        db.instance_extra_update_by_uuid(self.context, uuids.second_instance,
            dict(flavor=jsonutils.dumps(dict(
                cur=self.instance.flavor.obj_to_primitive(), old=None, new=None))))
        db.instance_system_metadata_update(self.context, uuids.second_instance,
            dict(image_hw_machine_type='pc-i440fx-2.11'), False)
        cell = objects.HostMapping.get_by_host(self.context, 'compute1').cell_mapping
        objects.InstanceMapping(self.context, instance_uuid=uuids.second_instance,
            project_id=self.instance.project_id, cell_mapping=cell).create()
        instance = objects.Instance.get_by_uuid(self.context, uuids.second_instance,
            expected_attrs=['flavor', 'system_metadata'])
        path = libvirt_utils.get_instance_path(instance)
        os.makedirs(path)
        with open(os.path.join(path, 'disk'), 'wb'):
            pass
        return instance

    def test_restored_unknown_nfs_blocks_actual_other_instance_with_healthy_mount(self):
        from nova.privsep import fs
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        ci = self.missing_nfs_mount_peer()
        mounted = fs.mount

        def lost_reply(*args):
            mounted(*args)
            raise TimeoutError('synthetic mount response loss')
        self.stub_out('nova.privsep.fs.mount', lost_reply)
        self.assertRaises(TimeoutError, self.producer.start,
                          self.context, self.instance)
        references = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')
        restored = mount._HostMountStateManager()
        restored.restore_lifecycle(references['current'], references['pending'],
                                   'compute1')
        restored.host_up(mock.Mock(list_guests=lambda **kwargs: []))
        self.stub_out('nova.virt.libvirt.volume.mount.get_manager', lambda: restored)
        self.assertIsNotNone(mount.read_mount(os.path.dirname(ci['data']['device_path'])))
        second = self.second_ordinary_instance()
        second_ci = copy.deepcopy(ci)
        second_ci['serial'] = uuids.second_volume
        second_ci['data']['name'] = 'volume-' + uuids.second_volume
        second_ci['data']['device_path'] = os.path.join(
            os.path.dirname(ci['data']['device_path']), second_ci['data']['name'])
        with open(second_ci['data']['device_path'], 'wb') as stream:
            stream.write(b'second ordinary volume')
        db.block_device_mapping_create(self.context, dict(uuid=uuids.second_bdm,
            instance_uuid=second.uuid, volume_id=uuids.second_volume,
            attachment_id=uuids.second_attachment, device_name='/dev/vdb',
            device_type='disk', disk_bus='virtio', source_type='volume',
            destination_type='volume', delete_on_termination=False,
            boot_index=-1, connection_info=jsonutils.dumps(second_ci)), legacy=False)
        attachment = copy.deepcopy(second_ci)
        attachment['data'].pop('device_path')
        self.stub_out('nova.volume.cinder.API.attachment_get', lambda *args:
            dict(id=uuids.second_attachment, volume_id=uuids.second_volume,
                instance=second.uuid, status='attached', connection_info=attachment))
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, second)
        self.assertEqual(['mount'], self.effects)
        self.assertEqual(1, len(restored.pending_resources()))
        self.assertEqual([], self.domains)

    def test_cold_cache_preserves_shareable_override_and_backend_io(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        ci, peer = self.ordinary_fc_peer()
        ci['multiattach'] = True
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.save()
        self.stub_out('nova.volume.cinder.API.get', lambda *args:
            dict(id=uuids.volume, multiattach=True))
        self.driver._disk_cachemode = None
        self.driver.disk_cachemodes = {'file': 'writeback', 'block': 'writeback'}
        self.stub_out('nova.privsep.utils.supports_direct_io',
                      lambda *args: self.fail('unowned cache probe'))
        self.producer.start(self.context, self.instance)
        disks = etree.fromstring(self.domains[-1].xml.encode()).findall('./devices/disk')
        root = next(d for d in disks if d.find('target').get('dev') == 'vda')
        volume = next(d for d in disks if d.find('target').get('dev') == 'vdb')
        self.assertEqual('writeback', root.find('driver').get('cache'))
        self.assertEqual('none', volume.find('driver').get('cache'))
        self.assertEqual('native', volume.find('driver').get('io'))
        self.assertIsNotNone(volume.find('shareable'))
        self.assertEqual([], self.record()['action_receipts']['start']['cache']['slots'])
        self.assertIsNone(self.driver._disk_cachemode)

    def test_cold_cache_explicit_network_mode_needs_no_local_probe(self):
        self.ordinary_rbd_image_peer()
        self.driver._disk_cachemode = None
        self.driver.disk_cachemodes = {'network': 'directsync'}
        self.stub_out('nova.privsep.utils.supports_direct_io',
                      lambda *args: self.fail('unowned cache probe'))
        self.producer.start(self.context, self.instance)
        disk = etree.fromstring(self.domains[-1].xml.encode()).find('./devices/disk')
        self.assertEqual('directsync', disk.find('driver').get('cache'))
        self.assertEqual([], self.record()['action_receipts']['start']['cache']['slots'])
        self.assertIsNone(self.driver._disk_cachemode)

    def native_scalar_defaults_peer(self):
        def define(xml):
            root = etree.fromstring(xml.encode())
            for name in ('memory', 'currentMemory'):
                node = root.find(name)
                if node is not None:
                    self.assertEqual(0, int(node.text) % 1024)
                    node.text = str(int(node.text) // 1024)
                    node.set('unit', 'MiB')
            vcpu = root.find('vcpu')
            vcpu.set('placement', 'static')
            vcpu.set('current', vcpu.text)
            return self.define(etree.tostring(root, encoding='unicode'))
        self.driver._host.get_connection().defineXML = define
        return define

    def test_native_xml_equivalent_memory_units_and_vcpu_defaults(self):
        self.native_scalar_defaults_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        self.assertEqual(['define', 'launch'], self.effects)
        self.assertEqual('succeeded', self.record()['status'])

    def test_native_xml_memory_quantity_drift_cannot_normalize(self):
        define = self.native_scalar_defaults_peer()

        def changed(xml):
            domain = define(xml)
            root = etree.fromstring(domain.xml.encode())
            root.find('memory').text = '513'
            domain.xml = etree.tostring(root, encoding='unicode')
            return domain
        self.driver._host.get_connection().defineXML = changed
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual(['define'], self.effects)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_define']['state'])

    def test_native_xml_live_id_must_match_independent_domain_id(self):
        def define(xml):
            domain = self.define(xml)
            description = domain.XMLDesc
            domain.ID = lambda: domain.run_id if domain.run_id is not None else -1

            def observed(flags=0):
                root = etree.fromstring(description(flags).encode())
                if domain.isActive() and flags == 0:
                    root.set('id', '999')
                return etree.tostring(root, encoding='unicode')
            domain.XMLDesc = observed
            return domain
        self.driver._host.get_connection().defineXML = define
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_launch']['state'])
        self.assertEqual(['define', 'launch'], self.effects)

    def test_inactive_xml_cannot_claim_a_live_domain_id(self):
        def define(xml):
            root = etree.fromstring(xml.encode())
            root.set('id', '111')
            return self.define(etree.tostring(root, encoding='unicode'))
        self.driver._host.get_connection().defineXML = define
        self.assertRaises(exception.DeviceMutationConflict,
                          self.producer.start, self.context, self.instance)
        self.assertEqual('UNKNOWN', self.record()['phases']['ordinary_define']['state'])
        self.assertEqual(['define'], self.effects)

    def ordinary_ceph_share_peer(self):
        from nova.virt.libvirt import share_mount
        from nova.virt.libvirt.volume import mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import ceph_witness, ceph_source
        from oslo_utils.fixture import uuidsentinel as uuids
        mapping = objects.ShareMapping(self.context, uuid=uuids.mapping,
            instance_uuid=self.instance.uuid, share_id=uuids.share, status='inactive',
            tag='ordinary-data', export_location='192.0.2.1:/export', share_proto='CEPHFS')
        mapping.create()
        base = share_mount.prepare(self.driver, self.instance, mapping, 'mount')
        witness = ceph_witness()
        witness['witness']['mount']['mountpoint'] = base['mountpoint']
        singleton = mount._HostMountStateManager()
        singleton.bind_reservations(self.context, self.instance.host)
        singleton.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__', singleton)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount',
                      lambda path: share_mount.expected_mount(base))
        self.stub_out('nova.privsep.ceph_mount_observation.epoch', lambda: dict(boot_id=witness['witness']['boot_id'], namespace=copy.deepcopy(witness['witness']['namespace'])))
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path: copy.deepcopy(witness))
        self.stub_out('nova.virt.libvirt.ceph_resolver.resolve', lambda export: ceph_source())
        return mapping, singleton, base, witness

    def test_ordinary_ceph_retained_start_hard_uses_v2_without_credentials(self):
        from nova.compute import device_mutation_contract as common
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        mapping, singleton, base, witness = self.ordinary_ceph_share_peer()
        with mock.patch.object(objects.ShareMapping, 'enhance_with_ceph_credentials',
                               side_effect=AssertionError('unused Manila read')):
            self.install_conductor_without_compute_sql()
            self.producer.start(self.context, self.instance)
            self.assertEqual(2, self.record()['action_receipts']['start']['shares'][0]['version'])
            self.assertEqual(['define', 'launch'], self.effects)
            current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
            self.effects.clear()
            self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        output = common.output(self.record(), 'mount:' + uuids.mapping)
        self.assertEqual(witness, output['ceph_mount'])
        self.assertEqual([], singleton.pending_resources())
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        restored = mount._HostMountStateManager()
        restored.restore_lifecycle(refs['current'], refs['pending'], 'compute1')
        self.assertEqual(witness, restored.owned_mounts[base['mountpoint']].ceph_mount)

    def test_ordinary_ceph_changed_known_generation_refuses_before_hard_stop(self):
        mapping, singleton, base, witness = self.ordinary_ceph_share_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        witness['witness']['directory']['mount_unique_id'] += 1
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot,
                          self.context, current, 'HARD')
        self.assertEqual([], self.effects)

    def test_ordinary_ceph_later_chmod_chown_preserves_resource_and_current_witness(self):
        mapping, singleton, base, witness = self.ordinary_ceph_share_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        witness['witness']['directory'].update(mode=0o42770, uid=1234, gid=5678)
        self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual(witness, singleton.state.mountpoints[base['mountpoint']].ceph_mount)

    def ordinary_stop_source_peer(self):
        self.domains[-1].autostart = lambda: 0
        root = etree.fromstring(self.domains[-1].xml.encode())
        etree.SubElement(root.find('./devices/disk'), 'address', type='pci',
                         domain='0x0000', bus='0x00', slot='0x04', function='0x0')
        self.domains[-1].xml = etree.tostring(root, encoding='unicode')

    def test_stop_owner_rpc_allowance_still_rejects_native_subworker_ovo(self):
        wire, owned = self.install_conductor_without_compute_sql(allow_stop_owner=True)
        current = self.start_ordinary()
        self.ordinary_stop_source_peer()
        calls = []
        def destroy():
            scope = owned[-1]._startup_invocation
            calls.append(scope._workers)
            scope.session.action('check')
            raise AssertionError('native worker OVO was allowed')
        self.domains[-1].destroy = destroy
        self.assertRaises(AssertionError, self.producer.stop,
                          self.context, current, clean_shutdown=False)
        self.assertEqual([2], calls)
        self.assertEqual('UNKNOWN', self.record()['phases']['stop_domain']['state'])

    def test_actual_stop_uses_retained_v2_without_unused_manila_credentials(self):
        from nova.privsep import ceph_mount
        mapping, singleton, base, witness = self.ordinary_ceph_share_peer()
        self.install_conductor_without_compute_sql(allow_stop_owner=True)
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.ordinary_stop_source_peer()
        self.effects.clear()
        physical = [copy.deepcopy(witness)]
        self.stub_out('nova.privsep.ceph_mount_observation.capture',
            lambda path: copy.deepcopy(physical[0]) if physical else None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount',
            lambda path: dict(fstype='ceph', export=base['export'], mountpoint=path) if physical else None)
        def remove(intent):
            physical.clear()
            return dict(outcome='unmounted')
        with mock.patch.object(ceph_mount, 'umount_owned', side_effect=remove) as call, \
                mock.patch.object(objects.ShareMapping, 'enhance_with_ceph_credentials',
                    side_effect=AssertionError('unused Manila read')):
            self.producer.stop(self.context, current, clean_shutdown=False)
        call.assert_called_once()
        self.assertEqual(2, self.record()['action_receipts']['stop']['shares'][0]['version'])
        self.assertEqual(['destroy'], self.effects)
        self.assertEqual([], singleton.pending_resources())

    def test_actual_stop_after_changed_boot_releases_restored_logical_share_without_mount(self):
        from nova.compute import lun_startup
        from nova.privsep import ceph_mount
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        mapping, singleton, base, witness = self.ordinary_ceph_share_peer()
        self.install_conductor_without_compute_sql(allow_stop_owner=True)
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.ordinary_stop_source_peer()
        self.effects.clear()
        self.stub_out('nova.privsep.ceph_mount_observation.epoch', lambda:
            dict(boot_id=uuids.new_boot, namespace=witness['witness']['namespace']))
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path: None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path: None)
        fresh = mount._HostMountStateManager()
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__', fresh)
        lun_startup.restore_mounts(self.context, 'compute1', fresh, mock.Mock(list_guests=lambda **kw: []))
        self.assertIsNone(fresh.owned_mounts[base['mountpoint']].ceph_mount)
        with mock.patch.object(ceph_mount, 'umount_owned', side_effect=AssertionError('no native removal')), \
                mock.patch('nova.share.ceph_access.read', side_effect=AssertionError('unused access')), \
                mock.patch('nova.virt.libvirt.ceph_resolver.resolve', side_effect=AssertionError('unused DNS')):
            self.producer.stop(self.context, current, clean_shutdown=False)
        record = self.record()
        self.assertEqual('prior_boot_absent', record['action_receipts']['stop']['shares'][0]['ceph']['mode'])
        self.assertEqual('CONFIRMED', record['phases']['mount:' + mapping.uuid]['state'])
        self.assertEqual([], fresh.pending_resources())
        self.assertNotIn(base['mountpoint'], fresh.owned_mounts)
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertEqual([], refs['current'])
        self.assertEqual(['destroy'], self.effects)

    def ordinary_ceph_rebooted_peer(self):
        import base64
        import struct
        from nova.compute import lun_startup
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        from nova.virt.libvirt.volume import mount
        from oslo_utils.fixture import uuidsentinel as uuids
        self.flags(ceph_mount_point_base='/nova', ceph_mount_options=[], group='libvirt')
        mapping, old, base, witness = self.ordinary_ceph_share_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        template = CephNeededResultTest().ready()
        recipe = template['ceph']['directory']
        recipe['existing'] = copy.deepcopy(template['ceph']['directory_ready']['nodes'])
        recipe['missing'] = []
        for value in (recipe['context'], template['ceph']['native']['kernel'], template['ceph']['parent']):
            value['boot_id'] = uuids.new_boot
        self.stub_out('nova.privsep.ceph_mount_observation.epoch', lambda:
            dict(boot_id=uuids.new_boot, namespace=recipe['context']['namespace']))
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path: None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path: None)
        self.stub_out('nova.privsep.ceph_mount.candidate', lambda configured: copy.deepcopy(template['ceph']['native']))
        self.stub_out('nova.virt.libvirt.ceph_directory.capture', lambda *args: copy.deepcopy(recipe))
        self.stub_out('nova.virt.libvirt.ceph_directory.parent', lambda *args: copy.deepcopy(template['ceph']['parent']))
        key = base64.b64encode(struct.pack('<HIIH', 1, 0, 0, 16) + b'x' * 16).decode()
        self.stub_out('nova.share.ceph_access.read', lambda *args, **kw: (template['ceph']['access'], key))
        fresh = mount._HostMountStateManager()
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__', fresh)
        lun_startup.restore_mounts(self.context, 'compute1', fresh, mock.Mock(list_guests=lambda **kw: []))
        return current, mapping, fresh, base

    def test_actual_hard_after_changed_boot_remounts_from_current_db_reference(self):
        from nova.privsep import ceph_mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        current, mapping, fresh, base = self.ordinary_ceph_rebooted_peer()
        physical = []
        def native(intent, *args):
            physical.append(CephNeededResultTest.mounted(self, intent))
            return copy.deepcopy(physical[-1])
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path:
            copy.deepcopy(physical[-1]) if physical else None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path:
            dict(fstype='ceph', export=base['export'], mountpoint=path) if physical else None)
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=native) as call:
            self.producer.reboot(self.context, current, 'HARD')
        call.assert_called_once()
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual([physical[-1]], list(fresh.owned_mounts[base['mountpoint']].ceph_bindings.values()))
        self.assertEqual([], fresh.pending_resources())

    def test_prior_boot_remount_committed_lost_ack_restores_new_binding_and_pending(self):
        from nova.compute import lun_local_power, lun_startup
        from nova.privsep import ceph_mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        current, mapping, fresh, base = self.ordinary_ceph_rebooted_peer()
        physical = []
        def native(intent, *args):
            physical.append(CephNeededResultTest.mounted(self, intent))
            return copy.deepcopy(physical[-1])
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path:
            copy.deepcopy(physical[-1]) if physical else None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path:
            dict(fstype='ceph', export=base['export'], mountpoint=path) if physical else None)
        original = lun_local_power.LocalPowerSession.action
        phase = 'mount:' + mapping.uuid
        def lost(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'] == phase:
                raise TimeoutError('confirmed remount acknowledgement lost')
            return result
        old = copy.deepcopy(fresh.owned_mounts[base['mountpoint']].ceph_bindings)
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=native) as call, \
                mock.patch.object(lun_local_power.LocalPowerSession, 'action', lost):
            self.assertRaises(TimeoutError, self.producer.reboot, self.context, current, 'HARD')
        call.assert_called_once()
        self.assertEqual('CONFIRMED', self.record()['phases'][phase]['state'])
        self.assertEqual(old, fresh.owned_mounts[base['mountpoint']].ceph_bindings)
        pending = copy.deepcopy(fresh.pending_mounts)
        fresh.host_down()
        lun_startup.restore_mounts(self.context, 'compute1', fresh, mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual(pending, fresh.pending_mounts)
        self.assertEqual([physical[-1]], list(fresh.owned_mounts[base['mountpoint']].ceph_bindings.values()))
        self.assertRaises(exception.DeviceMutationConflict, fresh.state._require_settled, base['mountpoint'])
        self.assertEqual(['destroy'], self.effects)

    def test_actual_hard_refuses_witnessless_user_before_stop_after_changed_boot(self):
        current, mapping, fresh, base = self.ordinary_ceph_rebooted_peer()
        fresh.owned_mounts[base['mountpoint']].ceph_bindings.clear()
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot,
                          self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertNotIn('ordinary_stop', self.record()['phases'])

    def ordinary_ceph_needed_peer(self, mount_base='/nova'):
        import base64
        import struct
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededContractTest
        self.flags(ceph_mount_point_base=mount_base, ceph_mount_options=[], group='libvirt')
        mapping, singleton, base, unused = self.ordinary_ceph_share_peer()
        template = CephNeededContractTest.plan(self)
        if mount_base != '/nova':
            from nova.compute import ceph_directory_contract
            recipe = template['ceph']['directory']
            recipe.update(base=mount_base, path=base['mountpoint'])
            recipe['missing'] = ceph_directory_contract.paths(base['mountpoint'])[len(recipe['existing']):]
        key = base64.b64encode(struct.pack('<HIIH', 1, 0, 0, 16) + b'x' * 16).decode()
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path: None)
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path: None)
        self.stub_out('nova.privsep.ceph_mount.candidate', lambda configured: copy.deepcopy(template['ceph']['native']))
        self.stub_out('nova.virt.libvirt.ceph_directory.capture', lambda base, export: copy.deepcopy(template['ceph']['directory']))
        self.stub_out('nova.virt.libvirt.ceph_directory.parent', lambda recipe: copy.deepcopy(template['ceph']['parent']))
        self.stub_out('nova.share.ceph_access.read', lambda context, mapping, expected=None:
            (copy.deepcopy(template['ceph']['access']), key))
        return mapping, singleton, base, template['ceph']['directory']

    def test_needed_ceph_prepare_lost_reply_reserves_before_hard_stop(self):
        from nova.compute import lun_local_power
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        mapping, singleton, base, recipe = self.ordinary_ceph_needed_peer()
        original = lun_local_power.LocalPowerSession.action
        def lost(session, name, *args):
            result = original(session, name, *args)
            if name == 'prepare_start':
                raise TimeoutError('prepared reply lost')
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', lost):
            self.assertRaises(TimeoutError, self.producer.reboot, self.context, current, 'HARD')
        record = self.record()
        plan = record['action_receipts']['start']['shares'][0]
        self.assertEqual('needed', plan['ceph']['mode'])
        self.assertIsNone(plan['ceph']['directory_ready'])
        self.assertEqual({}, record['phases'])
        self.assertEqual([], self.effects)
        reserved = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual(['directory', 'mount'], [value['kind'] for value in reserved['reservations']])
        self.assertTrue(all(value['state'] == 'NOT_SENT' for value in reserved['reservations']))

    def test_needed_ceph_parent_drift_refuses_before_hard_stop(self):
        from nova.virt.libvirt import ceph_directory
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        mapping, singleton, base, recipe = self.ordinary_ceph_needed_peer()
        original, calls = ceph_directory.parent, []
        def changed(recipe):
            value = original(recipe)
            calls.append(1)
            if len(calls) > 1:
                value['mount']['propagation'] = ['shared:27']
            return value
        with mock.patch.object(ceph_directory, 'parent', changed), \
                mock.patch.object(ceph_directory, 'create', side_effect=exception.DeviceMutationConflict()):
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], self.effects)
        self.assertNotIn('ordinary_stop', self.record()['phases'])

    def test_needed_ceph_publication_checks_host_exclusion_before_hard_stop(self):
        from nova.db.main import share_reservations
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        self.ordinary_ceph_needed_peer()
        with mock.patch.object(share_reservations, 'check', side_effect=exception.DeviceMutationConflict()) as check:
            error = self.assertRaises(Exception, self.producer.reboot,
                                     self.context, current, 'HARD')
        check.assert_called_once()
        self.assertIsInstance(error, exception.DeviceMutationConflict)
        self.assertNotIn('start', self.record()['action_receipts'])
        self.assertEqual([], self.effects)

    def test_needed_ceph_directory_unknown_keeps_exact_child_and_prevents_mount(self):
        from nova.virt.libvirt import ceph_directory
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        mapping, singleton, base, recipe = self.ordinary_ceph_needed_peer()
        with mock.patch.object(ceph_directory, 'create', side_effect=TimeoutError('directory result lost')) as create:
            error = self.assertRaises(Exception, self.producer.reboot, self.context, current, 'HARD')
        create.assert_called_once()
        self.assertIsInstance(error, TimeoutError)
        phase = 'share_directory:' + mapping.uuid + ':0'
        record = self.record()
        self.assertEqual('UNKNOWN', record['phases'][phase]['state'])
        self.assertNotIn('mount:' + mapping.uuid, record['phases'])
        self.assertEqual(['destroy'], self.effects)
        reserved = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        child = next(item for item in reserved['reservations'] if item['phase'] == phase)
        self.assertEqual(record['phases'][phase]['grant'], child['grant'])
        self.assertEqual(recipe['missing'][0], child['path'])

    def test_needed_ceph_directory_confirmed_ack_releases_only_created_component(self):
        from nova.compute import device_mutation_contract as common
        from nova.compute import lun_local_power
        from nova.virt.libvirt import ceph_directory
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        mapping, singleton, base, recipe = self.ordinary_ceph_needed_peer()
        observed = copy.deepcopy(recipe)
        output = dict(recipe_sha256=common.digest(recipe), index=0, context=recipe['context'],
            node=dict(path=recipe['missing'][0], identity=dict(recipe['existing'][-1]['identity'], ino=90)))
        def created(intent, check_native):
            check_native()
            observed['existing'].append(copy.deepcopy(output['node']))
            observed['missing'] = []
            return copy.deepcopy(output)
        original = lun_local_power.LocalPowerSession.action
        def stop_before_mount(session, name, *args):
            if name == 'dispatch' and args[0] == 'mount:' + mapping.uuid:
                raise TimeoutError('test boundary before mount dispatch')
            return original(session, name, *args)
        with mock.patch.object(ceph_directory, 'capture', side_effect=lambda *args: copy.deepcopy(observed)), \
                mock.patch.object(ceph_directory, 'create', side_effect=created), \
                mock.patch.object(lun_local_power.LocalPowerSession, 'action', stop_before_mount):
            error = self.assertRaises(Exception, self.producer.reboot, self.context, current, 'HARD')
        self.assertEqual([], singleton.directory_pending)
        self.assertIsInstance(error, TimeoutError)
        record = self.record()
        phase = 'share_directory:' + mapping.uuid + ':0'
        self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
        self.assertEqual(output, common.output(record, phase))
        reserved = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual(['mount'], [value['kind'] for value in reserved['reservations']])
        self.assertEqual(output['node'], reserved['reservations'][0]['anchor'])

    def ordinary_ceph_created_directory_peer(self, replaced=False, initial_start=True):
        from nova.compute import device_mutation_contract as common
        self.install_conductor_without_compute_sql()
        if initial_start:
            self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        mapping, singleton, base, recipe = self.ordinary_ceph_needed_peer()
        observed = copy.deepcopy(recipe)
        output = dict(recipe_sha256=common.digest(recipe), index=0, context=recipe['context'],
            node=dict(path=recipe['missing'][0], identity=dict(recipe['existing'][-1]['identity'], ino=90)))
        def created(intent, check_native):
            check_native()
            observed['existing'].append(copy.deepcopy(output['node']))
            observed['missing'] = []
            if replaced:
                observed['existing'][-1]['identity']['ino'] += 1
            return copy.deepcopy(output)
        self.stub_out('nova.virt.libvirt.ceph_directory.capture', lambda *args: copy.deepcopy(observed))
        self.stub_out('nova.virt.libvirt.ceph_directory.create', created)
        return current, mapping, singleton, output

    def ordinary_resume_retained_ceph_peer(self):
        self.flags(resume_guests_state_on_host_boot=True)
        mapping, singleton, base, witness = self.ordinary_ceph_share_peer()
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        return current, mapping, singleton, witness

    def test_actual_topology_none_resume_retains_ceph_without_credentials_or_power(self):
        from nova.compute import lun_startup
        current, mapping, singleton, witness = self.ordinary_resume_retained_ceph_peer()
        original, finished = lun_startup.Session.finish, []
        def finish(session, *args):
            result = original(session, *args)
            finished.append(copy.deepcopy(session.record))
            return result
        with mock.patch.object(objects.ShareMapping, 'enhance_with_ceph_credentials',
                side_effect=AssertionError('unused Manila read')), \
                mock.patch.object(lun_startup.Session, 'finish', finish):
            self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
        self.assertEqual([], self.effects)
        self.assertEqual(1, len(finished))
        record = finished[0]
        self.assertIsNone(record['request']['topology'])
        self.assertEqual('retained', record['action_receipts']['share_plan'][0]['ceph']['mode'])
        self.assertEqual('CONFIRMED', record['phases']['mount:' + mapping.uuid]['state'])
        self.assertEqual('CONFIRMED', record['phases']['resume']['state'])
        self.assertEqual([], singleton.pending_resources())

    def ordinary_resume_legacy_route_unknown(self, state):
        from nova.compute import lun_startup
        current, mapping, singleton, witness = self.ordinary_resume_retained_ceph_peer()
        original, entered = lun_startup.Session.native, []
        def native(session, phase, *args, **kwargs):
            if phase == 'resume':
                entered.append(session)
                if state == 'absent':
                    self.driver._host.get_guest = mock.Mock(side_effect=
                        exception.InstanceNotFound(instance_id=current.uuid))
                else:
                    self.domains[-1].raw, self.domains[-1].run_id = 5, None
            return original(session, phase, *args, **kwargs)
        def observe_mdevs(instance):
            # This is the first read in the real decorated _hard_reboot body,
            # not a replacement for that body or a repair-success assertion.
            scope = lun_startup.invocation(instance, 'resume')
            self.assertIs(scope.session, entered[0])
            self.assertEqual('CONFIRMED', scope.session.record['phases']['mount:' + mapping.uuid]['state'])
            self.assertEqual('DISPATCHED', scope.session.record['phases']['resume']['state'])
            raise TimeoutError('legacy startup observation result lost')
        with mock.patch.object(lun_startup.Session, 'native', native), \
                mock.patch.object(self.driver, '_get_all_assigned_mediated_devices',
                                  side_effect=observe_mdevs) as call:
            self.assertRaises(TimeoutError, lun_startup.resume, self.compute,
                              self.context, current, [])
            self.assertEqual('UNKNOWN', entered[0].record['phases']['resume']['state'])
            self.assertRaises(exception.DeviceMutationConflict, lun_startup.resume,
                              self.compute, self.context, current, [])
        call.assert_called_once()
        self.assertEqual(1, len(entered))
        self.assertEqual([], self.effects)
        self.assertEqual([], singleton.pending_resources())

    def test_actual_stopped_ordinary_resume_routes_to_legacy_body_once_under_grant(self):
        self.ordinary_resume_legacy_route_unknown('stopped')

    def test_actual_absent_ordinary_resume_routes_to_legacy_body_once_under_grant(self):
        self.ordinary_resume_legacy_route_unknown('absent')

    def test_actual_topology_none_resume_prepares_needed_ceph_before_running_guest_noop(self):
        from nova.compute import lun_startup
        from nova.privsep import ceph_mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        self.flags(resume_guests_state_on_host_boot=True)
        current, mapping, singleton, directory_output = self.ordinary_ceph_created_directory_peer()
        physical, finished = [], []
        def native(intent, *args):
            physical.append(CephNeededResultTest.mounted(self, intent))
            return copy.deepcopy(physical[-1])
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path:
            copy.deepcopy(physical[-1]) if physical else None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path:
            dict(fstype='ceph', export='192.0.2.1:/export', mountpoint=path) if physical else None)
        original = lun_startup.Session.finish
        def finish(session, *args):
            result = original(session, *args)
            finished.append(copy.deepcopy(session.record))
            return result
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=native) as call, \
                mock.patch.object(lun_startup.Session, 'finish', finish):
            self.assertTrue(lun_startup.resume(self.compute, self.context, current, []))
        call.assert_called_once()
        self.assertEqual([], self.effects)
        self.assertEqual(1, len(finished))
        self.assertIsNone(finished[0]['request']['topology'])
        self.assertEqual('needed', finished[0]['action_receipts']['share_plan'][0]['ceph']['mode'])
        self.assertEqual('CONFIRMED', finished[0]['phases']['resume']['state'])
        self.assertEqual([], singleton.pending_resources())

    def test_needed_ceph_actual_hard_mounts_once_with_private_current_key(self):
        from nova.compute import device_mutation_contract as common
        from nova.privsep import ceph_mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        current, mapping, singleton, directory_output = self.ordinary_ceph_created_directory_peer()
        mounted, calls = [], []
        def native(intent, operation_id, grant_id, key):
            self.assertTrue(key)
            self.assertNotIn(key, repr(intent))
            self.assertNotIn(key, repr(mapping.obj_to_primitive()))
            value = CephNeededResultTest.mounted(self, intent)
            mounted.append(copy.deepcopy(value))
            calls.append((intent, operation_id, grant_id))
            return value
        self.stub_out('nova.privsep.ceph_mount_observation.capture',
            lambda path: copy.deepcopy(mounted[-1]) if mounted else None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount',
            lambda path: dict(fstype='ceph', export='192.0.2.1:/export', mountpoint=path) if mounted else None)
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=native):
            self.producer.reboot(self.context, current, 'HARD')
        self.assertEqual(['destroy', 'define', 'launch'], self.effects)
        self.assertEqual(1, len(calls))
        record = self.record()
        self.assertEqual(mounted[-1], common.output(record, 'mount:' + mapping.uuid)['ceph_mount'])
        self.assertEqual([], singleton.pending_resources())
        self.assertEqual([], singleton.directory_pending)
        self.assertEqual([], objects.InstanceDeviceMutation.startup_mount_reservations(
            self.context, 'compute1', None)['reservations'])

    def test_needed_ceph_actual_start_mounts_and_finishes_without_topology(self):
        from nova.privsep import ceph_mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        current, mapping, singleton, directory_output = self.ordinary_ceph_created_directory_peer(initial_start=False)
        mounted = []
        def native(intent, operation_id, grant_id, key):
            value = CephNeededResultTest.mounted(self, intent)
            mounted.append(copy.deepcopy(value))
            return value
        self.stub_out('nova.privsep.ceph_mount_observation.capture',
            lambda path: copy.deepcopy(mounted[-1]) if mounted else None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount',
            lambda path: dict(fstype='ceph', export='192.0.2.1:/export', mountpoint=path) if mounted else None)
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=native) as send:
            self.producer.start(self.context, current)
        self.assertEqual(['define', 'launch'], self.effects)
        send.assert_called_once()
        self.assertIsNone(self.record()['action_receipts']['local_power']['topology'])
        self.assertEqual([], singleton.pending_resources())

    def test_needed_ceph_mount_unknown_retains_exact_grant_without_replay(self):
        from nova.privsep import ceph_mount
        current, mapping, singleton, directory_output = self.ordinary_ceph_created_directory_peer()
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=TimeoutError('PRIVATE-KEY-CANARY')) as send:
            error = self.assertRaises(exception.DeviceMutationConflict,
                self.producer.reboot, self.context, current, 'HARD')
            self.assertNotIn('PRIVATE-KEY-CANARY', str(error))
            record = self.record()
            phase = 'mount:' + mapping.uuid
            self.assertEqual('UNKNOWN', record['phases'][phase]['state'])
            self.assertEqual(['destroy'], self.effects)
            self.assertEqual(record['phases'][phase]['grant'],
                singleton.pending_mounts[record['phases'][phase]['intent']['arguments']['mountpoint']][0]['grant'])
            reserved = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
            self.assertEqual(['UNKNOWN'], [value['state'] for value in reserved['reservations']])
            self.assertRaises(exception.DeviceMutationConflict,
                self.producer.reboot, self.context, current, 'HARD')
        send.assert_called_once()

    def test_needed_ceph_mount_committed_lost_confirm_preserves_local_quarantine(self):
        from nova.compute import lun_local_power, lun_startup
        from nova.privsep import ceph_mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        current, mapping, singleton, directory_output = self.ordinary_ceph_created_directory_peer()
        mounted = []
        def native(intent, operation_id, grant_id, key):
            value = CephNeededResultTest.mounted(self, intent)
            mounted.append(copy.deepcopy(value))
            return value
        self.stub_out('nova.privsep.ceph_mount_observation.capture',
            lambda path: copy.deepcopy(mounted[-1]) if mounted else None)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount',
            lambda path: dict(fstype='ceph', export='192.0.2.1:/export', mountpoint=path) if mounted else None)
        phase = 'mount:' + mapping.uuid
        original = lun_local_power.LocalPowerSession.action
        def lost(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'] == phase:
                raise TimeoutError('mount confirm committed reply lost')
            return result
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=native) as send, \
                mock.patch.object(lun_local_power.LocalPowerSession, 'action', lost):
            self.assertRaises(TimeoutError, self.producer.reboot, self.context, current, 'HARD')
        send.assert_called_once()
        record = self.record()
        self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
        path = record['phases'][phase]['intent']['arguments']['mountpoint']
        pending = copy.deepcopy(singleton.pending_mounts)
        self.assertEqual([record['phases'][phase]['grant']], [item['grant'] for item in pending[path]])
        singleton.host_down()
        lun_startup.restore_mounts(self.context, 'compute1', singleton, mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual(pending, singleton.pending_mounts)
        self.assertRaises(exception.DeviceMutationConflict, singleton.state._require_settled, path)
        self.assertEqual(['destroy'], self.effects)

    def test_needed_ceph_directory_committed_lost_confirm_keeps_local_quarantine(self):
        from nova.compute import lun_local_power
        from nova.compute import lun_startup
        current, mapping, singleton, output = self.ordinary_ceph_created_directory_peer()
        phase = 'share_directory:' + mapping.uuid + ':0'
        original = lun_local_power.LocalPowerSession.action
        def lost(session, name, *args):
            result = original(session, name, *args)
            if name == 'confirm' and args[0]['phase'] == phase:
                raise TimeoutError('committed directory confirm reply lost')
            return result
        with mock.patch.object(lun_local_power.LocalPowerSession, 'action', lost):
            self.assertRaises(TimeoutError, self.producer.reboot, self.context, current, 'HARD')
        record = self.record()
        self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
        self.assertEqual([record['phases'][phase]['grant']], [value['grant'] for value in singleton.directory_pending])
        pending = copy.deepcopy(singleton.directory_pending)
        singleton.host_down()
        lun_startup.restore_mounts(self.context, 'compute1', singleton, mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual(pending, singleton.directory_pending)
        self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                          'compute1', output['node']['path'], record)
        self.assertNotIn('mount:' + mapping.uuid, record['phases'])
        self.assertEqual(['destroy'], self.effects)

    def test_needed_ceph_directory_replacement_after_result_keeps_quarantine(self):
        current, mapping, singleton, output = self.ordinary_ceph_created_directory_peer(replaced=True)
        self.assertRaises(exception.DeviceMutationConflict, self.producer.reboot,
                          self.context, current, 'HARD')
        record = self.record()
        phase = 'share_directory:' + mapping.uuid + ':0'
        self.assertEqual('CONFIRMED', record['phases'][phase]['state'])
        self.assertEqual(1, len(singleton.directory_pending))
        self.assertNotIn('mount:' + mapping.uuid, record['phases'])
        self.assertEqual(['destroy'], self.effects)

    def test_needed_ceph_unknown_ancestor_restores_exclusion_for_other_legacy_target(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup
        from nova.virt.libvirt import ceph_directory
        from nova.virt.libvirt.volume import mount
        self.install_conductor_without_compute_sql()
        self.producer.start(self.context, self.instance)
        current = objects.Instance.get_by_uuid(self.context, self.instance.uuid)
        self.effects.clear()
        mapping, singleton, base, recipe = self.ordinary_ceph_needed_peer('/nova/missing')
        with mock.patch.object(ceph_directory, 'create', side_effect=TimeoutError('ancestor result lost')):
            self.assertRaises(TimeoutError, self.producer.reboot, self.context, current, 'HARD')
        phase = 'share_directory:' + mapping.uuid + ':0'
        self.assertEqual('UNKNOWN', self.record()['phases'][phase]['state'])
        fresh = mount._HostMountStateManager()
        lun_startup.restore_mounts(self.context, 'compute1', fresh, mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual([], fresh.directory_pending)  # New process has no local acknowledgement history.
        values = fresh.reservation_reader.values
        self.assertEqual(['UNKNOWN', 'NOT_SENT', 'NOT_SENT'], [value['state'] for value in values])
        self.assertEqual('/nova/missing', values[0]['path'])
        other = SimpleNamespace(uuid='11111111-1111-4111-8111-111111111111', host='compute1')
        with mock.patch.object(mount, '__manager__', fresh), \
                mock.patch.object(mount.fileutils, 'ensure_tree') as mkdir, \
                mock.patch('nova.privsep.fs.mount') as effect:
            self.assertRaises(exception.DeviceMutationConflict, mount.mount, 'nfs',
                'other:/export', 'volume', '/nova/missing/other-target', other)
        mkdir.assert_not_called()
        effect.assert_not_called()
