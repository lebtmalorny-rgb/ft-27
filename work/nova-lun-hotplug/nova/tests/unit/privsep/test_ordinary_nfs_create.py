# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite explicit creation policy only; no mount/helper/network execution."""
import copy
import importlib
from unittest import mock

from nova import exception, test


class NfsCreationPolicyTest(test.NoDBTestCase):
    def test_default_input_keeps_policy_unspecified_for_kernel_selection(self):
        native = importlib.import_module('nova.privsep.ordinary_nfs_create')
        for argv in ([], ['-o', ''], ['-o', 'defaults']):
            try:
                value = native.policy('192.0.2.55:/export', argv)
            except exception.DeviceMutationConflict:
                self.fail('ordinary defaults have no creation policy')
            self.assertEqual(dict(version=2, export='192.0.2.55:/export',
                server='192.0.2.55', profile='defaults-v4'), value)
            # A default request must never become legacy explicit mount data.
            self.assertRaises(exception.DeviceMutationConflict, native.data, value)

    def test_unsupported_inputs_refuse_before_directory_or_helper_observation(self):
        from nova.tests import fixtures as nova_fixtures
        self.useFixture(nova_fixtures.PrivsepFixture())
        native = importlib.import_module('nova.privsep.ordinary_nfs_create')
        with mock.patch.object(native.directory, 'capture', side_effect=AssertionError('directory observation')) as capture, \
                mock.patch.object(native, 'helper_checks', side_effect=AssertionError('helper observation')) as helper, \
                mock.patch.object(native, 'validate_context', side_effect=AssertionError('context validation')) as context:
            for argv in (['-o', 'bg'], ['-o', 'vers=3'], ['-o', 'defaults,soft']):
                self.assertRaises(exception.DeviceMutationConflict, native.policy, '192.0.2.55:/export', argv)
                self.assertRaises(exception.DeviceMutationConflict, native.inspect_create,
                    '/nova', '192.0.2.55:/export', argv, 'volume', 'raw', {})
            capture.assert_not_called()
            helper.assert_not_called()
            context.assert_not_called()

    def candidate(self):
        native = importlib.import_module('nova.privsep.ordinary_nfs_create')
        argv = ['-o', 'rw,hard,vers=4.2,proto=tcp,sec=sys,port=2049',
                '-o', 'clientaddr=192.0.2.60,timeo=600,retrans=2']
        return native, argv, native.policy('192.0.2.55:/export', argv)

    def test_exact_explicit_policy_has_no_invented_defaults_or_vfs_text(self):
        native, argv, value = self.candidate()
        self.assertEqual(dict(version=1, export='192.0.2.55:/export',
            server='192.0.2.55', minor='4.2', clientaddr='192.0.2.60',
            timeo=600, retrans=2), value)
        self.assertEqual('vers=4.2,proto=tcp,sec=sys,hard,port=2049,clientaddr=192.0.2.60,timeo=600,retrans=2,addr=192.0.2.55', native.data(value))
        for bad in (['-o'], argv + ['-o', 'rw'], argv + ['-o', 'addr=192.0.2.99'],
                    argv + ['-o', 'soft'], argv + ['-o', 'rsize=4096'],
                    ['-o', argv[1]], ['-o', argv[1], '-o', argv[3].replace('600', '601')],
                    ['-o', argv[1], '-o', argv[3].replace('600', '6010')],
                    argv + ['-f']):
            self.assertRaises(exception.DeviceMutationConflict, native.policy, value['export'], bad)
        for export in ('server:/export', '192.0.2.55:/export/../other', '192.0.2.055:/export', '192.0.2.55:/export//child'):
            self.assertRaises(exception.DeviceMutationConflict, native.policy, export, argv)
        self.assertEqual(value, native.policy(value['export'], argv + ['-o', 'addr=192.0.2.55']))

    def observed(self):
        return dict(mount=dict(id=77, parent=20, device=[0, 11], root='/',
            mountpoint='/nova/share', fstype='nfs4', export='192.0.2.55:/export'),
            mount_options='rw,relatime', optional=[],
            super_options='rw,vers=4.2,rsize=1048576,wsize=1048576,namlen=255,hard,proto=tcp,timeo=600,retrans=2,sec=sys,clientaddr=192.0.2.60,local_lock=none,addr=192.0.2.55')

    def test_result_preserves_literal_policy_and_parses_quoted_lsm_fields(self):
        native, argv, value = self.candidate()
        observed = self.observed()
        observed['super_options'] += ',context="system_u:object_r:nfs_t:s0:c1,c2"'
        original = copy.deepcopy(observed)
        native.result_policy(value, observed)
        self.assertEqual(original, observed)
        observed['super_options'] += ',port=2049'
        native.result_policy(value, observed)
        for suffix in (',vers=4.2', ',soft', ',softerr', ',softreval', ',ro'):
            wrong = copy.deepcopy(original); wrong['super_options'] += suffix
            self.assertRaises(exception.DeviceMutationConflict, native.result_policy, value, wrong)
        for old, new in (('vers=4.2', 'vers=4.1'), ('sec=sys', 'sec=krb5'),
                         ('timeo=600', 'timeo=60'), ('clientaddr=192.0.2.60', 'clientaddr=192.0.2.61')):
            wrong = copy.deepcopy(original); wrong['super_options'] = wrong['super_options'].replace(old, new)
            self.assertRaises(exception.DeviceMutationConflict, native.result_policy, value, wrong)
        for key, bad in (('root', '/export'), ('fstype', 'nfs'), ('export', '192.0.2.99:/export')):
            wrong = copy.deepcopy(original); wrong['mount'][key] = bad
            self.assertRaises(exception.DeviceMutationConflict, native.result_policy, value, wrong)
        for text in ('rw,vers=4.2,context="unterminated', 'rw,vers=4.2,,hard'):
            wrong = copy.deepcopy(original); wrong['super_options'] = text
            self.assertRaises(exception.DeviceMutationConflict, native.result_policy, value, wrong)

    def test_default_result_keeps_negotiated_policy_and_requires_own_selection(self):
        native = importlib.import_module('nova.privsep.ordinary_nfs_create')
        request = native.policy('192.0.2.55:/export', [])
        selection = dict(minor='4.1', clientaddr='192.0.2.60')
        observed = self.observed()
        observed['super_options'] = observed['super_options'].replace('4.2', '4.1').replace('sec=sys', 'sec=krb5i').replace('timeo=600', 'timeo=700')
        original = copy.deepcopy(observed)
        native.result_policy(request, observed, selection)
        self.assertEqual(original, observed)
        for changed in (dict(selection, minor='4.2'), dict(selection, clientaddr='192.0.2.99'),
                        dict(selection, minor='3'), None):
            self.assertRaises(exception.DeviceMutationConflict, native.result_policy, request, observed, changed)
        for old, new in (('sec=krb5i', 'sec=unknown'), ('hard', 'soft'),
                         ('timeo=700', 'timeo=wrong'), ('retrans=2', 'retrans=99999999999')):
            wrong = copy.deepcopy(observed)
            wrong['super_options'] = wrong['super_options'].replace(old, new)
            self.assertRaises(exception.DeviceMutationConflict, native.result_policy, request, wrong, selection)


