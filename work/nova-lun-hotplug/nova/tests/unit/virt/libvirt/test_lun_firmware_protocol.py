# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Protocol tests use in-memory fake streams: no real bind/connect/syscalls."""
import importlib
import importlib.util
import struct
import unittest
from unittest import mock


class Stream:
    def __init__(self, incoming):
        self.incoming = incoming
        self.sent = b''

    def recv(self, count):
        value, self.incoming = self.incoming[:count], self.incoming[count:]
        return value

    def sendall(self, value):
        self.sent += value

    def settimeout(self, timeout):
        self.timeout = timeout


class ProtocolTest(unittest.TestCase):
    def module(self):
        name = 'nova.virt.libvirt.firmware_protocol'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'finite firmware protocol is not implemented')
        return importlib.import_module(name)

    def test_bounded_exact_json_roundtrip(self):
        p = self.module()
        stream = Stream(b'')
        p.send(stream, {'version': 1, 'nonce': 'a' * 64})
        stream.incoming = stream.sent
        self.assertEqual({'version': 1, 'nonce': 'a' * 64}, p.receive(stream))

    def test_duplicate_and_oversize_and_truncation_refuse(self):
        p = self.module()
        for body in (b'{"nonce":1,"nonce":2}', b'[]', b'{bad'):
            with self.subTest(body=body), self.assertRaises(p.Refused):
                p.receive(Stream(struct.pack('!I', len(body)) + body))
        for data in (struct.pack('!I', p.MAX_BYTES + 1), b'\x00',
                     struct.pack('!I', 10) + b'{}'):
            with self.subTest(data=data), self.assertRaises(p.Refused):
                p.receive(Stream(data))

    def test_request_has_no_path_command_pid_or_extra_fields(self):
        p = self.module()
        request = dict(version=1, purpose='same_host_reuse', nonce='a' * 64,
            token_id='11111111-1111-4111-8111-111111111111',
            instance_uuid='22222222-2222-4222-8222-222222222222',
            owner=dict(role='compute', id='worker', host='host', generation=1),
            topology_revision=1, topology_sha256='b' * 64,
            boot_sha256='c' * 64)
        self.assertEqual(request, p.request(request))
        for key in ('path', 'pid', 'command', 'ready'):
            with self.subTest(key=key), self.assertRaises(p.Refused):
                p.request(dict(request, **{key: '/arbitrary'}))

    def test_reply_nonce_and_peer_incarnation_checked_before_projection(self):
        p = self.module()
        request = dict(nonce='a' * 64)
        evidence = dict(profile='local_file_dac_v1', resources=[])
        reply = dict(version=1, nonce='a' * 64, observer_pid=42,
                     observer_incarnation='d' * 64, evidence=evidence)
        self.assertEqual(dict(evidence, observer_incarnation='d' * 64),
                         p.reply(reply, request, 42))
        for changes in ({'nonce': 'e' * 64}, {'observer_pid': 43},
                        {'observer_incarnation': ''}, {'extra': True}):
            with self.subTest(changes=changes), self.assertRaises(p.Refused):
                p.reply(dict(reply, **changes), request, 42)

    def test_slow_stream_absolute_deadline(self):
        p = self.module()
        with mock.patch.object(p.time, 'monotonic', side_effect=[0, 10]):
            self.assertRaises(p.Refused, p.receive, Stream(b'anything'))

    def test_authenticated_transport_rejects_wrong_server_uid(self):
        name = 'nova.virt.libvirt.firmware_transport'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'actual Unix client/server transport missing')
        p = importlib.import_module(name)
        request = dict(version=1, purpose='same_host_reuse', nonce='a' * 64,
            token_id='11111111-1111-4111-8111-111111111111',
            instance_uuid='22222222-2222-4222-8222-222222222222',
            owner=dict(role='compute', id='worker', host='host', generation=1),
            topology_revision=1, topology_sha256='b' * 64,
                boot_sha256='c' * 64)
        connection = mock.MagicMock()
        connection.__enter__.return_value = connection
        with mock.patch.object(p, '_socket_identity', return_value=(1, 2)), \
                mock.patch.object(p.socket, 'socket',
                    return_value=connection), \
                mock.patch.object(p.wire, 'peer', return_value=(77, 1001,
                    1002)):
            self.assertRaises(p.wire.Refused, p.observe, request)
        connection.sendall.assert_not_called()

    def test_server_authenticates_before_lookup(self):
        name = 'nova.virt.libvirt.firmware_transport'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'actual Unix client/server transport missing')
        p = importlib.import_module(name)
        observer = mock.Mock()
        observer.runtime.profile = dict(client_uid=1001, client_gid=1002)
        stream = Stream(b'')
        with mock.patch.object(p.wire, 'peer', return_value=(10, 999, 1002)):
            self.assertRaises(p.wire.Refused, p.serve_one, stream, observer)
        observer.observe.assert_not_called()
