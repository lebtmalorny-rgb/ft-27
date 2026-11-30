# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private collector parsing; every process/file/network leaf is fake."""
import contextlib
import copy
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from nova import exception, test


class ConnectorValuesTest(test.NoDBTestCase):
    def values(self):
        return dict(initiator='iqn.1993-08.org.debian:01:example',
            wwpns=['5000000000000001'], wwnns=['5000000000000002'],
            root_uuid='A1B2-C3D4', system_uuid=uuids.system,
            nvme_present=True, hostid=uuids.host,
            nvme_nqn='nqn.2014-08.org.nvmexpress:uuid:' + uuids.host,
            lightos_nqn='nqn.2014-08.org.nvmexpress:uuid:' + uuids.host,
            native_multipath=True, found_dsc='found', host_ips=['192.0.2.1', '2001:db8::1'])

    def test_fixed_properties_match_actual_linux_collector_field_merge(self):
        from nova.privsep import ordinary_connector as fixed
        from os_brick.initiator import connector
        from oslo_utils import importutils
        v = self.values()
        returns = dict(BaseLinuxConnector=dict(multipath=True, enforce_multipath=True),
            ISCSIConnector=dict(initiator=v['initiator']),
            FibreChannelConnector=dict(wwpns=v['wwpns'], wwnns=v['wwnns']),
            RBDConnector=dict(do_local_attach=False),
            NVMeOFConnector={'nvme_hostid': v['hostid'], 'uuid': v['root_uuid'],
                'system uuid': v['system_uuid'], 'nqn': v['nvme_nqn'],
                'nvme_native_multipath': True},
            LightOSConnector=dict(nqn=v['lightos_nqn'], found_dsc='found', host_ips=v['host_ips']))
        called = []
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(connector.platform, 'machine', return_value='x86_64'))
            stack.enter_context(mock.patch.object(connector.sys, 'platform', 'linux'))
            for name in connector.unix_connector_list:
                cls = importutils.import_class(name)
                if cls.__name__ in ('FibreChannelConnectorS390X', 'FibreChannelConnectorPPC64'):
                    continue  # Actual platform filter must omit them.
                def getter(*args, _name=cls.__name__, **kwargs):
                    called.append(_name)
                    return copy.deepcopy(returns.get(_name, {}))
                stack.enter_context(mock.patch.object(cls, 'get_connector_properties', new=staticmethod(getter)))
            expected = connector.get_connector_properties('unused', '192.0.2.2', True, True, host='compute1')
        actual = fixed.properties(v, 'compute1', '192.0.2.2', True)
        self.assertEqual(expected, actual)
        self.assertEqual(list(expected), list(actual))
        self.assertIn('LightOSConnector', called)
        self.assertNotIn('FibreChannelConnectorS390X', called)
        self.assertNotIn('FibreChannelConnectorPPC64', called)

    def test_lightos_still_supplies_nqn_when_nvme_cli_is_absent(self):
        from nova.privsep import ordinary_connector as fixed
        v = self.values(); v.update(nvme_present=False, hostid=None, nvme_nqn=None, root_uuid=None)
        result = fixed.properties(v, 'compute1', '192.0.2.2', False)
        self.assertEqual(v['lightos_nqn'], result['nqn'])
        self.assertEqual(False, result['do_local_attach'])
        self.assertNotIn('nvme_hostid', result)
        self.assertNotIn('uuid', result)
        v['nvme_nqn'] = 'nqn.changed'
        self.assertRaises(exception.DeviceMutationConflict, fixed.properties, v, 'compute1', '192.0.2.2', False)

    def test_fixed_query_parsing_never_accepts_free_blkid_option(self):
        from nova.privsep import ordinary_connector as fixed
        self.assertEqual('/dev/mapper/root', fixed.root_source(b'/dev/mapper/root\n'))
        self.assertIsNone(fixed.root_source(b'overlay\n'))
        self.assertEqual('A1B2-C3D4', fixed.filesystem_uuid(b'A1B2-C3D4\n'))
        self.assertEqual('iqn.example:test', fixed.initiator(b'# comment\nInitiatorName=iqn.example:test\n'))
        for value in (b'--help\n', b'/dev/x/../root\n', b'/dev/root\x00', b'/tmp/root\n'):
            self.assertRaises(exception.DeviceMutationConflict, fixed.root_source, value)
        for value in (b'\xff', b'uuid\x00', b'A' * 4097):
            self.assertRaises(exception.DeviceMutationConflict, fixed.filesystem_uuid, value)

