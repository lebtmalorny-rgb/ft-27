# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import contextlib
import copy
from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import uuidutils

from nova import exception
from nova import test
from nova.compute import device_mutation_contract as common
from nova.virt.libvirt.volume import mount


class Child:
    """The explicit lifecycle child interface; no fabricated share token."""

    def __init__(self, action, instance=uuids.instance):
        self.intent = dict(version=1, action=action, instance_uuid=instance,
            mapping_uuid=uuids.mapping, share_id=uuids.share, host='compute1',
            fstype='nfs', export='server:/share', mountpoint='/mnt/share',
            mapping_before=dict(uuid=uuids.mapping, instance_uuid=instance,
                share_id=uuids.share, status='inactive', tag='data',
                export_location='server:/share', share_proto='NFS'))
        self.uncertain = False
        self._grant = None

    @property
    def grant(self):
        phase = ('ordinary_mount:' + self.intent['binding']['uuid'] if
                 self.intent.get('resource_kind') == 'ordinary_nfs_bdm' else
                 'mount:' + self.intent['mapping_uuid'])
        digest = common.digest(dict(arguments=self.intent))
        if self._grant is None or self._grant['seal_hash'] != digest:
            self._grant = dict(id=uuidutils.generate_uuid(), token_id=self.intent.get(
                'operation_id', uuidutils.generate_uuid()), phase=phase,
                seal_hash=digest, revision=1, owner_generation=1)
        return copy.deepcopy(self._grant)

    @property
    def snapshot(self):
        grant = self.grant
        return dict(id=grant['token_id'], kind='lifecycle_start', revision=1,
            owner_generation=1, admitted_host=self.intent['host'], instance_uuid=self.intent['instance_uuid'],
            phases={grant['phase']: dict(state='DISPATCHED', grant=grant,
                hash=grant['seal_hash'], intent=dict(arguments=copy.deepcopy(self.intent)))}, phase_results={})

    @property
    def pending(self):
        return mount.pending_record(self.snapshot, self.grant)

    def confirmed(self, result):
        record, grant = self.snapshot, self.grant
        record['revision'] = 2
        record['phases'][grant['phase']]['state'] = 'CONFIRMED'
        record['phase_results'][grant['phase']] = dict(phase=grant['phase'], grant=grant,
            seal_hash=grant['seal_hash'], dispatch_revision=grant['revision'], owner_generation=1,
            output=result, output_hash=common.digest(result))
        return record

    def acknowledge(self, state, result):
        state.acknowledge(self.confirmed(result), self.grant, result)

    def check_native(self):
        if self.uncertain:
            raise exception.DeviceMutationConflict()

    @contextlib.contextmanager
    def worker(self):
        self.check_native()
        try:
            yield
        except BaseException:
            self.mark_incomplete()
            raise

    def mark_incomplete(self):
        self.uncertain = True


class OwnedShareMountTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.host = SimpleNamespace(list_guests=lambda **kw: [])
        self.state = mount._HostMountState(self.host, 3)
        self.instance = SimpleNamespace(uuid=uuids.instance, host='compute1')
        self.entry = dict(fstype='nfs', export='server:/share',
                          mountpoint='/mnt/share')
        self.table = None
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount',
                      lambda path: self.table)
        self.mkdir = mock.Mock()
        self.stub_out('nova.virt.libvirt.volume.mount.fileutils.ensure_tree',
                      self.mkdir)
        self.rmdir = mock.Mock()
        self.stub_out('nova.privsep.path.rmdir', self.rmdir)

    def attach(self, scope):
        result = self.state.mount('nfs', 'server:/share', uuids.share,
            '/mnt/share', self.instance, [], mutation_scope=scope)
        scope.acknowledge(self.state, result)
        return result

    def test_mount_records_exact_identity_and_shared_ref(self):
        def effect(*args):
            self.table = self.entry
        with mock.patch('nova.privsep.fs.mount', side_effect=effect) as call:
            result = self.attach(Child('mount'))
        call.assert_called_once()
        self.assertEqual('mounted', result['outcome'])
        self.assertEqual(self.entry, result['mount'])
        self.assertEqual({(uuids.share, uuids.instance)},
            {(r['name'], r['instance_uuid']) for r in self.state.mountpoints['/mnt/share'].references.values()})
        with mock.patch('nova.privsep.fs.mount') as again:
            self.attach(Child('mount'))
        again.assert_not_called()

    def test_timeout_blocks_new_reuse_and_keeps_reference(self):
        self.table = self.entry
        self.attach(Child('mount'))
        scope = Child('umount')
        with mock.patch('nova.privsep.fs.umount_once', create=True,
                        side_effect=TimeoutError) as call:
            self.assertRaises(TimeoutError, self.state.umount, uuids.share,
                '/mnt/share', self.instance, mutation_scope=scope)
        call.assert_called_once()
        self.assertTrue(scope.uncertain)
        self.assertEqual({(uuids.share, uuids.instance)},
            {(r['name'], r['instance_uuid']) for r in self.state.mountpoints['/mnt/share'].references.values()})
        # An apparently present mount does not prove the remote worker ended.
        self.assertRaises(exception.DeviceMutationConflict, self.attach,
                          Child('mount'))
        self.assertRaises(exception.DeviceMutationConflict, self.state.mount,
            'nfs', 'server:/share', uuids.other, '/mnt/share',
            SimpleNamespace(uuid=uuids.other), [])
        self.rmdir.assert_not_called()

    def test_wrong_export_is_not_reused(self):
        self.table = dict(self.entry, export='server:/replacement')
        with mock.patch('nova.privsep.fs.mount') as call:
            self.assertRaises(exception.DeviceMutationConflict, self.attach,
                              Child('mount'))
        call.assert_not_called()

    def test_actual_manager_driver_mount_and_umount_chain(self):
        from nova.compute import manager
        from nova import context
        from nova import objects
        from nova.virt.libvirt import driver
        from nova.virt.libvirt import share_mount
        mapping = objects.ShareMapping(
            **Child('mount').intent['mapping_before'])
        compute = object.__new__(manager.ComputeManager)
        compute.driver = object.__new__(driver.LibvirtDriver)
        scope = Child('mount')
        scope.intent = share_mount.prepare(compute.driver, self.instance,
                                          mapping, 'mount')
        expected = share_mount.expected_mount(scope.intent)
        host_manager = mount._HostMountStateManager()
        host_manager.state = self.state
        with mock.patch.object(mount, '__manager__', host_manager):
            with mock.patch(
                'nova.privsep.fs.mount',
                side_effect=lambda *args: setattr(self, 'table', expected),
            ):
                result = compute._mount_share(context.get_admin_context(),
                    self.instance, mapping, mutation_scope=scope)
            self.assertEqual('mounted', result['outcome'])
            scope.acknowledge(self.state, result)
            scope = Child('umount')
            scope.intent = share_mount.prepare(compute.driver, self.instance,
                                              mapping, 'umount')
            with mock.patch('nova.privsep.fs.umount_once',
                    side_effect=lambda *args: setattr(self, 'table', None)):
                result = compute._umount_share(context.get_admin_context(),
                    self.instance, mapping, mutation_scope=scope)
            scope.acknowledge(self.state, result)
        self.assertEqual('unmounted', result['outcome'])
        self.assertEqual(0, host_manager.use_count)
        self.rmdir.assert_not_called()

    def test_quarantine_survives_mount_state_generation(self):
        manager = mount._HostMountStateManager()
        manager.host_up(self.host)
        manager.state.pending_mounts['/mnt/share'] = [Child('umount').pending]
        manager.host_down()
        manager.host_up(self.host)
        self.assertRaises(exception.DeviceMutationConflict,
            manager.state.mount, 'nfs', 'server:/share', uuids.other,
            '/mnt/share', SimpleNamespace(uuid=uuids.other), [])

    def test_restore_pending_blocks_new_generation_before_use(self):
        manager = mount._HostMountStateManager()
        child = Child('umount')
        manager.restore_pending([child.pending], 'compute1')
        manager.host_up(self.host)
        self.assertRaises(exception.DeviceMutationConflict,
            manager.state.mount, 'nfs', 'server:/share', uuids.share,
            '/mnt/share', self.instance, [])
        self.assertEqual([child.pending], manager.pending_resources())

    def test_cephfs_shared_ref_and_last_user_umount(self):
        scope = Child('mount')
        scope.intent.update(fstype='ceph', export='mon:/share')
        scope.intent['mapping_before'].update(
            share_proto='CEPHFS', export_location='mon:/share')
        self.table = dict(fstype='ceph', export='mon:/share',
                          mountpoint='/mnt/share')
        mounted = self.state.mount('ceph', 'mon:/share', uuids.share, '/mnt/share',
                         self.instance, [], mutation_scope=scope)
        scope.acknowledge(self.state, mounted)
        other = Child('mount', instance=uuids.other)
        other.intent.update(fstype='ceph', export='mon:/share')
        other.intent['mapping_before'].update(
            share_proto='CEPHFS', export_location='mon:/share')
        other_instance = SimpleNamespace(uuid=uuids.other, host='compute1')
        mounted = self.state.mount('ceph', 'mon:/share', uuids.share, '/mnt/share',
                         other_instance, [], mutation_scope=other)
        other.acknowledge(self.state, mounted)
        scope.intent['action'] = 'umount'
        with mock.patch('nova.privsep.fs.umount_once') as call:
            result = self.state.umount(
                uuids.share,
                '/mnt/share',
                self.instance,
                mutation_scope=scope)
        self.assertEqual('retained', result['outcome'])
        scope.acknowledge(self.state, result)
        call.assert_not_called()
        other.intent['action'] = 'umount'
        with mock.patch(
            'nova.privsep.fs.umount_once',
            side_effect=lambda *args: setattr(self, 'table', None),
        ) as call:
            result = self.state.umount(
                uuids.share,
                '/mnt/share',
                other_instance,
                mutation_scope=other)
        self.assertEqual('unmounted', result['outcome'])
        other.acknowledge(self.state, result)
        call.assert_called_once_with('/mnt/share')
        self.rmdir.assert_not_called()

    def test_needed_ceph_v1_has_no_credential_authority(self):
        scope = Child('mount')
        scope.intent.update(fstype='ceph', export='mon:/share')
        scope.intent['mapping_before'].update(share_proto='CEPHFS', export_location='mon:/share')
        with mock.patch('nova.privsep.fs.mount') as native:
            self.assertRaises(exception.DeviceMutationUnsupported, self.state.mount,
                'ceph', 'mon:/share', uuids.share, '/mnt/share', self.instance, [], mutation_scope=scope)
        native.assert_not_called()
        self.mkdir.assert_not_called()
        self.assertEqual({}, self.state.pending_mounts)

    def test_owned_references_survive_host_generation(self):
        manager = mount._HostMountStateManager()
        manager.host_up(self.host)
        self.table = self.entry
        manager.state.mount('nfs', 'server:/share', uuids.share, '/mnt/share',
                            self.instance, [], mutation_scope=Child('mount'))
        manager.host_down()
        manager.host_up(self.host)
        self.assertEqual({(uuids.share, uuids.instance)},
                         {(r['name'], r['instance_uuid']) for r in manager.state.mountpoints['/mnt/share'].references.values()})

    def test_nfs4_kernel_type_is_pinned_in_result(self):
        self.table = dict(self.entry, fstype='nfs4')
        result = self.attach(Child('mount'))
        self.assertEqual('nfs4', result['mount']['fstype'])

    def test_late_remote_umount_cannot_race_new_user_after_timeout(self):
        self.table = self.entry
        self.attach(Child('mount'))
        remote = []

        def dispatch(*args):
            remote.append(lambda: setattr(self, 'table', None))
            raise TimeoutError('caller ended; remote worker still runs')
        with mock.patch('nova.privsep.fs.umount_once', side_effect=dispatch):
            self.assertRaises(TimeoutError, self.state.umount, uuids.share,
                '/mnt/share', self.instance, mutation_scope=Child('umount'))
        other = SimpleNamespace(uuid=uuids.other, host='compute1')
        self.assertRaises(exception.DeviceMutationConflict, self.state.mount,
            'nfs', 'server:/share', uuids.share, '/mnt/share', other, [],
            mutation_scope=Child('mount', instance=uuids.other))
        remote[0]()  # Late remote completion is not a receipt or worker join.
        self.assertRaises(exception.DeviceMutationConflict,
                          self.attach, Child('mount'))
        self.rmdir.assert_not_called()
        self.assertEqual({(uuids.share, uuids.instance)},
                         {(r['name'], r['instance_uuid']) for r in self.state.mountpoints['/mnt/share'].references.values()})

    def test_startup_restores_current_confirmed_users_before_last_umount(self):
        from nova.virt.libvirt import share_mount
        first = Child('mount')
        second = Child('mount', instance=uuids.other)
        second.intent['mapping_uuid'] = uuids.other_mapping
        second.intent['mapping_before']['uuid'] = uuids.other_mapping
        manager = mount._HostMountStateManager()
        manager.restore_owned([(first.intent,
                                share_mount.result(first.intent,
                                                   'mounted',
                                                   self.entry)),
                               (second.intent,
                                share_mount.result(second.intent,
                                                   'mounted',
                                                   self.entry))],
                              'compute1')
        manager.host_up(self.host)
        self.table = self.entry
        scope = Child('umount')
        with mock.patch('nova.privsep.fs.umount_once') as effect:
            result = manager.state.umount(
                uuids.share,
                '/mnt/share',
                self.instance,
                mutation_scope=scope)
        scope.acknowledge(manager.state, result)
        self.assertEqual('retained', result['outcome'])
        effect.assert_not_called()
        self.assertEqual({(uuids.share, uuids.other)},
                         {(r['name'], r['instance_uuid']) for r in manager.state.mountpoints['/mnt/share'].references.values()})
