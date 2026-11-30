# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

from types import SimpleNamespace
from unittest import mock
import warnings

from ovsdbapp.schema.open_vswitch import impl_idl
from vif_plug_ovs.ovsdb import impl_vsctl

from nova import test
from nova.tests.unit.network.test_mutation_adapters import Scope
from nova.virt.libvirt import network_adapters as subject


class NetworkNativeAdapterTest(test.NoDBTestCase):
    def test_linux_bridge_plugin_uses_fixed_privileged_strict_helpers(self):
        import fixtures
        from os_vif import objects as osv_objects
        from oslo_utils.fixture import uuidsentinel as uuids
        from pyroute2.netlink import exceptions as netlink
        from vif_plug_linux_bridge import linux_bridge
        from nova.privsep import network_mutation as privileged
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        osv_objects.register_all()
        plugin = object.__new__(linux_bridge.LinuxBridgePlugin)
        plugin.config = SimpleNamespace(network_device_mtu=1500,
                                         flat_interface=None)
        vif = osv_objects.vif.VIFBridge(id=uuids.port, plugin='linux_bridge',
            vif_name='tap-test', bridge_name='br-test',
            address='fa:16:3e:00:00:08', has_traffic_filtering=True,
            network=osv_objects.network.Network(bridge='br-test',
                should_provide_bridge=True, bridge_interface=None))
        scope = Scope()
        owned = subject.owned_plugin(plugin, scope)
        peer = mock.MagicMock()
        peer.__enter__.return_value = peer
        peer.link_lookup.side_effect = [[], [7]]
        boundary = privileged.bridge_operation.args[0]
        with mock.patch.object(privileged, 'bridge_operation',
                side_effect=boundary) as remote, mock.patch.object(
                    privileged.impl_pyroute2.iproute, 'IPRoute',
                    return_value=peer), mock.patch.object(
                        privileged.bridge_net.os.path, 'exists',
                            return_value=False), \
                warnings.catch_warnings(record=True) as observed:
            warnings.simplefilter('always', DeprecationWarning)
            owned.plug(vif, osv_objects.instance_info.InstanceInfo(
                uuid=uuids.instance))
            self.assertEqual(1, remote.call_count)
            self.assertEqual(['add', 'set'],
                [c.args[0] for c in peer.link.call_args_list])
            peer.link_lookup.side_effect = netlink.NetlinkError(13)
            self.assertRaises(netlink.NetlinkError, owned.plug, vif,
                osv_objects.instance_info.InstanceInfo(uuid=uuids.instance))
            self.assertEqual(2, peer.link.call_count)
        self.assertEqual(2, len(observed))
        self.assertTrue(all('LinuxBridgePlugin' in str(w.message)
                            for w in observed))
        self.assertTrue(scope.uncertain)

    def test_selected_legacy_midonet_failure_is_not_suppressed(self):
        from oslo_concurrency import processutils
        from nova.virt.libvirt import vif
        driver = object.__new__(vif.LibvirtGenericVIFDriver)
        driver._network_mutation_scope = Scope()
        driver.get_vif_devname = lambda value: 'tap-test'
        with mock.patch('nova.privsep.network_mutation.legacy_tap',
                        side_effect=processutils.ProcessExecutionError()):
            self.assertRaises(processutils.ProcessExecutionError,
                driver.plug_midonet, SimpleNamespace(), dict(id='port'))

    def test_selected_legacy_midonet_success_preserves_tap_arguments(self):
        from nova.virt.libvirt import vif
        driver = object.__new__(vif.LibvirtGenericVIFDriver)
        driver._network_mutation_scope = Scope()
        driver.get_vif_devname = lambda value: 'tap-test'
        with mock.patch('nova.privsep.network_mutation.legacy_tap') as create:
            driver.plug_midonet(SimpleNamespace(), dict(id='port'))
            create.assert_called_once_with('plug_midonet', 'tap-test',
                                           port_id='port')
        self.assertFalse(driver._network_mutation_scope.uncertain)

    def test_actual_ovs_plugin_uses_owned_strict_backend(self):
        from os_vif import objects as osv_objects
        from oslo_utils.fixture import uuidsentinel as uuids
        from vif_plug_ovs import ovs
        osv_objects.register_all()
        plugin = ovs.OvsPlugin(SimpleNamespace(ovs_vsctl_timeout=1,
            ovsdb_connection=None, ovsdb_interface='vsctl',
                per_port_bridge=False))
        vif = osv_objects.vif.VIFOpenVSwitch(id=uuids.port,
            plugin='ovs', vif_name='tap-test', address='fa:16:3e:00:00:08',
            network=osv_objects.network.Network(bridge='br-test'),
            port_profile=osv_objects.vif.VIFPortProfileOpenVSwitch(
                interface_id=uuids.port))
        owned = subject.owned_plugin(plugin, Scope())
        with mock.patch.object(impl_vsctl, '_run_vsctl',
            return_value='') as io:
            owned.plug(vif, osv_objects.instance_info.InstanceInfo(
                uuid=uuids.instance))
            self.assertEqual(1, io.call_count)
            self.assertIn('add-br', io.call_args.args[0])
        self.assertIsNone(plugin.ovsdb._ovsdb)
        with mock.patch.object(impl_vsctl, '_run_vsctl',
                               side_effect=TimeoutError(
                                   'lost ovs reply')) as io:
            self.assertRaises(TimeoutError, owned.plug, vif,
                osv_objects.instance_info.InstanceInfo(uuid=uuids.instance))
            self.assertEqual(1, io.call_count)

    def test_vsctl_default_command_errors_are_strict_and_isolated(self):
        original = impl_vsctl.OvsdbVsctl(SimpleNamespace(timeout=1,
                                                        connection=None))
        owned = subject.owned_backend(original, Scope())
        with mock.patch.object(impl_vsctl, '_run_vsctl',
                               side_effect=TimeoutError(
                                   'lost ovs reply')) as io:
            self.assertRaises(TimeoutError, owned.add_br('br-test').execute)
            self.assertEqual(1, io.call_count)
            self.assertIsNone(original.add_br('br-test').execute())
        self.assertIs(type(original), impl_vsctl.OvsdbVsctl)

    def test_installed_native_post_commit_swallow_is_closed(self):
        original = impl_idl.OvsVsctlTransaction(SimpleNamespace(),
                                               SimpleNamespace(timeout=1))
        original.do_post_commit = mock.Mock(side_effect=TimeoutError(
            'late ack'))
        # The installed superclass logs this uncertainty and returns success.
        self.assertIsNone(original.post_commit(SimpleNamespace()))
        owned = subject.NativeTransaction(SimpleNamespace(),
            SimpleNamespace(timeout=1), Scope())
        owned.do_post_commit = original.do_post_commit
        self.assertRaises(TimeoutError, owned.post_commit, SimpleNamespace())

    def test_native_try_again_never_resubmits(self):
        from ovs.db import idl
        scope = Scope()
        transaction = SimpleNamespace(TRY_AGAIN='again', ERROR='error',
            NOT_LOCKED='not_locked', ABORTED='aborted', UNCHANGED='unchanged',
            SUCCESS='success', commit_block=mock.Mock(return_value='again'),
            abort=mock.Mock())
        connection = SimpleNamespace(timeout=1)
        api = SimpleNamespace(idl=object(), _ovs=mock.Mock())
        owned = subject.NativeTransaction(api, connection, scope)
        owned.commands = [mock.Mock()]
        connection.queue_txn = lambda value: value.results.put(
            value.do_commit())
        with mock.patch.object(idl, 'Transaction', return_value=transaction):
            self.assertRaises(Exception, owned.commit)
        self.assertTrue(scope.uncertain)
        self.assertEqual(1, transaction.commit_block.call_count)
        self.assertEqual(1, owned.commands[0].run_idl.call_count)

    def test_native_commit_return_after_poison_skips_callbacks_and_ack(self):
        from ovs.db import idl
        scope = Scope()

        def committed():
            scope.mark_incomplete()
            return 'success'
        transaction = SimpleNamespace(SUCCESS='success', UNCHANGED='unchanged',
            commit_block=committed, abort=mock.Mock())
        api = SimpleNamespace(idl=mock.Mock(), _ovs=mock.Mock())
        connection = SimpleNamespace(timeout=1)
        owned = subject.NativeTransaction(api, connection, scope)
        command = mock.Mock()
        owned.commands = [command]
        connection.queue_txn = lambda value: value.results.put(
            value.do_commit())
        with mock.patch.object(idl, 'Transaction', return_value=transaction):
            self.assertRaises(Exception, owned.commit)
        command.post_commit.assert_not_called()
        api.idl.run.assert_not_called()

    def test_legacy_tap_process_failures_stop_before_later_mutation(self):
        import os
        from oslo_concurrency import processutils
        import nova.privsep
        from nova.virt.libvirt import vif as vif_driver
        from nova.network import model
        for action, failed in (('plug_midonet', 'create'),
                               ('plug_tap', 'enable'),
                               ('plug_tap', 'mtu'),
                               ('unplug_tap', 'delete')):
            scope = Scope()
            driver = object.__new__(vif_driver.LibvirtGenericVIFDriver)
            driver._network_mutation_scope = scope
            driver.get_vif_devname = lambda value: 'tap-test'
            driver.get_vif_model = lambda **kwargs: 'e1000'
            network = model.Network(id='network', mtu=1500)
            value = dict(id='11111111-1111-4111-8111-111111111111',
                         details={}, network=network)
            calls = []

            def io(*args, **kwargs):
                calls.append(args)
                stage = ('create' if args[:2] == ('ip', 'tuntap') else
                         'mtu' if 'mtu' in args else
                         'delete' if 'delete' in args else 'enable')
                if stage == failed:
                    allowed = kwargs.get('check_exit_code', True)
                    if allowed is True or 2 not in allowed:
                        raise processutils.ProcessExecutionError(exit_code=2)
                return '', ''
            exists = os.path.exists
            with mock.patch.object(nova.privsep.sys_admin_pctxt,
                                   'client_mode', False), mock.patch.object(
                    processutils, 'execute', side_effect=io), mock.patch(
                    'nova.privsep.linux_net.os.path.exists', side_effect=
                    lambda path: action == 'unplug_tap' if path.startswith(
                        '/sys/class/net/') else exists(path)):
                self.assertRaises(Exception, scope.native_call,
                    getattr(driver, action), SimpleNamespace(image_meta=None),
                    value)
            self.assertTrue(scope.uncertain)
            self.assertEqual({'create': 1, 'enable': 2, 'mtu': 3,
                              'delete': 1}[failed], len(calls))
            self.assertFalse(any(call[0] == 'tunctl' for call in calls))

    def test_actual_filtered_linux_bridge_uses_gateway_rules(self):
        import fixtures
        from os_vif import objects as osv_objects
        from oslo_utils.fixture import uuidsentinel as uuids
        from oslo_concurrency import processutils
        from vif_plug_linux_bridge import linux_bridge
        import nova.privsep
        from nova.privsep import network_mutation as privileged
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        osv_objects.register_all()
        plugin = object.__new__(linux_bridge.LinuxBridgePlugin)
        plugin.config = SimpleNamespace(network_device_mtu=1500,
                                         flat_interface=None)
        vif = osv_objects.vif.VIFBridge(id=uuids.port, plugin='linux_bridge',
            vif_name='tap-test', bridge_name='br-test',
            address='fa:16:3e:00:00:08', has_traffic_filtering=False,
            network=osv_objects.network.Network(bridge='br-test',
                should_provide_bridge=True, bridge_interface=None))
        manager = privileged.iptables.IptablesManager()
        with mock.patch.object(privileged.bridge_net,
                               '_IPTABLES_MANAGER', manager):
            owned = subject.owned_plugin(plugin, Scope())
            with mock.patch.object(nova.privsep.sys_admin_pctxt,
                                   'client_mode', False), mock.patch.object(
                    privileged.StrictIP, 'exists', return_value=True), \
                    mock.patch.object(processutils, 'execute',
                                      return_value=('', '')) as io, \
                    warnings.catch_warnings(record=True) as observed:
                warnings.simplefilter('always', DeprecationWarning)
                owned.plug(vif, osv_objects.instance_info.InstanceInfo(
                    uuid=uuids.instance))
        self.assertEqual(1, len(observed))
        self.assertIn('LinuxBridgePlugin', str(observed[0].message))
        payload = io.call_args.kwargs['process_input']
        self.assertIn('-i br-test -j ACCEPT', payload)
        self.assertIn('-o br-test -j ACCEPT', payload)
        self.assertIn('--out-interface br-test -j DROP', payload)
        self.assertEqual(['iptables-save', 'iptables-restore'],
                         [call.args[0] for call in io.call_args_list])

    def test_native_poison_between_callbacks_stops_later_callback_and_ack(
        self):
        scope = Scope()
        api = SimpleNamespace(idl=mock.Mock(), _ovs=mock.Mock())
        owned = subject.NativeTransaction(api, SimpleNamespace(timeout=1),
            scope)
        first, second = mock.Mock(), mock.Mock()
        first.post_commit.side_effect = lambda txn: scope.mark_incomplete()
        owned.commands = [first, second]
        owned.do_post_commit = mock.Mock()
        self.assertRaises(RuntimeError, owned.post_commit, mock.sentinel.txn)
        first.post_commit.assert_called_once_with(mock.sentinel.txn)
        second.post_commit.assert_not_called()
        owned.do_post_commit.assert_not_called()

    def test_legacy_midonet_real_helpers_success_and_unscoped_isolation(self):
        import os
        from oslo_concurrency import processutils
        from nova.network import model
        import nova.privsep
        from nova.privsep import linux_net
        from nova.virt.libvirt import vif as vif_driver
        driver = object.__new__(vif_driver.LibvirtGenericVIFDriver)
        driver._network_mutation_scope = Scope()
        driver.get_vif_devname = lambda value: 'tap-test'
        driver.get_vif_model = lambda **kwargs: 'e1000'
        value = dict(id='11111111-1111-4111-8111-111111111111', details={},
                     network=model.Network(id='network', mtu=1500))
        original = linux_net.create_tap_dev
        exists, present, strict = os.path.exists, [False], [True]
        calls = []

        def io(*args, **kwargs):
            calls.append(args)
            if strict[0]:
                self.assertIs(True, kwargs['check_exit_code'])
                self.assertEqual(1, kwargs['attempts'])
                self.assertFalse(kwargs['delay_on_retry'])
            elif args[:2] == ('ip', 'tuntap'):
                self.assertEqual([0, 2, 254], kwargs['check_exit_code'])
                raise processutils.ProcessExecutionError(exit_code=2)
            return '', ''
        with mock.patch.object(nova.privsep.sys_admin_pctxt,
                               'client_mode', False), mock.patch.object(
                processutils, 'execute', side_effect=io), mock.patch(
                'nova.privsep.linux_net.os.path.exists', side_effect=
                lambda path: present[0] if path.startswith('/sys/class/net/')
                else exists(path)):
            driver.plug_midonet(SimpleNamespace(), value)
            present[0] = True
            driver.unplug_midonet(SimpleNamespace(), value)
            self.assertEqual(['ip', 'ip', 'mm-ctl', 'mm-ctl', 'ip'],
                             [call[0] for call in calls])
            self.assertEqual('--bind-port', calls[2][1])
            self.assertEqual('--unbind-port', calls[3][1])
            present[0] = False
            calls.clear()
            value['details'][model.VIF_DETAILS_TAP_MAC_ADDRESS] = (
                'fa:16:3e:00:00:08')
            driver.plug_tap(SimpleNamespace(image_meta=None), value)
            present[0] = True
            driver.unplug_tap(SimpleNamespace(), value)
            self.assertEqual(5, len(calls))
            self.assertIn('address', calls[1])
            self.assertIn('mtu', calls[3])
            self.assertIn('delete', calls[4])
            value['details'].clear()
            present[0], strict[0] = False, False
            calls.clear()
            unscoped = object.__new__(vif_driver.LibvirtGenericVIFDriver)
            unscoped.get_vif_devname = driver.get_vif_devname
            unscoped.get_vif_model = driver.get_vif_model
            unscoped.plug_tap(SimpleNamespace(image_meta=None), value)
            self.assertEqual(['ip', 'tunctl', 'ip', 'ip'],
                             [call[0] for call in calls])
        self.assertFalse(driver._network_mutation_scope.uncertain)
        self.assertIs(original, linux_net.create_tap_dev)