from testtools import ExpectedException


class NfsCreationHelperProfileTest(test.NoDBTestCase):
    def peer(self):
        from nova.tests.unit.privsep import test_ordinary_nfs_tables as table_tests
        from nova.privsep import ordinary_nfs_create as native
        tables, nodes, fds, epoch, calls = table_tests.NfsTablesTest.peer(self)
        import copy
        expected = dict(version=1, directory=dict(epoch, credentials=dict(uid=[0]*4, gid=[0]*4, groups=[0], umask=0o022, cap_effective='0000000000200000', no_new_privs=0)), network_namespace=dict(dev=7, ino=89))
        self.stub_out('nova.privsep.ordinary_nfs_create.context', lambda: copy.deepcopy(expected))
        self.stub_out('os.listdir', lambda fd: list(nodes[fds[fd][1]].get('children', [])))
        return native, tables, nodes, fds, expected, calls

    def test_creation_tables_have_no_fake_removed_mount_id(self):
        import os
        from unittest import mock
        from nova.tests.unit.privsep import test_ordinary_nfs_tables as table_tests
        tables, nodes, fds, epoch, calls = table_tests.NfsTablesTest.peer(self)
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            with tables.creation_checks('/mnt/selected') as current:
                current.check()
                self.assertTrue(fds)
            self.assertFalse(fds)
            self.assertRaises(exception.DeviceMutationConflict, tables._Tables, '/mnt/selected', None)

    def test_absent_empty_config_is_pinned_and_context_or_file_change_refuses(self):
        import os, copy
        from unittest import mock
        native, tables, nodes, fds, expected, calls = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            with native.helper_checks(expected) as current:
                current.check()
                self.assertTrue(fds)
            self.assertFalse(fds)
            nodes['/etc/nfsmount.conf'] = dict(identity=dict(nodes['/run/mount/utab']['identity'], ino=777), data=b'', link=None, proc=False)
            nodes['/etc/nfsmount.conf.d'] = dict(identity=dict(nodes['/etc']['identity'], ino=778), data=b'', link=None, proc=False, children=[])
            with native.helper_checks(expected) as current:
                current.check()
            self.assertFalse(fds)
            for change in ('content', 'entry', 'network', 'identity'):
                saved_nodes, saved_context = copy.deepcopy(nodes), copy.deepcopy(expected)
                with ExpectedException(exception.DeviceMutationConflict):
                    with native.helper_checks(expected) as current:
                        if change == 'content':
                            nodes['/etc/nfsmount.conf']['data'] = b'PRIVATE-HELPER-CANARY'
                        elif change == 'entry':
                            nodes['/etc/nfsmount.conf.d']['children'] = ['private.conf']
                        elif change == 'network':
                            expected['network_namespace']['ino'] += 1
                        else:
                            nodes['/etc/nfsmount.conf']['identity']['ino'] += 1
                        current.check()
                self.assertFalse(fds)
                nodes.clear(); nodes.update(saved_nodes)
                expected.clear(); expected.update(saved_context)

    def test_nonempty_symlink_and_read_failure_config_are_not_absence(self):
        import os, stat
        from unittest import mock
        native, tables, nodes, fds, expected, calls = self.peer()
        for kind in ('nonempty', 'symlink', 'readerror', 'directory'):
            nodes['/etc/nfsmount.conf'] = dict(identity=dict(nodes['/run/mount/utab']['identity'], ino=777), data=b'', link=None, proc=False)
            selected = nodes['/etc/nfsmount.conf']
            if kind == 'nonempty': selected['data'] = b'PRIVATE-HELPPER-CANARY'
            if kind == 'symlink': selected['identity']['mode'] = stat.S_IFLNK | 0o777; selected['link'] = '/run/mount/utab'
            if kind == 'directory': selected['identity']['mode'] = stat.S_IFDIR | 0o755
            if kind == 'readerror': selected['read_error'] = True
            with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
                with ExpectedException(exception.DeviceMutationConflict):
                    with native.helper_checks(expected):
                        self.fail('unsupported helper profile entered')
            self.assertFalse(fds)