class ConnectorFDPeer:
    def peer(self):
        import os
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_connector as native
        nodes = {'/': dict(mode=stat.S_IFDIR | 0o755),
                 '/etc': dict(mode=stat.S_IFDIR | 0o755),
                 '/etc/nvme': dict(mode=stat.S_IFDIR | 0o755),
                 '/etc/nvme/hostnqn': dict(mode=stat.S_IFREG | 0o644, data=b'nqn.example:host\n'),
                 '/etc/nvme/hostid': dict(mode=stat.S_IFREG | 0o644, data=uuids.host.encode() + b'\n')}
        fds, calls = {}, []
        for index, node in enumerate(nodes.values(), 1): node['ino'] = index
        def value(path):
            node = nodes[path]
            return SimpleNamespace(st_dev=1, st_ino=node['ino'], st_mode=node['mode'],
                st_uid=0, st_gid=0, st_size=len(node.get('data', b'')),
                st_mtime_ns=7, st_ctime_ns=8)
        def path_for(path, dir_fd=None):
            return path if dir_fd is None else fds[dir_fd][0].rstrip('/') + '/' + path
        def opened(path, flags, *, dir_fd=None):
            path = path_for(path, dir_fd); calls.append(('open', path, flags))
            if path.startswith('/proc/self/fd/'):
                path = fds[int(path.rsplit('/', 1)[1])][0]
            if path not in nodes: raise FileNotFoundError()
            if nodes[path].get('denied'): raise PermissionError()
            fd = max(fds, default=10) + 1; fds[fd] = [path, 0]; return fd
        def read(fd, size):
            path, position = fds[fd]; data = nodes[path].get('data', b'')
            fds[fd][1] += min(size, len(data) - position)
            return data[position:position + size]
        self.stub_out('nova.privsep.ordinary_connector._context', lambda: {'directory': {'credentials': {'uid': [0]*4, 'gid': [0]*4, 'umask': 0o022}}})
        def stated(path, *, dir_fd=None, follow_symlinks=True):
            path = path_for(path, dir_fd)
            if path not in nodes: raise FileNotFoundError()
            return value(path)
        private_os = SimpleNamespace(**{name: getattr(os, name, 0x200000 if name == 'O_PATH' else 0) for name in
            ('O_PATH', 'O_CLOEXEC', 'O_NOFOLLOW', 'O_DIRECTORY', 'O_RDONLY', 'O_NONBLOCK', 'O_CREAT')})
        private_os.open, private_os.close, private_os.read = opened, lambda fd: fds.pop(fd), read
        private_os.fstat = lambda fd: value(fds[fd][0])
        private_os.stat = stated
        self.stub_out('nova.privsep.ordinary_connector.os', private_os)
        return native, nodes, fds, calls

class ConnectorQueryProjectionTest(test.NoDBTestCase):
    def test_settled_query_codes_and_values_are_finite_and_private(self):
        from nova.privsep import ordinary_connector as native
        for name, raw, expected in (('findmnt', b'/dev/mapper/root\n', '/dev/mapper/root'),
                                   ('blkid', b'A1B2-C3D4\n', 'A1B2-C3D4'),
                                   ('dmidecode', uuids.system.encode() + b'\n', uuids.system),
                                   ('nvme', b'nvme version 2.8\n', True)):
            self.assertEqual(expected, native.query_value(name, dict(version=1, exit_code=0, stdout=raw)))
            self.assertEqual(False if name == 'nvme' else None,
                native.query_value(name, dict(version=1, exit_code=2, stdout=b'PRIVATE-REJECTED')))
        self.assertIsNone(native.query_value('findmnt', dict(version=1, exit_code=0, stdout=b'overlay\n')))
        self.assertIsNone(native.query_value('dmidecode', dict(version=1, exit_code=0, stdout=b'')))

    def test_malformed_query_reply_is_not_optional_negative(self):
        from nova.privsep import ordinary_connector as native
        for reply in (dict(version=True, exit_code=0, stdout=b''),
                      dict(version=1, exit_code=False, stdout=b''),
                      dict(version=1, exit_code=-9, stdout=b''),
                      dict(version=1, exit_code=256, stdout=b''),
                      dict(version=1, exit_code=0, stdout='PRIVATE'),
                      dict(version=1, exit_code=0, stdout=b'X'*4097)):
            error = self.assertRaises(exception.DeviceMutationConflict, native.query_value, 'nvme', reply)
            self.assertNotIn('PRIVATE', str(error))


