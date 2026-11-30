# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

import re
from unittest import mock

import fixtures

from pyroute2.netlink import exceptions as netlink
from vif_plug_ovs import linux_net as ovs_linux_net  # noqa: F401
from os_vif.internal.ip.linux import impl_pyroute2
from oslo_concurrency import processutils

from nova import test
from nova import exception


def saved_filter(payload, short_interfaces=True, explicit_reject=True):
    """Model the selected iptables-save spelling, not restore input echo."""
    if short_interfaces:
        payload = payload.replace('--in-interface ', '-i ')
        payload = payload.replace('--out-interface ', '-o ')
    if explicit_reject:
        payload = re.sub(r'-j REJECT(?=\n|$)',
                         '-j REJECT --reject-with icmp-port-unreachable',
                         payload)
    return payload


class StrictNetworkHelperTest(test.NoDBTestCase):
    def test_installed_pyroute_body_rejects_suppressed_error_and_false_absence(
            self):
        from nova.privsep import network_mutation as subject
        peer = mock.Mock()
        peer.__enter__ = mock.Mock(return_value=peer)
        peer.__exit__ = mock.Mock(return_value=False)
        peer.link_lookup.return_value = [7]
        peer.link.side_effect = netlink.NetlinkError(2)
        owned = subject.StrictIP()
        with mock.patch.object(impl_pyroute2.iproute, 'IPRoute',
            return_value=peer):
            # Actual installed body demonstrates the known swallow first.
            self.assertIsNone(impl_pyroute2.PyRoute2().set(
                'tap-test', mtu=1500, check_exit_code=[0, 2, 254]))
            for method, args in ((owned.set, ('tap-test',)),
                                 (owned.add, ('tap-test', 'bridge')),
                                 (owned.delete, ('tap-test',))):
                self.assertRaises(netlink.NetlinkError, method, *args,
                                  check_exit_code=[0, 2, 254])
            peer.link_lookup.side_effect = netlink.NetlinkError(13)
            self.assertFalse(impl_pyroute2.PyRoute2().exists('tap-test'))
            self.assertRaises(netlink.NetlinkError, owned.exists, 'tap-test')
            self.assertRaises(netlink.NetlinkError, owned.set, 'tap-test',
                mtu=1500)
            peer.link_lookup.side_effect = None
            peer.link_lookup.return_value = []
            self.assertFalse(owned.exists('tap-test'))

    def test_owned_route_helper_forces_one_strict_attempt(self):
        from nova.privsep import network_mutation as subject
        module = subject.helper_module('bridge', privileged=True)
        route = 'inet 192.0.2.1/24 scope global eth0'
        with mock.patch.object(processutils, 'execute', side_effect=[
                ('', ''), (route, ''),
                    TimeoutError('lost ip addr delete')]) as io:
            self.assertRaises(TimeoutError, module._update_bridge_routes,
                              'eth0', 'br-test')
        self.assertEqual(3, io.call_count)
        for call in io.call_args_list:
            self.assertEqual(1, call.kwargs['attempts'])
            self.assertIs(True, call.kwargs['check_exit_code'])

    def test_fixed_veth_nested_helpers_preserve_success_and_stop_on_error(
        self):
        from nova.privsep import network_mutation as subject
        peer = mock.MagicMock()
        peer.__enter__.return_value = peer
        peer.link_lookup.return_value = [7]
        boundary = subject.network_helper.args[0]
        original = ovs_linux_net.create_veth_pair
        with mock.patch.object(impl_pyroute2.iproute, 'IPRoute',
            return_value=peer):
            boundary('ovs', 'create_veth_pair', ('left', 'right', 1500), {})
            self.assertEqual(['del', 'del', 'add'] + ['set', 'get', 'set',
                'set'] * 2,
                             [c.args[0] for c in peer.link.call_args_list])
            self.assertEqual('right',
                peer.link.call_args_list[2].kwargs['peer'])
            peer.link.reset_mock()
            peer.link.side_effect = netlink.NetlinkError(2)
            self.assertRaises(netlink.NetlinkError, boundary, 'ovs',
                'create_veth_pair', ('left', 'right', 1500), {})
            self.assertEqual(1, peer.link.call_count)
            # Installed unscoped body still retains its permissive semantics.
            self.assertIsNone(ovs_linux_net.delete_net_dev.args[0]('left'))
            self.assertEqual(2, peer.link.call_count)
        self.assertIs(original, ovs_linux_net.create_veth_pair)
        self.assertIs(type(ovs_linux_net.ip_lib), impl_pyroute2.PyRoute2)

    def test_filter_owned_single_restore_preserves_shared_rules(
            self):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        manager = subject.iptables.IptablesManager()
        original_rules = list(manager.ipv4['filter'].rules)
        with mock.patch.object(subject.bridge_net, '_IPTABLES_MANAGER',
            manager):
            module = subject.helper_module('bridge', privileged=True)
        with mock.patch.object(processutils, 'execute', return_value=('',
            '')) as io:
            module._ensure_bridge_filtering('br-test', False)
            self.assertEqual(['iptables-save', 'iptables-restore'],
                             [c.args[0] for c in io.call_args_list])
            payload = io.call_args.kwargs['process_input']
            self.assertIn('--in-interface br-test', payload)
            self.assertIn('--out-interface br-test', payload)
            self.assertEqual(1, io.call_args.kwargs['attempts'])
            self.assertEqual(original_rules, manager.ipv4['filter'].rules)
            subject.iptables.iptables_restore.args[0](payload)
            self.assertEqual(5, io.call_args.kwargs['attempts'])
        with mock.patch.object(processutils, 'execute', side_effect=[
                ('', ''), TimeoutError('lost restore reply')]) as io:
            self.assertRaises(TimeoutError, module._ensure_bridge_filtering,
                              'br-next', False)
            self.assertEqual(2, io.call_count)
            self.assertEqual(1, io.call_args.kwargs['attempts'])

    def test_privileged_boundary_rejects_unknown_version_and_wrapper_before_io(
            self):
        from nova.privsep import network_mutation as subject
        boundary = subject.network_helper.args[0]
        with mock.patch.object(subject.metadata, 'version',
            return_value='future'), \
                mock.patch.object(impl_pyroute2.iproute, 'IPRoute') as io:
            self.assertRaises(exception.DeviceMutationUnsupported, boundary,
                'ovs', 'delete_net_dev', ('left',), {})
            io.assert_not_called()
        with mock.patch.object(ovs_linux_net, 'delete_net_dev',
                               ovs_linux_net.delete_net_dev.args[0]), \
                mock.patch.object(impl_pyroute2.iproute, 'IPRoute') as io:
            self.assertRaises(exception.DeviceMutationUnsupported, boundary,
                'ovs', 'delete_net_dev', ('left',), {})
            io.assert_not_called()

    def test_independent_owned_filters_retain_prior_bridge_rules(self):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        manager = subject.iptables.IptablesManager()
        with mock.patch.object(subject.bridge_net, '_IPTABLES_MANAGER',
            manager):
            first = subject.helper_module('bridge', privileged=True)
            second = subject.helper_module('bridge', privileged=True)
        kernel = ['']

        def io(command, *args, **kwargs):
            if command == 'iptables-save':
                return saved_filter(kernel[0]), ''
            kernel[0] = kwargs['process_input']
            return '', ''
        with mock.patch.object(processutils, 'execute', side_effect=io):
            first._ensure_bridge_filtering('br-first', False)
            second._ensure_bridge_filtering('br-second', False)
        for bridge in ('br-first', 'br-second'):
            self.assertIn('--in-interface ' + bridge, kernel[0])
            self.assertIn('--out-interface ' + bridge, kernel[0])

    def test_concurrent_unscoped_helper_keeps_installed_error_policy(self):
        from eventlet import patcher
        from nova.privsep import network_mutation as subject
        native = patcher.original('threading')
        entered, finished = native.Event(), native.Event()
        errors, results = [], []
        strict_peer, unscoped_peer = mock.MagicMock(), mock.MagicMock()
        for peer in (strict_peer, unscoped_peer):
            peer.__enter__.return_value = peer
            peer.link_lookup.return_value = [7]
        unscoped_peer.link.side_effect = netlink.NetlinkError(2)

        def strict_send(*args, **kwargs):
            entered.set()
            if not finished.wait(2):
                raise RuntimeError('unscoped peer did not finish')
            raise netlink.NetlinkError(2)
        strict_peer.link.side_effect = strict_send

        def unscoped():
            try:
                if not entered.wait(2):
                    raise RuntimeError('owned peer did not enter')
                results.append(ovs_linux_net.delete_net_dev.args[0]('other'))
            except BaseException as error:
                errors.append(error)
            finally:
                finished.set()

        def peer():
            return unscoped_peer if native.current_thread(
                ).name == 'unscoped' else strict_peer
        with mock.patch.object(impl_pyroute2.iproute, 'IPRoute',
            side_effect=peer):
            worker = native.Thread(name='unscoped', target=unscoped,
                daemon=True)
            worker.start()
            try:
                self.assertRaises(netlink.NetlinkError,
                    subject.network_helper.args[0],
                    'ovs', 'delete_net_dev', ('owned',), {})
            finally:
                worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual([], errors)
        self.assertEqual([None], results)
        self.assertEqual(1, strict_peer.link.call_count)
        self.assertEqual(1, unscoped_peer.link.call_count)

    def test_filter_unknown_ipv6_state_refuses_before_either_restore(self):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        manager = subject.iptables.IptablesManager(use_ipv6=True)
        with mock.patch.object(subject.bridge_net, '_IPTABLES_MANAGER',
            manager):
            module = subject.helper_module('bridge', privileged=True)
        unexpected = ('# save\n*filter\n[0:0] -A %s-FORWARD '
            '-j ACCEPT\nCOMMIT\n# end\n' % subject.iptables.binary_name)
        calls = []

        def io(command, *args, **kwargs):
            calls.append(command)
            return (unexpected if command == 'ip6tables-save' else ''), ''
        with mock.patch.object(processutils, 'execute', side_effect=io):
            self.assertRaises(exception.DeviceMutationUnsupported,
                              module._ensure_bridge_filtering, 'br-test',
                                  False)
        self.assertEqual(['iptables-save', 'ip6tables-save'], calls)

    def test_filter_binds_namespace_preserves_both_families_and_changes_target(
            self):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        config = dict(binary_name='nova-compute', use_ipv6=True,
                      drop_action='DROP', top_regex=None, bottom_regex=None,
                      forward_interfaces=['all'])
        boundary = subject.bridge_filter.args[0]
        kernel = {'iptables': '', 'ip6tables': ''}
        sends = []

        def io(command, *args, **kwargs):
            family, operation = command.split('-')
            sends.append(command)
            self.assertEqual(1, kwargs['attempts'])
            if operation == 'save':
                return saved_filter(kernel[family]), ''
            kernel[family] = kwargs['process_input']
            return '', ''
        with mock.patch.object(processutils, 'execute', side_effect=io):
            boundary(config, 'br-first', False)
            kernel['iptables'] = kernel['iptables'].replace(
                '*filter', '*filter\n:unrelated - [0:0]\n'
                '[3:7] -A unrelated -j ACCEPT')
            boundary(config, 'br-second', False)
            boundary(dict(config, drop_action='REJECT'), 'br-first', False)
        self.assertEqual(['iptables-save', 'ip6tables-save',
                          'iptables-restore', 'ip6tables-restore'] * 3, sends)
        self.assertIn('[3:7] -A unrelated -j ACCEPT', kernel['iptables'])
        self.assertIn('nova-compute-FORWARD', kernel['iptables'])
        self.assertIn('nova-compute-FORWARD', kernel['ip6tables'])
        self.assertNotIn('--in-interface br-first -j DROP', kernel['iptables'])
        self.assertEqual(1, kernel['iptables'].count(
            '--in-interface br-first -j REJECT'))
        self.assertIn('--in-interface br-second -j DROP', kernel['iptables'])
        self.assertLess(kernel['iptables'].index('--in-interface br-first'),
                        kernel['iptables'].index('--in-interface br-second'))

    def test_filter_rejects_unqualified_configuration_without_io(self):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        config = dict(binary_name='nova-compute', use_ipv6=False,
                      drop_action='DROP', top_regex=None, bottom_regex=None,
                      forward_interfaces=['all'])
        with mock.patch.object(processutils, 'execute') as io:
            for changed in ({'drop_action': 'CUSTOM'}, {'top_regex': 'foo'},
                            {'bottom_regex': 'foo'}, {'binary_name': 'bad x'}):
                self.assertRaises(exception.DeviceMutationUnsupported,
                    subject.bridge_filter.args[0], dict(config, **changed),
                    'br-test', False)
            io.assert_not_called()

    def test_remote_filter_timeout_holds_lock_until_restore_settles(
            self):
        import eventlet
        from eventlet import event
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        manager = subject.iptables.IptablesManager()
        with mock.patch.object(subject.bridge_net, '_IPTABLES_MANAGER',
            manager):
            first = subject.helper_module('bridge')
            second = subject.helper_module('bridge')
        entered, release, started = event.Event(), event.Event(), event.Event()
        kernel, calls, workers = [''], [], []
        boundary = subject.bridge_filter.args[0]

        def io(command, *args, **kwargs):
            calls.append(command)
            if command == 'iptables-save':
                return saved_filter(kernel[0]), ''
            if len(calls) == 2:
                entered.send()
                release.wait()
            kernel[0] = kwargs['process_input']
            return '', ''

        def remote(config, bridge, gateway):
            worker = eventlet.spawn(boundary, config, bridge, gateway)
            workers.append(worker)
            if len(workers) == 1:
                entered.wait()
                raise TimeoutError('caller timeout while remote restore runs')
            started.send()
            return worker.wait()

        with mock.patch.object(processutils, 'execute', side_effect=io), \
                mock.patch.object(subject, 'bridge_filter',
                    side_effect=remote):
            with eventlet.Timeout(3):
                self.assertRaises(TimeoutError, first._ensure_bridge_filtering,
                                  'br-first', False)
                next_call = eventlet.spawn(second._ensure_bridge_filtering,
                                          'br-second', False)
                try:
                    started.wait()
                    eventlet.sleep(0)
                    self.assertFalse(workers[0].dead)
                    self.assertFalse(workers[1].dead)
                    self.assertEqual(['iptables-save', 'iptables-restore'],
                        calls)
                finally:
                    release.send()
                workers[0].wait()
                next_call.wait()
        self.assertEqual(['iptables-save', 'iptables-restore'] * 2, calls)
        self.assertIn('--in-interface br-first', kernel[0])
        self.assertIn('--in-interface br-second', kernel[0])
        self.assertFalse(any('br-first' in str(rule) or
            'br-second' in str(rule)
                             for rule in manager.ipv4['filter'].rules))

    def test_remote_bridge_timeout_holds_lock_without_daemon_manager(
            self):
        import eventlet
        from eventlet import event
        from nova.privsep import network_mutation as subject
        from nova.tests.unit.network.test_mutation_adapters import Scope
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        manager = subject.iptables.IptablesManager()
        with mock.patch.object(subject.bridge_net, '_IPTABLES_MANAGER',
            manager):
            first = subject.helper_module('bridge')
            second = subject.helper_module('bridge')
        entered, release = event.Event(), event.Event()
        calls, workers, kernel = [], [], ['']
        old = subject.network_helper.args[0]
        entry = getattr(subject, 'bridge_operation', None)
        new = entry.args[0] if entry is not None else None
        scope = Scope()

        def add(bridge, *args, **kwargs):
            calls.append(('bridge', bridge))
            if bridge == 'br-first':
                entered.send()
                release.wait()

        def io(command, *args, **kwargs):
            calls.append((command,))
            if command == 'iptables-save':
                return saved_filter(kernel[0]), ''
            kernel[0] = kwargs['process_input']
            return '', ''

        def remote(*args, **kwargs):
            body = old if args[0] == 'bridge' else new
            worker = eventlet.spawn(body, *args, **kwargs)
            workers.append(worker)
            if len(workers) == 1:
                entered.wait()
                raise TimeoutError('caller lost remote bridge reply')
            return worker.wait()

        with mock.patch.object(subject, 'network_helper',
            side_effect=remote), \
                mock.patch.object(subject, 'bridge_operation',
                                  side_effect=remote, create=True), \
                mock.patch.object(subject.bridge_net, '_IPTABLES_MANAGER',
                    None), \
                mock.patch.object(subject.StrictIP, 'exists',
                    return_value=False), \
                mock.patch.object(subject.StrictIP, 'add', side_effect=add), \
                mock.patch.object(subject.StrictIP, 'set'), \
                mock.patch.object(subject.bridge_net.os.path, 'exists',
                                  return_value=False), \
                mock.patch.object(processutils, 'execute', side_effect=io):
            with eventlet.Timeout(3):
                self.assertRaises(TimeoutError, scope.native_call,
                                  first.ensure_bridge, 'br-first', None)
                next_call = eventlet.spawn(second.ensure_bridge,
                                          'br-second', None, gateway=False)
                try:
                    eventlet.sleep(0)
                    eventlet.sleep(0)
                    self.assertEqual([('bridge', 'br-first')], calls)
                    self.assertFalse(workers[0].dead)
                finally:
                    release.send()
                workers[0].wait()
                next_call.wait()
        self.assertTrue(scope.uncertain)
        self.assertRaises(RuntimeError, scope.check_native)
        self.assertEqual([('bridge', 'br-first'), ('iptables-save',),
                          ('iptables-restore',), ('bridge', 'br-second'),
                          ('iptables-save',), ('iptables-restore',)], calls)
        self.assertIn('-i br-first -j ACCEPT', kernel[0])
        self.assertIn('--in-interface br-second -j DROP', kernel[0])

    def test_gateway_and_non_gateway_filters_preserve_named_interface_rules(
        self):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        config = dict(binary_name='nova-compute', use_ipv6=True,
                      drop_action='DROP', top_regex=None, bottom_regex=None,
                      forward_interfaces=['eth0', 'eth1'])
        boundary = subject.bridge_filter.args[0]
        kernel = {'iptables': '', 'ip6tables': ''}

        def io(command, *args, **kwargs):
            family, operation = command.split('-')
            if operation == 'save':
                return saved_filter(kernel[family]), ''
            kernel[family] = kwargs['process_input']
            return '', ''
        with mock.patch.object(processutils, 'execute', side_effect=io):
            boundary(config, 'br-first', True)
            expected = list(subject.iptables.IptablesManager(
                forward_bridge_interface=['eth0', 'eth1']).get_gateway_rules(
                    'br-first'))
            for chain, rule in expected:
                self.assertIn(rule, kernel['iptables'])
            first = kernel['iptables']
            boundary(config, 'br-second', False)
            for chain, rule in expected:
                self.assertIn(rule, kernel['iptables'])
            self.assertIn('--in-interface br-second -j DROP',
                kernel['iptables'])
            boundary(dict(config, drop_action='REJECT'), 'br-first', False)
            self.assertNotIn('-i br-first', kernel['iptables'])
            self.assertIn('--in-interface br-first -j REJECT',
                kernel['iptables'])
            self.assertIn('--in-interface br-second -j DROP',
                kernel['iptables'])
            self.assertLess(kernel['iptables'].index(
                '--in-interface br-first'),
                            kernel['iptables'].index(
                                '--in-interface br-second'))
            self.assertNotEqual(first, kernel['iptables'])
            saved = dict(kernel)
            kernel['ip6tables'] = kernel['ip6tables'].replace(
                'COMMIT', '[0:0] -A nova-compute-FORWARD -j CUSTOM\nCOMMIT')
            self.assertRaises(exception.DeviceMutationUnsupported, boundary,
                              config, 'br-third', True)
            self.assertEqual(saved['iptables'], kernel['iptables'])

    def _saved_rule_roundtrip(self, short_interfaces, explicit_reject):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        boundary = subject.bridge_filter.args[0]
        for gateway in (False, True):
            for action in ('DROP', 'REJECT'):
                with self.subTest(gateway=gateway, action=action):
                    config = dict(binary_name='nova-compute', use_ipv6=True,
                                  drop_action=action, top_regex=None,
                                  bottom_regex=None,
                                  forward_interfaces=['eth0', 'eth1'])
                    kernel = {'iptables': '', 'ip6tables': ''}
                    calls = []

                    def io(command, *args, **kwargs):
                        calls.append(command)
                        family, operation = command.split('-')
                        if operation == 'save':
                            return saved_filter(kernel[family],
                                short_interfaces, explicit_reject), ''
                        kernel[family] = kwargs['process_input']
                        return '', ''

                    def target_rules(bridge):
                        return [
                            line for line in kernel['iptables'].splitlines()
                            if bridge in line]

                    with mock.patch.object(processutils, 'execute',
                                           side_effect=io):
                        boundary(config, 'br-first', gateway)
                        first = target_rules('br-first')
                        boundary(config, 'br-second', not gateway)
                        self.assertEqual(first, target_rules('br-first'))
                        second = target_rules('br-second')
                        boundary(dict(config, drop_action=(
                            'REJECT' if action == 'DROP' else 'DROP')),
                            'br-first', not gateway)
                        self.assertEqual(second, target_rules('br-second'))
                        self.assertNotEqual(first, target_rules('br-first'))
                        replaced = list(target_rules('br-first'))
                        boundary(dict(config, drop_action=(
                            'REJECT' if action == 'DROP' else 'DROP')),
                            'br-first', not gateway)
                        self.assertEqual(replaced, target_rules('br-first'))
                        self.assertEqual(second, target_rules('br-second'))
                    self.assertEqual(['iptables-save', 'ip6tables-save',
                        'iptables-restore', 'ip6tables-restore'] * 4, calls)
                    self.assertNotIn('br-first', kernel['ip6tables'])
                    self.assertNotIn('br-second', kernel['ip6tables'])

    def test_saved_short_interfaces_roundtrip(self):
        self._saved_rule_roundtrip(True, False)

    def test_saved_explicit_default_reject_roundtrip(self):
        self._saved_rule_roundtrip(False, True)

    def test_saved_short_interfaces_and_default_reject_roundtrip(self):
        self._saved_rule_roundtrip(True, True)

    def test_saved_unknown_rules_refuse_before_either_restore(self):
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        config = dict(binary_name='nova-compute', use_ipv6=True,
                      drop_action='REJECT', top_regex=None, bottom_regex=None,
                      forward_interfaces=['eth0', 'eth1'])
        boundary = subject.bridge_filter.args[0]
        kernel = {'iptables': '', 'ip6tables': ''}

        def io(command, *args, **kwargs):
            family, operation = command.split('-')
            if operation == 'save':
                return saved_filter(kernel[family]), ''
            kernel[family] = kwargs['process_input']
            return '', ''

        with mock.patch.object(processutils, 'execute', side_effect=io):
            boundary(config, 'br-first', False)
        saved = {family: saved_filter(payload)
                 for family, payload in kernel.items()}
        cases = [
            ('iptables', saved['iptables'].replace(
                'icmp-port-unreachable', 'icmp-host-prohibited')),
            ('iptables', saved['iptables'].replace(
                '-i br-first -j', '-i br-first -m comment --comment x -j')),
            ('iptables', saved['iptables'].replace(
                '-o br-first -j', '-o br-other -j')),
            ('iptables', saved['iptables'].replace(
                '-j REJECT', '-j DROP')),
            ('ip6tables', saved['ip6tables'].replace('COMMIT',
                '[0:0] -A nova-compute-FORWARD -i br-first -j REJECT '
                '--reject-with icmp6-port-unreachable\nCOMMIT', 1)),
        ]
        for family, payload in cases:
            with self.subTest(family=family, payload=payload):
                kernel = dict(saved, **{family: payload})
                before = dict(kernel)
                with mock.patch.object(processutils, 'execute',
                                       side_effect=io) as execute:
                    self.assertRaises(exception.DeviceMutationUnsupported,
                                      boundary, config, 'br-second', True)
                self.assertEqual(['iptables-save', 'ip6tables-save'],
                                 [c.args[0] for c in execute.call_args_list])
                self.assertEqual(before, kernel)

    def test_fixed_vlan_bridge_keeps_lock_order_and_caller_configuration(self):
        from contextlib import contextmanager
        from nova.privsep import network_mutation as subject
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        config = dict(binary_name='nova-compute', use_ipv6=False,
                      drop_action='REJECT', top_regex=None, bottom_regex=None,
                      forward_interfaces=['all'])
        real_lock = subject.lockutils.lock
        active, calls = [], []

        @contextmanager
        def locked(name, *args, **kwargs):
            with real_lock(name, *args, **kwargs) as value:
                active.append(name)
                try:
                    yield value
                finally:
                    active.pop()

        def add(name, kind, **kwargs):
            calls.append((name, kind, tuple(active)))

        def io(command, *args, **kwargs):
            self.assertEqual(['nova-lock_bridge', 'nova-iptables'], active)
            if command.endswith('restore'):
                self.assertIn('--in-interface br-test -j REJECT',
                              kwargs['process_input'])
            return '', ''
        with mock.patch.object(subject.lockutils, 'lock',
            side_effect=locked), \
                mock.patch.object(subject.bridge_net, '_IPTABLES_MANAGER',
                    None), \
                mock.patch.object(subject.StrictIP, 'exists',
                    return_value=False), \
                mock.patch.object(subject.StrictIP, 'add', side_effect=add), \
                mock.patch.object(subject.StrictIP, 'set'), \
                mock.patch.object(subject.bridge_net.os.path, 'exists',
                                  return_value=False), \
                mock.patch.object(processutils, 'execute', side_effect=io):
            result = subject.bridge_operation.args[0](config, 'vlan',
                'br-test', 'eth0', vlan=42, mtu=1500)
        self.assertEqual('vlan42', result)
        self.assertEqual([('vlan42', 'vlan', ('nova-lock_vlan',)),
                          ('br-test', 'bridge', ('nova-lock_bridge',))], calls)
        self.assertEqual([], active)

    def test_legacy_boundary_rejects_wrapper_drift_before_process_send(self):
        from nova.privsep import linux_net
        from nova.privsep import network_mutation as subject
        with mock.patch.object(linux_net, 'create_tap_dev',
                               linux_net.create_tap_dev.args[0]), \
                mock.patch.object(processutils, 'execute') as io:
            self.assertRaises(exception.DeviceMutationUnsupported,
                subject.legacy_tap.args[0], 'plug_tap', 'tap-test')
        io.assert_not_called()
