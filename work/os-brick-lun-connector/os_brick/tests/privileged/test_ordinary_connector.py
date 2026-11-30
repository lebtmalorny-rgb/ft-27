# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fake-only fixed origin observations; never start a privsep daemon."""
import contextlib
import copy
import json
import unittest
from unittest import mock

from os_brick import privileged
from os_brick.privileged import ordinary_connector as native

BOOT = '9d98f846-676c-446e-bc06-23c97dfd26fb'
INCARNATION = '75fb54c5-0240-469e-9d0c-770f50b949ca'
STATUS = ('Uid:\t1001\t1001\t1001\t1001\nGid:\t1002\t1002\t1002\t1002\n'
          'Groups:\t1002 1003 \nUmask:\t0022\nCapInh:\t0000000000000000\n'
          'CapPrm:\t0000000000000000\nCapEff:\t0000000000000000\n'
          'CapBnd:\t000001ffffffffff\nCapAmb:\t0000000000000000\n'
          'NoNewPrivs:\t0\nSeccomp:\t0\n')


class OriginTest(unittest.TestCase):
    def origin(self):
        stack = self.enterContext(contextlib.ExitStack())
        values = dict(status=STATUS, boot=BOOT + '\n')
        root = dict(dev=11, ino=2, mode=0o40755, uid=0, gid=0, mount_id=77)
        namespaces = dict(mnt=dict(dev=4, ino=51), net=dict(dev=4, ino=52))
        @contextlib.contextmanager
        def held_root():
            yield copy.deepcopy(root)
        @contextlib.contextmanager
        def held_namespaces():
            yield copy.deepcopy(namespaces)
        def read(path):
            if path == '/proc/thread-self/status':
                return values['status']
            self.assertEqual('/proc/sys/kernel/random/boot_id', path)
            return values['boot']
        for name, value in (('_INCARNATION', (4242, INCARNATION)),
                            ('_read', read), ('_root', held_root),
                            ('_namespaces', held_namespaces)):
            stack.enter_context(mock.patch.object(native, name, value))
        stack.enter_context(mock.patch.object(native.os, 'getpid', return_value=4242))
        stack.enter_context(mock.patch.object(native.platform, 'system', return_value='Linux'))
        stack.enter_context(mock.patch.object(native.platform, 'machine', return_value='x86_64'))
        stack.enter_context(mock.patch.dict(native.os.environ,
            {'PATH': '/usr/bin:/usr/sbin', 'PRIVATE_TEST_SECRET': 'never-in-origin'}, clear=True))
        return values, root, namespaces

    def test_origin_records_actual_unprivileged_context_and_only_path(self):
        self.origin()
        value = native._observe('osbrick')
        self.assertEqual('osbrick', value['origin'])
        self.assertEqual((1001,) * 4, value['credentials']['uid'])
        self.assertEqual((1002, 1003), value['credentials']['groups'])
        self.assertEqual('/usr/bin:/usr/sbin', value['path'])
        self.assertEqual(INCARNATION, value['incarnation'])
        self.assertNotIn('never-in-origin', json.dumps(value))
        self.assertNotIn('PRIVATE_TEST_SECRET', json.dumps(value))
        native.validate_origin(value)

    def test_no_arg_endpoint_uses_actual_osbrick_context_registration(self):
        self.origin()
        self.assertTrue(privileged.default.is_entrypoint(native.observe_origin))
        with mock.patch.object(privileged.default, 'client_mode', False):
            self.assertEqual('osbrick', native.observe_origin()['origin'])
            with self.assertRaises(TypeError):
                native.observe_origin('findmnt')
        self.assertEqual('compute', native.observe_compute_origin()['origin'])

    def test_unset_path_is_distinct_from_empty_and_no_other_env_is_returned(self):
        self.origin()
        native.os.environ.pop('PATH')
        self.assertIsNone(native._observe('osbrick')['path'])
        native.os.environ['PATH'] = ''
        self.assertEqual('', native._observe('osbrick')['path'])

    def test_credentials_or_path_drift_never_returns_observation(self):
        values, unused_root, unused_namespaces = self.origin()
        read = native._read
        def changed(path):
            value = read(path)
            if path.endswith('/status'):
                values['status'] = STATUS.replace('Uid:\t1001', 'Uid:\t1002')
            return value
        with mock.patch.object(native, '_read', changed):
            with self.assertRaises(native.ObservationIncomplete):
                native._observe('osbrick')
        values['status'] = STATUS
        def changed_path(path):
            value = read(path)
            native.os.environ['PATH'] = '/different'
            return value
        with mock.patch.object(native, '_read', changed_path):
            with self.assertRaises(native.ObservationIncomplete):
                native._observe('osbrick')

    def test_fork_and_expected_worker_identity_are_not_adopted(self):
        self.origin()
        before = native._observe('osbrick')
        with mock.patch.object(native.os, 'getpid', return_value=4243):
            with self.assertRaises(native.ObservationIncomplete):
                native._observe('osbrick')
            native._after_fork()
            after = native._observe('osbrick')
            self.assertNotEqual(before['incarnation'], after['incarnation'])
            self.assertEqual(4243, after['pid'])
            with self.assertRaises(native.ObservationIncomplete):
                native.require_origin(before, after)
        changed = copy.deepcopy(before)
        changed['origin'] = 'compute'
        with self.assertRaises(native.ObservationIncomplete):
            native.require_origin(before, changed)

    def test_bad_or_private_exception_never_exposes_contents(self):
        self.origin()
        with mock.patch.object(native, '_read', side_effect=OSError('never-in-origin')):
            with self.assertRaises(native.ObservationIncomplete) as result:
                native._observe('osbrick')
        self.assertNotIn('never-in-origin', str(result.exception))
        self.assertIsNone(result.exception.__cause__)
        value = native._observe('osbrick')
        value['version'] = True
        with self.assertRaises(native.ObservationIncomplete):
            native.validate_origin(value)

    def test_actual_privsep_reply_logging_is_redacted_and_wire_dto_validates(self):
        from concurrent import futures
        from types import SimpleNamespace
        from oslo_privsep import comm
        from oslo_privsep import daemon
        self.origin()
        native.os.environ['PATH'] = '/private/origin-canary/bin'
        with mock.patch.object(privileged.default, 'client_mode', False):
            value = native.observe_origin()
        data, logs = bytearray(), []
        class Socket:
            def sendall(self, chunk):
                data.extend(chunk)
            def recv(self, size):
                chunk = bytes(data[:size]); del data[:size]
                return chunk
        socket = Socket()
        server = daemon.Daemon.__new__(daemon.Daemon)
        server.channel = SimpleNamespace(send=comm.Serializer(socket).send)
        result = futures.Future()
        result.set_result((comm.Message.RET.value, value))
        with mock.patch.object(daemon.LOG, 'debug',
                side_effect=lambda fmt, args, **kw: logs.append(fmt % args)):
            server._create_done_callback(7)(result)
        self.assertTrue(logs)
        self.assertTrue(all('origin-canary' not in item for item in logs))
        msgid, (kind, received) = next(comm.Deserializer(socket))
        self.assertEqual(7, msgid)
        self.assertEqual(comm.Message.RET.value, kind)
        self.assertIs(type(received), dict)
        self.assertEqual('/private/origin-canary/bin', received['path'])
        native.validate_origin(received)
        native.require_origin(native._observe('osbrick'), received)

    def test_installed_wire_sequence_shape_preserves_closed_origin(self):
        from oslo_privsep import comm
        self.origin()
        data = bytearray()
        class Socket:
            def sendall(self, chunk):
                data.extend(chunk)
            def recv(self, size):
                chunk = bytes(data[:size]); del data[:size]
                return chunk
        socket = Socket()
        value = native._observe('osbrick')
        comm.Serializer(socket).send(value)
        received = next(comm.Deserializer(socket))
        native.validate_origin(received)
        native.require_origin(value, received)


