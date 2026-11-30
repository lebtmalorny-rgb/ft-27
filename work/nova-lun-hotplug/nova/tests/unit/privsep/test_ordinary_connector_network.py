# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
from nova import exception, test


class ConnectorHeadFramingTest(test.NoDBTestCase):
    def test_head_complete_framing_and_bounded_interim_responses(self):
        from nova.privsep import ordinary_connector_network as native
        self.assertEqual('found', native.response(b'HTTP/1.1 200 OK\r\nContent-Length: 900\r\n\r\n'))
        self.assertEqual('', native.response(b'HTTP/1.0 404 Not Found\r\n\r\n'))
        self.assertEqual('found', native.response(b'HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n'))
        self.assertIsNone(native.response(b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\n'))

    def test_invalid_truncated_conflicting_or_unbounded_head_is_not_empty_negative(self):
        from nova.privsep import ordinary_connector_network as native
        for raw in (b'', b'HTTP/1.1 200 OK\r\nX: value\r\n',
                    b'HTTP/1.1 200 OK\n\n', b'HTTP/1.1 200 OK\r\n X: folded\r\n\r\n',
                    b'HTTP/1.1 200 OK\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\n',
                    b'HTTP/1.1 200 OK\r\nContent-Length: 1\r\nTransfer-Encoding: chunked\r\n\r\n',
                    b'HTTP/1.1 200 OK\r\n\r\nBODY', b'HTTP/1.1 200 OK\r\nX: \x00\r\n\r\n',
                    b'HTTP/1.1 100 Continue\r\n\r\n' * 9,
                    b'X' * 65537):
            self.assertRaises(exception.DeviceMutationConflict, native.response, raw, final=True)


class ConnectorHeadTransportTest(test.NoDBTestCase):
    def peer(self, *, failures=(), chunks=None, late=None, send_error=False, close_error=False):
        import contextlib
        import socket
        from unittest import mock
        from types import SimpleNamespace
        from nova.privsep import ordinary_connector_network as native
        namespace = dict(dev=7, ino=81)
        effects, sockets = [], []
        clock = [0.0]
        @contextlib.contextmanager
        def network(value):
            self.assertEqual(namespace, value)
            def check(): effects.append('namespace')
            yield check
        def opened(family, kind, proto):
            index = len(sockets)
            value = mock.Mock(); sockets.append(value)
            def connect(address):
                effects.append(('connect', address))
                if index < len(failures) and failures[index] is not None: raise failures[index]
                if late == 'connect': clock[0] = 6
            value.connect.side_effect = connect
            def send(request):
                effects.append(('send', request))
                if send_error:
                    effects.append(('partial-send', request[:12]))
                    raise OSError('PRIVATE-PARTIAL-SEND')
                if late == 'send': clock[0] = 6
            stream = iter(chunks if chunks is not None else [b'HTTP/1.1 200 OK\r\n\r\n'])
            def recv(size):
                result = next(stream)
                if isinstance(result, BaseException): raise result
                if late == 'receive': clock[0] = 6
                return result
            def close():
                effects.append('close')
                if close_error: raise OSError('PRIVATE-CLOSE-LOSS')
                if late == 'close': clock[0] = 6
            value.sendall.side_effect, value.recv.side_effect, value.close.side_effect = send, recv, close
            return value
        self.stub_out('nova.privsep.ordinary_connector_network._network', network)
        self.stub_out('nova.privsep.ordinary_connector_network.socket', SimpleNamespace(
            AF_INET=socket.AF_INET, AF_INET6=socket.AF_INET6, SOCK_STREAM=socket.SOCK_STREAM,
            IPPROTO_TCP=socket.IPPROTO_TCP, socket=opened))
        self.stub_out('nova.privsep.ordinary_connector_network.time', SimpleNamespace(monotonic=lambda: clock[0]))
        candidates = [dict(family=int(socket.AF_INET6), address=['::1', 6060, 0, 0]),
                      dict(family=int(socket.AF_INET), address=['127.0.0.1', 6060])]
        return native, namespace, candidates, effects, sockets, clock

    def test_ordered_loopback_fallback_sends_only_one_head_and_closes(self):
        import errno
        native, namespace, candidates, effects, sockets, clock = self.peer(failures=[OSError(errno.ECONNREFUSED, 'refused')])
        self.assertEqual('found', native.transport(namespace, candidates))
        self.assertEqual([('connect', ('::1', 6060, 0, 0)), ('connect', ('127.0.0.1', 6060))],
                         [e for e in effects if isinstance(e, tuple) and e[0] == 'connect'])
        self.assertEqual([('send', native.REQUEST)], [e for e in effects if isinstance(e, tuple) and e[0] == 'send'])
        self.assertEqual(2, effects.count('close'))
        self.assertEqual('namespace', effects[-1])

    def test_nonloopback_candidate_refuses_before_any_socket(self):
        native, namespace, candidates, effects, sockets, clock = self.peer()
        candidates[-1]['address'][0] = '192.0.2.1'
        self.assertRaises(exception.DeviceMutationConflict, native.transport, namespace, candidates)
        self.assertEqual([], sockets)

    def test_connect_timeout_never_falls_back_or_reports_found(self):
        native, namespace, candidates, effects, sockets, clock = self.peer(failures=[TimeoutError()])
        self.assertRaises(exception.DeviceMutationConflict, native.transport, namespace, candidates)
        self.assertEqual(1, len(sockets)); self.assertEqual(1, effects.count('close'))
        self.assertFalse(any(isinstance(e, tuple) and e[0] == 'send' for e in effects))

    def test_truncated_reply_never_retries_request_or_uses_next_address(self):
        native, namespace, candidates, effects, sockets, clock = self.peer(chunks=[b'HTTP/1.1 200 OK\r\n', b''])
        self.assertRaises(exception.DeviceMutationConflict, native.transport, namespace, candidates)
        self.assertEqual(1, len(sockets)); self.assertEqual(1, effects.count('close'))
        self.assertEqual(1, len([e for e in effects if isinstance(e, tuple) and e[0] == 'send']))

    def test_absolute_deadline_rejects_late_connect_send_response_and_close(self):
        for stage in ('connect', 'send', 'receive', 'close'):
            native, namespace, candidates, effects, sockets, clock = self.peer(late=stage)
            self.assertRaises(exception.DeviceMutationConflict, native.transport, namespace, candidates)
            self.assertEqual(1, len(sockets)); self.assertEqual(1, effects.count('close'))
            sends = [e for e in effects if isinstance(e, tuple) and e[0] == 'send']
            self.assertEqual(0 if stage == 'connect' else 1, len(sends))


    def test_all_ordered_refusals_are_empty_without_head(self):
        import errno
        native, namespace, candidates, effects, sockets, clock = self.peer(
            failures=[OSError(errno.ECONNREFUSED, 'refused'), OSError(errno.ENETUNREACH, 'unreachable')])
        self.assertEqual('', native.transport(namespace, candidates))
        self.assertEqual(2, len(sockets)); self.assertEqual(2, effects.count('close'))
        self.assertFalse(any(isinstance(e, tuple) and e[0] == 'send' for e in effects))

    def test_partial_send_receive_timeout_and_close_error_never_retry(self):
        for kwargs in (dict(send_error=True), dict(chunks=[TimeoutError('PRIVATE-READ-LOSS')]), dict(close_error=True)):
            native, namespace, candidates, effects, sockets, clock = self.peer(**kwargs)
            error = self.assertRaises(exception.DeviceMutationConflict, native.transport, namespace, candidates)
            self.assertNotIn('PRIVATE', str(error))
            self.assertEqual(1, len(sockets)); self.assertEqual(1, effects.count('close'))
            self.assertEqual(1, len([e for e in effects if isinstance(e, tuple) and e[0] == 'send']))
            if kwargs.get('send_error'):
                self.assertEqual([('partial-send', native.REQUEST[:12])], [e for e in effects if isinstance(e, tuple) and e[0] == 'partial-send'])

    def test_duplicate_candidate_remains_next_after_settled_refusal(self):
        import errno
        native, namespace, candidates, effects, sockets, clock = self.peer(
            failures=[OSError(errno.ECONNREFUSED, 'refused')])
        candidates = [candidates[1], candidates[1]]
        self.assertEqual('found', native.transport(namespace, candidates))
        self.assertEqual([('connect', ('127.0.0.1', 6060))] * 2,
                         [e for e in effects if isinstance(e, tuple) and e[0] == 'connect'])
        self.assertEqual([('send', native.REQUEST)],
                         [e for e in effects if isinstance(e, tuple) and e[0] == 'send'])
        self.assertEqual(2, effects.count('close'))


class ConnectorNetworkNamespaceTest(test.NoDBTestCase):
    peer = ConnectorHeadTransportTest.peer
    def test_actual_thread_network_handle_is_held_and_freshly_rechecked(self):
        import os
        from types import SimpleNamespace
        from nova.privsep import ordinary_connector_network as native
        current = [dict(dev=7, ino=81)]
        fds, paths = {}, []
        def opened(path, flags):
            self.assertEqual('/proc/thread-self/ns/net', path)
            paths.append(path); fd = max(fds, default=10) + 1
            fds[fd] = dict(current[0]); return fd
        fake_os = SimpleNamespace(O_PATH=0x200000, O_CLOEXEC=os.O_CLOEXEC,
            open=opened, close=lambda fd: fds.pop(fd))
        self.stub_out('nova.privsep.ordinary_connector_network.os', fake_os)
        self.stub_out('nova.privsep.ordinary_connector_network.observed._namespace_identity', lambda fd: fds[fd])
        with native._network(dict(current[0])) as check:
            check()
            self.assertEqual(1, len(fds))
        self.assertEqual({}, fds)
        def changed():
            with native._network(dict(current[0])) as check:
                current[0] = dict(dev=7, ino=82)
                check()
        self.assertRaises(exception.DeviceMutationConflict, changed)
        self.assertEqual({}, fds)
        self.assertGreater(len(paths), 3)

    def test_namespace_open_failure_cannot_start_socket_or_return_negative(self):
        import os
        from types import SimpleNamespace
        from nova.privsep import ordinary_connector_network as native
        actual = native._network
        native, namespace, candidates, effects, sockets, clock = self.peer()
        self.stub_out('nova.privsep.ordinary_connector_network._network', actual)
        def unavailable(*args): raise PermissionError('PRIVATE-NAMESPACE-ERROR')
        self.stub_out('nova.privsep.ordinary_connector_network.os', SimpleNamespace(
            O_PATH=0x200000, O_CLOEXEC=os.O_CLOEXEC, open=unavailable))
        error = self.assertRaises(exception.DeviceMutationConflict, native.transport, namespace, candidates)
        self.assertNotIn('PRIVATE', str(error))
        self.assertEqual([], sockets)
