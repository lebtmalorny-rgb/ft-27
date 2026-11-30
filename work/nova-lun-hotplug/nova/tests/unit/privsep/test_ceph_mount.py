# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed Ceph public preparation and native entrypoints, fake external leaves."""
import contextlib
import copy
from unittest import mock
from nova import exception
from nova import test
from nova.tests.unit.virt.libvirt.test_ceph_mount_profile import native_profile


class CephMountEntrypointTest(test.NoDBTestCase):
    def test_public_candidate_captures_privileged_namespace_and_realized_options(self):
        import nova.privsep
        from nova.privsep import ceph_mount
        value = native_profile()
        @contextlib.contextmanager
        def namespace():
            yield dict(dev=4, ino=30)
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(ceph_mount.observed, '_namespace', namespace), \
                mock.patch.object(ceph_mount.kernel, 'capture', return_value=copy.deepcopy(value['kernel'])), \
                mock.patch.object(ceph_mount.config, 'capture', return_value=copy.deepcopy(value['configuration'])), \
                mock.patch.object(ceph_mount.firmware_runtime, 'lsm_inventory', return_value='capability,yama\n'):
            result = ceph_mount.candidate([])
        self.assertEqual(dict(dev=4, ino=30), result['namespace'])
        self.assertEqual(['capability', 'yama'], result['lsm'])
        self.assertEqual(value['options'], result['options'])
        self.assertNotIn('key', result)

    def test_unqualified_security_output_profile_refuses_before_mount(self):
        import nova.privsep
        from nova.privsep import ceph_mount
        @contextlib.contextmanager
        def namespace():
            yield dict(dev=4, ino=30)
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(ceph_mount.observed, '_namespace', namespace), \
                mock.patch.object(ceph_mount.firmware_runtime, 'lsm_inventory', return_value='capability,selinux\n'), \
                mock.patch.object(ceph_mount.kernel, 'capture') as capture:
            self.assertRaises(exception.DeviceMutationConflict, ceph_mount.candidate, [])
        capture.assert_not_called()

    def test_public_candidate_refuses_namespace_drift_during_capture(self):
        import nova.privsep
        from nova.privsep import ceph_mount
        value = native_profile()
        count = []
        @contextlib.contextmanager
        def namespace():
            count.append(1)
            yield dict(dev=4, ino=30 if len(count) == 1 else 31)
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(ceph_mount.observed, '_namespace', namespace), \
                mock.patch.object(ceph_mount.kernel, 'capture', return_value=value['kernel']), \
                mock.patch.object(ceph_mount.config, 'capture', return_value=value['configuration']), \
                mock.patch.object(ceph_mount.firmware_runtime, 'lsm_inventory', return_value='capability,yama\n'):
            self.assertRaises(exception.DeviceMutationConflict, ceph_mount.candidate, [])

