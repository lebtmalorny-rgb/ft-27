# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite localhost resolver lifetime using fake threads and NSS leaves."""
import copy
import os
from types import SimpleNamespace
from unittest import mock

from nova import exception
from nova import test


class ConnectorResolverTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        from nova.virt.libvirt import ordinary_connector_resolver as native
        self.native = native
        self.real_threading = native.threading
        self.now, self.autorun, self.in_worker = 0, True, False
        self.threads, self.calls, self.context_calls = [], [], []
        self.expected = dict(version=1, origin='compute',
            incarnation='75fb54c5-0240-469e-9d0c-770f50b949ca', pid=os.getpid(),
            boot_id='9d98f846-676c-446e-bc06-23c97dfd26fb',
            root=dict(dev=11, ino=2, mode=0o40755, uid=0, gid=0, mount_id=77),
            namespaces=dict(mnt=dict(dev=4, ino=51), net=dict(dev=4, ino=52)),
            credentials=dict(uid=(1001,)*4, gid=(1002,)*4, groups=(1002,), umask=0o22,
                capabilities={key: '0000000000000000' for key in
                    ('inheritable', 'permitted', 'effective', 'bounding', 'ambient')},
                no_new_privs=0, seccomp=0), path='/usr/bin', default_path='/bin:/usr/bin')
        self.current = copy.deepcopy(self.expected)
        case = self
        class Event:
            def set(self): pass
            def wait(self, timeout):
                if not case.autorun: case.now += 6
        class Thread:
            alive = False
            def __init__(self, target, args, daemon):
                self.target, self.args = target, args
            def start(self):
                case.threads.append(self); self.alive = True
                if case.autorun: self.finish()
            def finish(self):
                case.in_worker = True
                try: self.target(*self.args)
                finally: self.alive = False; case.in_worker = False
            def join(self, timeout): pass
            def is_alive(self): return self.alive
        self.stub_out('nova.virt.libvirt.ordinary_connector_resolver.threading',
                      SimpleNamespace(Thread=Thread, Event=Event, Lock=native.threading.Lock))
        self.stub_out('nova.virt.libvirt.ordinary_connector_resolver.time.monotonic', lambda: self.now)
        self.stub_out('nova.virt.libvirt.ordinary_connector_resolver.socket.getaddrinfo', self.lookup)
        def context():
            self.context_calls.append(self.in_worker)
            return copy.deepcopy(self.current)
        self.stub_out('os_brick.privileged.ordinary_connector.observe_compute_origin', context)
        self.stub_out('nova.virt.libvirt.ordinary_connector_resolver._PENDING', {})
        self.stub_out('nova.virt.libvirt.ordinary_connector_resolver._INHERITED', [])

    def lookup(self, host, port, family, kind, protocol, flags):
        socket = self.native.socket
        self.assertTrue(self.in_worker)
        self.assertEqual(('localhost', 6060, socket.AF_UNSPEC, socket.SOCK_STREAM, 0, 0),
                         (host, port, family, kind, protocol, flags))
        self.calls.append((host, port))
        return [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', ('::1', 6060, 0, 0)),
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', ('127.0.0.1', 6060)),
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', ('127.0.0.1', 6060))]

    def test_complete_ordered_loopback_result_keeps_duplicates_and_owner_check(self):
        result = self.native.resolve(self.expected)
        self.assertEqual(['::1', '127.0.0.1', '127.0.0.1'], [v['address'][0] for v in result])
        self.assertEqual([('localhost', 6060)], self.calls)
        self.assertEqual([True, True, False], self.context_calls)
        self.assertEqual({}, self.native._PENDING)

    def test_timeout_retains_slot_and_late_worker_never_starts_nss(self):
        self.autorun = False
        with mock.patch.object(self.native, 'CAPACITY', 1):
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual(1, len(self.threads))
        self.assertEqual(1, len(self.native._PENDING))
        self.threads[0].finish()
        self.assertEqual([], self.calls)
        self.native._retire_finished()
        self.assertEqual({}, self.native._PENDING)

    def test_late_nss_result_is_discarded_without_second_lookup(self):
        lookup = self.lookup
        def late(*args):
            result = lookup(*args); self.now = 6
            return result
        with mock.patch.object(self.native.socket, 'getaddrinfo', side_effect=late):
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual([('localhost', 6060)], self.calls)

    def test_wrong_native_thread_or_owner_context_never_returns_candidates(self):
        self.current['namespaces']['net']['ino'] += 1
        self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual([], self.calls)
        self.current = copy.deepcopy(self.expected)
        def context():
            value = copy.deepcopy(self.current)
            if not self.in_worker: value['root']['ino'] += 1
            return value
        with mock.patch.object(self.native.origin, 'observe_compute_origin', side_effect=context):
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual([('localhost', 6060)], self.calls)

    def test_nonloopback_malformed_or_nss_error_never_returns_candidates(self):
        s = self.native.socket
        valid = (s.AF_INET, s.SOCK_STREAM, s.IPPROTO_TCP, '', ('127.0.0.1', 6060))
        for rows in ([valid, (s.AF_INET, s.SOCK_STREAM, s.IPPROTO_TCP, '', ('192.0.2.1', 6060))],
                     [(s.AF_INET, True, s.IPPROTO_TCP, '', ('127.0.0.1', 6060))],
                     [], [valid] * 17):
            with mock.patch.object(s, 'getaddrinfo', return_value=rows):
                self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        with mock.patch.object(s, 'getaddrinfo', side_effect=OSError('private NSS failure')):
            error = self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
            self.assertNotIn('private NSS failure', str(error))

    def test_forked_entry_is_quarantined_and_never_joined_or_replayed(self):
        self.autorun = False
        self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        entry = next(iter(self.native._PENDING.values()))
        before = entry['incarnation']
        self.native._after_fork()
        self.assertNotEqual(before, self.native._INCARNATION)
        self.assertEqual([entry], self.native._INHERITED)
        self.threads[0].finish()
        self.assertEqual([], self.calls)
        self.assertIsNone(entry['result'])
        self.assertFalse(entry['done'])
        with mock.patch.object(self.native, 'CAPACITY', 1):
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual(1, len(self.threads))

    def test_mutated_caller_origin_after_worker_cannot_rebind_owner_check(self):
        def changed(timeout):
            self.assertFalse(self.in_worker)
            self.expected['root']['ino'] += 1
            self.current = copy.deepcopy(self.expected)
        with mock.patch.object(self.native.threading.Thread, 'join', side_effect=changed):
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual([('localhost', 6060)], self.calls)

    def test_actual_native_thread_blocked_in_fake_nss_survives_caller_timeout(self):
        entered, release = self.real_threading.Event(), self.real_threading.Event()
        done = self.real_threading.Event()
        case = self
        calls = []
        class Event:
            def set(self): done.set()
            def wait(self, timeout):
                case.assertTrue(entered.wait(1))
                case.now = 6  # Deadline while NSS is still in flight.
        def blocked(host, port, family, kind, protocol, flags):
            calls.append((host, port))
            entered.set()
            if not release.wait(2):
                raise RuntimeError('fake resolver barrier timed out')
            s = case.native.socket
            return [(s.AF_INET, s.SOCK_STREAM, s.IPPROTO_TCP, '', ('127.0.0.1', 6060))]
        entry = None
        try:
            with mock.patch.object(self.native, 'threading', SimpleNamespace(
                    Thread=self.real_threading.Thread, Event=Event, Lock=self.real_threading.Lock)), \
                    mock.patch.object(self.native.origin, 'observe_compute_origin',
                                      side_effect=lambda: copy.deepcopy(self.expected)), \
                    mock.patch.object(self.native.socket, 'getaddrinfo', side_effect=blocked), \
                    mock.patch.object(self.native, 'CAPACITY', 1):
                self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
                entry = next(iter(self.native._PENDING.values()))
                self.assertTrue(entry['thread'].is_alive())
                self.assertFalse(entry['done'])
                self.assertTrue(entry['expired'])
                self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
                self.assertEqual([('localhost', 6060)], calls)
                release.set()
                entry['thread'].join(1)
                self.assertFalse(entry['thread'].is_alive())
                self.assertTrue(entry['done'])
                self.assertIsNone(entry['result'])
                self.assertEqual(1, len(self.native._PENDING))
                self.native._retire_finished()
                self.assertEqual({}, self.native._PENDING)
        finally:
            release.set()
            if entry is not None:
                entry['thread'].join(1)

    def test_start_then_raise_keeps_handle_and_never_replays(self):
        self.autorun = False
        start = self.native.threading.Thread.start
        def ambiguous(thread):
            start(thread)
            raise RuntimeError('private start ambiguity')
        with mock.patch.object(self.native.threading.Thread, 'start', ambiguous), \
                mock.patch.object(self.native, 'CAPACITY', 1):
            error = self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
            self.assertNotIn('private start ambiguity', str(error))
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual(1, len(self.threads))
        entry = next(iter(self.native._PENDING.values()))
        self.assertTrue(entry['thread'].is_alive())
        self.assertTrue(entry['expired'])
        self.threads[0].finish()
        self.assertEqual([], self.calls)
        self.assertIsNone(entry['result'])
        self.native._retire_finished()
        self.assertEqual({}, self.native._PENDING)

    def test_origin_is_frozen_before_initial_validation_and_mapping(self):
        validate = self.native.origin.validate_origin
        changed = []
        def mutated(value):
            validate(value)
            if not changed:
                changed.append(True)
                self.expected['path'] = '/changed-after-validation'
                self.current['path'] = '/changed-after-validation'
        with mock.patch.object(self.native.origin, 'validate_origin', side_effect=mutated):
            self.assertRaises(exception.DeviceMutationConflict, self.native.resolve, self.expected)
        self.assertEqual([True], changed)
        self.assertEqual([], self.calls)
