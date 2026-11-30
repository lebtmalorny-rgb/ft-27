# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed original-origin executable lookup; all filesystem leaves are fake."""
import copy
import unittest
from unittest import mock

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_search as native
from os_brick.tests.privileged import test_ordinary_connector as peer


class SearchTest(unittest.TestCase):
    def fixture(self):
        nodes, fds, calls = peer.OriginFDTest.peer(self)
        for index, path in enumerate(('/early', '/usr', '/usr/sbin', '/usr/bin'), 70):
            nodes[path] = dict(dev=11, ino=index, mode=0o40755, magic=0x794c7630)
        nodes['/']['magic'] = 0x794c7630
        nodes['/usr/bin/nvme'] = dict(dev=11, ino=90, mode=0o100755,
                                     magic=0x794c7630, data=b'FAKE-QUALIFIED-CANDIDATE')
        private = origin.os
        opened, fstat, read = private.open, private.fstat, private.read
        def opening(path, flags, *, dir_fd=None):
            if dir_fd is not None:
                path = fds[dir_fd][0].rstrip('/') + '/' + path
            if path not in nodes and not path.startswith('/proc/thread-self/fd'):
                calls.append(('absent', path))
                raise FileNotFoundError()
            return opened(path, flags)
        def stated(fd):
            value = fstat(fd)
            node = fds[fd][1]
            value.st_size = len(node.get('data', node.get('target', '').encode()))
            value.st_mtime_ns = node.get('mtime', 1)
            value.st_ctime_ns = node.get('ctime', 1)
            return value
        private.open, private.fstat = opening, stated
        private.readlink = lambda path, dir_fd: fds[dir_fd][1]['target'] if path == '' else self.fail('unheld link')
        private.environ['PATH'] = '/early:/usr/sbin:/usr/bin'
        self.enterContext(mock.patch.object(native, 'os', private))
        expected = origin._observe('compute')
        return nodes, fds, calls, expected

    def test_earlier_absences_do_not_hide_later_existing_executable(self):
        nodes, fds, calls, expected = self.fixture()
        with native.search('nvme', expected) as value:
            self.assertEqual('present', value['kind'])
            self.assertEqual('/usr/bin/nvme', value['path'])
            self.assertEqual(90, value['identity']['ino'])
            self.assertTrue(fds)
        self.assertEqual({}, fds)
        self.assertIn(('absent', '/early/nvme'), calls)
        self.assertIn(('absent', '/usr/sbin/nvme'), calls)

    def test_full_absence_is_held_and_late_earlier_candidate_refuses(self):
        nodes, fds, calls, expected = self.fixture()
        del nodes['/usr/bin/nvme']
        with native.search('nvme', expected) as value:
            self.assertEqual('absent', value['kind'])
        self.assertEqual({}, fds)
        def appeared():
            with native.search('nvme', expected):
                nodes['/early/nvme'] = dict(dev=11, ino=91, mode=0o100755, magic=0x794c7630, data=b'LATE')
        self.assertRaises(origin.ObservationIncomplete, appeared)
        self.assertEqual({}, fds)

    def test_absolute_link_uses_held_root_and_replacement_is_not_adopted(self):
        nodes, fds, calls, expected = self.fixture()
        nodes['/usr/sbin/nvme'] = dict(dev=11, ino=92, mode=0o120777, magic=0x794c7630,
                                     target='/usr/bin/nvme')
        with native.search('nvme', expected) as value:
            self.assertEqual('/usr/sbin/nvme', value['path'])
            self.assertEqual(90, value['identity']['ino'])
        def replaced():
            with native.search('nvme', expected):
                nodes['/usr/sbin/nvme'] = dict(nodes['/usr/sbin/nvme'], ino=93)
        self.assertRaises(origin.ObservationIncomplete, replaced)
        self.assertEqual({}, fds)

    def test_access_nonexec_autofs_and_dotdot_are_unknown_not_absent(self):
        nodes, fds, calls, expected = self.fixture()
        file = copy.deepcopy(nodes['/usr/bin/nvme'])
        for updates in (dict(denied=True), dict(mode=0o100644), dict(mode=0o060600),
                        dict(mode=0o120777, target='../bin/nvme')):
            nodes['/usr/bin/nvme'] = dict(file, **updates)
            entered = []
            def rejected():
                with native.search('nvme', expected):
                    entered.append(True)
            self.assertRaises(origin.ObservationIncomplete, rejected)
            self.assertEqual([], entered)
            self.assertEqual({}, fds)
        nodes['/usr/bin/nvme'] = file
        nodes['/usr']['magic'] = 0x187
        calls.clear()
        self.assertRaises(origin.ObservationIncomplete, rejected)
        self.assertEqual([], entered)
        self.assertNotIn(('open', '/usr/sbin'), calls)
        self.assertEqual({}, fds)

    def test_caller_mutation_after_origin_snapshot_cannot_change_search_path(self):
        nodes, fds, calls, expected = self.fixture()
        nodes['/alternate'] = dict(dev=11, ino=94, mode=0o40755, magic=0x794c7630)
        nodes['/alternate/nvme'] = dict(dev=11, ino=95, mode=0o100755, magic=0x794c7630, data=b'OTHER')
        original = copy.deepcopy
        changed = []
        def copied(value, *args, **kwargs):
            result = original(value, *args, **kwargs)
            if value is expected and not changed:
                expected['path'] = '/alternate'
                changed.append(True)
            return result
        with mock.patch.object(native.copy, 'deepcopy', side_effect=copied):
            with native.search('nvme', expected) as value:
                selected = value['path']
        self.assertEqual('/usr/bin/nvme', selected)
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)

    def test_relative_alias_and_unset_path_use_original_candidate_order(self):
        nodes, fds, calls, expected = self.fixture()
        nodes['/sbin'] = dict(dev=11, ino=101, mode=0o120777, magic=0x794c7630, target='usr/bin')
        origin.os.environ['PATH'] = '/sbin:/usr/bin'
        expected = origin._observe('compute')
        with native.search('nvme', expected) as value:
            selected = value['path']
        self.assertEqual('/sbin/nvme', selected)
        nodes['/bin'] = dict(dev=11, ino=102, mode=0o120777, magic=0x794c7630, target='usr/bin')
        origin.os.environ.pop('PATH')
        expected = origin._observe('compute')
        with native.search('nvme', expected) as value:
            selected = value['path']
        self.assertEqual('/bin/nvme', selected)
        self.assertEqual({}, fds)

    def test_unqualified_path_or_wrong_origin_purpose_refuses_without_yield(self):
        nodes, fds, calls, expected = self.fixture()
        for path in ('', '/usr/bin:', 'usr/bin', '/usr//bin', '/usr/../usr/bin'):
            origin.os.environ['PATH'] = path
            current = origin._observe('compute')
            entered = []
            def rejected():
                with native.search('nvme', current): entered.append(True)
            self.assertRaises(origin.ObservationIncomplete, rejected)
            self.assertEqual([], entered)
            self.assertEqual({}, fds)
        origin.os.environ['PATH'] = expected['path']
        entered = []
        def wrong():
            with native.search('findmnt', expected): entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, wrong)
        self.assertEqual([], entered)

    def test_selected_program_mutation_and_origin_drift_never_finish(self):
        nodes, fds, calls, expected = self.fixture()
        def changed():
            with native.search('nvme', expected):
                nodes['/usr/bin/nvme']['data'] = b'CHANGED-CANDIDATE'
                nodes['/usr/bin/nvme']['ctime'] = 2
        self.assertRaises(origin.ObservationIncomplete, changed)
        self.assertEqual({}, fds)
        def changed_origin():
            with native.search('nvme', expected):
                origin.os.environ['PATH'] = '/elsewhere'
        self.assertRaises(origin.ObservationIncomplete, changed_origin)
        self.assertEqual({}, fds)

    def test_symlink_loop_or_partial_program_read_is_not_optional_absence(self):
        nodes, fds, calls, expected = self.fixture()
        original = nodes['/usr/bin/nvme']
        nodes['/usr/bin/nvme'] = dict(dev=11, ino=103, mode=0o120777, magic=0x794c7630, target='nvme')
        entered = []
        def rejected():
            with native.search('nvme', expected): entered.append(True)
        self.assertRaises(origin.ObservationIncomplete, rejected)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)
        nodes['/usr/bin/nvme'] = original
        read = native.os.read
        def short(fd, size):
            if fds[fd][1] is original:
                return b''
            return read(fd, size)
        with mock.patch.object(native.os, 'read', short):
            self.assertRaises(origin.ObservationIncomplete, rejected)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)
