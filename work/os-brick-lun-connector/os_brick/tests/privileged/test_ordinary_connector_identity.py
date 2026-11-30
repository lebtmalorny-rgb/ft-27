# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import unittest
from unittest import mock

from os_brick import utils
from os_brick.privileged import ordinary_connector as origin
from os_brick.tests.privileged import test_ordinary_connector as source_peer
from os_brick.tests.privileged import test_ordinary_connector_files as peer


class IdentityTest(unittest.TestCase):
    def fixture(self):
        nodes, fds, calls, unused = peer.FixedFilesTest.fixture(self)
        nodes['/proc/thread-self/status']['data'] = source_peer.STATUS.encode()
        nodes['/etc/nvme'] = dict(dev=11, ino=601, mode=0o40755, magic=0x794c7630)
        nodes['/etc/nvme/hostnqn'] = dict(dev=11, ino=602, mode=0o100644, magic=0x794c7630,
            data=b'nqn.2014-08.org.nvmexpress:uuid:4f4e4518-3333-4444-8888-555555555555\n')
        nodes['/etc/nvme/hostid'] = dict(dev=11, ino=603, mode=0o100600, magic=0x794c7630,
            data=b'4f4e4518-3333-4444-8888-555555555555\n', denied=True)
        return nodes, fds, calls, origin.observe_compute_origin()

    def test_original_compute_read_does_not_touch_unrequested_hostid(self):
        nodes, fds, calls, expected = self.fixture()
        from os_brick.privileged import ordinary_connector_identity as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        with mock.patch('builtins.open', mock.mock_open(read_data=nodes['/etc/nvme/hostnqn']['data'].decode())), \
                mock.patch.object(utils.priv_nvme, 'create_hostnqn') as create:
            wanted = utils.get_host_nqn()
        create.assert_not_called()
        result = native.read_identity(expected, 'hostnqn')
        self.assertEqual('present', result['kind'])
        self.assertEqual(wanted, result['file']['value'])
        self.assertEqual(expected, result['origin'])
        self.assertEqual('hostnqn', result['name'])
        self.assertNotIn(('open', '/etc/nvme/hostid'), calls)
        self.assertEqual({}, fds)

    def test_file_absence_directory_absence_and_unreadable_are_distinct(self):
        nodes, fds, calls, expected = self.fixture()
        from os_brick.privileged import ordinary_connector_identity as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        file = nodes.pop('/etc/nvme/hostnqn')
        result = native.read_identity(expected, 'hostnqn')
        self.assertEqual('file_absent', result['kind'])
        self.assertIsNone(result['file'])
        self.assertIsNotNone(result['parents']['nvme'])
        directory = nodes.pop('/etc/nvme')
        result = native.read_identity(expected, 'hostnqn')
        self.assertEqual('directory_absent', result['kind'])
        self.assertIsNone(result['parents']['nvme'])
        nodes['/etc/nvme'] = directory
        nodes['/etc/nvme/hostnqn'] = dict(file, denied=True)
        self.assertRaises(origin.ObservationIncomplete, native.read_identity, expected, 'hostnqn')
        self.assertEqual({}, fds)

    def test_original_worker_origin_and_same_target_relation_allow_distinct_credentials(self):
        from os_brick import privileged
        from os_brick.privileged import ordinary_connector_identity as native
        nodes, fds, calls, expected = self.fixture()
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        del nodes['/etc/nvme/hostnqn']
        compute = native.read_identity(expected, 'hostnqn')
        nodes['/proc/thread-self/status']['data'] = source_peer.STATUS.replace('1001', '0').encode()
        worker_origin = origin._observe('osbrick')
        with mock.patch.object(privileged.default, 'client_mode', False):
            worker = dict(origin.observe_identity(worker_origin, 'hostnqn'))
            self.assertRaises(origin.ObservationIncomplete, origin.observe_identity, expected, 'hostnqn')
        self.assertNotEqual(compute['origin']['credentials'], worker['origin']['credentials'])
        self.assertTrue(native.missing_target(compute, worker))
        self.assertRaises(origin.ObservationIncomplete, native.read_identity, worker_origin, 'hostnqn')
        self.assertEqual({}, fds)

    def test_observed_target_drift_is_not_cross_origin_creation_authority(self):
        import copy
        from os_brick import privileged
        from os_brick.privileged import ordinary_connector_identity as native
        nodes, fds, calls, expected = self.fixture()
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        del nodes['/etc/nvme/hostnqn']
        compute = native.read_identity(expected, 'hostnqn')
        worker_origin = origin._observe('osbrick')
        with mock.patch.object(privileged.default, 'client_mode', False):
            worker = dict(origin.observe_identity(worker_origin, 'hostnqn'))
        for change in ('mount', 'parent', 'name', 'boot', 'root'):
            bad = copy.deepcopy(worker)
            if change == 'mount': bad['origin']['namespaces']['mnt']['ino'] += 1
            elif change == 'parent': bad['parents']['etc']['ino'] += 1
            elif change == 'name': bad['name'] = 'hostid'
            elif change == 'boot': bad['origin']['boot_id'] = '00000000-3333-4444-8888-555555555555'
            else:
                bad['origin']['root']['ino'] += 1
                bad['parents']['root']['ino'] += 1
            native.validate(bad)
            self.assertRaises(origin.ObservationIncomplete, native.missing_target, compute, bad)
        # No network action is performed by the fixed derived-identity writer;
        # each origin binds its own net namespace without inventing equality.
        changed_net = copy.deepcopy(worker)
        changed_net['origin']['namespaces']['net']['ino'] += 1
        self.assertTrue(native.missing_target(compute, changed_net))
        self.assertEqual({}, fds)

    def test_empty_malformed_or_changed_identity_is_not_absence(self):
        nodes, fds, calls, expected = self.fixture()
        from os_brick.privileged import ordinary_connector_identity as native
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        node = nodes['/etc/nvme/hostnqn']
        for data in (b'', b'not-an-nqn', b'\xff', b'nqn.' + b'x'*4096):
            node['data'] = data
            self.assertRaises(origin.ObservationIncomplete, native.read_identity, expected, 'hostnqn')
            self.assertEqual({}, fds)
        node['data'] = b'nqn.2026-01.example:host'
        read = origin.os.read
        changed = []
        def drift(fd, size):
            result = read(fd, size)
            if fds[fd][1] is node and not result and not changed:
                changed.append(True)
                node['data'] = b'nqn.2026-01.example:peer'
            return result
        with mock.patch.object(origin.os, 'read', drift):
            self.assertRaises(origin.ObservationIncomplete, native.read_identity, expected, 'hostnqn')
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)

    def test_worker_identity_wire_retains_closed_snapshot_without_private_repr(self):
        from os_brick import privileged
        from oslo_privsep import comm
        from os_brick.privileged import ordinary_connector_identity as native
        nodes, fds, calls, expected = self.fixture()
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        worker_origin = origin._observe('osbrick')
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.observe_identity(worker_origin, 'hostnqn')
        self.assertNotIn(result['file']['value'], repr(result))
        data = bytearray()
        class Socket:
            def sendall(self, chunk): data.extend(chunk)
            def recv(self, size):
                chunk = bytes(data[:size]); del data[:size]
                return chunk
        socket = Socket()
        comm.Serializer(socket).send(result)
        received = next(comm.Deserializer(socket))
        native.validate(received)
        self.assertEqual(result, received)
        self.assertEqual({}, fds)

    def creator(self, name):
        from os_brick.privileged import ordinary_connector_identity as native
        nodes, fds, calls, compute_origin = self.fixture()
        self.enterContext(mock.patch.object(native, 'os', origin.os))
        del nodes['/etc/nvme/' + name]
        compute = native.read_identity(compute_origin, name)
        nodes['/proc/thread-self/status']['data'] = source_peer.STATUS.replace('1001', '0').replace('1002', '0').encode()
        worker_origin = origin._observe('osbrick')
        worker = native._observe(worker_origin, name, 'osbrick')
        effects = []
        opened = origin.os.open
        def opening(path, flags, *, dir_fd=None):
            if dir_fd is not None:
                parent = next(key for key, node in nodes.items() if node is fds[dir_fd][1])
                path = parent.rstrip('/') + '/' + path
                return opened(path, flags)
            return opened(path, flags)
        self.enterContext(mock.patch.object(origin.os, 'open', opening))
        def create(parent, selected):
            self.assertEqual(name, selected)
            self.assertIs(nodes['/etc/nvme'], fds[parent][1])
            path = '/etc/nvme/' + selected
            if path in nodes:
                raise FileExistsError()
            effects.append('create')
            nodes[path] = dict(dev=11, ino=700, mode=0o100644, magic=0x794c7630, data=b'')
            return origin.os.open(path, 0)
        def write(fd, data):
            effects.append(('write', data))
            node = fds[fd][1]
            node['data'] += data; node['mtime'] = 2; node['ctime'] = 2
            return len(data)
        def sync(fd):
            effects.append('sync-directory' if fds[fd][1] is nodes['/etc/nvme'] else 'sync-file')
        def close(fd):
            effects.append('close-file'); origin.os.close(fd)
        self.enterContext(mock.patch.object(native, '_create_once', create, create=True))
        self.enterContext(mock.patch.object(native, '_write_once', write, create=True))
        self.enterContext(mock.patch.object(native, '_sync_once', sync, create=True))
        self.enterContext(mock.patch.object(native, '_close_once', close, create=True))
        return native, nodes, fds, calls, worker_origin, compute, worker, effects

    def test_fixed_worker_creator_uses_original_hostid_newline_and_nqn_bytes_once(self):
        from os_brick import privileged
        identifier = '4f4e4518-3333-4444-8888-555555555555'
        for name in ('hostnqn', 'hostid'):
            with self.subTest(name=name):
                native, nodes, fds, calls, worker_origin, compute, worker, effects = self.creator(name)
                with mock.patch.object(privileged.default, 'client_mode', False):
                    result = origin.create_identity(worker_origin, compute, worker, identifier)
                payload = (('nqn.2014-08.org.nvmexpress:uuid:' + identifier) if name == 'hostnqn' else identifier + '\n').encode()
                self.assertEqual(payload, nodes['/etc/nvme/' + name]['data'])
                self.assertEqual(['create', ('write', payload), 'sync-file', 'close-file', 'sync-directory'], effects)
                self.assertEqual('present', result['kind'])
                self.assertEqual(payload.decode().strip(), result['file']['value'])
                self.assertEqual({}, fds)

    def test_creator_preexisting_or_raced_file_never_adopts_or_retries(self):
        from os_brick import privileged
        native, nodes, fds, calls, worker_origin, compute, worker, effects = self.creator('hostnqn')
        with mock.patch.object(privileged.default, 'client_mode', False):
            nodes['/etc/nvme/hostnqn'] = dict(dev=11, ino=900, mode=0o100644, magic=0x794c7630,
                data=b'nqn.2026-01.example:foreign')
            self.assertRaises(origin.ObservationIncomplete, origin.create_identity, worker_origin, compute, worker,
                              '4f4e4518-3333-4444-8888-555555555555')
            self.assertEqual([], effects)
            del nodes['/etc/nvme/hostnqn']
            def raced(parent, name):
                effects.append('create-race')
                raise FileExistsError('private competing writer')
            with mock.patch.object(native, '_create_once', raced):
                self.assertRaises(origin.ObservationIncomplete, origin.create_identity, worker_origin, compute, worker,
                                  '4f4e4518-3333-4444-8888-555555555555')
            self.assertEqual(['create-race'], effects)
        self.assertEqual({}, fds)

    def test_short_write_sync_or_close_loss_leaves_created_file_without_cleanup(self):
        from os_brick import privileged
        identifier = '4f4e4518-3333-4444-8888-555555555555'
        for failure in ('write', 'sync-file', 'close-file', 'sync-directory'):
            with self.subTest(failure=failure):
                native, nodes, fds, calls, worker_origin, compute, worker, effects = self.creator('hostnqn')
                write, sync, close = native._write_once, native._sync_once, native._close_once
                def writing(fd, data):
                    return write(fd, data[:-1]) if failure == 'write' else write(fd, data)
                def syncing(fd):
                    kind = 'sync-directory' if fds[fd][1] is nodes['/etc/nvme'] else 'sync-file'
                    sync(fd)
                    if failure == kind:
                        raise OSError('private sync failure')
                def closing(fd):
                    close(fd)
                    if failure == 'close-file':
                        raise OSError('private close loss')
                with mock.patch.object(native, '_write_once', writing), \
                        mock.patch.object(native, '_sync_once', syncing), \
                        mock.patch.object(native, '_close_once', closing), \
                        mock.patch.object(privileged.default, 'client_mode', False):
                    self.assertRaises(origin.ObservationIncomplete, origin.create_identity, worker_origin, compute, worker, identifier)
                self.assertIn('/etc/nvme/hostnqn', nodes)
                self.assertEqual(1, effects.count('create'))
                self.assertEqual(1, effects.count('close-file'))
                self.assertEqual(1, len([item for item in effects if isinstance(item, tuple) and item[0] == 'write']))
                self.assertEqual({}, fds)
                with mock.patch.object(privileged.default, 'client_mode', False):
                    self.assertRaises(origin.ObservationIncomplete, origin.create_identity, worker_origin, compute, worker, identifier)
                self.assertEqual(1, effects.count('create'))

    def test_after_close_same_inode_mode_or_exact_bytes_drift_refuses(self):
        from os_brick import privileged
        identifier = '4f4e4518-3333-4444-8888-555555555555'
        for failure in ('mode', 'same-length-whitespace'):
            with self.subTest(failure=failure):
                native, nodes, fds, calls, worker_origin, compute, worker, effects = self.creator('hostid')
                close = native._close_once
                def changed(fd):
                    close(fd)
                    node = nodes['/etc/nvme/hostid']
                    if failure == 'mode':
                        node['mode'] = 0o100600
                    else:
                        # Keep synthetic inode/size/timestamps identical: only
                        # exact byte check can distinguish newline from CR.
                        node['data'] = identifier.encode() + b'\r'
                with mock.patch.object(native, '_close_once', changed), mock.patch.object(privileged.default, 'client_mode', False):
                    self.assertRaises(origin.ObservationIncomplete, origin.create_identity, worker_origin, compute, worker, identifier)
                self.assertEqual(1, effects.count('create'))
                self.assertEqual(1, effects.count('close-file'))
                self.assertEqual({}, fds)

    def mkdir_fixture(self):
        native, nodes, fds, calls, worker_origin, compute, worker, effects = self.creator('hostnqn')
        del nodes['/etc/nvme']
        worker_status = nodes['/proc/thread-self/status']['data']
        nodes['/proc/thread-self/status']['data'] = source_peer.STATUS.encode()
        compute = native.read_identity(compute['origin'], 'hostnqn')
        nodes['/proc/thread-self/status']['data'] = worker_status
        worker = native._observe(worker_origin, 'hostnqn', 'osbrick')
        def mkdir(name, mode, *, dir_fd):
            self.assertEqual(('nvme', 0o755), (name, mode))
            self.assertIs(nodes['/etc'], fds[dir_fd][1])
            effects.append('mkdir')
            if '/etc/nvme' in nodes:
                raise FileExistsError()
            nodes['/etc/nvme'] = dict(dev=11, ino=701, mode=0o40755, magic=0x794c7630)
        def sync(fd):
            effects.append('sync-made' if fds[fd][1] is nodes['/etc/nvme'] else 'sync-etc')
        self.enterContext(mock.patch.object(origin.os, 'mkdir', mkdir, create=True))
        self.enterContext(mock.patch.object(native, '_sync_once', sync))
        return native, nodes, fds, calls, worker_origin, compute, worker, effects

    def test_fixed_worker_mkdir_retains_selected_file_absence_for_next_step(self):
        from os_brick import privileged
        native, nodes, fds, calls, worker_origin, compute, worker, effects = self.mkdir_fixture()
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.mkdir_identity(worker_origin, compute, worker)
        self.assertEqual('file_absent', result['kind'])
        self.assertEqual(701, result['parents']['nvme']['ino'])
        self.assertEqual(['mkdir', 'sync-made', 'sync-etc'], effects)
        self.assertEqual({}, fds)
        with mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.mkdir_identity, worker_origin, compute, worker)
        self.assertEqual(['mkdir', 'sync-made', 'sync-etc'], effects)

    def test_mkdir_committed_loss_or_sync_failure_is_not_retried_or_adopted(self):
        from os_brick import privileged
        for failure in ('mkdir-lost', 'sync-made', 'sync-etc'):
            with self.subTest(failure=failure):
                native, nodes, fds, calls, worker_origin, compute, worker, effects = self.mkdir_fixture()
                mkdir, sync = origin.os.mkdir, native._sync_once
                def made(name, mode, **kwargs):
                    mkdir(name, mode, **kwargs)
                    if failure == 'mkdir-lost':
                        raise InterruptedError('private committed mkdir loss')
                def synced(fd):
                    kind = 'sync-made' if fds[fd][1] is nodes['/etc/nvme'] else 'sync-etc'
                    sync(fd)
                    if failure == kind:
                        raise OSError('private durability failure')
                with mock.patch.object(origin.os, 'mkdir', made), mock.patch.object(native, '_sync_once', synced), \
                        mock.patch.object(privileged.default, 'client_mode', False):
                    self.assertRaises(origin.ObservationIncomplete, origin.mkdir_identity, worker_origin, compute, worker)
                self.assertIn('/etc/nvme', nodes)
                self.assertEqual(1, effects.count('mkdir'))
                with mock.patch.object(privileged.default, 'client_mode', False):
                    self.assertRaises(origin.ObservationIncomplete, origin.mkdir_identity, worker_origin, compute, worker)
                self.assertEqual(1, effects.count('mkdir'))
                self.assertEqual({}, fds)

    def test_creator_umask_or_setgid_parent_refuses_before_effect(self):
        import copy
        from os_brick import privileged
        native, nodes, fds, calls, worker_origin, compute, worker, effects = self.creator('hostnqn')
        for kind in ('umask', 'parent'):
            bad_origin, bad_worker, bad_compute = copy.deepcopy((worker_origin, worker, compute))
            if kind == 'umask':
                bad_origin['credentials']['umask'] = 0o077
                bad_worker['origin']['credentials']['umask'] = 0o077
            else:
                bad_worker['parents']['nvme']['mode'] |= 0o2000
                bad_compute['parents']['nvme']['mode'] |= 0o2000
            with mock.patch.object(privileged.default, 'client_mode', False):
                self.assertRaises(origin.ObservationIncomplete, origin.create_identity, bad_origin, bad_compute, bad_worker,
                                  '4f4e4518-3333-4444-8888-555555555555')
            self.assertEqual([], effects)
            self.assertEqual({}, fds)

    def test_fixed_libc_create_write_sync_close_are_single_calls_without_retry(self):
        import ctypes
        from types import SimpleNamespace
        from os_brick.privileged import ordinary_connector_identity as native
        constants = SimpleNamespace(O_WRONLY=1, O_CREAT=64, O_EXCL=128, O_NOFOLLOW=131072, O_CLOEXEC=524288)
        call = mock.Mock(return_value=-1)
        library = SimpleNamespace(openat=call, write=call, fsync=call, close=call)
        with mock.patch.object(native, 'os', constants), mock.patch.object(ctypes, 'CDLL', return_value=library):
            self.assertRaises(origin.ObservationIncomplete, native._create_once, 22, 'hostnqn')
            call.assert_called_once_with(22, b'hostnqn', 1|64|128|131072|524288, 0o644)
            call.reset_mock(); call.return_value = 3
            self.assertEqual(3, native._write_once(23, b'fake'))
            self.assertEqual(1, call.call_count)
            self.assertEqual(4, call.call_args.args[2])
            self.assertEqual(b'fake', ctypes.string_at(call.call_args.args[1], 4))
            for function in (native._sync_once, native._close_once):
                call.reset_mock(); call.return_value = -1
                self.assertRaises(origin.ObservationIncomplete, function, 23)
                call.assert_called_once_with(23)