class OriginFDTest(unittest.TestCase):
    def peer(self):
        import os
        from types import SimpleNamespace
        stack = self.enterContext(contextlib.ExitStack())
        nodes = {'/': dict(dev=11, ino=2, mode=0o40755),
                 '/proc/thread-self/ns/mnt': dict(dev=4, ino=51, mode=0o100444, magic=0x6e736673),
                 '/proc/thread-self/ns/net': dict(dev=4, ino=52, mode=0o100444, magic=0x6e736673),
                 '/proc/thread-self/status': dict(dev=5, ino=61, mode=0o100444, magic=0x9fa0, data=STATUS.encode()),
                 '/proc/sys/kernel/random/boot_id': dict(dev=5, ino=62, mode=0o100444, magic=0x9fa0, data=(BOOT + '\n').encode())}
        fds, calls = {}, []
        def value(node):
            return SimpleNamespace(st_dev=node['dev'], st_ino=node['ino'],
                                   st_mode=node['mode'], st_uid=0, st_gid=0, st_size=0)
        def opened(path, flags):
            calls.append(('open', path))
            if path.startswith('/proc/thread-self/fdinfo/'):
                target = int(path.rsplit('/', 1)[1])
                self.assertIn(target, fds)
                nodes[path] = dict(dev=5, ino=100+target, mode=0o100444,
                                   magic=0x9fa0, data=b'mnt_id:\t77\n')
            if path.startswith('/proc/thread-self/fd/'):
                node = fds[int(path.rsplit('/', 1)[1])][1]
            else:
                node = nodes[path]
            if node.get('denied'):
                raise PermissionError('private path sentinel')
            fd = max(fds, default=10) + 1
            fds[fd] = [path, node, 0]
            return fd
        def read(fd, size):
            path, node, offset = fds[fd]
            data = node.get('data', b'')[offset:offset+size]
            fds[fd][2] += len(data)
            return data
        def close(fd):
            calls.append(('close', fd)); del fds[fd]
        private = SimpleNamespace(open=opened, read=read, close=close,
            fstat=lambda fd: value(fds[fd][1]), getpid=lambda: 4242,
            environ={'PATH': '/usr/bin:/usr/sbin'}, defpath='/bin:/usr/bin',
            **{name: getattr(os, name, 0) for name in ('O_CLOEXEC', 'O_NOFOLLOW', 'O_DIRECTORY', 'O_RDONLY', 'O_NONBLOCK')})
        stack.enter_context(mock.patch.object(native, 'os', private))
        stack.enter_context(mock.patch.object(native, '_magic', lambda fd: fds[fd][1].get('magic', 0)))
        stack.enter_context(mock.patch.object(native, '_INCARNATION', (4242, INCARNATION)))
        stack.enter_context(mock.patch.object(native.platform, 'system', return_value='Linux'))
        stack.enter_context(mock.patch.object(native.platform, 'machine', return_value='x86_64'))
        return nodes, fds, calls

    def test_actual_origin_fd_chain_pins_thread_namespaces_and_root(self):
        nodes, fds, calls = self.peer()
        value = native.observe_compute_origin()
        self.assertEqual((1001,) * 4, value['credentials']['uid'])
        self.assertEqual(dict(dev=4, ino=52), value['namespaces']['net'])
        self.assertEqual(77, value['root']['mount_id'])
        self.assertEqual({}, fds)
        self.assertTrue(any(item == ('open', '/proc/thread-self/status') for item in calls))
        self.assertFalse(any(item[0] == 'open' and '/proc/self/' in item[1] for item in calls))

    def test_actual_held_namespace_or_root_replacement_cannot_settle(self):
        nodes, fds, calls = self.peer()
        read = native.os.read
        changed = []
        def replaced(fd, size):
            data = read(fd, size)
            # Trigger only after the namespace handles have been acquired.
            if data and any(row[0] == '/proc/thread-self/ns/net' for row in fds.values()) and not changed:
                nodes['/proc/thread-self/ns/net'] = dict(nodes['/proc/thread-self/ns/net'], ino=99)
                changed.append(True)
            return data
        with mock.patch.object(native.os, 'read', replaced):
            with self.assertRaises(native.ObservationIncomplete):
                native._observe('osbrick')
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)
        original_root = nodes['/']
        def replace_root(fd, size):
            data = read(fd, size)
            if data and any(row[0] == '/proc/thread-self/ns/net' for row in fds.values()):
                nodes['/'] = dict(original_root, ino=99)
            return data
        with mock.patch.object(native.os, 'read', replace_root):
            with self.assertRaises(native.ObservationIncomplete):
                native._observe('osbrick')
        self.assertEqual({}, fds)

    def test_proc_magic_bounds_and_close_loss_refuse_without_private_error(self):
        nodes, fds, calls = self.peer()
        path = '/proc/thread-self/status'
        node = nodes[path]
        for updates in (dict(magic=1), dict(data=b'x' * 65537), dict(denied=True)):
            nodes[path] = dict(node, **updates)
            with self.assertRaises(native.ObservationIncomplete) as result:
                native._observe('osbrick')
            self.assertNotIn('private path sentinel', str(result.exception))
            self.assertEqual({}, fds)
        nodes[path] = node
        close = native.os.close
        def lost(fd):
            close(fd)
            raise OSError('private path sentinel')
        with mock.patch.object(native.os, 'close', lost):
            with self.assertRaises(native.ObservationIncomplete):
                native._observe('osbrick')
        self.assertEqual({}, fds)