class ConnectorIpProjectionTest(test.NoDBTestCase):
    def test_actual_lightos_ip_selection_keeps_order_and_only_excludes_lo(self):
        from types import SimpleNamespace
        from os_brick.initiator.connectors import lightos
        from nova.privsep import ordinary_connector as native
        data = {'lo': ['127.0.0.1', '::1'], 'lo0': ['127.0.0.2'],
                'eth0': ['192.0.2.3', 'fe80::12%eth0', '00:11:22:33:44:55', ''],
                'eth1': ['192.0.2.3', '2001:db8::5']}
        entries = [dict(interface=name, address=value) for name, values in data.items() for value in values]
        for enabled in (False, True):
            with mock.patch.object(lightos.psutil, 'net_if_addrs', return_value={
                    name: [SimpleNamespace(address=value) for value in values] for name, values in data.items()}), \
                    mock.patch.object(lightos.netutils, 'is_ipv6_enabled', return_value=enabled):
                expected = lightos.LightOSConnector.get_ip_addresses()
            self.assertEqual(expected, native.host_ips(entries, enabled))
            self.assertEqual('127.0.0.2', expected[0])
            self.assertEqual(2, expected.count('192.0.2.3'))
            self.assertEqual(enabled, 'fe80::12' in expected)


class ConnectorExecutableTest(test.NoDBTestCase):
    peer = ConnectorFDPeer.peer

    def program(self):
        native, nodes, fds, calls = self.peer()
        for index, path in enumerate(('/usr', '/usr/bin', '/usr/sbin'), 20):
            nodes[path] = dict(ino=index, mode=0o040755)
        nodes['/usr/bin/findmnt'] = dict(ino=25, mode=0o100755, data=b'FAKE-EXECUTABLE')
        def object_path(fd):
            self.assertIn(fd, fds)
            return '/proc/self/fd/%d' % fd
        self.stub_out('nova.virt.libvirt.firmware_runtime._object_path', object_path)
        return native, nodes, fds, calls

    def test_fixed_executable_stays_open_through_qualified_query_interval(self):
        native, nodes, fds, calls = self.program()
        with native._binary('findmnt') as value:
            self.assertEqual('/usr/bin/findmnt', value['path'])
            self.assertEqual(25, value['ino'])
            self.assertTrue(any(path == '/usr/bin/findmnt' for path, offset in fds.values()))
            self.assertEqual(64, len(value['sha256']))
        self.assertEqual({}, fds)

    def test_executable_replacement_after_yield_cannot_finish_observation(self):
        native, nodes, fds, calls = self.program()
        def changed():
            with native._binary('findmnt'):
                nodes['/usr/bin/findmnt']['ino'] += 1
        self.assertRaises(exception.DeviceMutationConflict, changed)
        self.assertEqual({}, fds)

    def test_one_missing_fixed_path_never_proves_optional_command_absent(self):
        native, nodes, fds, calls = self.program()
        nodes['/usr/bin/nvme'] = dict(ino=26, mode=0o100755, data=b'ALTERNATE')
        entered = []
        def observed():
            with native._binary('nvme') as value:
                entered.append(value)
        self.assertRaises(exception.DeviceMutationConflict, observed)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_unqualified_search_absence_and_access_error_never_yield_negative(self):
        native, nodes, fds, calls = self.program()
        entered = []
        def observed():
            with native._binary('nvme') as value:
                entered.append(value)
        self.assertRaises(exception.DeviceMutationConflict, observed)
        self.assertEqual([], entered)
        nodes['/usr/sbin/nvme'] = dict(ino=26, mode=0o100755, data=b'FAKE', denied=True)
        self.assertRaises(exception.DeviceMutationConflict, observed)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)


