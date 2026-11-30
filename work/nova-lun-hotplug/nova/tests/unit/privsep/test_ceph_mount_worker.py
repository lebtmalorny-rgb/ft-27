# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private-thread expiry protocol using fake threads and kernel leaves only."""
import base64
import struct
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test


class CephMountWorkerTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        from nova.privsep import ceph_mount_worker as worker
        self.worker = worker
        self.real_add_key, self.real_mount = worker._add_key, worker._mount
        self.now = 10.0
        self.pending, self.calls, self.closed = [], [], []
        self.stub_out('nova.privsep.ceph_mount_worker.os.close', self.closed.append)
        self.autorun = True
        self.wait_hook = None
        self.on_done = None
        case = self
        class Event:
            ready = False
            def set(self):
                self.ready = True
                if case.on_done:
                    case.on_done()
            def wait(self, timeout):
                if case.wait_hook:
                    case.wait_hook()
                return self.ready
        class Thread:
            def __init__(self, target, args, daemon):
                self.target, self.args = target, args
                self.alive = False
                case.assertTrue(daemon)
            def start(self):
                case.pending.append(self)
                self.alive = True
                if case.autorun:
                    self.complete()
            def complete(self):
                self.alive = True
                try:
                    self.target(*self.args)
                finally:
                    self.alive = False
            def join(self, timeout):
                pass
            def is_alive(self):
                return self.alive
        self.stub_out('nova.privsep.ceph_mount_worker.threading.Thread', Thread)
        self.stub_out('nova.privsep.ceph_mount_worker.threading.Event', Event)
        self.stub_out('nova.privsep.ceph_mount_worker.time.monotonic', lambda: self.now)
        self.stub_out('nova.privsep.ceph_mount_worker._add_key', self.add_key)
        self.stub_out('nova.privsep.ceph_mount_worker._mount', self.mount)
        self.addCleanup(worker._after_fork)
        worker._after_fork()
        self.key = base64.b64encode(struct.pack('<HIIH', 1, 0, 0, 16) + b'x' * 16).decode()
        self.request = dict(source='192.0.2.4:/export', mountpoint='/share/mount',
                            flags=0, options=['fsid=' + uuids.fsid])
        self.description = 'nova-ceph-' + uuids.token + '-' + uuids.grant

    def add_key(self, description, value):
        self.calls.append('key')
        self.assertEqual(self.description, description)
        self.assertEqual(28, len(value))
        return 7

    def mount(self, request, description, target_fd):
        self.calls.append('mount')
        self.assertEqual(self.request, request)
        self.assertEqual(317, target_fd)
        return 0

    def run_mount(self):
        return self.worker.run(self.request, self.description, self.key, target_fd=317, timeout=1)

    def test_exact_private_sequence_and_buffers_retire(self):
        self.assertIsNone(self.run_mount())
        self.assertEqual(['key', 'mount'], self.calls)
        self.assertEqual({}, self.worker._PENDING)
        self.assertEqual(bytearray(), self.pending[0].args[1]['key'])

    def test_expiry_before_worker_entry_forbids_even_key(self):
        self.autorun = False
        self.wait_hook = lambda: setattr(self, 'now', 12)
        self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual(1, len(self.worker._PENDING))
        self.pending[0].complete()
        self.assertEqual([], self.calls)
        self.assertEqual(1, len(self.worker._PENDING))
        self.worker._retire_finished()
        self.assertEqual({}, self.worker._PENDING)

    def test_expiry_after_key_forbids_mount(self):
        def add(description, key):
            self.add_key(description, key)
            self.now = 12
            return 7
        self.stub_out('nova.privsep.ceph_mount_worker._add_key', add)
        self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual(['key'], self.calls)

    def test_mount_entry_wins_expiry_without_second_effect_or_success(self):
        def mount(request, description, target_fd):
            self.mount(request, description, target_fd)
            self.now = 12
            return 0
        self.stub_out('nova.privsep.ceph_mount_worker._mount', mount)
        self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual(['key', 'mount'], self.calls)
        self.assertEqual({}, self.worker._PENDING)

    def test_ambiguous_add_key_has_no_mount_and_fixed_error(self):
        def add(*args):
            raise RuntimeError(self.key)
        self.stub_out('nova.privsep.ceph_mount_worker._add_key', add)
        error = self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertNotIn(self.key, str(error))
        self.assertEqual([], self.calls)

    def test_capacity_reserved_before_thread_and_fork_does_not_adopt(self):
        self.autorun = False
        self.wait_hook = lambda: setattr(self, 'now', self.now + 2)
        with mock.patch.object(self.worker, 'CAPACITY', 1):
            self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
            self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual(1, len(self.pending))
        inherited = self.pending[0]
        self.worker._after_fork()
        self.assertEqual(bytearray(), inherited.args[1]['key'])
        inherited.complete()
        self.assertEqual([], self.calls)

    def test_key_framing_rejects_unknown_trailing_and_wrong_lengths(self):
        for raw in (struct.pack('<HIIH', 0, 0, 0, 16) + b'x' * 16,
                    struct.pack('<HIIH', 1, 0, 0, 15) + b'x' * 15,
                    struct.pack('<HIIH', 1, 0, 0, 16) + b'x' * 17):
            with self.subTest(raw_length=len(raw)):
                self.key = base64.b64encode(raw).decode()
                self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual([], self.pending)

    def test_start_error_closes_pre_mount_handshake_for_late_thread(self):
        def start(thread):
            self.pending.append(thread)
            raise RuntimeError('thread start result lost')
        with mock.patch.object(self.worker.threading.Thread, 'start', start):
            self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.pending[0].complete()
        self.assertEqual([], self.calls)

    def test_registry_stays_until_native_thread_has_exited(self):
        self.on_done = lambda: self.assertEqual(1, len(self.worker._PENDING))
        self.run_mount()
        self.assertEqual({}, self.worker._PENDING)

    def test_native_abi_uses_private_thread_keyring_and_one_mount(self):
        import ctypes
        libc = mock.Mock()
        def syscall(number, kind, description, pointer, length, ring):
            self.assertEqual(248, number.value)
            self.assertEqual(b'ceph', kind.value)
            self.assertEqual(self.description.encode(), description.value)
            self.assertEqual(-1, ring.value)
            self.assertEqual(28, length.value)
            self.assertEqual(base64.b64decode(self.key),
                ctypes.string_at(pointer, length.value))
            return 8
        def mount(source, target, kind, flags, data):
            self.assertEqual(self.request['source'].encode(), source)
            self.assertEqual(b'/proc/self/fd/317', target)
            self.assertEqual(b'ceph', kind)
            self.assertEqual(0, flags)
            options = ctypes.string_at(data).decode()
            self.assertEqual('fsid=' + uuids.fsid + ',name=nova,key=' + self.description, options)
            self.assertNotIn(self.key, options)
            return 0
        libc.syscall.side_effect, libc.mount.side_effect = syscall, mount
        with mock.patch.object(self.worker, '_libc', return_value=libc):
            key = self.worker._key(self.key)
            self.assertEqual(8, self.real_add_key(self.description, key))
            self.assertEqual(0, self.real_mount(self.request, self.description, 317))
            self.worker._wipe(key)
        self.assertEqual(ctypes.c_long, libc.syscall.restype)
        self.assertEqual(ctypes.c_int, libc.mount.restype)
        self.assertEqual(1, libc.syscall.call_count)
        self.assertEqual(1, libc.mount.call_count)

    def test_final_page_limit_refuses_before_private_key_or_mount(self):
        self.request['options'] = ['snapdirname=' + 'x' * 4000]
        self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual([], self.calls)
        self.assertEqual({}, self.worker._PENDING)

    def test_new_mount_transport_refuses_remount_flags(self):
        self.request['flags'] = 32
        self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual([], self.calls)

    def test_fixed_native_mount_preserves_utf8_source_and_option_bytes(self):
        import ctypes
        libc = mock.Mock()
        self.request['source'] = '192.0.2.1:/каталог'
        self.request['options'] = ['snapdirname=снимки']
        def mount(source, target, kind, flags, data):
            self.assertEqual(self.request['source'].encode('utf-8'), source)
            self.assertEqual('snapdirname=снимки,name=nova,key=' + self.description,
                             ctypes.string_at(data).decode('utf-8'))
            return 0
        libc.mount.side_effect = mount
        with mock.patch.object(self.worker, '_libc', return_value=libc):
            self.assertEqual(0, self.real_mount(self.request, self.description, 317))

    def test_raw_auth_option_cannot_reach_kernel_even_if_later_key_would_override(self):
        self.request['options'] = ['snapdirname=x,secret=CANARY']
        error = self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual([], self.calls)
        self.assertNotIn('CANARY', str(error))

    def test_timeout_keeps_target_fd_until_late_worker_retires(self):
        self.autorun = False
        self.wait_hook = lambda: setattr(self, 'now', 12)
        self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertEqual([], self.closed)
        self.pending[0].complete()
        self.assertEqual([317], self.closed)
        self.assertEqual([], self.calls)
        self.worker._retire_finished()
        self.assertEqual({}, self.worker._PENDING)

    def test_fork_closes_only_inherited_local_target_descriptor(self):
        self.autorun = False
        self.wait_hook = lambda: setattr(self, 'now', 12)
        self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.worker._after_fork()
        self.assertEqual([317], self.closed)
        self.pending[0].complete()
        self.assertEqual([317], self.closed)
        self.assertEqual([], self.calls)

    def test_constructor_failure_retires_only_unstarted_private_reservation(self):
        with mock.patch.object(self.worker.threading, 'Thread', side_effect=RuntimeError(self.key)):
            error = self.assertRaises(exception.DeviceMutationConflict, self.run_mount)
        self.assertNotIn(self.key, str(error))
        self.assertEqual({}, self.worker._PENDING)
        self.assertEqual([317], self.closed)
        self.assertEqual([], self.calls)
