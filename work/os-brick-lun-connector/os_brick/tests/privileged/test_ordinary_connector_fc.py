# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
import io
import unittest
from types import SimpleNamespace
from unittest import mock

from os_brick.initiator import linuxfc
from os_brick.privileged import ordinary_connector as origin
from os_brick.tests.privileged import test_ordinary_connector_search as peer


class FibreChannelTest(unittest.TestCase):
    def fixture(self):
        nodes, fds, calls, expected = peer.SearchTest.fixture(self)
        for index, path in enumerate(('/sys', '/sys/class', '/sys/class/fc_host', '/sys/devices'), 401):
            nodes[path] = dict(dev=17, ino=index, mode=0o40755, magic=0x62656572)
        names = ['host7', 'host2', 'host9']
        data = {}
        for index, name in enumerate(names, 501):
            canonical = '/sys/devices/' + name + '/fc_host/' + name
            nodes['/sys/class/fc_host/' + name] = dict(dev=17, ino=index, mode=0o120777,
                magic=0x62656572, target='../../devices/' + name + '/fc_host/' + name)
            for offset, path in enumerate(('/sys/devices/' + name, '/sys/devices/' + name + '/fc_host', canonical), 1):
                nodes[path] = dict(dev=17, ino=index*10+offset, mode=0o40755, magic=0x62656572)
            attributes = dict(port_name='0x5000000000000001', node_name='0x5000000000000002',
                              port_state='Offline' if name == 'host2' else 'Online')
            for offset, (key, value) in enumerate(attributes.items(), 4):
                content = value + '\n'
                nodes[canonical + '/' + key] = dict(dev=17, ino=index*10+offset, mode=0o100444,
                    magic=0x62656572, data=content.encode())
                data['/sys/class/fc_host/' + name + '/' + key] = content
        def scandir(fd):
            self.assertEqual('/sys/class/fc_host', fds[fd][0] if not fds[fd][0].startswith('/proc/') else
                             next(path for path, node in nodes.items() if node is fds[fd][1]))
            calls.append(('scandir', tuple(names)))
            class Iterator:
                def __enter__(self): return iter([SimpleNamespace(name=name) for name in names])
                def __exit__(self, *args): pass
            return Iterator()
        origin.os.scandir = scandir
        return nodes, fds, calls, expected, names, data

    def test_fixed_compute_ww_readers_match_original_order_duplicates_and_online_filter(self):
        nodes, fds, calls, expected, names, data = self.fixture()
        from os_brick.privileged import ordinary_connector_fc as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        self.enterContext(mock.patch.object(native.files, 'os', origin.os))
        original = linuxfc.LinuxFibreChannel.__new__(linuxfc.LinuxFibreChannel)
        for kind in ('wwpns', 'wwnns'):
            with mock.patch.object(linuxfc.glob, 'glob', return_value=['/sys/class/fc_host/' + name for name in names]), \
                    mock.patch.object(linuxfc.os.path, 'realpath', side_effect=lambda path: '/sys/devices/' + path.rsplit('/', 1)[1]), \
                    mock.patch('builtins.open', side_effect=lambda path, mode: io.StringIO(data[path])):
                wanted = getattr(original, 'get_fc_' + kind)()
            result = native.fc_names(expected, kind)
            self.assertEqual(wanted, result)
            self.assertEqual(2, len(result))
            self.assertEqual(result[0], result[1])
            self.assertEqual({}, fds)

    def test_absent_fc_class_is_empty_but_error_cannot_be_empty(self):
        nodes, fds, calls, expected, names, data = self.fixture()
        from os_brick.privileged import ordinary_connector_fc as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        self.enterContext(mock.patch.object(native.files, 'os', origin.os))
        node = nodes.pop('/sys/class/fc_host')
        self.assertEqual([], native.fc_names(expected, 'wwpns'))
        nodes['/sys/class/fc_host'] = dict(node, denied=True)
        self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwnns')
        self.assertEqual({}, fds)

    def test_changed_order_missing_attribute_and_class_link_do_not_return_partial_names(self):
        nodes, fds, calls, expected, names, data = self.fixture()
        from os_brick.privileged import ordinary_connector_fc as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        self.enterContext(mock.patch.object(native.files, 'os', origin.os))
        scan = origin.os.scandir
        scans = []
        def drift(fd):
            if scans:
                names.reverse()
            scans.append(True)
            return scan(fd)
        with mock.patch.object(origin.os, 'scandir', drift):
            self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        self.assertEqual(2, len(scans))
        self.assertEqual({}, fds)
        names[:] = ['host7', 'host2', 'host9']
        node = nodes['/sys/devices/host9/fc_host/host9/node_name']
        node['denied'] = True
        self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        node.pop('denied')
        link = nodes['/sys/class/fc_host/host9']
        for target in ('../../devices/host9/fc_host/host2', '../../devices/../host9/fc_host/host9',
                       '/sys/devices/host9/fc_host/host9'):
            link['target'] = target
            self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwnns')
            self.assertEqual({}, fds)

    def test_sysfs_dynamic_state_drift_is_detected_even_when_inode_metadata_is_unchanged(self):
        nodes, fds, calls, expected, names, data = self.fixture()
        from os_brick.privileged import ordinary_connector_fc as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        self.enterContext(mock.patch.object(native.files, 'os', origin.os))
        read = origin.os.read
        selected = nodes['/sys/devices/host7/fc_host/host7/port_state']
        changed = []
        def drift(fd, size):
            result = read(fd, size)
            if fds[fd][1] is selected and not result and not changed:
                changed.append(True)
                selected['data'] = b'NoLink\n'  # Same length, identity/timestamps unchanged.
            return result
        with mock.patch.object(origin.os, 'read', drift):
            self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)

    def test_only_last_class_absence_and_complete_scandir_can_be_empty(self):
        nodes, fds, calls, expected, names, data = self.fixture()
        from os_brick.privileged import ordinary_connector_fc as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        self.enterContext(mock.patch.object(native.files, 'os', origin.os))
        names[:] = []
        self.assertEqual([], native.fc_names(expected, 'wwpns'))
        with mock.patch.object(origin.os, 'scandir', side_effect=PermissionError('private enumeration')):
            self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        saved = nodes.pop('/sys/class')
        self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        nodes['/sys/class'] = saved
        for bad in (['host1', 'host1'], ['other'], ['.hidden']*257):
            names[:] = bad
            self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        self.assertEqual({}, fds)

    def test_hidden_entries_match_original_glob_filter_and_invalid_kind_has_no_scan(self):
        nodes, fds, calls, expected, names, data = self.fixture()
        from os_brick.privileged import ordinary_connector_fc as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        self.enterContext(mock.patch.object(native.files, 'os', origin.os))
        names.insert(0, '.ignored')
        self.assertEqual(['5000000000000001']*2, native.fc_names(expected, 'wwpns'))
        calls.clear()
        self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'scan')
        self.assertFalse(any(item[0] == 'scandir' for item in calls))
        self.assertEqual({}, fds)

    def test_iterator_and_own_reopened_fd_close_loss_never_settle(self):
        nodes, fds, calls, expected, names, data = self.fixture()
        from os_brick.privileged import ordinary_connector_fc as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        self.enterContext(mock.patch.object(native.files, 'os', origin.os))
        class Broken:
            def __enter__(self):
                def values():
                    yield SimpleNamespace(name='host7')
                    raise OSError('private iterator loss')
                return values()
            def __exit__(self, *args): pass
        with mock.patch.object(origin.os, 'scandir', return_value=Broken()):
            self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        close = origin.os.close
        lost = []
        def fail(fd):
            path, node, offset = fds[fd]
            selected = path.startswith('/proc/thread-self/fd/') and node is nodes['/sys/class/fc_host']
            close(fd)
            if selected and not lost:
                lost.append(True)
                raise OSError('private owned fd close loss')
        with mock.patch.object(origin.os, 'close', fail):
            self.assertRaises(origin.ObservationIncomplete, native.fc_names, expected, 'wwpns')
        self.assertEqual([True], lost)
        self.assertEqual({}, fds)
