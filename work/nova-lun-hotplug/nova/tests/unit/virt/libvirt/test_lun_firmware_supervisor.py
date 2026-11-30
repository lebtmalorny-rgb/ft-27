# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import importlib
import importlib.util
import types
import unittest
from unittest import mock

from nova.virt.libvirt import firmware_protocol as wire


class SupervisorTest(unittest.TestCase):
    def module(self):
        name = 'nova.cmd.lun_firmware_observer'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'actual supervisor entry point missing')
        return importlib.import_module(name)

    def test_rpc_requires_authenticated_tls_and_pinned_credentials_config(
        self):
        p = self.module()
        rabbit = types.SimpleNamespace(ssl=True, ssl_ca_file='/etc/ca.pem',
            ssl_enforce_hostname_verification=True, ssl_cert_file='',
            ssl_key_file='')
        conf = types.SimpleNamespace(host='compute1',
            transport_url='rabbit://observer:fake-password@broker/cell',
            oslo_messaging_rabbit=rabbit)
        profile = dict(host='compute1', artifacts={p.CONFIG: 'a' * 64,
                                                   '/etc/ca.pem': 'b' * 64})
        p.rpc_configuration(conf, profile)
        for name, value in (('ssl', False),
                ('ssl_enforce_hostname_verification', False),
                ('ssl_ca_file', '')):
            previous = getattr(rabbit, name)
            setattr(rabbit, name, value)
            with self.subTest(name=name), self.assertRaises(wire.Refused):
                p.rpc_configuration(conf, profile)
            setattr(rabbit, name, previous)
        conf.transport_url = 'rabbit://broker/cell'
        with self.assertRaises(wire.Refused):
            p.rpc_configuration(conf, profile)

    def test_fixed_socket_only_no_existing_socket_adoption(self):
        p = self.module()
        observer = mock.Mock()
        observer.runtime.profile = dict(client_uid=1001, client_gid=1002)
        observer.runtime.daemon.poll.side_effect = [None, 0]
        listener = mock.MagicMock()
        listener.accept.side_effect = TimeoutError()
        with mock.patch.object(p.os, 'lstat',
            return_value=types.SimpleNamespace(
                st_uid=0, st_gid=1002, st_mode=0o40750)), \
                mock.patch.object(p.os.path, 'lexists', return_value=False), \
                mock.patch.object(p.socket, 'socket', return_value=listener), \
                mock.patch.object(p.os, 'chown') as chown, \
                mock.patch.object(p.os, 'chmod') as chmod, \
                mock.patch.object(p.os, 'unlink'):
            p.run_server(observer)
        listener.bind.assert_called_once_with(wire.SOCKET)
        chown.assert_called_once_with(wire.SOCKET, 0, 1002)
        chmod.assert_called_once_with(wire.SOCKET, 0o660)
        with mock.patch.object(p.os, 'lstat',
            return_value=types.SimpleNamespace(
                st_uid=0, st_gid=1002, st_mode=0o40750)), \
                mock.patch.object(p.os.path, 'lexists', return_value=True), \
                mock.patch.object(p.socket, 'socket') as factory:
            self.assertRaises(wire.Refused, p.run_server, observer)
        factory.assert_not_called()
