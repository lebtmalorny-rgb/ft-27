# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fake native-environ ABI and cwd; never reads this test process's environment."""
import copy
import importlib
from types import SimpleNamespace
import unittest
from unittest import mock

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_loader as loader
from os_brick.privileged import ordinary_connector_search as paths
from os_brick.tests.privileged import test_ordinary_connector_loader as peer


class NativeArray:
    def __init__(self, entries):
        self.entries = list(entries)
        self.calls = []
        self.address = 4096

    def base(self):
        self.calls.append(('base',))
        return self.address

    def pointer(self, index):
        self.calls.append(('pointer', index))
        return 8192 + index if index < len(self.entries) else None

    def length(self, pointer, limit):
        self.calls.append(('length', pointer, limit))
        data = self.entries[pointer - 8192]
        nul = data.find(b'\0', 0, limit)
        return limit if nul < 0 else nul

    def copy(self, pointer, length):
        self.calls.append(('copy', pointer, length))
        return self.entries[pointer - 8192][:length]


class EnvironmentTest(unittest.TestCase):
    def fixture(self, entries=None):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_environment')
        nodes, fds, calls, expected, verified = peer.LoaderTest.fixture(self)
        nodes['.'] = dict(dev=11, ino=300, mode=0o40755, magic=0x794c7630, uid=1001)
        stat = paths.os.fstat
        def fstat(fd):
            value = stat(fd)
            value.st_uid = fds[fd][1].get('uid', value.st_uid)
            return value
        paths.os.fstat = fstat
        array = NativeArray(entries if entries is not None else (
            b'PATH=/native-different/bin\0', b'LC_ALL=C\0', b'OPAQUE=\xff\xfe\0'))
        self.enterContext(mock.patch.object(loader, 'os', paths.os))
        self.enterContext(mock.patch.object(native, 'os', paths.os))
        self.enterContext(mock.patch.object(native, '_Runtime', return_value=array))
        return native, nodes, fds, calls, expected, array

    def test_actual_selection_loader_and_native_path_remain_distinct(self):
        native, nodes, fds, calls, expected, array = self.fixture()
        with paths.selected_nvme(expected) as selected:
            with loader.observe(selected) as files:
                with native.observe(selected, files) as held:
                    held.check()
                    representation = repr(held)
                    current = expected['path']
                    captured = native._CONTEXTS[held].snapshot[2]
        self.assertNotEqual('/native-different/bin', current)
        self.assertEqual(((b'PATH', b'/native-different/bin'), (b'LC_ALL', b'C'),
                          (b'OPAQUE', b'\xff\xfe')), captured)
        self.assertNotIn('native-different', representation)
        self.assertNotIn('OPAQUE', representation)
        self.assertTrue(any(call[0] == 'copy' for call in array.calls))
        self.assertEqual({}, fds)
        self.assertRaises(origin.ObservationIncomplete, held.check)

    def test_false_pointer_is_not_a_native_null_terminator(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_environment')
        array = NativeArray((b'A=x\0',))
        array.pointer = lambda index: False
        self.assertRaises(origin.ObservationIncomplete, native._capture, array)

    def test_entry_count_total_and_string_bounds_precede_copy(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_environment')
        array = NativeArray((b'A=' + b'x' * 65534,))
        self.assertRaises(origin.ObservationIncomplete, native._capture, array)
        self.assertFalse(any(call[0] == 'copy' for call in array.calls))
        entries = [b'K%02d=' % index + b'x' * 65531 + b'\0' for index in range(17)]
        array = NativeArray(entries[:16])
        self.assertEqual(16, len(native._capture(array)[2]))
        array = NativeArray(entries)
        self.assertRaises(origin.ObservationIncomplete, native._capture, array)
        self.assertEqual(16, sum(call[0] == 'copy' for call in array.calls))
        entries = [('K%d=x' % index).encode() + b'\0' for index in range(4097)]
        self.assertEqual(4096, len(native._capture(NativeArray(entries[:4096]))[2]))
        array = NativeArray(entries)
        self.assertRaises(origin.ObservationIncomplete, native._capture, array)
        self.assertEqual(4096, sum(call[0] == 'copy' for call in array.calls))
        self.assertEqual(4096, max(call[1] for call in array.calls if call[0] == 'pointer'))

    def test_exact_nul_first_equals_opaque_values_and_bad_names(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_environment')
        array = NativeArray((b'A=x=y\0UNREAD', b'EMPTY=\0', b'OPAQUE=\xff\xfe\0'))
        result = native._capture(array)
        self.assertEqual(((b'A', b'x=y'), (b'EMPTY', b''), (b'OPAQUE', b'\xff\xfe')), result[2])
        self.assertEqual(('copy', 8192, 6), next(call for call in array.calls if call[0] == 'copy'))
        self.assertEqual(3, max(call[1] for call in array.calls if call[0] == 'pointer'))
        for entries in ((b'A=x\0', b'A=y\0'), (b'=x\0',), (b'A-B=x\0',),
                        (b'9A=x\0',), (b'A\0',), (b'\xff=x\0',)):
            self.assertRaises(origin.ObservationIncomplete, native._capture, NativeArray(entries))

    def test_all_locale_categories_and_override_policy_use_native_values(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_environment')
        categories = ('COLLATE', 'CTYPE', 'MONETARY', 'NUMERIC', 'TIME', 'MESSAGES',
                      'PAPER', 'NAME', 'ADDRESS', 'TELEPHONE', 'MEASUREMENT', 'IDENTIFICATION')
        for category in categories:
            key = ('LC_' + category).encode()
            native._policy(((key, b'POSIX'), (b'LANG', b'C')))
            self.assertRaises(origin.ObservationIncomplete, native._policy,
                              ((key, b'C.UTF-8'), (b'LANG', b'C')))
            native._policy(((b'LC_ALL', b'C'), (key, b'C.UTF-8'), (b'LANG', b'OTHER')))
            self.assertRaises(origin.ObservationIncomplete, native._policy,
                              ((b'LC_ALL', b''), (key, b''), (b'LANG', b'C.UTF-8')))
        native._policy(())
        native._policy(((b'LC_ALL', b''), (b'LANG', b'')))
        for key in (b'LD_ASSUME_KERNEL', b'LD_PRELOAD', b'LD_LIBRARY_PATH', b'GLIBC_TUNABLES',
                    b'MALLOC_ARENA_MAX', b'LIBNVME_FORCE_4K', b'OPENSSL_ia32cap',
                    b'LOCPATH', b'GCONV_PATH'):
            self.assertRaises(origin.ObservationIncomplete, native._policy, ((key, b''),))

    def test_native_only_override_refuses_actual_context_before_yield(self):
        native, nodes, fds, calls, expected, array = self.fixture((b'LC_ALL=C\0', b'LD_ASSUME_KERNEL=\0'))
        self.assertNotIn('LD_ASSUME_KERNEL', paths.os.environ)
        reached, entered = [], []
        copy = array.copy
        def read(pointer, length):
            reached.append(True)
            return copy(pointer, length)
        array.copy = read
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with native.observe(selected, files):
                        entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, run)
        self.assertTrue(reached)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_same_size_values_array_order_and_cwd_drift_are_sticky(self):
        for kind in ('value', 'base', 'order', 'cwd'):
            native, nodes, fds, calls, expected, array = self.fixture()
            changed, refused = [], []
            def run():
                with paths.selected_nvme(expected) as selected:
                    with loader.observe(selected) as files:
                        with native.observe(selected, files) as held:
                            before = list(array.entries), array.address, nodes['.']
                            if kind == 'value':
                                array.entries[2] = b'OPAQUE=\xfe\xff\0'
                            elif kind == 'base':
                                array.address += 8
                            elif kind == 'order':
                                array.entries.reverse()
                            else:
                                nodes['.'] = dict(nodes['.'], ino=301)
                            changed.append(kind)
                            try:
                                held.check()
                            except origin.ObservationIncomplete:
                                refused.append(True)
                            array.entries, array.address, nodes['.'] = before
                            held.check()
            self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([kind], changed)
            self.assertEqual([True], refused)
            self.assertEqual({}, fds)

    def test_native_copy_failure_never_yields_or_leaks_private_text(self):
        native, nodes, fds, calls, expected, array = self.fixture()
        reached, entered = [], []
        def bad(pointer, length):
            reached.append(True)
            raise OSError('PRIVATE-NATIVE-ENVIRONMENT')
        array.copy = bad
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with native.observe(selected, files):
                        entered.append(True)
        with self.assertRaises(origin.ObservationIncomplete) as error:
            run()
        self.assertNotIn('PRIVATE', str(error.exception))
        self.assertIsNone(error.exception.__cause__)
        self.assertEqual([True], reached)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_last_native_capture_cwd_change_must_refuse_before_yield(self):
        native, nodes, fds, calls, expected, array = self.fixture()
        copied, changed, entered = [], [], []
        read = array.copy
        def later(pointer, length):
            value = read(pointer, length)
            copied.append(True)
            # Initial capture plus both capture passes of the initial check.
            if len(copied) == 9:
                nodes['.'] = dict(nodes['.'], ino=302)
                changed.append(True)
            return value
        array.copy = later
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with native.observe(selected, files):
                        entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, run)
        self.assertEqual([True], changed)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_cwd_registered_close_loss_keeps_all_provenance_incomplete(self):
        native, nodes, fds, calls, expected, array = self.fixture()
        target, closed, handles = [], [], []
        close = paths.os.close
        def closing(fd):
            fail = target and fd == target[0]
            close(fd)
            if fail:
                closed.append(fd)
                raise OSError('PRIVATE-CWD-CLOSE')
        def run():
            with paths.selected_nvme(expected) as selected:
                with loader.observe(selected) as files:
                    with native.observe(selected, files) as held:
                        handles.extend((selected, files, held))
                        target.append(native._CONTEXTS[held].cwd)
        with mock.patch.object(paths.os, 'close', closing):
            with self.assertRaises(origin.ObservationIncomplete) as error:
                run()
        self.assertNotIn('PRIVATE', str(error.exception))
        self.assertEqual(target, closed)
        self.assertEqual(1, len(closed))
        self.assertEqual({}, fds)
        self.assertRaises(origin.ObservationIncomplete, handles[0].info)
        self.assertRaises(origin.ObservationIncomplete, handles[1].check)
        self.assertRaises(origin.ObservationIncomplete, handles[2].check)

    def test_fixed_ctypes_facade_uses_bounded_c_functions_without_real_runtime(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_environment')
        array = NativeArray((b'A=x\0',))
        loaded, symbols = [], []
        class Function:
            def __call__(self, pointer, length):
                return array.length(pointer, length)
        library = SimpleNamespace(strnlen=Function())
        class Pointer:
            def __getitem__(self, index):
                return array.pointer(index)
        pointer = Pointer()
        class Binding:
            @staticmethod
            def in_dll(lib, name):
                if lib is not library or name != 'environ':
                    raise AssertionError('wrong fixed native binding')
                symbols.append(name)
                return pointer
        def load(name):
            loaded.append(name)
            return library
        def cast(value, kind):
            if value is not pointer or kind is not native.ctypes.c_void_p:
                raise AssertionError('wrong pointer interpretation')
            return SimpleNamespace(value=array.address)
        with mock.patch.object(native.ctypes, 'PyDLL', load), mock.patch.object(native.ctypes, 'POINTER', return_value=Binding), mock.patch.object(native.ctypes, 'cast', cast), mock.patch.object(native.ctypes, 'string_at', array.copy):
            runtime = native._Runtime()
            observed = native._capture(runtime)
        self.assertEqual(((b'A', b'x'),), observed[2])
        self.assertEqual([None], loaded)
        self.assertEqual(['environ'], symbols)
        self.assertEqual((native.ctypes.c_void_p, native.ctypes.c_size_t), library.strnlen.argtypes)
        self.assertIs(native.ctypes.c_size_t, library.strnlen.restype)
        self.assertEqual([('copy', 8192, 4)], [call for call in array.calls if call[0] == 'copy'])

    def test_copied_observations_and_foreign_loader_cannot_supply_context(self):
        native, nodes, fds, calls, expected, array = self.fixture()
        refused = []
        with paths.selected_nvme(expected) as selected:
            with loader.observe(selected) as files:
                with native.observe(selected, files) as held:
                    for fake in (copy.copy(held), object.__new__(type(held)), {}):
                        try:
                            native._Observation.check(fake)
                        except origin.ObservationIncomplete:
                            refused.append(True)
                    held.check()
        self.assertEqual([True] * 3, refused)
        self.assertEqual({}, fds)
        native, nodes, fds, calls, expected, array = self.fixture()
        reached, entered = [], []
        def foreign():
            with paths.selected_nvme(expected) as first:
                with loader.observe(first):
                    with paths.selected_nvme(expected) as second:
                        with loader.observe(second) as other:
                            reached.append(True)
                            with native.observe(first, other):
                                entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, foreign)
        self.assertEqual([True], reached)
        self.assertEqual([], entered)
        self.assertEqual([], array.calls)
        self.assertEqual({}, fds)

    def test_repeated_context_and_pid_thread_incarnation_refuse_before_native_sampling(self):
        for kind in ('repeat', 'pid', 'thread', 'incarnation'):
            native, nodes, fds, calls, expected, array = self.fixture()
            reached, counts = [], []
            def run():
                with paths.selected_nvme(expected) as selected:
                    with loader.observe(selected) as files:
                        with native.observe(selected, files) as held:
                            if kind != 'repeat':
                                target, field, value = {
                                    'pid': (paths.os, 'getpid', lambda: 9999),
                                    'thread': (paths.threading, 'get_native_id', lambda: -1),
                                    'incarnation': (origin, '_INCARNATION', (4242, 'foreign'))}[kind]
                                counts.append(len(array.calls))
                                with mock.patch.object(target, field, value):
                                    reached.append(kind)
                                    try:
                                        held.check()
                                    finally:
                                        counts.append(len(array.calls))
                        if kind == 'repeat':
                            counts.append(len(array.calls))
                            reached.append(kind)
                            try:
                                with native.observe(selected, files):
                                    reached.append('bad-second-yield')
                            finally:
                                counts.append(len(array.calls))
            self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([kind], reached)
            self.assertEqual(2, len(counts))
            self.assertEqual(counts[0], counts[1])
            self.assertEqual({}, fds)

    def test_closed_loader_cannot_be_reused_by_live_environment_observation(self):
        native, nodes, fds, calls, expected, array = self.fixture()
        selected_context = paths.selected_nvme(expected)
        selected = selected_context.__enter__()
        file_context = loader.observe(selected)
        files = file_context.__enter__()
        environment_context = native.observe(selected, files)
        held = environment_context.__enter__()
        file_context.__exit__(None, None, None)
        before = len(array.calls)
        self.assertRaises(origin.ObservationIncomplete, held.check)
        self.assertRaises(origin.ObservationIncomplete, environment_context.__exit__, None, None, None)
        self.assertRaises(origin.ObservationIncomplete, selected_context.__exit__, None, None, None)
        self.assertEqual(before, len(array.calls))
        self.assertEqual({}, fds)