class OriginErrorWireTest(unittest.TestCase):
    origin = OriginTest.origin
    def test_actual_daemon_failure_logs_and_wire_keep_only_fixed_error(self):
        import traceback
        from oslo_privsep import comm
        from oslo_privsep import daemon
        self.origin()
        server = daemon.Daemon.__new__(daemon.Daemon)
        server.context = privileged.default
        logs = []
        def logged(fmt, args, **kwargs):
            logs.append(fmt % args)
            if kwargs.get('exc_info'):
                logs.append(traceback.format_exc())
        with mock.patch.object(privileged.default, 'client_mode', False), \
                mock.patch.object(native, '_read', side_effect=OSError('private-origin-error-canary')), \
                mock.patch.object(daemon.LOG, 'debug', side_effect=logged):
            result = server._process_cmd(9, comm.Message.CALL,
                'os_brick.privileged.ordinary_connector.observe_origin', (), {})
        self.assertEqual(comm.Message.ERR.value, result[0])
        self.assertEqual(('Connector origin observation incomplete',), result[2])
        self.assertTrue(logs)
        self.assertTrue(all('private-origin-error-canary' not in item for item in logs))

    def test_malformed_status_or_origin_dto_never_qualifies(self):
        values, unused_root, unused_namespace = self.origin()
        for status in (STATUS + 'Uid:\t0 0 0 0\n', STATUS.replace('Umask:\t0022', 'Umask:\t0999'),
                       STATUS.replace('CapEff:\t0000000000000000', 'CapEff:\tbad'),
                       STATUS.replace('Groups:\t1002 1003 ', 'Groups:\t1002 1002 ')):
            values['status'] = status
            with self.assertRaises(native.ObservationIncomplete):
                native._observe('osbrick')
        values['status'] = STATUS
        before = native._observe('osbrick')
        for key, value in (('pid', True), ('origin', 'nova-worker'), ('path', 'x' * 8193),
                           ('incarnation', 'invalid')):
            changed = copy.deepcopy(before); changed[key] = value
            with self.assertRaises(native.ObservationIncomplete):
                native.validate_origin(changed)