class ConnectorOverlayTableTest(test.NoDBTestCase):
    def text(self):
        return ('77 20 0:11 / / rw,relatime - overlay overlay rw,lowerdir=/lower,upperdir=/upper\n'
                '78 77 0:12 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw\n'
                '79 77 0:13 / /sys ro,nosuid,nodev,noexec,relatime - sysfs sysfs ro\n')

    def test_complete_all_pseudo_table_binds_literal_unique_overlay_root(self):
        from nova.privsep import ordinary_connector as native
        value = native.overlay_table(self.text())
        self.assertEqual(dict(id=77, parent=20, device=[0, 11], root='/',
                              mountpoint='/', fstype='overlay', source='overlay'), value)

    def test_alias_block_source_duplicate_root_or_incomplete_table_refuses(self):
        from nova.privsep import ordinary_connector as native
        for text in ('', self.text()[:-1], self.text().replace('proc proc rw', 'proc / rw'),
                     self.text().replace('proc proc rw', 'ext4 /dev/sda1 rw'),
                     self.text() + '80 77 0:14 / / rw - tmpfs tmpfs rw\n',
                     self.text().replace('overlay overlay rw', 'overlay wrong rw'),
                     self.text().replace(' /proc ', ' /proc/../proc ')):
            self.assertRaises(exception.DeviceMutationConflict, native.overlay_table, text)


class ConnectorOverlayObservationTest(test.NoDBTestCase):
    peer = ConnectorFDPeer.peer
    text = ConnectorOverlayTableTest.text

    def setup_overlay(self):
        native, nodes, fds, calls = self.peer()
        table = [self.text()]
        def kernel_text(path):
            if path == '/proc/self/mountinfo':
                return table[0]
            self.assertTrue(path.startswith('/proc/self/fdinfo/'))
            self.assertIn(int(path.rsplit('/', 1)[1]), fds)
            return 'mnt_id:\t77\n'
        def statx(fd):
            self.assertEqual('/', fds[fd][0])
            return dict(mode=nodes['/']['mode'], uid=0, gid=0,
                        ino=nodes['/']['ino'], device=[0, 11],
                        mount_unique_id=2**32 + 77)
        self.stub_out('nova.privsep.ordinary_nfs_graph._kernel_text', kernel_text)
        self.stub_out('nova.privsep.ceph_mount_observation._statx', statx)
        return native, nodes, fds, calls, table

    def test_overlay_interval_holds_root_and_complete_table(self):
        native, nodes, fds, calls, table = self.setup_overlay()
        with native._overlay() as value:
            self.assertEqual(77, value['mount']['id'])
            self.assertEqual([0, 11], value['root']['device'])
            self.assertEqual(['/',], [path for path, offset in fds.values()])
        self.assertEqual({}, fds)
        self.assertTrue(all(path == '/' for _, path, flags in calls))

    def test_overlay_changed_other_mount_or_root_cannot_finish(self):
        native, nodes, fds, calls, table = self.setup_overlay()
        def changed_table():
            with native._overlay():
                table[0] = table[0].replace('nosuid,nodev', 'nodev,nosuid')
        self.assertRaises(exception.DeviceMutationConflict, changed_table)
        self.assertEqual({}, fds)
        table[0] = self.text()
        def changed_root():
            with native._overlay():
                nodes['/']['ino'] += 1
        self.assertRaises(exception.DeviceMutationConflict, changed_root)
        self.assertEqual({}, fds)

    def test_wrong_root_device_or_mount_id_refuses_before_interval(self):
        native, nodes, fds, calls, table = self.setup_overlay()
        entered = []
        def observed():
            with native._overlay() as value:
                entered.append(value)
        table[0] = table[0].replace('77 20 0:11', '77 20 0:12')
        self.assertRaises(exception.DeviceMutationConflict, observed)
        table[0] = self.text().replace('77 20 0:11', '76 20 0:11')
        self.assertRaises(exception.DeviceMutationConflict, observed)
        self.assertEqual([], entered)
        self.assertEqual({}, fds)

    def test_context_loss_empty_table_and_close_failure_never_settle(self):
        native, nodes, fds, calls, table = self.setup_overlay()
        original = native._context
        def context_loss():
            with native._overlay():
                self.stub_out('nova.privsep.ordinary_connector._context', lambda: {'different': True})
        self.assertRaises(exception.DeviceMutationConflict, context_loss)
        self.stub_out('nova.privsep.ordinary_connector._context', original)
        def empty_table():
            with native._overlay():
                table[0] = ''
        self.assertRaises(exception.DeviceMutationConflict, empty_table)
        self.assertEqual({}, fds)
        table[0] = self.text()
        close = native.os.close
        def lost_close(fd):
            close(fd)
            raise OSError('fake close loss')
        self.stub_out('nova.privsep.ordinary_connector.os.close', lost_close)
        def closed():
            with native._overlay():
                pass
        self.assertRaises(exception.DeviceMutationConflict, closed)
        self.assertEqual({}, fds)


