# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed process mechanics: actual held contexts, fake OS/Popen only."""
import contextlib
import importlib
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from nova import exception
from nova.compute import mutation_native
from os_brick.privileged import ordinary_connector_environment as environment
from os_brick.privileged import ordinary_connector_loader as loader
from os_brick.privileged import ordinary_connector_search as paths
from os_brick.tests.privileged import test_ordinary_connector_security as peer


class ProcessTest(unittest.TestCase):
    def fixture(self):
        native = importlib.import_module('nova.virt.libvirt.ordinary_connector_process')
        security, env, nodes, fds, calls, expected, array, xattr, library = peer.SecurityTest.fixture(self)
        state = dict(events=[], chunks={9002: [b'VERSION', b''], 9003: [b'']},
                     status=0, polls=0, clock=0.0)
        class Pipe:
            def __init__(self, fd):
                self.fd = fd
            def fileno(self):
                return self.fd
            def close(self):
                state['events'].append(('close', self.fd))
                if state.get('close_error') == self.fd:
                    raise OSError('PRIVATE-PIPE-CLOSE')
        process = SimpleNamespace(pid=878, returncode=None, stdin=Pipe(9001),
                                  stdout=Pipe(9002), stderr=Pipe(9003))
        def spawn(*args, **kwargs):
            state['events'].append(('spawn', args, kwargs))
            return process
        def waitpid(pid, flags):
            state['events'].append(('waitpid', pid, flags))
            state['polls'] += 1
            if state.get('wait_error') is not None:
                raise state['wait_error']
            if 'wait_reply' in state:
                return state['wait_reply']
            return (0, 0) if state['polls'] == 1 else (pid, state['status'])
        def read(fd, count):
            state['events'].append(('read', fd, count))
            return state['chunks'][fd].pop(0)
        class Selector:
            def __init__(self):
                self.items = {}
            def fileno(self):
                return 9004
            def register(self, pipe):
                self.items[pipe.fileno()] = SimpleNamespace(fd=pipe.fileno(), fileobj=pipe)
            def get_map(self):
                return self.items
            def select(self, delay):
                return [(key, 1) for key in list(self.items.values())]
            def unregister(self, pipe):
                return self.items.pop(pipe.fileno())
            def close(self):
                state['events'].append(('close', 9004))
                if state.get('close_error') == 9004:
                    raise OSError('PRIVATE-SELECTOR-CLOSE')
        fake_os = SimpleNamespace(getpid=os.getpid, WNOHANG=os.WNOHANG,
            WIFEXITED=os.WIFEXITED, WEXITSTATUS=os.WEXITSTATUS,
            WIFSIGNALED=os.WIFSIGNALED, WTERMSIG=os.WTERMSIG,
            waitpid=waitpid, read=read,
            set_blocking=lambda fd, value: state['events'].append(('blocking', fd, value)),
            close=lambda fd: state['events'].append(('raw-close', fd)))
        self.enterContext(mock.patch.object(native, 'os', fake_os))
        self.enterContext(mock.patch.object(native.subprocess, 'Popen', spawn))
        self.enterContext(mock.patch.object(native, '_Selector', Selector))
        self.enterContext(mock.patch.object(native.time, 'monotonic', lambda: state['clock']))
        self.enterContext(mock.patch.object(native, '_PENDING', {}))
        self.enterContext(mock.patch.object(native, '_INHERITED', []))
        scope = mutation_native.NativeControl()
        scope._started, scope._workers = True, 1
        return native, security, env, nodes, fds, calls, expected, scope, state, process

    def test_actual_held_contexts_fixed_args_and_own_waitpid_not_popen_poll(self):
        native, security, env, nodes, fds, calls, expected, scope, state, process = self.fixture()
        with paths.selected_nvme(expected) as selected:
            with loader.observe(selected) as files:
                with environment.observe(selected, files) as context:
                    with security.observe(selected, files, context) as guarded:
                        main = paths._selection(selected)['held'].readable
                        cwd = environment._CONTEXTS[context].cwd
                        entry = native._Entry(scope, expected)
                        native._PENDING[entry.token] = entry
                        entry.selected, entry.context, entry.security = selected, context, guarded
                        result = native._child(entry)
        self.assertEqual(dict(version=1, exit_code=0, stdout=b'VERSION'), result)
        spawned = [row for row in state['events'] if row[0] == 'spawn']
        self.assertEqual(1, len(spawned))
        self.assertEqual((['nvme', 'version'],), spawned[0][1])
        self.assertEqual(dict(executable='/proc/self/fd/' + str(main),
            cwd='/proc/self/fd/' + str(cwd), pass_fds=(main,), env=None,
            shell=False, close_fds=True, restore_signals=True,
            stdin=native.subprocess.PIPE, stdout=native.subprocess.PIPE,
            stderr=native.subprocess.PIPE), spawned[0][2])
        self.assertEqual([('waitpid', 878, os.WNOHANG)] * 2,
                         [row for row in state['events'] if row[0] == 'waitpid'])
        self.assertEqual(0, process.returncode)
        self.assertEqual([('close', fd) for fd in (9001, 9003, 9002, 9004)],
                         [row for row in state['events'] if row[0] == 'close'])
        self.assertEqual({}, fds)

    @contextlib.contextmanager
    def prepared(self):
        # Mechanics only: fixture creates the private entry. The subsequent
        # owner-integration tests must use actual Owned, never this helper.
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        with paths.selected_nvme(expected) as selected:
            with loader.observe(selected) as files:
                with environment.observe(selected, files) as context:
                    with security.observe(selected, files, context) as guarded:
                        entry = native._Entry(scope, expected)
                        native._PENDING[entry.token] = entry
                        entry.selected, entry.context, entry.security = selected, context, guarded
                        yield values + (entry,)

    def test_echild_is_unknown_without_popen_synthetic_success(self):
        with self.prepared() as values:
            native, security, env, nodes, fds, calls, expected, scope, state, process, entry = values
            state['wait_error'] = ChildProcessError('PRIVATE-ECHILD')
            with self.assertRaises(exception.DeviceMutationConflict) as captured:
                native._child(entry)
            retained = bool(fds)
            self.assertTrue(entry.unknown)
            self.assertTrue(scope.uncertain)
            self.assertIsNone(process.returncode)
            self.assertEqual(1, len([row for row in state['events'] if row[0] == 'spawn']))
            self.assertEqual([('waitpid', 878, os.WNOHANG)],
                             [row for row in state['events'] if row[0] == 'waitpid'])
            self.assertEqual([('close', 9001)], [row for row in state['events'] if row[0] == 'close'])
        self.assertNotIn('PRIVATE', str(captured.exception))
        self.assertTrue(retained)  # All context closures here are test-only fake cleanup.

    def test_settled_nonzero_and_signal_are_distinct(self):
        with self.prepared() as values:
            native, security, env, nodes, fds, calls, expected, scope, state, process, entry = values
            state['status'] = 7 << 8
            result = native._child(entry)
            self.assertEqual(7, result['exit_code'])
            self.assertEqual(7, process.returncode)
            self.assertFalse(scope.uncertain)
        with self.prepared() as values:
            native, security, env, nodes, fds, calls, expected, scope, state, process, entry = values
            state['status'] = 15
            self.assertRaises(exception.DeviceMutationConflict, native._child, entry)
            self.assertEqual(-15, process.returncode)
            self.assertTrue(entry.unknown)
            self.assertEqual(bytearray(), entry.output)
            self.assertEqual('closed', entry.records['selector']['state'])

    def test_malformed_waitpid_results_never_become_exit_zero(self):
        for reply in ((True, 0), (0, 1), (879, 0), (878, True),
                      (878, -1), (878, 0x10000), (878, 0x137f), [878, 0]):
            with self.subTest(reply=reply):
                refused, returned = [], []
                with self.prepared() as values:
                    native, security, env, nodes, fds, calls, expected, scope, state, process, entry = values
                    state['wait_reply'] = reply
                    try:
                        returned.append(native._child(entry))
                    except exception.DeviceMutationConflict:
                        refused.append(True)
                self.assertEqual([True], refused)
                self.assertEqual([], returned)
                self.assertIsNone(process.returncode)
                self.assertTrue(entry.unknown)
                self.assertEqual(1, state['polls'])

    def test_stdout_and_stderr_overflow_drain_but_never_publish(self):
        for fd in (9002, 9003):
            with self.prepared() as values:
                native, security, env, nodes, fds, calls, expected, scope, state, process, entry = values
                state['chunks'][fd] = [b'x' * 4096, b'x', b'']
                self.assertRaises(exception.DeviceMutationConflict, native._child, entry)
                self.assertTrue(entry.unknown)
                self.assertEqual(0, process.returncode)
                self.assertEqual(bytearray(), entry.output)
                self.assertEqual('closed', entry.records['selector']['state'])
                self.assertEqual(1, len([row for row in state['events'] if row[0] == 'spawn']))

    def test_pipe_and_selector_close_loss_never_retry_or_publish(self):
        for fd in (9001, 9002, 9003, 9004):
            with self.prepared() as values:
                native, security, env, nodes, fds, calls, expected, scope, state, process, entry = values
                state['close_error'] = fd
                self.assertRaises(exception.DeviceMutationConflict, native._child, entry)
                self.assertEqual(1, state['events'].count(('close', fd)))
                self.assertEqual('close-started', next(item['state'] for item in entry.records.values() if item['fd'] == fd))
                self.assertTrue(scope.uncertain)
                self.assertRaises(exception.DeviceMutationConflict, native._child, entry)
                self.assertEqual(1, len([row for row in state['events'] if row[0] == 'spawn']))
                self.assertEqual(1, state['events'].count(('close', fd)))

    def test_native_modules_are_original_not_eventlet_patched(self):
        from eventlet import patcher
        native = importlib.import_module('nova.virt.libvirt.ordinary_connector_process')
        self.assertIs(patcher.original('os'), native.os)
        self.assertIs(patcher.original('time'), native.time)
        self.assertIs(patcher.original('select'), native.select)

    def test_foreign_incarnation_unknown_does_not_touch_inherited_scope_lock(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        entry = native._Entry(scope, expected)
        native._PENDING[entry.token] = entry
        entry.incarnation = ('old-process',)
        touched = []
        scope._lock.acquire()
        try:
            with mock.patch.object(scope, 'mark_incomplete', side_effect=lambda: touched.append(True)):
                native._unknown(entry)
        finally:
            scope._lock.release()
        self.assertEqual([], touched)

    def test_fixed_selector_binds_original_epoll_without_selectors_reimport(self):
        from eventlet import patcher
        native = importlib.import_module('nova.virt.libvirt.ordinary_connector_process')
        self.assertIs(patcher.original('select'), native.select)
        calls = []
        class Epoll:
            def fileno(self):
                return 501
            def register(self, fd, flags):
                calls.append(('register', fd, flags))
            def unregister(self, fd):
                calls.append(('unregister', fd))
            def poll(self, delay, maximum):
                calls.append(('poll', delay, maximum))
                return [(500, 16)]
            def close(self):
                calls.append(('close',))
        def create(*args):
            calls.append(('create', args))
            return Epoll()
        fake = SimpleNamespace(epoll=create, EPOLL_CLOEXEC=0x80000,
                               EPOLLIN=1, EPOLLHUP=16, EPOLLERR=8)
        pipe = SimpleNamespace(fileno=lambda: 500)
        with mock.patch.object(native, 'select', fake):
            selector = native._Selector()
            selector.register(pipe)
            events = selector.select(0.05)
            selector.unregister(pipe)
            remaining = dict(selector.get_map())
            self.assertEqual(501, selector.fileno())
            selector.close()
        self.assertEqual({}, remaining)
        self.assertEqual(500, events[0][0].fd)
        self.assertIs(pipe, events[0][0].fileobj)
        self.assertEqual([('create', (-1, 0x80000)), ('register', 500, 25),
                          ('poll', 0.05, 2), ('unregister', 500), ('close',)], calls)

    def test_retained_worker_owns_contexts_and_waits_for_owner_ready(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        entry = native._register(scope, expected)
        self.assertEqual(2, scope._workers)
        entry.start_returned = True
        thread = native.threading.Thread(target=native._worker, args=(entry,), daemon=True)
        entry.thread = thread
        thread.start()
        try:
            self.assertTrue(entry.signal.wait(2))
            self.assertTrue(entry.ready)
            self.assertFalse(entry.done)
            self.assertTrue(fds)
            self.assertEqual([], [row for row in state['events'] if row[0] == 'spawn'])
            with native._LOCK:
                entry.permitted = True
            entry.signal.set()
            thread.join(2)
        finally:
            if thread.is_alive():
                native._unknown(entry)
                entry.signal.set()
                thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertTrue(entry.done)
        self.assertTrue(entry.closed)
        self.assertEqual(dict(version=1, origin=expected, present=True), entry.result)
        self.assertEqual(1, scope._workers)
        self.assertEqual({}, fds)
        self.assertEqual(1, len([row for row in state['events'] if row[0] == 'spawn']))

    def start_worker(self, native, scope, expected):
        entry = native._register(scope, expected)
        entry.start_returned = True
        entry.permitted = True  # Mechanics-only owner rendezvous leaf.
        entry.thread = native.threading.Thread(target=native._worker, args=(entry,), daemon=True)
        entry.thread.start()
        return entry

    def dispose_fake_quarantine(self, native, entry):
        # Fixture-only process-restart simulation: no real child/FD exists.
        # Never use this cleanup as evidence that production may retire UNKNOWN.
        with mock.patch.object(paths.threading, 'get_native_id', return_value=entry.thread.native_id):
            if entry.stack is not None:
                entry.stack.close()
        entry.registration.__exit__(None, None, None)
        native._PENDING.pop(entry.token, None)

    def test_blocked_preflight_retains_registration_and_never_spawns_after_timeout(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        reached, resume = native.threading.Event(), native.threading.Event()
        observe = loader.observe
        @contextlib.contextmanager
        def blocked(selected):
            reached.set()
            if not resume.wait(2):
                raise TimeoutError('fixture failed to release')
            with observe(selected) as held:
                yield held
        with mock.patch.object(loader, 'observe', blocked):
            entry = self.start_worker(native, scope, expected)
            try:
                self.assertTrue(reached.wait(2))
                self.assertEqual(2, scope._workers)
                self.assertTrue(fds)
                state['clock'] = 31
                native._unknown(entry)
                self.assertTrue(entry.thread.is_alive())
            finally:
                resume.set()
                entry.thread.join(2)
        self.assertFalse(entry.thread.is_alive())
        self.assertTrue(entry.closed)
        self.assertTrue(entry.unknown)
        self.assertIsNone(entry.result)
        self.assertEqual(1, scope._workers)
        self.assertEqual({}, fds)
        self.assertEqual([], [row for row in state['events'] if row[0] == 'spawn'])

    def test_blocked_popen_late_success_is_drained_without_result(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        reached, resume = native.threading.Event(), native.threading.Event()
        spawn = native.subprocess.Popen
        def blocked(*args, **kwargs):
            reached.set()
            if not resume.wait(2):
                raise TimeoutError('fixture failed to release')
            return spawn(*args, **kwargs)
        with mock.patch.object(native.subprocess, 'Popen', blocked):
            entry = self.start_worker(native, scope, expected)
            try:
                self.assertTrue(reached.wait(2))
                self.assertEqual(2, scope._workers)
                self.assertTrue(fds)
                state['clock'] = 31
                native._unknown(entry)
                self.assertTrue(entry.thread.is_alive())
                self.assertFalse(entry.done)
            finally:
                resume.set()
                entry.thread.join(2)
        self.assertFalse(entry.thread.is_alive())
        self.assertTrue(entry.closed)
        self.assertTrue(entry.unknown)
        self.assertIsNone(entry.result)
        self.assertEqual(0, process.returncode)
        self.assertEqual(1, scope._workers)
        self.assertEqual({}, fds)
        self.assertIs(native._PENDING[entry.token], entry)
        self.assertEqual(1, len([row for row in state['events'] if row[0] == 'spawn']))

    def test_popen_missing_handle_preserves_full_known_graph_and_capacity(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        reached = []
        def missing(*args, **kwargs):
            reached.append(True)
            raise OSError('PRIVATE-CONSTRUCTOR-LOSS')
        with mock.patch.object(native.subprocess, 'Popen', missing):
            entry = self.start_worker(native, scope, expected)
            entry.thread.join(2)
        try:
            self.assertEqual([True], reached)
            self.assertFalse(entry.thread.is_alive())
            self.assertTrue(entry.done)
            self.assertFalse(entry.closed)
            self.assertTrue(entry.unknown)
            self.assertIsNone(entry.result)
            self.assertIsNone(entry.process)
            self.assertTrue(fds)
            self.assertEqual(2, scope._workers)
            self.assertIs(native._PENDING[entry.token], entry)
            with mock.patch.object(native, 'CAPACITY', 1):
                self.assertRaises(exception.DeviceMutationConflict, native._register, scope, expected)
        finally:
            self.dispose_fake_quarantine(native, entry)
        self.assertEqual({}, fds)

    def test_unknown_between_final_check_and_publication_cannot_store_late_result(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        changed, holder = [], []
        check = scope.check_native
        def late():
            check()
            if holder and holder[0].closed:
                changed.append(True)
                native._unknown(holder[0])
        entry = native._register(scope, expected)
        holder.append(entry)
        entry.start_returned = entry.permitted = True
        with mock.patch.object(scope, 'check_native', late):
            entry.thread = native.threading.Thread(target=native._worker, args=(entry,), daemon=True)
            entry.thread.start()
            entry.thread.join(2)
        self.assertEqual([True], changed)
        self.assertFalse(entry.thread.is_alive())
        self.assertTrue(entry.closed)
        self.assertTrue(entry.unknown)
        self.assertIsNone(entry.result)
        self.assertEqual({}, fds)

    def test_unknown_after_completed_worker_clears_unconsumed_private_result(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        entry = self.start_worker(native, scope, expected)
        entry.thread.join(2)
        before = entry.result
        native._unknown(entry)
        self.assertEqual(dict(version=1, origin=expected, present=True), before)
        self.assertTrue(entry.unknown)
        self.assertIsNone(entry.result)
        self.assertEqual({}, fds)

    def test_fork_quarantines_known_graph_and_closes_only_recorded_open_raw_fds(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        entry = native._Entry(scope, expected)
        native._PENDING[entry.token] = entry
        entry.process = process
        entry.stack = object()
        entry.records = {
            'stdin': dict(fd=9001, state='closed', value=process.stdin),
            'stdout': dict(fd=9002, state='open', value=process.stdout),
            'stderr': dict(fd=9003, state='close-started', value=process.stderr)}
        previous = native._INCARNATION
        previous_lock = native._LOCK
        with mock.patch.object(native, '_INCARNATION', previous):
            native._before_fork()
            native._after_fork_child()
            self.assertNotEqual(previous, native._INCARNATION)
            self.assertEqual({}, native._PENDING)
            self.assertIsNot(previous_lock, native._LOCK)
            self.assertTrue(any(entry is item for item in native._INHERITED))
            self.assertIs(process, entry.process)
            self.assertIsNone(process.returncode)
            self.assertFalse(native._current(entry))
            previous_lock.release()  # Test simulation, not production child cleanup.
            self.assertRaises(exception.DeviceMutationConflict, native._child, entry)
        self.assertEqual([('raw-close', 9002)], state['events'])
        self.assertFalse(scope.uncertain)  # Never touch the inherited scope lock.

    def test_fork_parent_only_unlocks_and_keeps_every_descriptor(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        entry = native._Entry(scope, expected)
        native._PENDING[entry.token] = entry
        entry.records = {'stdout': dict(fd=9002, state='open', value=process.stdout)}
        lock = native._LOCK
        native._before_fork()
        native._after_fork_parent()
        self.assertIs(native._LOCK, lock)
        self.assertTrue(lock.acquire(False))
        lock.release()
        self.assertIs(native._PENDING[entry.token], entry)
        self.assertEqual([], state['events'])
        self.assertEqual([], native._INHERITED)

    def test_empty_fork_does_not_consume_capacity_and_quarantine_counts_entries(self):
        for number in (0, 2):
            values = self.fixture()
            native, security, env, nodes, fds, calls, expected, scope, state, process = values
            entries = [native._Entry(scope, expected) for unused in range(number)]
            for entry in entries:
                native._PENDING[entry.token] = entry
            old_lock = native._LOCK
            with mock.patch.object(native, '_INCARNATION', native._INCARNATION):
                native._before_fork()
                native._after_fork_child()
                old_lock.release()  # Test-only ordinary-fork simulation.
                count = len(native._INHERITED)
            self.assertEqual(number, count)
            self.assertEqual([], state['events'])

    def test_child_raw_close_error_is_recorded_once_with_known_graph_retained(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        entry = native._Entry(scope, expected)
        native._PENDING[entry.token] = entry
        entry.process = process
        entry.records = {'stdout': dict(fd=9002, state='open', value=process.stdout)}
        closed = []
        def lost(fd):
            closed.append(fd)
            raise OSError('PRIVATE-RAW-CLOSE')
        old_lock = native._LOCK
        with mock.patch.object(native, '_INCARNATION', native._INCARNATION), mock.patch.object(native.os, 'close', lost):
            native._before_fork()
            native._after_fork_child()
            old_lock.release()
            snapshot = entry.fork_snapshot
            native._after_fork_child()  # No old snapshot or numeric-FD retry.
        self.assertEqual([9002], closed)
        self.assertEqual([9002], snapshot['failed'])
        self.assertIs(entry, snapshot['entries'][0])
        self.assertIs(process, entry.process)
        self.assertEqual(1, len(native._INHERITED))
        self.assertEqual([], state['events'])

    def known_child_loss(self, failure):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        reached, release = native.threading.Event(), native.threading.Event()
        waits, reads = [], []
        def waitpid(pid, flags):
            waits.append((pid, flags, native.threading.get_native_id()))
            if release.is_set():
                return pid, 0
            native.time.sleep(0.002)
            return 0, 0
        def failed_read(fd, count):
            reads.append(fd)
            reached.set()
            raise OSError('PRIVATE-READ-FAILURE')
        failed = []
        def broken(*args, **kwargs):
            failed.append(failure)
            reached.set()
            raise OSError('PRIVATE-NATIVE-LOSS')
        with contextlib.ExitStack() as patches:
            patches.enter_context(mock.patch.object(native.os, 'waitpid', waitpid))
            if failure == 'read':
                patches.enter_context(mock.patch.object(native.os, 'read', failed_read))
            elif failure == 'selector':
                patches.enter_context(mock.patch.object(native._Selector, 'select', broken))
            elif failure == 'setup':
                patches.enter_context(mock.patch.object(native.os, 'set_blocking', broken))
            elif failure == 'close':
                patches.enter_context(mock.patch.object(process.stdin, 'close', broken))
            entry = self.start_worker(native, scope, expected)
            try:
                self.assertTrue(reached.wait(2))
                entry.thread.join(0.03)
                self.assertTrue(entry.thread.is_alive())
                self.assertTrue(entry.unknown)
                self.assertTrue(fds)
                self.assertEqual(2, scope._workers)
                self.assertIsNone(process.returncode)
            finally:
                release.set()
                entry.thread.join(2)
                self.assertFalse(entry.thread.is_alive())
                self.dispose_fake_quarantine(native, entry)
        self.assertEqual([9002] if failure == 'read' else [], reads)
        self.assertEqual([] if failure == 'read' else [failure], failed)
        # Failed drain/setup/close is never replayed.
        self.assertGreaterEqual(len(waits), 1 if failure in ('setup', 'close') else 2)
        self.assertEqual({entry.thread.native_id}, {row[2] for row in waits})
        self.assertEqual(0, process.returncode)
        self.assertIsNone(entry.result)
        self.assertTrue(entry.unknown)
        self.assertFalse(entry.closed)
        self.assertEqual({}, fds)

    def test_read_error_keeps_known_live_child_in_original_worker_until_own_reap(self):
        self.known_child_loss('read')

    def test_selector_error_keeps_known_live_child_without_poll_replay(self):
        self.known_child_loss('selector')

    def test_setup_error_keeps_known_live_child_without_setup_replay(self):
        self.known_child_loss('setup')

    def test_stdin_close_error_keeps_known_live_child_without_close_replay(self):
        self.known_child_loss('close')

    def test_post_child_current_program_dependency_and_origin_drift_prevent_result(self):
        for kind in ('main', 'dependency', 'origin'):
            with self.subTest(kind=kind):
                values = self.fixture()
                native, security, env, nodes, fds, calls, expected, scope, state, process = values
                changed = []
                spawn = native.subprocess.Popen
                def drift(*args, **kwargs):
                    child = spawn(*args, **kwargs)
                    if kind == 'origin':
                        paths.os.environ['PATH'] = '/changed'
                    else:
                        target = '/usr/bin/nvme' if kind == 'main' else '/usr/lib64/libc.so.6'
                        old = nodes[target]['data']
                        nodes[target]['data'] = old[:-1] + bytes((old[-1] ^ 1,))
                    changed.append(kind)
                    return child
                with mock.patch.object(native.subprocess, 'Popen', drift):
                    entry = self.start_worker(native, scope, expected)
                    entry.thread.join(2)
                try:
                    self.assertEqual([kind], changed)
                    self.assertFalse(entry.thread.is_alive())
                    self.assertEqual(0, process.returncode)
                    self.assertTrue(entry.unknown)
                    self.assertIsNone(entry.result)
                    self.assertIs(native._PENDING[entry.token], entry)
                    self.assertEqual({}, fds)
                finally:
                    self.dispose_fake_quarantine(native, entry)

    def test_security_recheck_after_ready_blocks_child_when_capability_appears(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        changed = []
        ready = native._await_permission
        def drift(entry):
            ready(entry)
            held = security._CONTEXTS[entry.security]
            held.runtime.call = lambda *args: 0
            changed.append(True)
        with mock.patch.object(native, '_await_permission', drift):
            entry = self.start_worker(native, scope, expected)
            entry.thread.join(2)
        try:
            self.assertEqual([True], changed)
            self.assertFalse(entry.thread.is_alive())
            self.assertEqual([], [row for row in state['events'] if row[0] == 'spawn'])
            self.assertTrue(entry.unknown)
            self.assertIsNone(entry.result)
            self.assertEqual({}, fds)
        finally:
            self.dispose_fake_quarantine(native, entry)

    def test_post_child_main_close_reply_loss_cannot_publish_or_release_registration(self):
        values = self.fixture()
        native, security, env, nodes, fds, calls, expected, scope, state, process = values
        closed = []
        close = paths.os.close
        main = []
        spawn = native.subprocess.Popen
        def capture(*args, **kwargs):
            main.append(kwargs['pass_fds'][0])
            return spawn(*args, **kwargs)
        def lost(fd):
            close(fd)
            if main and fd == main[0]:
                closed.append(fd)
                raise OSError('PRIVATE-COMMITTED-FD-CLOSE-LOSS')
        # ExitStack captures callback at open time, so install before worker.
        with mock.patch.object(paths.os, 'close', lost), mock.patch.object(native.subprocess, 'Popen', capture):
            entry = native._register(scope, expected)
            entry.start_returned = entry.permitted = True
            entry.thread = native.threading.Thread(target=native._worker, args=(entry,), daemon=True)
            entry.thread.start()
            entry.thread.join(2)
            try:
                self.assertEqual(1, len(closed))
                self.assertFalse(entry.thread.is_alive())
                self.assertEqual(0, process.returncode)
                self.assertTrue(entry.unknown)
                self.assertFalse(entry.closed)
                self.assertIsNone(entry.result)
                self.assertEqual(2, scope._workers)
                self.assertEqual({}, fds)
            finally:
                self.dispose_fake_quarantine(native, entry)
        self.assertEqual(1, len(closed))
