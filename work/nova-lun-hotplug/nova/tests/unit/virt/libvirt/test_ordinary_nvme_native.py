# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Installed catch/retry bodies with fake privileged leaves, never native I/O."""
from types import SimpleNamespace
from unittest import mock

from oslo_concurrency import processutils
from oslo_privsep import comm
from oslo_utils.fixture import uuidsentinel as uuids
from os_brick import exception as brick_exception
from os_brick.initiator.connectors import nvmeof

from nova import test
from nova.compute import lun_startup


class StickyConnectorTest(test.NoDBTestCase):
    def fixture(self, execute):
        from nova.virt.libvirt import ordinary_nvme_native as native
        original = object.__new__(nvmeof.NVMeOFConnector)
        original._execute, original._root_helper = execute, 'fixed-test-helper'
        original._linuxscsi = SimpleNamespace(_execute=execute)
        scope = lun_startup.Invocation(None, {}, {})
        copied = native.connector_copy(scope, original)
        self.assertIsNot(copied, original)
        self.assertIs(original._execute, execute)
        self.assertIsNot(copied._linuxscsi, original._linuxscsi)
        return scope, copied

    def test_real_end_raid_timeout_cannot_retry_remove_unlink_or_settle_late(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        calls, late = [], []
        def execute(*args, **kw):
            calls.append(args)
            self.assertEqual(1, kw['attempts']); self.assertIs(True, kw['raise_timeout'])
            if '--detail' in args: return '/dev/md/array:\n', ''
            late.append(lambda: None)
            raise comm.PrivsepTimeout('PRIVATE-TIMEOUT-CANARY')
        scope, copied = self.fixture(execute)
        with mock.patch.object(nvmeof.time, 'sleep', side_effect=AssertionError('retry after uncertainty')), \
                mock.patch.object(nvmeof.os, 'remove', side_effect=AssertionError('unlink after uncertainty')):
            error = self.assertRaises(native.Uncertain, scope.run, lambda: copied.end_raid('/dev/md/array'))
        self.assertNotIn('PRIVATE-TIMEOUT-CANARY', str(error))
        self.assertEqual([('mdadm', '--detail', '/dev/md/array'), ('mdadm', '--stop', '/dev/md/array')], calls)
        self.assertTrue(scope.uncertain)
        late[0]()
        self.assertTrue(scope.uncertain)
        self.assertFalse(scope._settled)

    def test_force_chainer_suppression_never_reaches_next_target_or_success(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        def execute(*args, **kw):
            if '--detail' in args: return '/dev/md/array:\n', ''
            raise comm.PrivsepTimeout()
        scope, copied = self.fixture(execute)
        target = SimpleNamespace(set_portals_controllers=lambda: self.fail('late discovery'), portals=[])
        def forced():
            exc = brick_exception.ExceptionChainer()
            with exc.context(True): copied.end_raid('/dev/md/array')
            copied._try_disconnect_all(SimpleNamespace(targets=[target]), exc)
        self.assertRaises(native.Uncertain, scope.run, forced)
        self.assertTrue(scope.uncertain)

    def test_execution_timeout_is_not_settled_negative_detail_probe(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        for error in (processutils.ProcessExecutionError(exit_code=1), brick_exception.ExecutionTimeout(exit_code=1)):
            def execute(*a, **kw):
                self.assertIs(True, kw['raise_timeout'])
                raise error
            scope, copied = self.fixture(execute)
            if isinstance(error, brick_exception.ExecutionTimeout):
                self.assertRaises(native.Uncertain, scope.run, lambda: copied.is_raid_exists('/dev/md/array'))
                self.assertTrue(scope.uncertain)
            else:
                self.assertFalse(scope.run(lambda: copied.is_raid_exists('/dev/md/array')))
                self.assertFalse(scope.uncertain)


class DirectLeafTest(test.NoDBTestCase):
    def setUp(self):
        import fixtures
        super().setUp()
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')

    def fixture(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from os_brick.initiator import linuxscsi
        scope = lun_startup.Invocation(None, {}, {})
        connector = object.__new__(nvmeof.NVMeOFConnector)
        connector._root_helper = 'fixed-test-helper'
        connector.check_multipath = lambda data: None
        connector._execute = lambda *a, **kw: ('', '')
        connector._linuxscsi = object.__new__(linuxscsi.LinuxSCSI)
        connector._linuxscsi._execute = connector._execute
        connector._linuxscsi._root_helper = connector._root_helper
        data = dict(target_nqn='nqn.test:volume', host_nqn='nqn.test:host', vol_uuid=uuids.namespace,
                    portals=[['192.0.2.70', '4420', 'tcp']], encrypted=True)
        self.stub_out('os_brick.initiator.connectors.nvmeof.Target.set_portals_controllers', lambda target: None)
        self.stub_out('os_brick.initiator.connectors.nvmeof.Portal.can_disconnect', lambda portal: False)
        return scope, connector, data

    def test_actual_connect_body_private_encrypted_link_and_no_shared_connector_change(self):
        from os_brick import utils
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        calls = []
        connector._connect_target = lambda target: '/dev/nvme4n2'
        original = connector._execute
        with mock.patch.object(native, '_read_host_nqn', side_effect=AssertionError('unused host NQN read')), \
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root', side_effect=lambda *a, **kw: calls.append((a, kw))):
            result = scope.run(lambda: native.call(scope, connector, 'connect', data))
        expected = utils._symlink_name_from_device_path('/dev/nvme4n2')
        self.assertEqual(dict(type='block', path=expected), result)
        self.assertEqual([(('/dev/nvme4n2', expected), {'force': True})], calls)
        self.assertIs(original, connector._execute)
        self.assertNotIn('device_path', data)

    def test_link_timeout_never_runs_inherited_connect_cleanup(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        connector._connect_target = lambda target: '/dev/nvme4n2'
        connector.disconnect_volume = lambda *a, **kw: self.fail('cleanup after lost link')
        with mock.patch.object(nvmeof.priv_rootwrap, 'link_root', side_effect=comm.PrivsepTimeout()):
            self.assertRaises(native.Uncertain, scope.run, lambda: native.call(scope, connector, 'connect', data))
        self.assertTrue(scope.uncertain)

    def test_actual_disconnect_body_custom_unlink_timeout_cannot_return_success(self):
        from os_brick import utils
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        link = utils._symlink_name_from_device_path('/dev/nvme4n2')
        data['device_path'] = link
        original_stat = nvmeof.os.stat
        def present(path, *args, **kwargs):
            return SimpleNamespace() if path == '/dev/nvme4n2' else original_stat(path, *args, **kwargs)
        with mock.patch.object(nvmeof.os, 'stat', side_effect=present), \
                mock.patch.object(nvmeof.priv_rootwrap, 'unlink_root', side_effect=comm.PrivsepTimeout()) as unlink:
            self.assertRaises(native.Uncertain, scope.run, lambda: native.call(scope, connector, 'disconnect', data, force=True))
        unlink.assert_called_once_with(link)
        self.assertTrue(scope.uncertain)
        self.assertEqual(link, data['device_path'])

    def test_missing_host_nqn_transport_timeout_is_sticky_before_connect(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data.pop('host_nqn')
        connector._connect_target = lambda target: self.fail('connect after lost NQN creation')
        with mock.patch.object(native, '_read_host_nqn', return_value=None), \
                mock.patch.object(nvmeof.priv_nvmeof, 'create_hostnqn', side_effect=comm.PrivsepTimeout()):
            self.assertRaises(native.Uncertain, scope.run, lambda: native.call(scope, connector, 'connect', data))
        self.assertTrue(scope.uncertain)

    def test_missing_nqn_creates_once_and_requires_current_file_agreement(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data.pop('host_nqn')
        seen = []
        connector._connect_target = lambda target: seen.append(target.host_nqn) or '/dev/nvme4n2'
        with mock.patch.object(native, '_read_host_nqn', side_effect=[None, 'nqn.test:created']), \
                mock.patch.object(nvmeof.priv_nvmeof, 'create_hostnqn', return_value='nqn.test:created') as create, \
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root'):
            scope.run(lambda: native.call(scope, connector, 'connect', data))
        create.assert_called_once_with()
        self.assertEqual(['nqn.test:created'], seen)
        self.assertNotIn('host_nqn', data)

    def test_existing_nqn_read_failure_or_invalid_creation_never_connects(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        for reads, created in ((['nqn.test:existing'], None),
                               ([PermissionError('private-read-error')], None),
                               ([''], None), ([None], ''),
                               ([None, 'nqn.test:foreign'], 'nqn.test:created')):
            scope, connector, data = self.fixture()
            data.pop('host_nqn')
            called = []
            connector._connect_target = lambda target: called.append(target.host_nqn) or '/dev/nvme4n2'
            with mock.patch.object(native, '_read_host_nqn', side_effect=reads), \
                    mock.patch.object(nvmeof.priv_nvmeof, 'create_hostnqn', return_value=created) as create, \
                    mock.patch.object(nvmeof.priv_rootwrap, 'link_root'):
                if reads == ['nqn.test:existing']:
                    scope.run(lambda: native.call(scope, connector, 'connect', data))
                    self.assertEqual(['nqn.test:existing'], called)
                else:
                    self.assertRaises(BaseException, scope.run, lambda: native.call(scope, connector, 'connect', data))
                    self.assertEqual([], called)
                    self.assertTrue(scope.uncertain)
            if reads[0] is not None: create.assert_not_called()

    def test_actual_linuxscsi_flush_timeout_stops_forced_disconnect(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data.update(encrypted=False, device_path='/dev/nvme4n2')
        calls = []
        def execute(*args, **kwargs):
            calls.append(args)
            self.assertEqual(1, kwargs['attempts'])
            self.assertIs(True, kwargs['raise_timeout'])
            raise brick_exception.ExecutionTimeout(exit_code=1)
        connector._linuxscsi._execute = execute
        original_stat = nvmeof.os.stat
        with mock.patch.object(nvmeof.os, 'stat', side_effect=lambda p, *a, **kw: SimpleNamespace() if p == data['device_path'] else original_stat(p, *a, **kw)):
            self.assertRaises(native.Uncertain, scope.run, lambda: native.call(scope, connector, 'disconnect', data, force=True))
        self.assertEqual([('blockdev', '--flushbufs', '/dev/nvme4n2')], calls)
        self.assertTrue(scope.uncertain)

    def test_actual_md_extend_timeout_does_not_read_size_or_return_success(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data.update(encrypted=False, device_path='/dev/md/volume')
        calls = []
        def execute(*args, **kwargs):
            calls.append(args)
            self.assertEqual(1, kwargs['attempts'])
            self.assertIs(True, kwargs['raise_timeout'])
            raise comm.PrivsepTimeout()
        connector._execute = execute
        with mock.patch.object(nvmeof.utils, 'get_device_size', side_effect=AssertionError('size after lost grow')):
            self.assertRaises(native.Uncertain, scope.run, lambda: native.call(scope, connector, 'extend', data))
        self.assertEqual([('mdadm', '--grow', '--size', 'max', '/dev/md/volume')], calls)
        self.assertTrue(scope.uncertain)

    def test_actual_extend_result_binds_selected_path_scope_input_and_size(self):
        from os_brick import utils
        from nova import exception
        from nova.virt.libvirt import ordinary_nvme_native as native
        for encrypted in (False, True):
            scope, connector, data = self.fixture()
            path = '/dev/md/volume'
            data.update(encrypted=encrypted, device_path=(
                utils._symlink_name_from_device_path(path) if encrypted else path))
            execute = mock.Mock(return_value=('', ''))
            connector._execute = execute
            original_paths = connector.get_volume_paths
            def run():
                result = native.call(scope, connector, 'extend', data)
                self.assertEqual(8192, result)
                self.assertEqual('8192', repr(result))
                self.assertEqual(path, native.extended_path(scope, data, result))
                self.assertRaises(exception.DeviceMutationConflict,
                    native.extended_path, scope, data, int(result))
                self.assertRaises(exception.DeviceMutationConflict,
                    native.extended_path, scope, dict(data, encrypted=not encrypted), result)
                foreign = lun_startup.Invocation(None, {}, {})
                foreign.run(lambda: self.assertRaises(exception.DeviceMutationConflict,
                    native.extended_path, foreign, data, result))
            with mock.patch.object(nvmeof.utils, 'get_device_size', return_value=8192) as size:
                scope.run(run)
            self.assertEqual(original_paths, connector.get_volume_paths)
            self.assertEqual(('mdadm', '--grow', '--size', 'max', path), execute.call_args.args)
            self.assertEqual(path, size.call_args.args[1])

    def test_extend_lineage_uses_actual_selected_path_when_ci_has_no_path(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data['encrypted'] = False
        connector.get_volume_paths = mock.Mock(return_value=['/dev/md/discovered'])
        with mock.patch.object(nvmeof.utils, 'get_device_size', return_value=12288):
            def run():
                result = native.call(scope, connector, 'extend', data)
                self.assertEqual('/dev/md/discovered', native.extended_path(scope, data, result))
            scope.run(run)
        connector.get_volume_paths.assert_called_once()
        self.assertNotIn('device_path', data)

    def test_actual_volume_extend_keeps_private_selected_result_in_live_permit(self):
        from os_brick import utils
        from nova import exception
        from nova.compute import ordinary_nvme_legacy
        from nova.virt.libvirt import ordinary_nvme_guard as guard
        from nova.virt.libvirt.volume import nvme
        scope, connector, data = self.fixture()
        data['device_path'] = utils._symlink_name_from_device_path('/dev/md/volume')
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector = object(), connector
        connector.extend_volume = lambda *a, **kw: self.fail('untracked cached extend')
        instance = SimpleNamespace(uuid=uuids.instance)
        ci = dict(driver_volume_type='nvmeof', data=data)
        scope.intent = dict(request=ordinary_nvme_legacy.request(
            'extend', instance.uuid, 'project', uuids.cell, ci, dict(requested_bytes=8192)))
        permit = guard.LegacyPermit(SimpleNamespace(native_host=backend.host), scope,
                                    instance, ci, 'extend')
        with mock.patch.object(guard, 'owned', return_value=permit), \
                mock.patch.object(nvmeof.utils, 'get_device_size', return_value=8192):
            def run():
                size = backend.extend_volume(ci, instance, 8192)
                self.assertEqual(8192, size)
                self.assertEqual('/dev/md/volume', permit.realization(backend.host, instance, ci))
                self.assertRaises(exception.DeviceMutationConflict, permit.extended,
                    backend.host, instance, ci, int(size))
            scope.run(run)

    def test_fixed_host_nqn_reader_pins_regular_nonblocking_no_follow_fd(self):
        import os
        import stat
        from nova.virt.libvirt import ordinary_nvme_native as native
        with mock.patch.object(os, 'open', return_value=97) as opened, \
                mock.patch.object(os, 'fstat', return_value=SimpleNamespace(st_mode=stat.S_IFREG | 0o600)), \
                mock.patch.object(os, 'read', return_value=b'nqn.test:host\n') as read, \
                mock.patch.object(os, 'close') as close:
            self.assertEqual('nqn.test:host', native._read_host_nqn())
        opened.assert_called_once_with('/etc/nvme/hostnqn', os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
        read.assert_called_once_with(97, 257)
        close.assert_called_once_with(97)

    def test_fixed_host_nqn_reader_absence_dangling_special_and_overlong(self):
        import os
        import stat
        from nova import exception
        from nova.virt.libvirt import ordinary_nvme_native as native
        with mock.patch.object(os, 'open', side_effect=FileNotFoundError()), \
                mock.patch.object(os, 'lstat', side_effect=FileNotFoundError()):
            self.assertIsNone(native._read_host_nqn())
        with mock.patch.object(os, 'open', side_effect=FileNotFoundError()), \
                mock.patch.object(os, 'lstat', return_value=SimpleNamespace(st_mode=stat.S_IFLNK)):
            self.assertRaises(exception.DeviceMutationConflict, native._read_host_nqn)
        for mode, data in ((stat.S_IFIFO, b''), (stat.S_IFREG, b'x' * 257)):
            with mock.patch.object(os, 'open', return_value=97), \
                    mock.patch.object(os, 'fstat', return_value=SimpleNamespace(st_mode=mode)), \
                    mock.patch.object(os, 'read', return_value=data) as read, \
                    mock.patch.object(os, 'close') as close:
                self.assertRaises(exception.DeviceMutationConflict, native._read_host_nqn)
            close.assert_called_once_with(97)
            if mode == stat.S_IFIFO: read.assert_not_called()

    def test_volume_driver_owned_connect_uses_private_adapter_before_ci_publication(self):
        from nova.virt.libvirt import ordinary_nvme_guard
        from nova.virt.libvirt.volume import nvme
        from os_brick import utils
        scope, connector, data = self.fixture()
        connector._connect_target = lambda target: '/dev/nvme4n2'
        # A cached-method override is not the qualified installed native body.
        connector.connect_volume = lambda *a, **kw: self.fail('cached connector invoked')
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector = object(), connector
        instance = SimpleNamespace(uuid='fixture-instance')
        ci = dict(driver_volume_type='nvmeof', data=data)
        permit = SimpleNamespace(scope=scope, connected=mock.Mock())
        with mock.patch.object(ordinary_nvme_guard, 'owned', return_value=permit), \
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root'):
            scope.run(lambda: backend.connect_volume(ci, instance))
        self.assertEqual(utils._symlink_name_from_device_path('/dev/nvme4n2'), ci['data']['device_path'])
        permit.connected.assert_called_once()

    def test_volume_driver_owned_disconnect_timeout_cannot_fall_back_to_cached_body(self):
        from nova.virt.libvirt import ordinary_nvme_guard, ordinary_nvme_native as native
        from nova.virt.libvirt.volume import nvme
        scope, connector, data = self.fixture()
        data.update(encrypted=False, device_path='/dev/nvme4n2')
        connector.disconnect_volume = lambda *a, **kw: self.fail('cached connector invoked')
        connector._linuxscsi._execute = mock.Mock(side_effect=comm.PrivsepTimeout())
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector = object(), connector
        ci = dict(driver_volume_type='nvmeof', data=data)
        permit = SimpleNamespace(scope=scope)
        original_stat = nvmeof.os.stat
        with mock.patch.object(ordinary_nvme_guard, 'owned', return_value=permit), \
                mock.patch.object(nvmeof.os, 'stat', side_effect=lambda p, *a, **kw: SimpleNamespace() if p == data['device_path'] else original_stat(p, *a, **kw)):
            self.assertRaises(native.Uncertain, scope.run, lambda: backend.disconnect_volume(ci, SimpleNamespace(), force=True))
        self.assertTrue(scope.uncertain)

    def test_actual_encrypted_connect_is_accepted_by_both_private_permits(self):
        import copy
        from nova.compute import ordinary_nvme_legacy
        from nova.virt.libvirt import ordinary_nvme_guard as guard
        from nova.virt.libvirt.volume import nvme
        from os_brick import utils
        for permit_type in (guard.Permit, guard.LegacyPermit):
            scope, connector, data = self.fixture()
            connector._connect_target = lambda target: '/dev/nvme4n2'
            backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
            backend.host, backend.connector = object(), connector
            instance = SimpleNamespace(uuid=uuids.instance)
            ci = dict(driver_volume_type='nvmeof', data=data)
            scope.intent = dict(request=ordinary_nvme_legacy.request(
                'connect', instance.uuid, 'project', uuids.cell, ci, {}))
            before = copy.deepcopy(ci)
            owner = SimpleNamespace(native_host=backend.host)
            scope.session = SimpleNamespace(record=dict(instance_uuid=instance.uuid))
            if permit_type is guard.Permit:
                permit = permit_type(owner, scope, [dict(connection_info=ci)])
            else:
                permit = permit_type(owner, scope, instance, ci, 'connect')
            def selected(host, selected_instance, selected_ci, action):
                permit.check(host, selected_instance, selected_ci, action)
                return permit
            with mock.patch.object(guard, 'owned', side_effect=selected), \
                    mock.patch.object(nvmeof.priv_rootwrap, 'link_root') as link:
                def run():
                    backend.connect_volume(ci, instance)
                    permit.check(backend.host, instance, ci, 'connect')
                    self.assertEqual('/dev/nvme4n2', permit.realization(backend.host, instance, ci))
                scope.run(run)
            self.assertEqual(utils._symlink_name_from_device_path('/dev/nvme4n2'), ci['data']['device_path'])
            self.assertEqual([ci], permit.realized)
            self.assertNotIn('device_path', before['data'])
            link.assert_called_once_with('/dev/nvme4n2', ci['data']['device_path'], force=True)

    def test_private_connect_lineage_rejects_foreign_scope_input_and_mutated_result(self):
        import copy
        from nova import exception
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data['secret'] = 'PRIVATE-LINEAGE-CANARY'
        connector._connect_target = lambda target: '/dev/nvme4n2'
        with mock.patch.object(nvmeof.priv_rootwrap, 'link_root'):
            def run():
                result = native.call(scope, connector, 'connect', data)
                self.assertNotIn('PRIVATE-LINEAGE-CANARY', repr(result))
                changed = copy.deepcopy(data); changed['target_nqn'] = 'nqn.foreign'
                self.assertRaises(exception.DeviceMutationConflict, native.connected_path, scope, changed, result)
                self.assertRaises(exception.DeviceMutationConflict, native.connected_path, scope, data, dict(result))
                foreign = lun_startup.Invocation(None, {}, {})
                foreign.run(lambda: self.assertRaises(exception.DeviceMutationConflict,
                    native.connected_path, foreign, data, result))
                original = result['path']; result['path'] = '/dev/nvme9n1'
                self.assertRaises(exception.DeviceMutationConflict, native.connected_path, scope, data, result)
                result['path'] = original
                self.assertEqual(original, native.connected_path(scope, data, result))
            scope.run(run)

    def test_actual_permit_link_timeout_cannot_publish_connection_info(self):
        import copy
        from nova.virt.libvirt import ordinary_nvme_guard as guard, ordinary_nvme_native as native
        from nova.virt.libvirt.volume import nvme
        scope, connector, data = self.fixture()
        connector._connect_target = lambda target: '/dev/nvme4n2'
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector = object(), connector
        instance = SimpleNamespace(uuid='fixture-instance', _startup_invocation=scope)
        ci = dict(driver_volume_type='nvmeof', data=data)
        before = copy.deepcopy(ci)
        scope.session = SimpleNamespace(record=dict(instance_uuid=instance.uuid))
        permit = guard.Permit(SimpleNamespace(native_host=backend.host), scope, [dict(connection_info=ci)])
        scope._ordinary_nvme_permit = permit
        with mock.patch.object(nvmeof.priv_rootwrap, 'link_root', side_effect=comm.PrivsepTimeout()):
            self.assertRaises(native.Uncertain, scope.run, lambda: backend.connect_volume(ci, instance))
        self.assertEqual(before, ci)
        self.assertEqual([], permit.realized)
        self.assertTrue(scope.uncertain)

    def test_actual_forced_end_raid_unlink_error_cannot_continue_controller_disconnect(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data.update(encrypted=False, device_path='/dev/md/array')
        commands, later = [], []
        def execute(*args, **kwargs):
            commands.append(args)
            return ('/dev/md/array:\n' if '--detail' in args else ''), ''
        connector._execute = execute
        stat = nvmeof.os.stat
        def present(path, *args, **kwargs):
            return SimpleNamespace() if path == data['device_path'] else stat(path, *args, **kwargs)
        with mock.patch.object(nvmeof.os, 'stat', side_effect=present), \
                mock.patch.object(nvmeof.os, 'remove', side_effect=PermissionError('PRIVATE-UNLINK')) as remove, \
                mock.patch.object(nvmeof.Target, 'set_portals_controllers', side_effect=lambda: later.append(True)):
            error = self.assertRaises(native.Uncertain, scope.run,
                lambda: native.call(scope, connector, 'disconnect', data, force=True))
        self.assertNotIn('PRIVATE-UNLINK', str(error))
        self.assertEqual([('mdadm', '--detail', '/dev/md/array'),
            ('mdadm', '--stop', '/dev/md/array'), ('mdadm', '--remove', '/dev/md/array')], commands)
        remove.assert_called_once_with('/dev/md/array')
        self.assertEqual([], later)
        self.assertTrue(scope.uncertain)

    def test_actual_disconnect_stat_error_is_not_settled_absence(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        scope, connector, data = self.fixture()
        data.update(encrypted=False, device_path='/dev/md/array')
        stat = nvmeof.os.stat
        def failed(path, *args, **kwargs):
            if path == data['device_path']: raise PermissionError()
            return stat(path, *args, **kwargs)
        with mock.patch.object(nvmeof.os, 'stat', side_effect=failed):
            self.assertRaises(native.Uncertain, scope.run,
                lambda: native.call(scope, connector, 'disconnect', data, force=True))
        self.assertTrue(scope.uncertain)