class CephTargetPinTest(test.NoDBTestCase):
    def ready_intent(self):
        from nova.compute import ceph_directory_contract
        from nova.compute import device_mutation_contract as common
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededContractTest
        value = CephNeededContractTest.plan(self)
        recipe = value['ceph']['directory']
        output = dict(recipe_sha256=common.digest(recipe), index=0, context=recipe['context'],
            node=dict(path=recipe['path'], identity=dict(recipe['existing'][-1]['identity'], ino=90)))
        value['ceph']['directory_ready'] = ceph_directory_contract.ready(recipe, [output])
        return value

    @contextlib.contextmanager
    def pin_leaves(self, value, changed_prefix=False, changed_duplicate=False,
                   changed_namespace=False, already_mounted=False, changed_parent=False):
        from nova.privsep import ceph_mount
        nodes = value['ceph']['directory_ready']['nodes']
        walks, namespaces = [], []
        @contextlib.contextmanager
        def namespace():
            namespaces.append(1)
            current = copy.deepcopy(value['ceph']['native']['namespace'])
            if changed_namespace and len(namespaces) > 1:
                current['ino'] += 1
            yield current
        @contextlib.contextmanager
        def walk(paths):
            self.assertEqual([node['path'] for node in nodes], paths)
            walks.append(1)
            current = copy.deepcopy(nodes)
            if changed_prefix and len(walks) > 1:
                current[0]['identity']['ino'] += 1
            yield list(range(10, 10 + len(nodes))), current, None
        def parent(fd):
            result = copy.deepcopy(value['ceph']['parent'])
            if changed_parent:
                result['mount']['propagation'] = ['shared:27']
            return result
        def statx(fd):
            result = copy.deepcopy(nodes[-1 if fd == 901 else fd - 10]['identity'])
            if changed_duplicate and fd == 901:
                result['ino'] += 1
            return result
        with mock.patch.object(ceph_mount.observed, '_namespace', namespace), \
                mock.patch.object(ceph_mount.observed, '_boot', return_value=value['ceph']['native']['kernel']['boot_id']), \
                mock.patch.object(ceph_mount.directory, '_walk', walk), \
                mock.patch.object(ceph_mount.observed, 'capture', return_value={} if already_mounted else None), \
                mock.patch.object(ceph_mount.observed, '_statx', side_effect=statx), \
                mock.patch.object(ceph_mount.observed, 'parent', side_effect=parent), \
                mock.patch.object(ceph_mount.observed, '_ordinary_id', return_value=33), \
                mock.patch.object(ceph_mount.firmware_runtime, '_object_path', side_effect=lambda fd: '/proc/self/fd/' + str(fd)), \
                mock.patch.object(ceph_mount.os, 'dup', return_value=901) as duplicate, \
                mock.patch.object(ceph_mount.os, 'close') as close:
            yield duplicate, close

    def test_pinned_target_validates_full_ready_prefix_and_transfers_private_fd(self):
        from nova.privsep import ceph_mount
        value = self.ready_intent()
        with self.pin_leaves(value) as (duplicate, close):
            fd = ceph_mount._pin_target(value)
        self.assertEqual(901, fd)
        duplicate.assert_called_once_with(10 + len(value['ceph']['directory_ready']['nodes']) - 1)
        close.assert_not_called()  # Ownership transfers to the fixed caller/worker.

    def test_changed_prefix_namespace_or_existing_mount_refuses_before_transfer(self):
        from nova.privsep import ceph_mount
        for option in ('changed_prefix', 'changed_namespace', 'already_mounted'):
            value = self.ready_intent()
            with self.pin_leaves(value, **{option: True}) as (duplicate, close):
                self.assertRaises(exception.DeviceMutationConflict, ceph_mount._pin_target, value)
            duplicate.assert_not_called()
            close.assert_not_called()

    def test_duplicate_identity_mismatch_closes_only_private_copy(self):
        from nova.privsep import ceph_mount
        value = self.ready_intent()
        with self.pin_leaves(value, changed_duplicate=True) as (duplicate, close):
            self.assertRaises(exception.DeviceMutationConflict, ceph_mount._pin_target, value)
        duplicate.assert_called_once()
        close.assert_called_once_with(901)

    def test_changed_containing_parent_refuses_before_target_transfer(self):
        from nova.privsep import ceph_mount
        value = self.ready_intent()
        with self.pin_leaves(value, changed_parent=True) as (duplicate, close):
            self.assertRaises(exception.DeviceMutationConflict, ceph_mount._pin_target, value)
        duplicate.assert_not_called()
        close.assert_not_called()


