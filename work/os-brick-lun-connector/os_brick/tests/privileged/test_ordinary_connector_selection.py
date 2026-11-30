# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Local held-program provenance only; no process or native filesystem I/O."""
import copy
import unittest
from unittest import mock

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_search as native
from os_brick.tests.privileged import test_ordinary_connector_search as peer


class SelectionTest(unittest.TestCase):
    fixture = peer.SearchTest.fixture

    def test_actual_search_yields_same_readable_fd_without_program_reopen(self):
        nodes, fds, calls, expected = self.fixture()
        observed_handles = []
        original_observe = native._Search.observe
        def observe(search):
            result = original_observe(search)
            observed_handles.append((search.readable, search.program))
            return result
        with mock.patch.object(native._Search, 'observe', observe):
            with native.selected_nvme(expected) as selected:
                observed = selected.info()
                before = list(calls)
                fd = selected.take(expected)
                actual = fds[fd][1]['ino']
                after = list(calls)
                held = fd in fds
                representation = repr(selected)
        self.assertEqual('present', observed['kind'])
        self.assertEqual(90, actual)
        self.assertTrue(held)
        self.assertEqual(observed_handles[0][0], fd)
        readable_open = ('open', '/proc/thread-self/fd/' + str(observed_handles[0][1]))
        self.assertGreaterEqual(before.count(readable_open), 1)
        self.assertEqual(before.count(readable_open), after.count(readable_open))
        # The fake allocator may have reused this FD number before the selected
        # O_PATH was held; only the transfer interval excludes new data opens.
        self.assertNotIn('/usr/bin', representation)
        self.assertEqual({}, fds)
        self.assertRaises(origin.ObservationIncomplete, selected.info)
        self.assertRaises(origin.ObservationIncomplete, selected.take, expected)

    def test_absence_is_observation_not_a_file_to_take(self):
        nodes, fds, calls, expected = self.fixture()
        del nodes['/usr/bin/nvme']
        with native.selected_nvme(expected) as selected:
            observed = selected.info()
        self.assertEqual('absent', observed['kind'])
        entered = []
        def absent_take():
            with native.selected_nvme(expected) as selected:
                entered.append(selected.info()['kind'])
                selected.take(expected)
        self.assertRaises(origin.ObservationIncomplete, absent_take)
        self.assertEqual(['absent'], entered)
        self.assertEqual({}, fds)

    def test_copied_or_forged_object_and_foreign_origin_cannot_take_fd(self):
        nodes, fds, calls, expected = self.fixture()
        refused = []
        with native.selected_nvme(expected) as selected:
            for forged in (copy.copy(selected), object.__new__(type(selected)), selected.info()):
                try:
                    native._take_nvme(forged, expected)
                except origin.ObservationIncomplete:
                    refused.append(True)
            actual = selected.take(expected)
            held = actual in fds
        self.assertEqual([True] * 3, refused)
        self.assertTrue(held)
        entered = []
        def foreign():
            with native.selected_nvme(expected) as selected:
                entered.append(True)
                wrong = copy.deepcopy(expected)
                wrong['incarnation'] = '00000000-0000-0000-0000-000000000001'
                selected.take(wrong)
        self.assertRaises(origin.ObservationIncomplete, foreign)
        self.assertEqual([True], entered)
        self.assertEqual({}, fds)

    def test_repeated_take_and_mutated_current_name_never_reuse_selection(self):
        nodes, fds, calls, expected = self.fixture()
        taken = []
        def repeated():
            with native.selected_nvme(expected) as selected:
                taken.append(selected.take(expected))
                selected.take(expected)
        self.assertRaises(origin.ObservationIncomplete, repeated)
        self.assertEqual(1, len(taken))
        self.assertEqual({}, fds)
        entered = []
        def changed():
            with native.selected_nvme(expected) as selected:
                entered.append(True)
                nodes['/usr/bin/nvme'] = dict(nodes['/usr/bin/nvme'], ino=999)
                selected.take(expected)
        self.assertRaises(origin.ObservationIncomplete, changed)
        self.assertEqual([True], entered)
        self.assertEqual({}, fds)

    def test_fork_incarnation_and_native_thread_mismatch_refuse_before_take(self):
        for changed in ('pid', 'incarnation', 'thread'):
            with self.subTest(changed=changed):
                nodes, fds, calls, expected = self.fixture()
                entered = []
                def rejected():
                    with native.selected_nvme(expected) as selected:
                        entered.append(True)
                        if changed == 'pid':
                            target, attribute, value = native.os, 'getpid', 4243
                        elif changed == 'thread':
                            target, attribute, value = native.threading, 'get_native_id', -1
                        else:
                            with mock.patch.object(origin, '_INCARNATION',
                                    (4242, '00000000-0000-0000-0000-000000000002')):
                                selected.take(expected)
                            return
                        with mock.patch.object(target, attribute, return_value=value):
                            selected.take(expected)
                self.assertRaises(origin.ObservationIncomplete, rejected)
                self.assertEqual([True], entered)
                self.assertEqual({}, fds)

    def test_mutable_observation_cannot_replace_private_selected_file(self):
        nodes, fds, calls, expected = self.fixture()
        with native.selected_nvme(expected) as selected:
            value = selected.info()
            value['kind'] = 'absent'
            value['path'] = '/private-replacement'
            value['identity']['ino'] = 999
            fd = selected.take(expected)
            actual = fds[fd][1]['ino']
            repeated = selected.info()
        self.assertEqual(90, actual)
        self.assertEqual('present', repeated['kind'])
        self.assertEqual('/usr/bin/nvme', repeated['path'])
        self.assertEqual({}, fds)

    def test_failed_check_is_sticky_even_if_current_file_is_restored(self):
        nodes, fds, calls, expected = self.fixture()
        errors = []
        def restored():
            with native.selected_nvme(expected) as selected:
                original = nodes['/usr/bin/nvme']
                nodes['/usr/bin/nvme'] = dict(original, ino=999)
                try:
                    selected.info()
                except origin.ObservationIncomplete:
                    errors.append('changed')
                nodes['/usr/bin/nvme'] = original
                try:
                    selected.take(expected)
                except origin.ObservationIncomplete:
                    errors.append('restored-still-invalid')
        self.assertRaises(origin.ObservationIncomplete, restored)
        self.assertEqual(['changed', 'restored-still-invalid'], errors)
        self.assertEqual({}, fds)

    def test_foreign_origin_rejects_before_yield_and_close_loss_is_not_success(self):
        nodes, fds, calls, expected = self.fixture()
        entered = []
        wrong = copy.deepcopy(expected); wrong['origin'] = 'osbrick'
        def foreign():
            with native.selected_nvme(wrong):
                entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, foreign)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)
        saved, closed = [], []
        selected_fd = [None]
        close = native.os.close
        def closing(value):
            close(value)
            if value == selected_fd[0]:
                closed.append(value)
                raise OSError('PRIVATE-CLOSE-FAILURE')
        def close_loss():
            with native.selected_nvme(expected) as selected:
                selected_fd[0] = selected.take(expected)
                saved.append(selected)
        with mock.patch.object(native.os, 'close', closing):
            error = self.assertRaises(origin.ObservationIncomplete, close_loss)
        self.assertEqual([selected_fd[0]], closed)
        self.assertEqual(1, len(saved))
        self.assertNotIn('PRIVATE', str(error))
        self.assertRaises(origin.ObservationIncomplete, saved[0].info)
        self.assertEqual({}, fds)