class ConnectorFlagObservationTest(test.NoDBTestCase):
    peer = ConnectorFDPeer.peer

    def flag_peer(self):
        native, nodes, fds, calls = self.peer()
        for index, path in enumerate(('/sys', '/sys/module', '/sys/module/nvme_core',
                '/sys/module/nvme_core/parameters', '/proc', '/proc/sys', '/proc/sys/net',
                '/proc/sys/net/ipv6', '/proc/sys/net/ipv6/conf', '/proc/sys/net/ipv6/conf/default'), 30):
            nodes[path] = dict(ino=index, mode=0o040555)
        nodes['/sys/module/nvme_core/parameters/multipath'] = dict(ino=50, mode=0o100444, data=b'Y\n')
        nodes['/proc/sys/net/ipv6/conf/default/disable_ipv6'] = dict(ino=51, mode=0o100644, data=b'0\n')
        self.stub_out('nova.privsep.ordinary_connector._caller_context', lambda: {'uid': 1001})
        self.stub_out('nova.virt.libvirt.firmware_runtime._object_path', lambda fd: '/proc/self/fd/%d' % fd)
        self.stub_out('nova.virt.libvirt.firmware_runtime._magic',
            lambda fd: 0x62656572 if fds[fd][0].startswith('/sys') else 0x9fa0)
        return native, nodes, fds, calls

    def test_uncached_compute_flags_read_exact_kernel_nodes_without_root_requirement(self):
        from os_brick.initiator.connectors import nvmeof
        from oslo_utils import netutils
        native, nodes, fds, calls = self.flag_peer()
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.native_multipath_supported', None)
        self.stub_out('oslo_utils.netutils._IS_IPV6_ENABLED', None)
        self.assertIs(True, native.compute_flag('native_multipath'))
        self.assertIs(True, native.compute_flag('ipv6'))
        self.assertIs(True, nvmeof.NVMeOFConnector.native_multipath_supported)
        self.assertIs(True, netutils._IS_IPV6_ENABLED)
        self.assertEqual({}, fds)
        before = list(calls)
        nodes.clear()
        self.assertIs(True, native.compute_flag('native_multipath'))
        self.assertIs(True, native.compute_flag('ipv6'))
        self.assertEqual(before, calls)

    def test_absent_compute_flag_is_false_but_access_error_is_not_cached(self):
        from os_brick.initiator.connectors import nvmeof
        native, nodes, fds, calls = self.flag_peer()
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.native_multipath_supported', None)
        path = '/sys/module/nvme_core/parameters/multipath'
        nodes[path]['denied'] = True
        self.assertRaises(exception.DeviceMutationConflict, native.compute_flag, 'native_multipath')
        self.assertIsNone(nvmeof.NVMeOFConnector.native_multipath_supported)
        del nodes[path]
        self.assertIs(False, native.compute_flag('native_multipath'))
        self.assertIs(False, nvmeof.NVMeOFConnector.native_multipath_supported)
        self.assertEqual({}, fds)

    def test_pseudo_file_size_is_not_payload_length(self):
        native, nodes, fds, calls = self.flag_peer()
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.native_multipath_supported', None)
        self.stub_out('oslo_utils.netutils._IS_IPV6_ENABLED', None)
        fstat = native.os.fstat
        def pseudo(fd):
            value = fstat(fd)
            if fds[fd][0].endswith('/multipath'):
                value.st_size = 4096
            elif fds[fd][0].endswith('/disable_ipv6'):
                value.st_size = 0
            return value
        self.stub_out('nova.privsep.ordinary_connector.os.fstat', pseudo)
        self.assertIs(True, native.compute_flag('native_multipath'))
        self.assertIs(True, native.compute_flag('ipv6'))
        self.assertEqual({}, fds)

    def test_changed_contents_context_or_concurrent_cache_never_overwrite(self):
        from os_brick.initiator.connectors import nvmeof
        native, nodes, fds, calls = self.flag_peer()
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.native_multipath_supported', None)
        path = '/sys/module/nvme_core/parameters/multipath'
        original = native.os.read
        def changed(fd, size):
            data = original(fd, size)
            if data and fds[fd][0] == path:
                nodes[path]['data'] = b'N\n'
            return data
        self.stub_out('nova.privsep.ordinary_connector.os.read', changed)
        self.assertRaises(exception.DeviceMutationConflict, native.compute_flag, 'native_multipath')
        self.assertIsNone(nvmeof.NVMeOFConnector.native_multipath_supported)
        self.assertEqual({}, fds)
        self.stub_out('nova.privsep.ordinary_connector.os.read', original)
        nodes[path]['data'] = b'Y\n'
        def concurrent(fd, size):
            data = original(fd, size)
            if data:
                nvmeof.NVMeOFConnector.native_multipath_supported = False
            return data
        self.stub_out('nova.privsep.ordinary_connector.os.read', concurrent)
        self.assertRaises(exception.DeviceMutationConflict, native.compute_flag, 'native_multipath')
        self.assertIs(False, nvmeof.NVMeOFConnector.native_multipath_supported)
        self.assertEqual({}, fds)
        nvmeof.NVMeOFConnector.native_multipath_supported = None
        def changed_context(fd, size):
            data = original(fd, size)
            self.stub_out('nova.privsep.ordinary_connector._caller_context', lambda: {'uid': 1002})
            return data
        self.stub_out('nova.privsep.ordinary_connector.os.read', changed_context)
        self.assertRaises(exception.DeviceMutationConflict, native.compute_flag, 'native_multipath')
        self.assertIsNone(nvmeof.NVMeOFConnector.native_multipath_supported)
        self.assertEqual({}, fds)

    def test_wrong_magic_malformed_data_and_close_loss_do_not_cache(self):
        from os_brick.initiator.connectors import nvmeof
        native, nodes, fds, calls = self.flag_peer()
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnector.native_multipath_supported', None)
        path = '/sys/module/nvme_core/parameters/multipath'
        for data in (b'', b'Y' * 65, b'not-a-flag\n'):
            nodes[path]['data'] = data
            self.assertRaises(exception.DeviceMutationConflict, native.compute_flag, 'native_multipath')
            self.assertIsNone(nvmeof.NVMeOFConnector.native_multipath_supported)
        nodes[path]['data'] = b'Y\n'
        from nova.virt.libvirt import firmware_runtime
        magic = firmware_runtime._magic
        self.stub_out('nova.virt.libvirt.firmware_runtime._magic', lambda fd: 1)
        self.assertRaises(exception.DeviceMutationConflict, native.compute_flag, 'native_multipath')
        self.stub_out('nova.virt.libvirt.firmware_runtime._magic', magic)
        close = native.os.close
        def lost(fd):
            close(fd)
            raise OSError('fake lost close')
        self.stub_out('nova.privsep.ordinary_connector.os.close', lost)
        self.assertRaises(exception.DeviceMutationConflict, native.compute_flag, 'native_multipath')
        self.assertIsNone(nvmeof.NVMeOFConnector.native_multipath_supported)
        self.assertEqual({}, fds)