class CephOwnedMountEntrypointTest(test.NoDBTestCase):
    def prepared(self):
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        fixture = CephNeededResultTest()
        intent = fixture.ready()
        return intent, fixture.mounted(intent)

    @contextlib.contextmanager
    def entry_leaves(self, intent, result, error=None, changed_parent=False):
        import nova.privsep
        from nova.privsep import ceph_mount
        parent_calls = []
        def parent(fd):
            parent_calls.append(fd)
            value = copy.deepcopy(intent['ceph']['parent'])
            if changed_parent and len(parent_calls) > 1:
                value['mount']['propagation'] = ['shared:27']
            return value
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(ceph_mount, 'candidate', return_value=intent['ceph']['native']), \
                mock.patch.object(ceph_mount, '_pin_target', return_value=901), \
                mock.patch.object(ceph_mount.os, 'dup', return_value=902), \
                mock.patch.object(ceph_mount.os, 'close') as close, \
                mock.patch.object(ceph_mount.observed, 'parent', side_effect=parent), \
                mock.patch.object(ceph_mount.observed, '_statx', return_value=intent['ceph']['directory_ready']['node']['identity']), \
                mock.patch.object(ceph_mount.firmware_runtime, '_object_path', return_value='/proc/self/fd/902'), \
                mock.patch.object(ceph_mount.observed, 'capture', return_value=result) as capture, \
                mock.patch.object(ceph_mount.worker, 'run', side_effect=error) as run:
            yield run, close, capture

    def test_fixed_entrypoint_transfers_only_worker_copy_and_returns_public_proof(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ceph_mount
        intent, result = self.prepared()
        with self.entry_leaves(intent, result) as (run, close, capture):
            output = ceph_mount.mount_owned(intent, uuids.operation, uuids.grant, 'PRIVATE-CANARY')
        self.assertEqual(result, output)
        self.assertNotIn('PRIVATE-CANARY', repr(output))
        close.assert_called_once_with(901)
        request, description, key = run.call_args.args
        self.assertEqual(902, run.call_args.kwargs['target_fd'])
        self.assertEqual('PRIVATE-CANARY', key)
        self.assertEqual('nova-ceph-' + uuids.operation + '-' + uuids.grant, description)
        self.assertEqual(dict(source=intent['ceph']['source']['source'], mountpoint=intent['mountpoint'],
            flags=intent['ceph']['native']['options']['flags'],
            options=intent['ceph']['native']['options']['options']), request)

    def test_worker_uncertainty_keeps_worker_fd_and_forbids_post_success_observation(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ceph_mount
        intent, result = self.prepared()
        with self.entry_leaves(intent, result, error=TimeoutError('PRIVATE-CANARY')) as (run, close, capture):
            error = self.assertRaises(exception.DeviceMutationConflict,
                ceph_mount.mount_owned, intent, uuids.operation, uuids.grant, 'PRIVATE-CANARY')
        self.assertNotIn('PRIVATE-CANARY', str(error))
        run.assert_called_once()
        close.assert_called_once_with(901)
        capture.assert_not_called()

    def test_parent_change_after_call_refuses_without_retry_or_cleanup(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ceph_mount
        intent, result = self.prepared()
        with self.entry_leaves(intent, result, changed_parent=True) as (run, close, capture):
            self.assertRaises(exception.DeviceMutationConflict,
                ceph_mount.mount_owned, intent, uuids.operation, uuids.grant, 'PRIVATE-CANARY')
        run.assert_called_once()
        close.assert_called_once_with(901)
        capture.assert_not_called()

    def test_real_privsep_dispatch_callback_logs_and_reply_exclude_key_on_failure(self):
        import concurrent.futures
        import fixtures
        import nova.privsep
        from oslo_privsep import comm, daemon
        from oslo_utils.fixture import uuidsentinel as uuids
        intent, result = self.prepared()
        key = 'CEPH-PRIVATE-KEY-CANARY'
        log = self.useFixture(fixtures.FakeLogger('oslo_privsep.daemon', level=10))
        server = object.__new__(daemon.Daemon)
        server.context, server.channel = nova.privsep.sys_admin_pctxt, mock.Mock()
        with self.entry_leaves(intent, result, error=RuntimeError(key)):
            reply = server._process_cmd(1, comm.Message.CALL,
                'nova.privsep.ceph_mount.mount_owned', (intent, uuids.operation, uuids.grant, key), {})
        future = concurrent.futures.Future()
        future.set_result(reply)
        server._create_done_callback(1)(future)
        self.assertEqual(comm.Message.ERR.value, reply[0])
        for public in (repr(reply), log.output, repr(server.channel.send.call_args)):
            self.assertNotIn(key, public)


class CephOwnedUmountTest(test.NoDBTestCase):
    def test_fixed_abi_uses_parent_fd_basename_nofollow_once(self):
        from nova.privsep import ceph_mount
        libc = mock.Mock()
        libc.syscall.return_value = 0
        with mock.patch.object(ceph_mount.worker, '_libc', return_value=libc):
            ceph_mount._umount_once(81, 'share')
        call = libc.syscall.call_args.args
        self.assertEqual(166, call[0].value)
        self.assertEqual(b'/proc/self/fd/81/share', call[1].value)
        self.assertEqual(8, call[2].value)
        libc.syscall.assert_called_once()

    @contextlib.contextmanager
    def umount_leaves(self, fault=None):
        import nova.privsep
        from nova.privsep import ceph_mount
        from nova.virt.libvirt import share_mount
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import ceph_share, ceph_source, ceph_witness
        binding = ceph_witness()
        intent = share_mount.retained(ceph_share('umount'), ceph_source(), binding)
        parent_identity = dict(binding['witness']['directory'], device=[0, 40], ino=8, mount_unique_id=2**32 + 7)
        parent = dict(version=1, boot_id=binding['witness']['boot_id'], namespace=binding['witness']['namespace'],
            mount_unique_id=parent_identity['mount_unique_id'], mount=dict(version=1, id=20, parent=1,
                device=[0, 40], root='/', mountpoint='/nova', mount_options=['rw', 'relatime'],
                propagation=[], fstype='ext4'))
        if fault == 'root':
            intent['mountpoint'] = '/'
            intent['ceph']['mount']['witness']['mount']['mountpoint'] = '/'
        closed, sends, walks = [], [], []
        @contextlib.contextmanager
        def namespace():
            yield binding['witness']['namespace']
        @contextlib.contextmanager
        def walk(paths):
            self.assertEqual(['/', '/nova'], paths)
            walks.append(1)
            fds = [80, 81] if len(walks) == 1 else [180, 181]
            values = [dict(path=path, identity=copy.deepcopy(parent_identity)) for path in paths]
            if fault == 'prefix' and len(walks) > 1:
                values[0]['identity']['ino'] += 1
            try:
                yield fds, values, None
            finally:
                closed.extend(reversed(fds))
        def send(fd, name):
            self.assertEqual(81, fd)
            self.assertEqual('share', name)
            self.assertIn(44, closed)
            self.assertNotIn(81, closed)
            sends.append((fd, name))
            if fault == 'timeout':
                raise TimeoutError('unsettled umount')
        def statx(fd):
            value = copy.deepcopy(binding['witness']['directory'] if fd == 44 else parent_identity)
            if fault == 'target' and fd == 44:
                value['ino'] += 1
            return value
        mountinfo = b'20 1 0:40 / /nova rw - ext4 private rw\n41 20 0:55 / /nova/share rw - ceph public rw\n'
        if fault == 'child':
            mountinfo += b'42 41 0:56 / /nova/share/child rw - tmpfs private rw\n'
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(ceph_mount.directory, '_walk', walk), \
                mock.patch.object(ceph_mount.observed, '_namespace', namespace), \
                mock.patch.object(ceph_mount.observed, '_boot', return_value=binding['witness']['boot_id']), \
                mock.patch.object(ceph_mount.observed, 'parent', return_value=parent), \
                mock.patch.object(ceph_mount.observed, '_statx', side_effect=statx), \
                mock.patch.object(ceph_mount.observed, '_ordinary_id', return_value=41), \
                mock.patch.object(ceph_mount.observed, 'revalidate_binding', return_value=binding), \
                mock.patch.object(ceph_mount.observed, 'capture', return_value=None), \
                mock.patch.object(ceph_mount.firmware_runtime, '_object_path', side_effect=lambda fd: '/proc/self/fd/' + str(fd)), \
                mock.patch.object(ceph_mount.os, 'open', return_value=44), \
                mock.patch.object(ceph_mount.os, 'close', side_effect=closed.append), \
                mock.patch.object(ceph_mount.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(ceph_mount.kernel, '_read', return_value=mountinfo), \
                mock.patch.object(ceph_mount, '_umount_once', side_effect=send), \
                mock.patch.object(ceph_mount, 'candidate', side_effect=AssertionError('unused credentials/config')):
            yield intent, closed, sends

    def test_fixed_entrypoint_closes_target_before_single_parent_bound_send(self):
        from nova.privsep import ceph_mount
        with self.umount_leaves() as (intent, closed, sends):
            result = ceph_mount.umount_owned(intent)
        self.assertEqual(dict(outcome='unmounted'), result)
        self.assertEqual([(81, 'share')], sends)
        self.assertIn(81, closed)

    def test_known_child_replacement_prefix_and_root_refuse_before_send(self):
        from nova.privsep import ceph_mount
        for fault in ('child', 'target', 'prefix', 'root'):
            with self.umount_leaves(fault) as (intent, closed, sends):
                self.assertRaises(exception.DeviceMutationConflict, ceph_mount.umount_owned, intent)
            self.assertEqual([], sends)

    def test_uncertain_removal_never_retries_or_issues_fallback(self):
        from nova.privsep import ceph_mount
        with self.umount_leaves('timeout') as (intent, closed, sends):
            self.assertRaises(exception.DeviceMutationConflict, ceph_mount.umount_owned, intent)
        self.assertEqual([(81, 'share')], sends)
        self.assertEqual(1, closed.count(44))
        self.assertEqual(1, closed.count(81))
