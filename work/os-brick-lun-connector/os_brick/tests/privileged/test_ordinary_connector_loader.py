# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Held-reader mechanics with fake OS and reference leaf, never ELF readiness."""
import copy
import importlib
import unittest
from unittest import mock

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_reference as reference
from os_brick.privileged import ordinary_connector_search as paths
from os_brick.tests.privileged import test_ordinary_connector_cache as tables
from os_brick.tests.privileged import test_ordinary_connector_search as peer


class LoaderTest(unittest.TestCase):
    def fixture(self):
        nodes, fds, calls, expected = peer.SearchTest.fixture(self)
        for index, path in enumerate(('/etc', '/usr/lib64'), 200):
            nodes[path] = dict(dev=11, ino=index, mode=0o40755, magic=0x794c7630)
        nodes['/lib64'] = dict(dev=11, ino=202, mode=0o120777, magic=0x794c7630,
                               target='usr/lib64')
        nodes['/etc/ld.so.cache'] = dict(dev=11, ino=203, mode=0o100644,
                                        magic=0x794c7630, data=tables.table())
        nodes['/etc/ld.so.preload'] = dict(dev=11, ino=204, mode=0o100644,
                                          magic=0x794c7630, data=b'')
        values = {'nvme': nodes['/usr/bin/nvme']['data']}
        for index, name in enumerate(tables._NAMES, 210):
            role = name.decode()
            values[role] = b'MECHANICS-ONLY:' + name
            nodes['/usr/lib64/' + role] = dict(dev=11, ino=index, mode=0o100644,
                                                magic=0x794c7630, data=values[role])
        verified = []
        def verify(role, data):
            if role not in values or data != values[role]:
                origin._fail()
            verified.append(role)
        self.enterContext(mock.patch.object(reference, 'verify', verify))
        def pread(fd, count, offset):
            calls.append(('pread', fd, count, offset))
            return fds[fd][1].get('data', b'')[offset:offset + count]
        paths.os.pread = pread
        return nodes, fds, calls, expected, verified

    def test_actual_selection_same_main_fd_and_readable_nonexec_dependencies(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        nodes, fds, calls, expected, verified = self.fixture()
        with mock.patch.object(native, 'os', paths.os):
            with paths.selected_nvme(expected) as selected:
                main = paths._selection(selected)['held'].readable
                pinned = paths._selection(selected)['held'].program
                position = fds[main][2]
                before = list(calls)
                with native.observe(selected) as held:
                    held.check()
                    self.assertEqual(position, fds[main][2])
                    self.assertIn(main, fds)
                    self.assertNotIn('/usr', repr(held))
                    inspected = set(verified)
                interval = calls[len(before):]
        self.assertEqual({'nvme'} | {x.decode() for x in tables._NAMES}, inspected)
        self.assertTrue(any(item[0] == 'pread' and item[1] == main for item in interval))
        # Current path rechecks may O_PATH-open the name, but must never create
        # a second data-readable main FD through the proc descriptor path.
        self.assertNotIn(('open', '/proc/thread-self/fd/' + str(pinned)), interval)
        main_pin = paths._SELECTIONS.get(selected)
        self.assertIsNone(main_pin)
        self.assertEqual({}, fds)
        self.assertRaises(origin.ObservationIncomplete, held.check)

    def test_same_size_cache_library_and_main_byte_drift_is_sticky(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for target in ('/etc/ld.so.cache', '/usr/lib64/libc.so.6', '/usr/bin/nvme'):
            nodes, fds, calls, expected, verified = self.fixture()
            changed, refused = [], []
            def run():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected) as held:
                        original = nodes[target]['data']
                        nodes[target]['data'] = original[:-1] + bytes((original[-1] ^ 1,))
                        changed.append(target)
                        try:
                            held.check()
                        except origin.ObservationIncomplete:
                            refused.append(True)
                        nodes[target]['data'] = original
                        held.check()  # Restoring data cannot retire uncertainty.
            with mock.patch.object(native, 'os', paths.os):
                self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([target], changed)
            self.assertEqual([True], refused)
            self.assertEqual({}, fds)

    def test_current_library_name_symlink_and_origin_drift_refuse(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for kind in ('name', 'link', 'origin'):
            nodes, fds, calls, expected, verified = self.fixture()
            changed = []
            def run():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected) as held:
                        if kind == 'name':
                            path = '/usr/lib64/libc.so.6'
                            nodes[path] = dict(nodes[path], ino=999)
                        elif kind == 'link':
                            nodes['/lib64'] = dict(nodes['/lib64'], target='/usr/lib64')
                        else:
                            paths.os.environ['PATH'] = '/different'
                        changed.append(kind)
                        held.check()
            with mock.patch.object(native, 'os', paths.os):
                self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([kind], changed)
            self.assertEqual({}, fds)

    def test_preload_absence_is_supported_but_appearance_and_nonempty_refuse(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        nodes, fds, calls, expected, verified = self.fixture()
        preload = nodes.pop('/etc/ld.so.preload')
        with mock.patch.object(native, 'os', paths.os):
            with paths.selected_nvme(expected) as selected:
                with native.observe(selected) as held:
                    held.check()
            changed = []
            def appeared():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected) as held:
                        nodes['/etc/ld.so.preload'] = preload
                        changed.append(True)
                        held.check()
            self.assertRaises(origin.ObservationIncomplete, appeared)
            self.assertEqual([True], changed)
            nodes['/etc/ld.so.preload'] = dict(preload, data=b'PRIVATE-LIBRARY')
            entered = []
            def nonempty():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected):
                        entered.append(True)
            self.assertRaises(origin.ObservationIncomplete, nonempty)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_same_reference_bytes_at_other_interpreter_inode_are_not_same_loader(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        nodes, fds, calls, expected, verified = self.fixture()
        nodes['/lib64'] = dict(dev=11, ino=205, mode=0o40755, magic=0x794c7630)
        nodes['/lib64/ld-linux-x86-64.so.2'] = dict(nodes['/usr/lib64/ld-linux-x86-64.so.2'], ino=999)
        entered = []
        def run():
            with paths.selected_nvme(expected) as selected:
                with native.observe(selected):
                    entered.append(True)
        with mock.patch.object(native, 'os', paths.os):
            self.assertRaises(origin.ObservationIncomplete, run)
        self.assertGreaterEqual(verified.count('ld-linux-x86-64.so.2'), 2)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_special_dependency_and_setid_main_never_reach_new_data_read(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for kind in ('special', 'writable', 'setid'):
            nodes, fds, calls, expected, verified = self.fixture()
            target = '/usr/bin/nvme' if kind == 'setid' else '/usr/lib64/libc.so.6'
            nodes[target]['mode'] = {'special': 0o60600, 'writable': 0o100666,
                                     'setid': 0o104755}[kind]
            data_opens, selected_marker, entered = [], [], []
            opened = paths.os.open
            def opening(path, flags, **kwargs):
                if path.startswith('/proc/thread-self/fd/'):
                    pin = int(path.rsplit('/', 1)[1])
                    if fds[pin][1] is nodes[target] and selected_marker:
                        data_opens.append(target)
                return opened(path, flags, **kwargs)
            def run():
                with paths.selected_nvme(expected) as selected:
                    selected_marker.append(True)
                    with native.observe(selected):
                        entered.append(True)
            with mock.patch.object(native, 'os', paths.os), mock.patch.object(paths.os, 'open', opening):
                self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([True], selected_marker)
            self.assertEqual([], data_opens)
            self.assertEqual([], entered)
            if kind == 'setid':
                self.assertNotIn('nvme', verified)
            self.assertEqual({}, fds)

    def test_read_short_error_and_origin_change_during_collection_do_not_yield(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for kind in ('short', 'error', 'origin'):
            nodes, fds, calls, expected, verified = self.fixture()
            read = paths.os.pread
            changed, entered = [], []
            def pread(fd, count, offset):
                if fds[fd][1] is nodes['/usr/lib64/libc.so.6'] and not changed:
                    changed.append(kind)
                    if kind == 'short':
                        return b''
                    if kind == 'error':
                        raise OSError('PRIVATE-READ')
                    paths.os.environ['PATH'] = '/late-change'
                return read(fd, count, offset)
            def run():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected):
                        entered.append(True)
            with mock.patch.object(native, 'os', paths.os), mock.patch.object(paths.os, 'pread', pread):
                with self.assertRaises(origin.ObservationIncomplete) as error:
                    run()
            self.assertNotIn('PRIVATE', str(error.exception))
            self.assertEqual([kind], changed)
            self.assertEqual([], entered)
            self.assertEqual({}, fds)

    def test_close_loss_invalidates_actual_selection_and_observation(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        nodes, fds, calls, expected, verified = self.fixture()
        close = paths.os.close
        closed, entered, handles = [], [], []
        def closing(fd):
            path, node, offset = fds[fd]
            fail = path.startswith('/proc/thread-self/fd/') and node is nodes['/usr/lib64/libc.so.6']
            close(fd)
            if fail and not closed:
                closed.append(fd)
                raise OSError('PRIVATE-CLOSE')
        def run():
            with paths.selected_nvme(expected) as selected:
                with native.observe(selected) as held:
                    handles.extend((selected, held))
                    entered.append(True)
        # Install before ExitStack captures the close callback.
        with mock.patch.object(native, 'os', paths.os), mock.patch.object(paths.os, 'close', closing):
            with self.assertRaises(origin.ObservationIncomplete) as error:
                run()
        self.assertNotIn('PRIVATE', str(error.exception))
        self.assertEqual([True], entered)
        self.assertEqual(1, len(closed))
        self.assertEqual({}, fds)
        self.assertRaises(origin.ObservationIncomplete, handles[0].info)
        self.assertRaises(origin.ObservationIncomplete, handles[1].check)

    def test_copied_forged_or_detached_objects_cannot_check_or_start(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        nodes, fds, calls, expected, verified = self.fixture()
        refused = []
        with mock.patch.object(native, 'os', paths.os):
            with paths.selected_nvme(expected) as selected:
                with native.observe(selected) as held:
                    for fake in (copy.copy(held), object.__new__(type(held)), {}):
                        try:
                            native._Observation.check(fake)
                        except origin.ObservationIncomplete:
                            refused.append('observation')
                    for fake in (copy.copy(selected), selected.info(), object()):
                        try:
                            with native.observe(fake):
                                refused.append('unexpected-yield')
                        except origin.ObservationIncomplete:
                            refused.append('selection')
                    held.check()  # Foreign objects do not create or settle a grant.
        self.assertEqual(['observation'] * 3 + ['selection'] * 3, refused)
        self.assertRaises(origin.ObservationIncomplete, held.check)
        self.assertEqual({}, fds)

    def test_repeated_qualification_and_preconsumed_main_stop_before_new_reads(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for kind in ('repeat', 'taken'):
            nodes, fds, calls, expected, verified = self.fixture()
            markers = []
            counts = []
            def run():
                with paths.selected_nvme(expected) as selected:
                    if kind == 'repeat':
                        with native.observe(selected) as held:
                            held.check()
                        markers.append('first-completed')
                    else:
                        selected.take(expected)
                        markers.append('taken')
                    counts.append(sum(call[0] == 'pread' for call in calls))
                    try:
                        with native.observe(selected):
                            markers.append('bad-second-yield')
                    finally:
                        counts.append(sum(call[0] == 'pread' for call in calls))
            with mock.patch.object(native, 'os', paths.os):
                self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual(['first-completed' if kind == 'repeat' else 'taken'], markers)
            self.assertEqual(2, len(counts))
            self.assertEqual(counts[0], counts[1])
            self.assertEqual({}, fds)

    def test_foreign_pid_thread_incarnation_and_closed_selection_refuse(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for kind in ('pid', 'thread', 'incarnation'):
            nodes, fds, calls, expected, verified = self.fixture()
            changed = []
            counts = []
            def run():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected) as held:
                        targets = {
                            'pid': (paths.os, 'getpid', lambda: 9999),
                            'thread': (paths.threading, 'get_native_id', lambda: -1),
                            'incarnation': (origin, '_INCARNATION', (4242, 'different'))}
                        target, field, value = targets[kind]
                        counts.append(sum(call[0] == 'pread' for call in calls))
                        with mock.patch.object(target, field, value):
                            changed.append(kind)
                            try:
                                held.check()
                            finally:
                                counts.append(sum(call[0] == 'pread' for call in calls))
            with mock.patch.object(native, 'os', paths.os):
                self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([kind], changed)
            self.assertEqual(2, len(counts))
            self.assertEqual(counts[0], counts[1])
            self.assertEqual({}, fds)
        nodes, fds, calls, expected, verified = self.fixture()
        with mock.patch.object(native, 'os', paths.os):
            parent = paths.selected_nvme(expected)
            selected = parent.__enter__()
            child = native.observe(selected)
            held = child.__enter__()
            parent.__exit__(None, None, None)
            before = sum(call[0] == 'pread' for call in calls)
            self.assertRaises(origin.ObservationIncomplete, held.check)
            self.assertRaises(origin.ObservationIncomplete, child.__exit__, None, None, None)
            self.assertEqual(before, sum(call[0] == 'pread' for call in calls))
        self.assertEqual({}, fds)

    def test_per_role_zero_and_upper_bounds_refuse_before_data_open(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for path, size in (('/etc/ld.so.cache', 0), ('/etc/ld.so.cache', 8 * 1024 * 1024 + 1),
                           ('/usr/lib64/libc.so.6', 0), ('/usr/lib64/libc.so.6', 2549361),
                           ('/etc/ld.so.preload', 1)):
            nodes, fds, calls, expected, verified = self.fixture()
            fstat, opened = paths.os.fstat, paths.os.open
            data_opens, reached, entered = [], [], []
            def stated(fd):
                value = fstat(fd)
                if fds[fd][1] is nodes[path]:
                    value.st_size = size
                    reached.append(True)
                return value
            def opening(name, flags, **kwargs):
                if name.startswith('/proc/thread-self/fd/'):
                    pin = int(name.rsplit('/', 1)[1])
                    if fds[pin][1] is nodes[path]:
                        data_opens.append(path)
                return opened(name, flags, **kwargs)
            def run():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected):
                        entered.append(True)
            with mock.patch.object(native, 'os', paths.os), mock.patch.object(paths.os, 'fstat', stated), mock.patch.object(paths.os, 'open', opening):
                self.assertRaises(origin.ObservationIncomplete, run)
            self.assertTrue(reached)
            self.assertEqual([], data_opens)
            self.assertEqual([], entered)
            self.assertEqual({}, fds)

    def test_late_library_read_cannot_hide_earlier_name_replacement(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        for target in ('/etc/ld.so.cache', '/usr/bin/nvme'):
            nodes, fds, calls, expected, verified = self.fixture()
            pread = paths.os.pread
            changed, entered = [], []
            def read(fd, count, offset):
                data = pread(fd, count, offset)
                if fds[fd][1] is nodes['/usr/lib64/libz.so.1'] and data and not changed:
                    nodes[target] = dict(nodes[target], ino=9876)
                    changed.append(target)
                return data
            def run():
                with paths.selected_nvme(expected) as selected:
                    with native.observe(selected):
                        entered.append(True)
            with mock.patch.object(native, 'os', paths.os), mock.patch.object(paths.os, 'pread', read):
                self.assertRaises(origin.ObservationIncomplete, run)
            self.assertEqual([target], changed)
            self.assertIn('libc.so.6', verified)
            self.assertIn('libz.so.1', verified)
            self.assertEqual([], entered)
            self.assertEqual({}, fds)

    def test_short_complete_offset_reads_preserve_main_position(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_loader')
        nodes, fds, calls, expected, verified = self.fixture()
        pread = paths.os.pread
        sizes = []
        def partial(fd, count, offset):
            value = pread(fd, min(count, 7), offset)
            sizes.append(len(value))
            return value
        with mock.patch.object(native, 'os', paths.os), mock.patch.object(paths.os, 'pread', partial):
            with paths.selected_nvme(expected) as selected:
                main = paths._selection(selected)['held'].readable
                before = fds[main][2]
                with native.observe(selected) as held:
                    held.check()
                    after = fds[main][2]
        self.assertEqual(before, after)
        self.assertIn(7, sizes)
        self.assertIn(0, sizes)
        self.assertEqual({}, fds)
