# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Actual private provenance with fake fgetxattr/FDs; no native xattr reads."""
import copy
import errno
import importlib
from types import SimpleNamespace
import unittest
from unittest import mock

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_loader as loader
from os_brick.privileged import ordinary_connector_search as paths
from os_brick.tests.privileged import test_ordinary_connector_environment as peer


class SecurityTest(unittest.TestCase):
    def fixture(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_security')
        env, nodes, fds, calls, expected, array = peer.EnvironmentTest.fixture(self)
        state = dict(errno=999, result=-1, error=errno.ENODATA, calls=[], events=[])
        class Function:
            def __call__(self, *args):
                state['events'].append(('call', state['errno']))
                state['calls'].append(args)
                state['errno'] = state['error']
                if state.get('after') is not None:
                    state['after']()
                return state['result']
        library = SimpleNamespace(fgetxattr=Function())
        def load(name, **kwargs):
            state['events'].append(('load', name, kwargs))
            return library
        def set_errno(value):
            state['events'].append(('set', value))
            state['errno'] = value
        def get_errno():
            state['events'].append(('get', state['errno']))
            return state['errno']
        self.enterContext(mock.patch.object(native.ctypes, 'CDLL', load))
        self.enterContext(mock.patch.object(native.ctypes, 'set_errno', set_errno))
        self.enterContext(mock.patch.object(native.ctypes, 'get_errno', get_errno))
        return native, env, nodes, fds, calls, expected, array, state, library

    def test_exact_held_main_fd_absence_and_private_fixed_facade(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        entered = []
        with paths.selected_nvme(expected) as selected:
            with loader.observe(selected) as files:
                with env.observe(selected, files) as environment:
                    main = paths._selection(selected)['held'].readable
                    with native.observe(selected, files, environment) as held:
                        entered.append(True)
                        held.check()
                        representation = repr(held)
        self.assertEqual([True], entered)
        self.assertEqual([(main, b'security.capability', None, 0)] * 3, state['calls'])
        self.assertEqual([('load', None, {'use_errno': True})],
                         [event for event in state['events'] if event[0] == 'load'])
        self.assertEqual([('call', 0)] * 3,
                         [event for event in state['events'] if event[0] == 'call'])
        self.assertEqual((native.ctypes.c_int, native.ctypes.c_char_p,
                          native.ctypes.c_void_p, native.ctypes.c_size_t),
                         library.fgetxattr.argtypes)
        self.assertIs(native.ctypes.c_ssize_t, library.fgetxattr.restype)
        self.assertNotIn(str(main), representation)
        self.assertFalse(hasattr(held, 'take'))
        self.assertEqual({}, fds)

    def test_present_empty_other_errno_and_malformed_never_yield(self):
        for result, error in ((0, errno.ENODATA), (20, 0), (-1, 0),
                              (-1, errno.EACCES), (-1, errno.ENOTSUP),
                              (-1, errno.EINTR), (-2, errno.ENODATA),
                              (False, errno.ENODATA), ('-1', errno.ENODATA),
                              (-1, True)):
            with self.subTest(result=result, error=error):
                native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
                state.update(result=result, error=error)
                entered = []
                def run():
                    with paths.selected_nvme(expected) as selected:
                        with loader.observe(selected) as files:
                            with env.observe(selected, files) as environment:
                                with native.observe(selected, files, environment):
                                    entered.append(True)
                self.assertRaises(origin.ObservationIncomplete, run)
                self.assertEqual(1, len(state['calls']))
                self.assertEqual([], entered)
                self.assertEqual({}, fds)

    def test_failed_xattr_does_not_leak_error_or_retry(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        entered = []
        def fail():
            raise OSError('PRIVATE-XATTR-DETAIL')
        state['after'] = fail
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with env.observe(selected, files) as environment:
                        with native.observe(selected, files, environment):
                            entered.append(True)
        with self.assertRaises(origin.ObservationIncomplete) as error:
            run()
        self.assertNotIn('PRIVATE', str(error.exception))
        self.assertIsNone(error.exception.__cause__)
        self.assertEqual(1, len(state['calls']))
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_descriptor_metadata_change_during_xattr_refuses_before_yield(self):
        for change in ('mode', 'inode'):
            native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
            entered, changed = [], []
            def drift():
                main = state['calls'][-1][0]
                if change == 'mode':
                    fds[main][1]['mode'] = 0o104755
                else:
                    fds[main][1]['ino'] += 1
                changed.append(change)
            state['after'] = drift
            def run():
                with paths.selected_nvme(expected) as selected:
                    with loader.observe(selected) as files:
                        with env.observe(selected, files) as environment:
                            with native.observe(selected, files, environment):
                                entered.append(True)
            self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([change], changed)
            self.assertEqual(1, len(state['calls']))
            self.assertEqual([], entered)
            self.assertEqual({}, fds)

    def test_capability_appearing_after_initial_observation_is_sticky(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        entered, refused = [], []
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with env.observe(selected, files) as environment:
                        with native.observe(selected, files, environment) as held:
                            entered.append(True)
                            state.update(result=20, error=0)
                            try:
                                held.check()
                            except origin.ObservationIncomplete:
                                refused.append(True)
                            state.update(result=-1, error=errno.ENODATA)
                            held.check()
        self.assertRaises(origin.ObservationIncomplete, run)
        self.assertEqual([True], entered)
        self.assertEqual([True], refused)
        self.assertEqual(2, len(state['calls']))
        self.assertEqual({}, fds)

    def test_copy_forgery_closed_and_repeat_have_no_xattr_authority(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        refused = []
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with env.observe(selected, files) as environment:
                        with native.observe(selected, files, environment) as held:
                            for fake in (copy.copy(held), object.__new__(type(held))):
                                self.assertRaises(origin.ObservationIncomplete, fake.check)
                                refused.append(True)
                        before = len(state['calls'])
                        try:
                            with native.observe(selected, files, environment):
                                self.fail('repeated security lifetime')
                        except origin.ObservationIncomplete:
                            refused.append(True)
                        self.assertEqual(before, len(state['calls']))
        self.assertRaises(origin.ObservationIncomplete, run)
        self.assertEqual([True] * 3, refused)
        self.assertEqual(2, len(state['calls']))
        self.assertEqual({}, fds)

    def test_foreign_environment_is_not_the_selected_loader_context(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        reached, entered = [], []
        def run():
            with paths.selected_nvme(expected) as first:
                with loader.observe(first) as first_files:
                    with env.observe(first, first_files) as first_env:
                        with paths.selected_nvme(expected) as second:
                            with loader.observe(second) as second_files:
                                with env.observe(second, second_files):
                                    reached.append(True)
                                    with native.observe(second, second_files, first_env):
                                        entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, run)
        self.assertEqual([True], reached)
        self.assertEqual([], entered)
        self.assertEqual([], state['calls'])
        self.assertEqual({}, fds)

    def test_taken_selection_cannot_begin_security_observation(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        taken, entered = [], []
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with env.observe(selected, files) as environment:
                        taken.append(selected.take(expected))
                        with native.observe(selected, files, environment):
                            entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, run)
        self.assertEqual(1, len(taken))
        self.assertEqual([], entered)
        self.assertEqual([], state['calls'])
        self.assertEqual({}, fds)

    def test_pid_thread_and_incarnation_drift_precede_another_xattr(self):
        for kind in ('pid', 'thread', 'incarnation'):
            native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
            reached, refused = [], []
            def run():
                with paths.selected_nvme(expected) as selected:
                    with loader.observe(selected) as files:
                        with env.observe(selected, files) as environment:
                            with native.observe(selected, files, environment) as held:
                                if kind == 'pid':
                                    patch = mock.patch.object(paths.os, 'getpid', return_value=expected['pid'] + 1)
                                elif kind == 'thread':
                                    thread = paths.threading.get_native_id()
                                    patch = mock.patch.object(paths.threading, 'get_native_id', return_value=thread + 1)
                                else:
                                    patch = mock.patch.object(origin, '_INCARNATION', ('foreign',))
                                with patch:
                                    reached.append(kind)
                                    try:
                                        held.check()
                                    except origin.ObservationIncomplete:
                                        refused.append(kind)
            self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([kind], reached)
            self.assertEqual([kind], refused)
            self.assertEqual(1, len(state['calls']))
            self.assertEqual({}, fds)

    def test_closed_environment_rejects_before_xattr_and_all_handles_close(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        selection_cm = paths.selected_nvme(expected)
        selected = selection_cm.__enter__()
        loader_cm = loader.observe(selected)
        files = loader_cm.__enter__()
        env_cm = env.observe(selected, files)
        environment = env_cm.__enter__()
        security_cm = native.observe(selected, files, environment)
        held = security_cm.__enter__()
        env_cm.__exit__(None, None, None)
        self.assertRaises(origin.ObservationIncomplete, held.check)
        self.assertEqual(1, len(state['calls']))
        for context in (security_cm, loader_cm, selection_cm):
            self.assertRaises(origin.ObservationIncomplete, context.__exit__, None, None, None)
        self.assertEqual({}, fds)
        self.assertRaises(origin.ObservationIncomplete, held.check)

    def test_initial_setid_or_writable_main_never_reaches_xattr(self):
        for mode in (0o104755, 0o102755, 0o100777):
            native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
            nodes['/usr/bin/nvme']['mode'] = mode
            entered = []
            def run():
                with paths.selected_nvme(expected) as selected:
                    with loader.observe(selected) as files:
                        with env.observe(selected, files) as environment:
                            with native.observe(selected, files, environment):
                                entered.append(True)
            self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([], entered)
            self.assertEqual([], state['calls'])
            self.assertEqual({}, fds)

    def test_main_readable_is_not_reopened_and_no_security_fd_is_owned(self):
        native, env, nodes, fds, calls, expected, array, state, library = self.fixture()
        with paths.selected_nvme(expected) as selected:
            with loader.observe(selected) as files:
                with env.observe(selected, files) as environment:
                    main = paths._selection(selected)['held']
                    pinned, readable = main.program, main.readable
                    before, position, live = len(calls), fds[readable][2], set(fds)
                    with native.observe(selected, files, environment):
                        inside = set(fds)
                    after = set(fds)
                    observed_position = fds[readable][2]
                    interval = calls[before:]
        self.assertEqual(live, inside)
        self.assertEqual(live, after)
        self.assertEqual(position, observed_position)
        self.assertNotIn(('open', '/proc/thread-self/fd/' + str(pinned)), interval)
        self.assertEqual([(readable, b'security.capability', None, 0)] * 2, state['calls'])
        self.assertEqual({}, fds)
