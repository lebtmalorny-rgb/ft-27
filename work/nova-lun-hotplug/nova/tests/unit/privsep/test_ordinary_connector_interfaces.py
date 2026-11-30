# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
import copy
from types import SimpleNamespace
from unittest import mock

from nova import exception, test
from nova.privsep import ordinary_connector as native
from os_brick.initiator.connectors import lightos
from os_brick.privileged import ordinary_connector as origin
from os_brick.tests.privileged import test_ordinary_connector as peer


class InterfacesTest(test.NoDBTestCase):
    def fixture(self):
        nodes, fds, calls = peer.OriginFDTest.peer(self)
        expected = origin.observe_compute_origin()
        self.enterContext(mock.patch.object(lightos.netutils, '_IS_IPV6_ENABLED', True))
        rows = {'lo': [SimpleNamespace(address='127.0.0.1')],
                'eth1': [SimpleNamespace(address='2001:db8::1%eth1'), SimpleNamespace(address='192.0.2.1'),
                         SimpleNamespace(address='192.0.2.1'), SimpleNamespace(address='aa:bb:cc:dd:ee:ff')],
                'lo0': [SimpleNamespace(address='192.0.2.2')]}
        return nodes, fds, calls, expected, rows

    def test_fixed_psutil_wrapper_preserves_actual_lightos_order_and_duplicates(self):
        nodes, fds, calls, expected, rows = self.fixture()
        for enabled in (False, True):
            with mock.patch.object(lightos.netutils, 'is_ipv6_enabled', return_value=enabled), \
                    mock.patch.object(lightos.psutil, 'net_if_addrs', return_value=copy.deepcopy(rows)):
                wanted = lightos.LightOSConnector.get_ip_addresses()
            def read():
                held = {row[0] for row in fds.values()}
                self.assertTrue({'/', '/proc/thread-self/ns/mnt', '/proc/thread-self/ns/net'} <= held)
                return copy.deepcopy(rows)
            with mock.patch.object(lightos.psutil, 'net_if_addrs', side_effect=read) as getter, \
                    mock.patch.object(lightos.netutils, '_IS_IPV6_ENABLED', enabled):
                actual = native.interface_addresses(expected, enabled)
            self.assertEqual(wanted, actual)
            getter.assert_called_once_with()
            self.assertEqual({}, fds)

    def test_changed_context_and_reader_failure_cannot_return_addresses(self):
        nodes, fds, calls, expected, rows = self.fixture()
        def changed():
            nodes['/proc/thread-self/ns/net'] = dict(nodes['/proc/thread-self/ns/net'], ino=999)
            return rows
        with mock.patch.object(lightos.psutil, 'net_if_addrs', side_effect=changed):
            self.assertRaises(exception.DeviceMutationConflict, native.interface_addresses, expected, True)
        self.assertEqual({}, fds)
        nodes['/proc/thread-self/ns/net']['ino'] = 52
        with mock.patch.object(lightos.psutil, 'net_if_addrs', side_effect=OSError('private interfaces')):
            self.assertRaises(exception.DeviceMutationConflict, native.interface_addresses, expected, True)
        self.assertEqual({}, fds)

    def test_argument_cannot_override_current_original_ipv6_cache(self):
        nodes, fds, calls, expected, rows = self.fixture()
        with mock.patch.object(lightos.netutils, '_IS_IPV6_ENABLED', False), \
                mock.patch.object(lightos.psutil, 'net_if_addrs', return_value=rows) as getter:
            self.assertRaises(exception.DeviceMutationConflict, native.interface_addresses, expected, True)
            getter.assert_not_called()
        self.assertEqual({}, fds)

    def test_cache_change_or_malformed_return_after_one_call_refuses(self):
        nodes, fds, calls, expected, rows = self.fixture()
        def changed():
            lightos.netutils._IS_IPV6_ENABLED = False
            return rows
        with mock.patch.object(lightos.psutil, 'net_if_addrs', side_effect=changed) as getter:
            self.assertRaises(exception.DeviceMutationConflict, native.interface_addresses, expected, True)
            getter.assert_called_once_with()
        self.assertEqual({}, fds)
        lightos.netutils._IS_IPV6_ENABLED = True
        for bad in ([], {'eth0': ()}, {'eth0': [SimpleNamespace(address=1)]},
                    {'eth0': [SimpleNamespace(address='192.0.2.1')]*4097}):
            with mock.patch.object(lightos.psutil, 'net_if_addrs', return_value=bad) as getter:
                self.assertRaises(exception.DeviceMutationConflict, native.interface_addresses, expected, True)
                getter.assert_called_once_with()
            self.assertEqual({}, fds)

    def test_close_loss_and_mutated_expected_origin_do_not_publish_result(self):
        nodes, fds, calls, expected, rows = self.fixture()
        close = origin.os.close
        lost = []
        def closing(fd):
            net = fds[fd][0] == '/proc/thread-self/ns/net'
            close(fd)
            if net and not lost:
                lost.append(True)
                raise OSError('private context close failure')
        with mock.patch.object(origin.os, 'close', closing), \
                mock.patch.object(lightos.psutil, 'net_if_addrs', return_value=rows) as getter:
            self.assertRaises(exception.DeviceMutationConflict, native.interface_addresses, expected, True)
            getter.assert_not_called()  # Failed initial actual origin capture.
        self.assertEqual([True], lost)
        self.assertEqual({}, fds)
        def rebound():
            expected['namespaces']['net']['ino'] = 999
            nodes['/proc/thread-self/ns/net'] = dict(nodes['/proc/thread-self/ns/net'], ino=999)
            return rows
        with mock.patch.object(lightos.psutil, 'net_if_addrs', side_effect=rebound) as getter:
            self.assertRaises(exception.DeviceMutationConflict, native.interface_addresses, expected, True)
            getter.assert_called_once_with()
        self.assertEqual({}, fds)
