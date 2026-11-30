# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite DNS preparation through fake native threads and resolver leaves."""
from unittest import mock

from nova import exception
from nova import test


class CephResolverTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        from nova.virt.libvirt import ceph_resolver as resolver
        self.resolver = resolver
        self.now, self.autorun = 0, True
        self.threads, self.calls = [], []
        case = self
        class Event:
            def set(self):
                pass
            def wait(self, timeout):
                if not case.autorun:
                    case.now += 11
        class Thread:
            alive = False
            def __init__(self, target, args, daemon):
                self.target, self.args = target, args
            def start(self):
                case.threads.append(self)
                self.alive = True
                if case.autorun:
                    self.finish()
            def finish(self):
                try:
                    self.target(*self.args)
                finally:
                    self.alive = False
            def join(self, timeout):
                pass
            def is_alive(self):
                return self.alive
        self.stub_out('nova.virt.libvirt.ceph_resolver.threading.Thread', Thread)
        self.stub_out('nova.virt.libvirt.ceph_resolver.threading.Event', Event)
        self.stub_out('nova.virt.libvirt.ceph_resolver.time.monotonic', lambda: self.now)
        self.stub_out('nova.virt.libvirt.ceph_resolver.socket.getaddrinfo', self.lookup)
        resolver._after_fork()
        self.addCleanup(resolver._after_fork)

    def lookup(self, host, service, family, kind, protocol):
        socket = self.resolver.socket
        self.assertEqual((socket.AF_UNSPEC, socket.SOCK_STREAM, socket.IPPROTO_TCP),
                         (family, kind, protocol))
        self.calls.append((host, service))
        port = 6789 if service == 'ceph' else int(service or 0)
        return [(socket.AF_INET, kind, protocol, '', ('192.0.2.4', port)),
                (socket.AF_INET6, kind, protocol, '', ('2001:db8::4', port, 0, 0))]

    def test_complete_ordered_numeric_result(self):
        value = self.resolver.resolve('mon:ceph,other:/share')
        self.assertEqual([('mon', 'ceph'), ('other', None)], self.calls)
        self.assertEqual('192.0.2.4:6789,[2001:db8::4]:6789,192.0.2.4,[2001:db8::4]:/share', value['source'])
        self.assertEqual({}, self.resolver._PENDING)

    def test_timeout_reserves_capacity_and_late_thread_makes_no_dns_call(self):
        self.autorun = False
        with mock.patch.object(self.resolver, 'CAPACITY', 1):
            self.assertRaises(exception.DeviceMutationConflict, self.resolver.resolve, 'mon:/share')
            self.assertRaises(exception.DeviceMutationConflict, self.resolver.resolve, 'other:/share')
        self.assertEqual(1, len(self.threads))
        self.threads[0].finish()
        self.assertEqual([], self.calls)
        self.resolver._retire_finished()
        self.assertEqual({}, self.resolver._PENDING)

    def test_late_resolver_result_cannot_resolve_remaining_monitors(self):
        lookup = self.lookup
        def late(*args):
            answer = lookup(*args)
            self.now = 11
            return answer
        self.stub_out('nova.virt.libvirt.ceph_resolver.socket.getaddrinfo', late)
        self.assertRaises(exception.DeviceMutationConflict,
            self.resolver.resolve, 'mon,other:/share')
        self.assertEqual([('mon', None)], self.calls)

    def test_failed_or_scoped_address_is_not_numeric_success(self):
        socket = self.resolver.socket
        with mock.patch.object(socket, 'getaddrinfo', side_effect=RuntimeError('DNS failed')):
            self.assertRaises(exception.DeviceMutationConflict,
                self.resolver.resolve, 'mon:/share')
        with mock.patch.object(socket, 'getaddrinfo', return_value=[
                (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, '',
                 ('fe80::1', 0, 0, 4))]):
            self.assertRaises(exception.DeviceMutationConflict,
                self.resolver.resolve, 'mon:/share')