class NfsCreationContextTest(test.NoDBTestCase):
    def test_actual_calling_thread_network_identity_and_all_fds_close(self):
        import os
        from unittest import mock
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_nfs_create as native
        expected = dict(boot_id=uuids.boot, namespace=dict(dev=2, ino=45),
            credentials=dict(uid=[0]*4, gid=[0]*4, groups=[0], umask=0o022,
                cap_effective='0000000000200000', no_new_privs=0))
        self.stub_out('nova.virt.libvirt.ceph_directory.context', lambda: copy.deepcopy(expected))
        for changed in (False, True):
            opened, closed, identities, paths = [], [], [], {}
            def open_namespace(path, flags):
                self.assertIn(path, ('/proc/thread-self/ns/net', '/proc/thread-self/ns/mnt'))
                self.assertEqual(os.O_PATH | os.O_CLOEXEC, flags)
                fd = 500 + len(opened)
                opened.append(fd)
                paths[fd] = path
                return fd
            def identity(fd):
                identities.append(fd)
                return dict(dev=2, ino=45) if paths[fd].endswith('/mnt') else dict(dev=5, ino=123 + int(changed and fd == 502))
            with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.object(os, 'open', side_effect=open_namespace), mock.patch.object(os, 'close', side_effect=closed.append), mock.patch.object(native.observed, '_namespace_identity', side_effect=identity):
                if changed:
                    self.assertRaises(exception.DeviceMutationConflict, native.context)
                else:
                    actual = native.context()
                    self.assertEqual(expected, actual['directory'])
                    self.assertEqual(dict(dev=5, ino=123), actual['network_namespace'])
            self.assertEqual([500, 501, 502] if changed else [500, 501, 502, 503], opened)
            self.assertEqual([502, 501, 500] if changed else [502, 503, 501, 500], closed)
            self.assertIn(500, identities)

    def test_restricted_real_uid_and_malformed_network_context_refuse(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_nfs_create as native
        value = dict(version=1, directory=dict(boot_id=uuids.boot, namespace=dict(dev=2, ino=45),
            credentials=dict(uid=[0]*4, gid=[0]*4, groups=[0], umask=0o022,
                cap_effective='0000000000200000', no_new_privs=0)), network_namespace=dict(dev=5, ino=123))
        native.validate_context(value)
        for update in (lambda v: v['directory']['credentials']['uid'].__setitem__(0, 1000),
                       lambda v: v['network_namespace'].update(ino=True),
                       lambda v: v.update(version=True)):
            changed = copy.deepcopy(value); update(changed)
            self.assertRaises(exception.DeviceMutationConflict, native.validate_context, changed)

    def test_compute_namespace_capture_does_not_require_worker_credentials(self):
        import os
        from unittest import mock
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_nfs_create as native
        directory = dict(boot_id=uuids.boot, namespace=dict(dev=2, ino=45),
            credentials=dict(uid=[42424]*4, gid=[42424]*4, groups=[42424],
                umask=0o022, cap_effective='0000000000000000', no_new_privs=0))
        opened, closed = {}, []
        def opened_namespace(path, flags):
            fd = 500 + len(opened); opened[fd] = path; return fd
        def identity(fd):
            return dict(dev=2, ino=45) if opened[fd].endswith('/mnt') else dict(dev=5, ino=123)
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.object(os, 'open', side_effect=opened_namespace), mock.patch.object(os, 'close', side_effect=closed.append), mock.patch.object(native.observed, '_namespace_identity', side_effect=identity), mock.patch.object(native.directory, 'context', return_value=directory):
            self.assertEqual(dict(boot_id=uuids.boot, namespace=dict(dev=2, ino=45), network_namespace=dict(dev=5, ino=123)), native.caller_namespace())
            self.assertRaises(exception.DeviceMutationConflict, native.context)
        self.assertEqual(set(opened), set(closed))

    def test_thread_mount_namespace_must_match_directory_epoch(self):
        import os
        from unittest import mock
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ordinary_nfs_create as native
        expected = dict(boot_id=uuids.boot, namespace=dict(dev=2, ino=45),
            credentials=dict(uid=[0]*4, gid=[0]*4, groups=[0], umask=0o022,
                cap_effective='0000000000200000', no_new_privs=0))
        self.stub_out('nova.virt.libvirt.ceph_directory.context', lambda: copy.deepcopy(expected))
        opened, closed = {}, []
        def open_namespace(path, flags):
            self.assertIn(path, ('/proc/thread-self/ns/net', '/proc/thread-self/ns/mnt'))
            fd = 500 + len(opened); opened[fd] = path
            return fd
        def identity(fd):
            return dict(dev=2, ino=99) if opened[fd].endswith('/mnt') else dict(dev=5, ino=123)
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.object(os, 'open', side_effect=open_namespace), mock.patch.object(os, 'close', side_effect=closed.append), mock.patch.object(native.observed, '_namespace_identity', side_effect=identity):
            self.assertRaises(exception.DeviceMutationConflict, native.context)
        self.assertEqual(set(opened), set(closed))


class NfsCreationLeafTest(test.NoDBTestCase):
    def default_peer(self, minor='4.2', failure=None):
        import ctypes
        import errno
        import os
        from types import SimpleNamespace
        from eventlet import patcher
        native, expected, argv, before, nodes, fds, state = self.peer()
        target = before['policy']['mount']['mountpoint']
        underlying = nodes[target]
        actual = dict(identity=dict(underlying['identity'], device=[0, 11],
            ino=301, mount_unique_id=2**32+77), data=b'', link=None, proc=False)
        before['policy']['super_options'] = before['policy']['super_options'].replace('4.2', minor)
        native_close = os.close
        events, active, contexts = [], set(), {}
        def close(fd):
            if fd >= 6000:
                self.assertIn(fd, active)
                active.remove(fd)
                events.append(('close', fd))
            else:
                native_close(fd)
        def syscall(number, *args):
            number = number.value
            values = tuple(arg.value for arg in args)
            events.append((number, values))
            if number == 430:
                self.assertEqual((b'nfs', 1), values)
                if failure == 'open-unsupported':
                    ctypes.set_errno(errno.ENOSYS)
                    return -1
                fd = 6000 + len(contexts)
                contexts[fd] = {}
                active.add(fd)
                return fd
            if number == 431:
                fd, command, key, value, aux = values
                self.assertIn(fd, active)
                self.assertEqual(0, aux)
                if command == 1:
                    if failure == 'parameter-rejected':
                        ctypes.set_errno(errno.EINVAL)
                        return -1
                    contexts[fd][key] = value
                    return 0
                self.assertEqual((6, None, None), (command, key, value))
                options = contexts[fd]
                self.assertEqual({b'source', b'vers', b'addr', b'clientaddr'}, set(options))
                self.assertEqual(b'192.0.2.55:/export', options[b'source'])
                self.assertEqual(b'192.0.2.55', options[b'addr'])
                self.assertEqual(b'192.0.2.60', options[b'clientaddr'])
                if failure == 'create-loss':
                    raise TimeoutError('PRIVATE-CREATE-LOSS')
                if failure == 'create-interrupted':
                    ctypes.set_errno(errno.EINTR)
                    return -1
                if failure == 'create-io-error':
                    ctypes.set_errno(errno.EIO)
                    return -1
                if options[b'vers'].decode() != minor:
                    ctypes.set_errno({'create-access': errno.EACCES,
                                      'create-invalid': errno.EINVAL}.get(failure, errno.EPROTONOSUPPORT))
                    return -1
                return 0
            if number == 432:
                fd, flags, attrs = values
                self.assertIn(fd, active)
                self.assertEqual((1, 0), (flags, attrs))
                if failure == 'fsmount-unsupported':
                    ctypes.set_errno(errno.ENOSYS)
                    return -1
                if failure == 'before-publish':
                    state['child'] = True
                if failure == 'network-drift':
                    expected['network_namespace']['ino'] += 1
                if failure == 'helper-drift':
                    nodes['/etc/nfsmount.conf'] = dict(identity=dict(nodes['/run/mount/utab']['identity'], ino=988),
                        data=b'PRIVATE-CHANGED-CONFIG', link=None, proc=False)
                active.add(6100)
                return 6100
            self.assertEqual(429, number)
            source, empty1, destination, empty2, flags = values
            self.assertEqual((6100, b'', b'', 0x44), (source, empty1, empty2, flags))
            self.assertIn(source, active)
            self.assertIs(underlying, fds[destination][0])
            if failure == 'publish-unsupported':
                state['sends'].append(destination)
                ctypes.set_errno(errno.ENOSYS)
                return -1
            state['sends'].append(destination)
            nodes[target] = actual
            state['mounted'] = True
            if failure == 'publish-loss':
                raise TimeoutError('PRIVATE-PUBLISH-LOSS')
            if failure == 'publish-interrupted':
                ctypes.set_errno(errno.EINTR)
                return -1
            return 0
        self.enterContext(mock.patch.object(native, '_libc', autospec=False, return_value=SimpleNamespace(syscall=mock.Mock(side_effect=syscall))))
        self.enterContext(mock.patch.object(os, 'close', autospec=False, side_effect=close))
        sock = mock.Mock()
        sock.__enter__ = mock.Mock(return_value=sock)
        sock.__exit__ = mock.Mock(return_value=False)
        def bind(address):
            self.assertEqual(('0.0.0.0', 0), address)
        def connect(address):
            self.assertEqual(('192.0.2.55', 0), address)
            if failure == 'route-loss':
                raise OSError('PRIVATE-ROUTE-ERROR')
        sock.bind.side_effect = bind
        sock.connect.side_effect = connect
        sock.getsockname.return_value = ('invalid' if failure == 'route-malformed' else '192.0.2.60', 12345)
        self.enterContext(mock.patch.object(patcher.original('socket'), 'socket', autospec=False, return_value=sock))
        self.enterContext(mock.patch.object(os, 'O_PATH', 0x200000, create=True))
        self.enterContext(mock.patch.dict(os.environ, {}, clear=True))
        self.enterContext(mock.patch.object(native, '_mount_once', autospec=False, side_effect=AssertionError('default sent to legacy mount')))
        return native, expected, before, state, events, active, fds

    def test_default_creation_negotiates_detached_then_publishes_once(self):
        for minor in ('4.2', '4.1', '4.0'):
            with self.subTest(minor=minor):
                native, expected, before, state, events, active, fds = self.default_peer(minor)
                try:
                    plan = native.inspect_create('/nova', '192.0.2.55:/export', [], 'volume', 'raw', expected)
                except exception.DeviceMutationConflict:
                    self.fail('default creation refused before detached preparation')
                result = native.mount_owned(plan, [])
                self.assertEqual(before, result['observed'])
                self.assertEqual(dict(minor=minor, clientaddr='192.0.2.60'), result['selection'])
                self.assertEqual(1, len(state['sends']))
                self.assertFalse(active)
                self.assertFalse(fds)
                versions = [args[3] for number, args in events
                            if number == 431 and args[2] == b'vers']
                self.assertEqual([b'4.2', b'4.1', b'4.0'][:3-int(minor[-1])], versions)
                self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
                self.assertEqual(1, len(state['sends']))

    def test_default_uncertainty_or_drift_never_advances_or_republishes(self):
        for failure in ('create-loss', 'create-interrupted', 'before-publish', 'publish-loss'):
            with self.subTest(failure=failure):
                native, expected, before, state, events, active, fds = self.default_peer(failure=failure)
                try:
                    plan = native.inspect_create('/nova', '192.0.2.55:/export', [], 'volume', 'raw', expected)
                except exception.DeviceMutationConflict:
                    self.fail('default creation refused before the tested uncertainty')
                caught = self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
                self.assertNotIn('PRIVATE-', str(caught))
                self.assertEqual(int(failure == 'publish-loss'), len(state['sends']))
                self.assertEqual(1, sum(number == 430 for number, args in events))
                self.assertFalse(active)
                self.assertFalse(fds)

    def test_default_only_settled_create_negotiation_can_advance(self):
        for failure in ('create-access', 'create-invalid'):
            with self.subTest(failure=failure):
                native, expected, before, state, events, active, fds = self.default_peer('4.0', failure)
                plan = native.inspect_create('/nova', '192.0.2.55:/export', [], 'volume', 'raw', expected)
                result = native.mount_owned(plan, [])
                self.assertEqual('4.0', result['selection']['minor'])
                self.assertEqual(3, sum(number == 430 for number, args in events))
                self.assertEqual(1, len(state['sends']))
                self.assertFalse(active)
                self.assertFalse(fds)

    def test_default_exhausted_v4_never_calls_v3_or_legacy_mount(self):
        native, expected, before, state, events, active, fds = self.default_peer('3')
        plan = native.inspect_create('/nova', '192.0.2.55:/export', [], 'volume', 'raw', expected)
        self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
        self.assertEqual([b'4.2', b'4.1', b'4.0'], [args[3] for number, args in events
                                                if number == 431 and args[2] == b'vers'])
        self.assertEqual([], state['sends'])
        self.assertFalse(active)
        self.assertFalse(fds)

    def test_default_abi_route_or_late_observation_failure_stops_publication(self):
        for failure in ('open-unsupported', 'parameter-rejected', 'create-io-error',
                        'fsmount-unsupported', 'publish-unsupported', 'publish-interrupted',
                        'network-drift', 'helper-drift', 'route-loss', 'route-malformed'):
            with self.subTest(failure=failure):
                native, expected, before, state, events, active, fds = self.default_peer(failure=failure)
                plan = native.inspect_create('/nova', '192.0.2.55:/export', [], 'volume', 'raw', expected)
                caught = self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
                self.assertNotIn('PRIVATE-', str(caught))
                self.assertEqual(int(failure in ('publish-unsupported', 'publish-interrupted')), len(state['sends']))
                self.assertLessEqual(sum(number == 430 for number, args in events), 1)
                self.assertFalse(active)
                self.assertFalse(fds)

    def peer(self):
        import os
        from nova import utils
        from nova.privsep import ordinary_nfs_create as native
        from nova.tests.unit.privsep import test_ordinary_nfs_mount as mount_tests
        old, before, nodes, fds, epoch, state = mount_tests.NfsMountTest.peer(self)
        export = '192.0.2.55:/export'
        target = '/nova/' + utils.get_hash_str(export)
        nodes.pop('/nova/share')
        underlying = dict(identity=dict(nodes['/nova']['identity'], ino=201), data=b'', link=None, proc=False)
        nodes[target] = underlying
        actual = dict(identity=dict(underlying['identity'], device=[0, 11], ino=301, mount_unique_id=2**32+77), data=b'', link=None, proc=False)
        before['graph']['source'] = target + '/volume'
        before['graph']['directory'].update(path=target, resolved=target, file=dict(dev=os.makedev(0, 11), ino=301, mount_id=77))
        for mounted in (before['policy']['mount'], before['graph']['mount']):
            mounted.update(mountpoint=target, export=export)
        before['policy']['super_options'] = 'rw,vers=4.2,hard,proto=tcp,timeo=600,retrans=2,sec=sys,clientaddr=192.0.2.60,addr=192.0.2.55'
        expected = dict(version=1, directory=dict(epoch, credentials=dict(uid=[0]*4, gid=[0]*4, groups=[0], umask=0o022, cap_effective='0000000000200000', no_new_privs=0)), network_namespace=dict(dev=7, ino=89))
        self.stub_out('nova.virt.libvirt.ceph_directory.context', lambda: copy.deepcopy(expected['directory']))
        self.stub_out('nova.privsep.ordinary_nfs_create.context', lambda: copy.deepcopy(expected))
        self.stub_out('nova.privsep.ceph_mount_observation._ordinary_id', lambda fd: 77 if fds[fd][0]['identity']['mount_unique_id']==2**32+77 else 20)
        state.update(mounted=False, sends=[], malformed=False, child=False, wrong_policy=False, fail_graph=False)
        def kernel(path):
            if path.startswith('/proc/self/fdinfo/'):
                fd = int(path.rsplit('/', 1)[1])
                return 'mnt_id:\t%d\n' % (77 if fds[fd][0]['identity']['mount_unique_id']==2**32+77 else 20)
            self.assertEqual('/proc/self/mountinfo', path)
            if state['malformed']: return ''
            rows = '20 1 0:3 / /nova rw,relatime - ext4 /dev/fake rw\n'
            if state['mounted']:
                rows += '77 20 0:11 / %s rw,relatime - nfs4 %s %s\n' % (target, export, before['policy']['super_options'])
            if state['child']:
                rows += '78 20 0:12 / %s/child rw - tmpfs tmpfs rw\n' % target
            return rows
        self.stub_out('nova.privsep.ordinary_nfs_graph._kernel_text', kernel)
        def send(policy, fd):
            self.assertEqual(target, fds[fd][1])
            self.assertIs(underlying, fds[fd][0])
            self.assertEqual(export, policy['export'])
            state['sends'].append(fd)
            nodes[target] = actual
            state['mounted'] = True
            if state['loss']: raise TimeoutError('PRIVATE-MOUNT-CANARY')
            if state['wrong_policy']: before['policy']['super_options'] = before['policy']['super_options'].replace('sec=sys', 'sec=krb5')
            if state['table_drift']: nodes['/run/mount/utab']['data'] = b'TARGET=/other OPTS=changed-private\n'
        self.stub_out('nova.privsep.ordinary_nfs_create._mount_once', send)
        def graph(*args):
            if state['fail_graph']: raise OSError('PRIVATE-GRAPH-CANARY')
            return copy.deepcopy(before)
        self.stub_out('nova.privsep.ordinary_nfs_graph._observe_swap', graph)
        argv = ['-o', 'rw,hard,vers=4.2,proto=tcp,sec=sys,port=2049,clientaddr=192.0.2.60,timeo=600,retrans=2']
        return native, expected, argv, before, nodes, fds, state

    def test_fixed_needed_mount_binds_original_fd_and_full_actual_graph(self):
        import os
        from unittest import mock
        native, expected, argv, before, nodes, fds, state = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            plan = native.inspect_create('/nova', '192.0.2.55:/export', argv, 'volume', 'raw', expected)
            self.assertFalse(fds)
            self.assertEqual([], state['sends'])
            self.assertEqual([], plan['recipe']['missing'])
            result = native.mount_owned(plan, [])
            self.assertEqual(before, result['observed'])
            self.assertEqual(2**32+77, result['directory']['mount_unique_id'])
            self.assertEqual(1, len(state['sends']))
            self.assertFalse(fds)
            self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
            self.assertEqual(1, len(state['sends']))

    def test_preexisting_child_or_empty_inventory_refuses_before_send(self):
        import os
        from unittest import mock
        native, expected, argv, before, nodes, fds, state = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            for key in ('child', 'malformed'):
                state[key] = True
                self.assertRaises(exception.DeviceMutationConflict, native.inspect_create, '/nova', '192.0.2.55:/export', argv, 'volume', 'raw', expected)
                self.assertFalse(fds); self.assertEqual([], state['sends'])
                state[key] = False

    def test_mount_loss_or_postcheck_failure_keeps_effect_and_closes_only_fds(self):
        import os
        from unittest import mock
        for failure in ('loss', 'wrong_policy', 'table_drift', 'fail_graph'):
            native, expected, argv, before, nodes, fds, state = self.peer()
            with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
                plan = native.inspect_create('/nova', '192.0.2.55:/export', argv, 'volume', 'raw', expected)
                state[failure] = True
                caught = self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
                self.assertNotIn('PRIVATE-', str(caught))
                self.assertTrue(state['mounted'])
                self.assertEqual(1, len(state['sends']))
                self.assertFalse(fds)
                self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
                self.assertEqual(1, len(state['sends']))

    def test_privileged_capture_is_fixed_and_masks_private_failure(self):
        from unittest import mock
        native, expected, argv, before, nodes, fds, state = self.peer()
        self.assertEqual(expected, native.capture_context())
        with mock.patch.object(native, 'context', side_effect=OSError('PRIVATE-CONTEXT-CANARY')):
            caught = self.assertRaises(exception.DeviceMutationConflict, native.capture_context)
        self.assertNotIn('PRIVATE-', str(caught))
        self.assertEqual([], state['sends'])
        self.assertFalse(fds)

    def test_missing_component_uses_exact_own_result_before_mount(self):
        import os
        from unittest import mock
        native, expected, argv, before, nodes, fds, state = self.peer()
        target = before['policy']['mount']['mountpoint']
        underlying = nodes.pop(target)
        created = []
        def mkdir(name, mode, *, dir_fd):
            self.assertEqual(os.path.basename(target), name)
            self.assertEqual('/nova', fds[dir_fd][1])
            self.assertEqual(0o777, mode)
            self.assertNotIn(target, nodes)
            created.append(name)
            nodes[target] = underlying
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(os, 'mkdir', side_effect=mkdir):
            plan = native.inspect_create('/nova', '192.0.2.55:/export', argv, 'volume', 'raw', expected)
            self.assertEqual([target], plan['recipe']['missing'])
            self.assertRaises(exception.DeviceMutationConflict, native.mount_owned, plan, [])
            output = native.mkdir_owned(plan, 0, [])
            self.assertFalse(fds)
            self.assertEqual(target, output['node']['path'])
            self.assertRaises(exception.DeviceMutationConflict, native.mkdir_owned, plan, 0, [])
            result = native.mount_owned(plan, [output])
            self.assertEqual(before, result['observed'])
            self.assertEqual(1, len(created))
            self.assertEqual(1, len(state['sends']))
            self.assertFalse(fds)


class NfsCreationAbiTest(test.NoDBTestCase):
    def test_one_libc_send_fixed_data_and_immediate_errno_without_retry(self):
        import ctypes
        import errno
        from types import SimpleNamespace
        from unittest import mock
        from nova.privsep import ordinary_nfs_create as native
        selected = native.policy('192.0.2.55:/export', ['-o', 'rw,hard,vers=4.2,proto=tcp,sec=sys,port=2049,clientaddr=192.0.2.60,timeo=600,retrans=2'])
        for outcome, number in ((0, 0), (-1, errno.EINTR), (-1, errno.EIO), (1, 0)):
            events = []
            def send(source, target, fstype, flags, data):
                events.append('send')
                self.assertEqual(b'192.0.2.55:/export', source)
                self.assertEqual(b'/proc/self/fd/88', target)
                self.assertEqual(b'nfs', fstype)
                self.assertEqual(0, flags)
                self.assertEqual(native.data(selected).encode('ascii'), ctypes.string_at(data))
                return outcome
            call = mock.Mock(side_effect=send)
            def get_errno():
                events.append('errno'); return number
            with mock.patch.object(native, '_libc', return_value=SimpleNamespace(mount=call)), mock.patch.object(native.firmware_runtime, '_object_path', return_value='/proc/self/fd/88'), mock.patch.object(ctypes, 'get_errno', side_effect=get_errno):
                if outcome == 0:
                    native._mount_once(selected, 88)
                else:
                    self.assertRaises(exception.DeviceMutationConflict, native._mount_once, selected, 88)
            self.assertEqual(['send', 'errno'], events)
            self.assertEqual(ctypes.c_int, call.restype)
            self.assertEqual([ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_void_p], call.argtypes)
