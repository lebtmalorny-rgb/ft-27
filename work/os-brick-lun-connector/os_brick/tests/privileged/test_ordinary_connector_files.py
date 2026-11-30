# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
import unittest
from unittest import mock

from os_brick import privileged
from os_brick.initiator.connectors import iscsi
from os_brick.privileged import ordinary_connector as origin
from os_brick.tests.privileged import test_ordinary_connector_search as peer


class FixedFilesTest(unittest.TestCase):
    def fixture(self):
        nodes, fds, calls, unused = peer.SearchTest.fixture(self)
        from os_brick.privileged import ordinary_connector_files
        self.enterContext(mock.patch.object(ordinary_connector_files, 'os', origin.os))
        for index, path in enumerate(('/etc', '/etc/iscsi'), 201):
            nodes[path] = dict(dev=11, ino=index, mode=0o40755, magic=0x794c7630)
        nodes['/etc/iscsi/initiatorname.iscsi'] = dict(dev=11, ino=203, mode=0o100600,
            magic=0x794c7630, data=b'# fixed fixture\nInitiatorName=iqn.2026-01.example:host\n')
        nodes['/proc/thread-self/status']['data'] = nodes['/proc/thread-self/status']['data'].replace(b'1001', b'0')
        return nodes, fds, calls, origin._observe('osbrick')

    def test_fixed_initiator_preserves_first_exact_original_line_semantics(self):
        nodes, fds, calls, expected = self.fixture()
        original = iscsi.ISCSIConnector.__new__(iscsi.ISCSIConnector)
        original._root_helper = 'unused'
        for data in (b'# comment\nInitiatorName=iqn.2026-01.example:first\nInitiatorName=iqn.second\n',
                     b'InitiatorName=  \nInitiatorName=iqn.second\n',
                     b' InitiatorName=ignored\n# no exact line\n'):
            nodes['/etc/iscsi/initiatorname.iscsi']['data'] = data
            original._execute = mock.Mock(return_value=(data.decode(), ''))
            source_value = original.get_initiator() or None
            with mock.patch.object(privileged.default, 'client_mode', False):
                result = origin.read_initiator(expected)
            self.assertEqual(dict(version=1, purpose='initiator', origin=expected,
                                  kind='read', value=source_value), result)
            original._execute.assert_called_once_with('cat', '/etc/iscsi/initiatorname.iscsi',
                                                       run_as_root=True, root_helper='unused')
            self.assertEqual({}, fds)

    def test_initiator_positive_absence_is_distinct_from_access_failure(self):
        nodes, fds, calls, expected = self.fixture()
        file = nodes.pop('/etc/iscsi/initiatorname.iscsi')
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.read_initiator(expected)
            self.assertEqual(('absent', None), (result['kind'], result['value']))
            nodes['/etc/iscsi/initiatorname.iscsi'] = dict(file, denied=True)
            self.assertRaises(origin.ObservationIncomplete, origin.read_initiator, expected)
        self.assertEqual({}, fds)

    def dmi(self, nodes, fds):
        for index, path in enumerate(('/sys', '/sys/class', '/sys/class/dmi', '/sys/devices',
                                     '/sys/devices/virtual', '/sys/devices/virtual/dmi',
                                     '/sys/devices/virtual/dmi/id'), 301):
            nodes[path] = dict(dev=17, ino=index, mode=0o40755, magic=0x62656572)
        nodes['/sys/class/dmi/id'] = dict(dev=17, ino=308, mode=0o120777, magic=0x62656572,
                                         target='../../devices/virtual/dmi/id')
        nodes['/sys/devices/virtual/dmi/id/product_uuid'] = dict(dev=17, ino=309, mode=0o100400,
            magic=0x62656572, data=b'4f4E4518-3333-4444-8888-555555555555\n', pseudo_size=4096)
        fstat = origin.os.fstat
        def stated(fd):
            result = fstat(fd)
            if 'pseudo_size' in fds[fd][1]:
                result.st_size = fds[fd][1]['pseudo_size']
            return result
        self.enterContext(mock.patch.object(origin.os, 'fstat', stated))
        return nodes['/sys/devices/virtual/dmi/id/product_uuid']

    def test_dmi_qualified_class_relation_preserves_original_case_and_pseudo_size(self):
        from os_brick.privileged import nvmeof
        nodes, fds, calls, expected = self.fixture()
        node = self.dmi(nodes, fds)
        for size in (4096, 0):
            node['pseudo_size'] = size
            with mock.patch.object(privileged.default, 'client_mode', False):
                with mock.patch('builtins.open', mock.mock_open(read_data=node['data'].decode())) as opened:
                    with mock.patch.object(nvmeof.rootwrap, 'custom_execute') as execute:
                        value = nvmeof.get_system_uuid()
                opened.assert_called_once_with('/sys/class/dmi/id/product_uuid', 'r')
                execute.assert_not_called()
                result = origin.read_system_uuid(expected)
            self.assertEqual(dict(version=1, purpose='system_uuid', origin=expected, kind='read', value=value), result)
            self.assertEqual('4f4E4518-3333-4444-8888-555555555555', value)
            self.assertEqual({}, fds)

    def test_dmi_missing_or_unqualified_relation_cannot_grant_cli_fallback(self):
        nodes, fds, calls, expected = self.fixture()
        node = self.dmi(nodes, fds)
        link = nodes['/sys/class/dmi/id']
        with mock.patch.object(privileged.default, 'client_mode', False):
            for target in ('../../devices/other/dmi/id', '/sys/devices/virtual/dmi/id', '../id'):
                link['target'] = target
                calls.clear()
                self.assertRaises(origin.ObservationIncomplete, origin.read_system_uuid, expected)
                self.assertFalse(any(item == ('open', '/sys/devices/virtual/dmi/id/product_uuid') for item in calls))
                self.assertEqual({}, fds)
            link['target'] = '../../devices/virtual/dmi/id'
            del nodes['/sys/devices/virtual/dmi/id/product_uuid']
            self.assertRaises(origin.ObservationIncomplete, origin.read_system_uuid, expected)
            nodes['/sys/devices/virtual/dmi/id/product_uuid'] = dict(node, denied=True)
            self.assertRaises(origin.ObservationIncomplete, origin.read_system_uuid, expected)
        self.assertEqual({}, fds)

    def test_changed_content_or_current_name_cannot_settle(self):
        nodes, fds, calls, expected = self.fixture()
        node = self.dmi(nodes, fds)
        read = origin.os.read
        changed = []
        def drift(fd, size):
            value = read(fd, size)
            if fds[fd][1] is node and not value and not changed:
                changed.append(True)
                node['data'] = b'00000000-3333-4444-8888-555555555555\n'
            return value
        with mock.patch.object(origin.os, 'read', drift), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.read_system_uuid, expected)
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)
        initiator = nodes['/etc/iscsi/initiatorname.iscsi']
        changed.clear()
        def replaced(fd, size):
            value = read(fd, size)
            if fds[fd][1] is initiator and not value and not changed:
                changed.append(True)
                nodes['/etc/iscsi/initiatorname.iscsi'] = dict(initiator, ino=999)
            return value
        with mock.patch.object(origin.os, 'read', replaced), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.read_initiator, expected)
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)

    def test_link_drift_and_namespace_drift_cannot_settle_after_read(self):
        nodes, fds, calls, expected = self.fixture()
        node = self.dmi(nodes, fds)
        read = origin.os.read
        for kind in ('link', 'namespace'):
            changed = []
            def drift(fd, size):
                value = read(fd, size)
                if fds[fd][1] is node and not value and not changed:
                    changed.append(True)
                    if kind == 'link':
                        nodes['/sys/class/dmi/id']['target'] = '../../devices/foreign/dmi/id'
                    else:
                        nodes['/proc/thread-self/ns/mnt'] = dict(nodes['/proc/thread-self/ns/mnt'], ino=999)
                return value
            with mock.patch.object(origin.os, 'read', drift), mock.patch.object(privileged.default, 'client_mode', False):
                self.assertRaises(origin.ObservationIncomplete, origin.read_system_uuid, expected)
            self.assertEqual([True], changed)
            self.assertEqual({}, fds)
            nodes['/sys/class/dmi/id']['target'] = '../../devices/virtual/dmi/id'
            nodes['/proc/thread-self/ns/mnt']['ino'] = 51

    def test_missing_directory_late_file_and_partial_close_keep_uncertainty(self):
        nodes, fds, calls, expected = self.fixture()
        directory = nodes.pop('/etc/iscsi')
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.read_initiator(expected)
            self.assertEqual('absent', result['kind'])
            nodes['/etc/iscsi'] = directory
            selected = nodes.pop('/etc/iscsi/initiatorname.iscsi')
            opened = origin.os.open
            appeared = []
            def appeared_after_absence(path, flags, **kwargs):
                try:
                    return opened(path, flags, **kwargs)
                except FileNotFoundError:
                    if path == 'initiatorname.iscsi' and not appeared:
                        appeared.append(True)
                        nodes['/etc/iscsi/initiatorname.iscsi'] = selected
                    raise
            with mock.patch.object(origin.os, 'open', appeared_after_absence):
                self.assertRaises(origin.ObservationIncomplete, origin.read_initiator, expected)
            self.assertEqual([True], appeared)
            self.assertEqual({}, fds)
            close = origin.os.close
            lost = []
            def lose(fd):
                own = fds[fd][1] is selected
                close(fd)
                if own and not lost:
                    lost.append(True)
                    raise OSError('private close sentinel')
            with mock.patch.object(origin.os, 'close', lose):
                self.assertRaises(origin.ObservationIncomplete, origin.read_initiator, expected)
            self.assertEqual([True], lost)
        self.assertEqual({}, fds)

    def test_worker_reply_redacts_values_and_frozen_input_cannot_rebind(self):
        import copy
        from oslo_privsep import comm
        nodes, fds, calls, expected = self.fixture()
        frozen = copy.deepcopy(expected)
        validate = origin.validate_origin
        changed = []
        def mutate(value):
            if not changed:
                changed.append(True)
                expected['origin'] = 'compute'
                expected['path'] = '/private/changed-origin'
            return validate(value)
        with mock.patch.object(origin, 'validate_origin', mutate), mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.read_initiator(expected)
        self.assertEqual(frozen, result['origin'])
        self.assertNotIn(result['value'], repr(result))
        data = bytearray()
        class Socket:
            def sendall(self, chunk):
                data.extend(chunk)
            def recv(self, size):
                chunk = bytes(data[:size]); del data[:size]
                return chunk
        socket = Socket()
        comm.Serializer(socket).send(result)
        received = next(comm.Deserializer(socket))
        self.assertEqual(result, received)
        origin.require_origin(frozen, received['origin'])
        self.assertEqual({}, fds)

    def test_initiator_exec_equivalence_rejects_mixed_uid_but_dmi_keeps_direct_reader(self):
        nodes, fds, calls, expected = self.fixture()
        self.dmi(nodes, fds)
        status = nodes['/proc/thread-self/status']['data']
        nodes['/proc/thread-self/status']['data'] = status.replace(b'Uid:\t0\t0\t0\t0', b'Uid:\t1001\t1001\t1001\t0')
        current = origin._observe('osbrick')
        self.assertEqual((1001, 1001, 1001, 0), current['credentials']['uid'])
        calls.clear()
        with mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.read_initiator, current)
            self.assertNotIn(('open', '/etc/iscsi/initiatorname.iscsi'), calls)
            result = origin.read_system_uuid(current)
        self.assertEqual('read', result['kind'])
        self.assertEqual({}, fds)
