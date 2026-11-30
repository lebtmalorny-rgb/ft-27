# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite Ceph lifecycle share templates and immutable realization slots."""
import copy

from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import ceph_mount_source
from nova.compute import ceph_mount_state
from nova import exception
from nova import test
from nova.virt.libvirt import share_mount


def ceph_share(action='mount'):
    export = '192.0.2.1:/export'
    return dict(version=1, action=action, instance_uuid=uuids.instance,
        mapping_uuid=uuids.mapping, share_id=uuids.share, host='compute1',
        fstype='ceph', export=export, mountpoint='/nova/share',
        mapping_before=dict(uuid=uuids.mapping, instance_uuid=uuids.instance,
            share_id=uuids.share, status='inactive', tag='data',
            export_location=export, share_proto='CEPHFS'))


def ceph_source():
    return ceph_mount_source.realization('192.0.2.1:/export', [[
        dict(family='ipv4', address='192.0.2.1', port=0)]])


def ceph_witness():
    raw = dict(version=1, boot_id=uuids.boot, namespace=dict(dev=4, ino=30),
        directory=dict(device=[0, 55], ino=5, mode=0o40755, uid=0, gid=0,
                       mount_unique_id=2**32 + 9),
        mount=ceph_mount_state.parse(
            '41 20 0:55 / /nova/share rw,relatime - ceph '
            '192.0.2.1:/export rw,name=nova,secret=<hidden>,acl\n', '/nova/share'))
    return ceph_mount_state.bind(raw, 8192)


class CephShareContractTest(test.NoDBTestCase):
    def test_retained_mount_and_umount_use_public_witness_without_key_profile(self):
        for action in ('mount', 'umount'):
            base, source, witness = ceph_share(action), ceph_source(), ceph_witness()
            intent = share_mount.retained(base, source, witness)
            self.assertEqual(1, base['version'])
            self.assertEqual(2, intent['version'])
            self.assertEqual(dict(version=1, mode='retained', source=source,
                                  mount=witness), intent['ceph'])
            result = share_mount.result(intent, 'mounted' if action == 'mount' else 'retained',
                                        share_mount.expected_mount(intent), ceph_mount=witness)
            share_mount.validate_result(intent, result)
            if action == 'umount':
                removed = share_mount.result(intent, 'unmounted', None, ceph_mount=None)
                share_mount.validate_result(intent, removed)

    def test_retained_foreign_source_generation_and_extra_key_refuse(self):
        intent = share_mount.retained(ceph_share(), ceph_source(), ceph_witness())
        bad = copy.deepcopy(intent)
        bad['ceph']['source']['original'] = 'other:/export'
        self.assertRaises(exception.DeviceMutationConflict, share_mount.validate, bad)
        bad = copy.deepcopy(intent)
        bad['ceph']['key'] = 'CANARY'
        self.assertRaises(exception.DeviceMutationConflict, share_mount.validate, bad)
        witness = ceph_witness()
        witness['witness']['directory']['mount_unique_id'] += 1
        self.assertRaises(exception.DeviceMutationConflict, share_mount.result, intent,
                          'mounted', share_mount.expected_mount(intent), ceph_mount=witness)

    def test_v1_shape_is_not_rewritten_or_given_v2_result_fields(self):
        legacy = ceph_share()
        share_mount.validate(legacy)
        result = share_mount.result(legacy, 'mounted', share_mount.expected_mount(legacy))
        result['ceph_mount'] = ceph_witness()
        self.assertRaises(exception.DeviceMutationConflict, share_mount.validate_result, legacy, result)


class CephShareRuntimeTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        from types import SimpleNamespace
        from nova.virt.libvirt.volume import mount
        from nova.tests.unit.virt.libvirt.volume.test_owned_share_mount import Child
        self.mount, self.Child = mount, Child
        self.state = mount._HostMountState(SimpleNamespace(list_guests=lambda **kw: []), 1)
        self.instance = SimpleNamespace(uuid=uuids.instance, host='compute1')
        self.witness = ceph_witness()
        self.current = copy.deepcopy(self.witness)
        self.current_epoch = dict(boot_id=self.witness['witness']['boot_id'], namespace=self.witness['witness']['namespace'])
        self.stub_out('nova.privsep.ceph_mount_observation.epoch', lambda: copy.deepcopy(self.current_epoch))
        self.stub_out('nova.privsep.ceph_mount_observation.capture', self.observe)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path:
            share_mount.expected_mount(ceph_share()) if self.current else None)

    def observe(self, path):
        self.assertEqual('/nova/share', path)
        point = self.state.mountpoints[path]
        self.assertTrue(point.lock.acquire(blocking=False), 'native observation under point lock')
        point.lock.release()
        return copy.deepcopy(self.current)

    def scope(self, action):
        child = self.Child(action)
        child.intent = share_mount.retained(ceph_share(action), ceph_source(), self.witness)
        return child

    def test_retained_mount_then_last_umount_records_full_witness_outside_point_lock(self):
        from unittest import mock
        attach = self.scope('mount')
        result = self.state.mount('ceph', attach.intent['export'], uuids.share,
            '/nova/share', self.instance, [], mutation_scope=attach)
        self.assertEqual(self.witness, result['ceph_mount'])
        self.assertEqual(self.witness, self.state.mountpoints['/nova/share'].ceph_mount)
        attach.acknowledge(self.state, result)
        detach = self.scope('umount')
        def remove(intent):
            self.observe(intent['mountpoint'])
            self.current = None
            return dict(outcome='unmounted')
        with mock.patch('nova.privsep.ceph_mount.umount_owned', side_effect=remove) as call:
            output = self.state.umount(uuids.share, '/nova/share', self.instance,
                                       mutation_scope=detach)
        call.assert_called_once_with(detach.intent)
        self.assertEqual('unmounted', output['outcome'])
        self.assertIn('/nova/share', self.state.pending_mounts)
        detach.acknowledge(self.state, output)
        self.assertNotIn('/nova/share', self.state.pending_mounts)

    def test_same_reference_different_full_witness_refuses_without_native_removal(self):
        from unittest import mock
        attach = self.scope('mount')
        result = self.state.mount('ceph', attach.intent['export'], uuids.share,
            '/nova/share', self.instance, [], mutation_scope=attach)
        attach.acknowledge(self.state, result)
        self.current['witness']['directory']['mount_unique_id'] += 1
        detach = self.scope('umount')
        with mock.patch('nova.privsep.ceph_mount.umount_owned') as call:
            self.assertRaises(exception.DeviceMutationConflict, self.state.umount,
                uuids.share, '/nova/share', self.instance, mutation_scope=detach)
        call.assert_not_called()

    def test_restoration_keeps_full_witness_and_v1_pending_without_authority(self):
        attach = self.scope('mount')
        output = share_mount.result(attach.intent, 'mounted',
            share_mount.expected_mount(attach.intent), ceph_mount=self.witness)
        manager = self.mount._HostMountStateManager()
        manager.restore_owned([(attach.intent, output)], 'compute1')
        point = manager.owned_mounts['/nova/share']
        self.assertEqual(self.witness, point.ceph_mount)
        legacy = self.Child('mount')
        legacy.intent = ceph_share()
        manager.restore_pending([legacy.pending], 'compute1')
        self.assertEqual([legacy.pending], manager.pending_resources())
        self.assertEqual(self.witness, manager.owned_mounts['/nova/share'].ceph_mount)
        changed = copy.deepcopy(output)
        changed['ceph_mount']['witness']['directory']['mount_unique_id'] += 1
        other = copy.deepcopy(attach.intent)
        other['ceph']['mount'] = copy.deepcopy(changed['ceph_mount'])
        self.assertRaises(exception.DeviceMutationConflict, manager.restore_owned,
                          [(other, changed)], 'compute1')

    def test_lost_confirmation_quarantine_blocks_same_reference_reuse(self):
        attach = self.scope('mount')
        output = self.state.mount('ceph', attach.intent['export'], uuids.share,
            '/nova/share', self.instance, [], mutation_scope=attach)
        # Durable commit may have happened, but no matched local acknowledge.
        self.assertRaises(exception.DeviceMutationConflict, self.state.mount,
            'ceph', attach.intent['export'], uuids.share, '/nova/share',
            self.instance, [], mutation_scope=self.scope('mount'))
        attach.acknowledge(self.state, output)
        second = self.scope('mount')
        result = self.state.mount('ceph', second.intent['export'], uuids.share,
            '/nova/share', self.instance, [], mutation_scope=second)
        second.acknowledge(self.state, result)

    def test_actual_manager_driver_retained_paths_never_fetch_or_render_key(self):
        import contextlib
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import manager
        from nova import objects
        from nova.virt.libvirt import driver
        self.flags(ceph_mount_point_base='/nova', group='libvirt')
        mapping = objects.ShareMapping(**ceph_share()['mapping_before'])
        # Even a caller's already-enriched object must not render an unused key.
        mapping.access_to, mapping.access_key = 'nova', 'CANARY-UNUSED-CEPH-KEY'
        libvirt = object.__new__(driver.LibvirtDriver)
        compute = SimpleNamespace(driver=libvirt)
        base = share_mount.prepare(libvirt, self.instance, mapping, 'mount')
        path = base['mountpoint']
        self.witness['witness']['mount']['mountpoint'] = path
        self.current = copy.deepcopy(self.witness)
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda target: copy.deepcopy(self.current))
        @contextlib.contextmanager
        def state():
            yield self.state
        with mock.patch.object(self.mount.__manager__, 'get_state', state), \
                mock.patch.object(objects.ShareMapping, 'enhance_with_ceph_credentials',
                    side_effect=AssertionError('unused Manila read')) as credentials, \
                mock.patch.object(objects.ShareMapping, 'set_access_according_to_protocol',
                    side_effect=AssertionError('unused credential mutation')), \
                mock.patch.object(libvirt, '_get_share_connection_info',
                    side_effect=AssertionError('legacy secret rendering')):
            attach = self.Child('mount')
            attach.intent = share_mount.retained(base, ceph_source(), self.witness)
            result = manager.ComputeManager._mount_share.__wrapped__(compute, None,
                self.instance, mapping, mutation_scope=attach)
            attach.acknowledge(self.state, result)
            detach = self.Child('umount')
            base['action'] = 'umount'
            detach.intent = share_mount.retained(base, ceph_source(), self.witness)
            with mock.patch('nova.privsep.ceph_mount.umount_owned', side_effect=lambda intent:
                            (setattr(self, 'current', None) or dict(outcome='unmounted'))):
                output = manager.ComputeManager._umount_share.__wrapped__(compute, None,
                    self.instance, mapping, mutation_scope=detach)
            detach.acknowledge(self.state, output)
        credentials.assert_not_called()

    def test_prior_boot_reference_is_logical_only_and_mixes_with_current_binding(self):
        from unittest import mock
        from nova.privsep import ceph_mount_observation
        attach = self.scope('mount')
        old_output = share_mount.result(attach.intent, 'mounted',
            share_mount.expected_mount(attach.intent), self.witness)
        context = dict(boot_id=uuids.new_boot, namespace=self.witness['witness']['namespace'])
        manager = self.mount._HostMountStateManager()
        with mock.patch.object(ceph_mount_observation, 'epoch', return_value=context, create=True):
            manager.restore_owned([(attach.intent, old_output)], 'compute1')
        point = manager.owned_mounts['/nova/share']
        self.assertIsNone(point.ceph_mount)
        self.assertIsNone(point.identity)
        self.assertEqual(1, len(point.references))
        self.assertEqual([self.witness], list(point.ceph_bindings.values()))
        fresh = copy.deepcopy(self.witness)
        fresh['witness']['boot_id'] = uuids.new_boot
        fresh['witness']['directory']['mount_unique_id'] += 100
        base = ceph_share()
        base.update(instance_uuid=uuids.other_instance, mapping_uuid=uuids.other_mapping)
        base['mapping_before'].update(instance_uuid=uuids.other_instance, uuid=uuids.other_mapping)
        other = share_mount.retained(base, ceph_source(), fresh)
        output = share_mount.result(other, 'mounted', share_mount.expected_mount(other), fresh)
        restored = self.mount._HostMountStateManager()
        with mock.patch.object(ceph_mount_observation, 'epoch', return_value=context, create=True):
            restored.restore_lifecycle([(attach.intent, old_output), (other, output)], [], 'compute1')
        point = restored.owned_mounts['/nova/share']
        self.assertEqual(2, len(point.references))
        self.assertEqual(2, len(point.ceph_bindings))
        self.assertEqual(fresh, point.ceph_mount)

    def test_same_boot_namespace_change_does_not_retire_physical_binding(self):
        from unittest import mock
        from nova.privsep import ceph_mount_observation
        attach = self.scope('mount')
        output = share_mount.result(attach.intent, 'mounted', share_mount.expected_mount(attach.intent), self.witness)
        context = dict(boot_id=self.witness['witness']['boot_id'], namespace=dict(dev=4, ino=99))
        with mock.patch.object(ceph_mount_observation, 'epoch', return_value=context, create=True):
            self.assertRaises(exception.DeviceMutationConflict,
                self.mount._HostMountStateManager().restore_owned, [(attach.intent, output)], 'compute1')

    def restored_prior_boot(self, path='/nova/share'):
        from types import SimpleNamespace
        self.current_epoch['boot_id'] = uuids.new_boot
        self.current = None
        self.witness['witness']['mount']['mountpoint'] = path
        refs = []
        for instance, mapping in ((uuids.instance, uuids.mapping),
                                  (uuids.other_instance, uuids.other_mapping)):
            base = ceph_share()
            base['mountpoint'] = path
            base.update(instance_uuid=instance, mapping_uuid=mapping)
            base['mapping_before'].update(instance_uuid=instance, uuid=mapping)
            intent = share_mount.retained(base, ceph_source(), self.witness)
            refs.append((intent, share_mount.result(intent, 'mounted',
                share_mount.expected_mount(intent), self.witness)))
        manager = self.mount._HostMountStateManager()
        manager.restore_lifecycle(refs, [], 'compute1')
        self.state = self.mount._HostMountState(SimpleNamespace(list_guests=lambda **kw: []),
            2, manager.pending_mounts, manager.owned_mounts)
        return refs

    def test_prior_boot_absent_release_keeps_other_logical_reference_without_native(self):
        from unittest import mock
        self.restored_prior_boot()
        intent = self.state.prepare_ceph_absent(ceph_share('umount'))
        self.assertEqual(dict(version=1, mode='prior_boot_absent',
            prior_mount=self.witness, current=self.current_epoch), intent['ceph'])
        child = self.Child('umount')
        child.intent = intent
        with mock.patch('nova.privsep.ceph_mount.umount_owned', side_effect=AssertionError('no native removal')):
            output = self.state.umount(uuids.share, '/nova/share', self.instance, mutation_scope=child)
            self.assertEqual('unmounted', output['outcome'])
            self.assertEqual(2, len(self.state.mountpoints['/nova/share'].references))
            child.acknowledge(self.state, output)
        point = self.state.mountpoints['/nova/share']
        self.assertEqual(1, len(point.references))
        self.assertEqual(uuids.other_instance, next(iter(point.references.values()))['instance_uuid'])
        self.assertEqual(1, len(point.ceph_bindings))
        self.assertIsNone(point.ceph_mount)

    def test_needed_mount_preserves_all_prior_boot_users_and_binds_only_confirmed_owner(self):
        from unittest import mock
        from nova.privsep import ceph_mount
        fixture = CephNeededResultTest()
        original = fixture.plan
        def fresh_plan():
            intent = original()
            for value in (intent['ceph']['native']['kernel'], intent['ceph']['directory']['context'],
                          intent['ceph']['parent']):
                value['boot_id'] = uuids.new_boot
            return intent
        fixture.plan = fresh_plan
        intent = fixture.ready()
        self.restored_prior_boot(intent['mountpoint'])
        child = self.Child('mount')
        child.intent = intent
        def native_call(function, *args):
            with child.worker():
                return function(*args)
        child.native_call = native_call
        self.stub_out('nova.privsep.ceph_mount_observation.capture', lambda path: copy.deepcopy(self.current))
        def mounted(*args):
            self.current = fixture.mounted(intent)
            return copy.deepcopy(self.current)
        with mock.patch.object(ceph_mount, 'mount_owned', side_effect=mounted) as call:
            output = self.state._ceph_needed(child, 'private-test-key')
        call.assert_called_once()
        point = self.state.mountpoints[intent['mountpoint']]
        own = self.mount.reference_key(self.mount.runtime_reference(intent))
        self.assertEqual(self.witness, point.ceph_bindings[own])
        child.acknowledge(self.state, output)
        self.assertEqual(2, len(point.references))
        self.assertEqual(self.current, point.ceph_bindings[own])
        other = next(key for key in point.ceph_bindings if key != own)
        self.assertEqual(self.witness, point.ceph_bindings[other])

    def test_prior_boot_release_refuses_unqualified_users_pending_and_changed_epoch(self):
        for alteration in ('same_boot', 'witnessless', 'legacy', 'observed', 'foreign', 'pending'):
            self.restored_prior_boot()
            point = self.state.mountpoints['/nova/share']
            if alteration == 'same_boot':
                self.current_epoch['boot_id'] = self.witness['witness']['boot_id']
            elif alteration == 'witnessless':
                point.ceph_bindings.clear()
            elif alteration == 'legacy':
                point.attachments.add(('legacy', uuids.other_instance))
            elif alteration == 'observed':
                point.observations[('opaque',)] = 1
            elif alteration == 'foreign':
                next(iter(point.references.values()))['export'] = '192.0.2.2:/other'
            else:
                self.state.retain_pending('/nova/share', self.scope('mount').pending)
            self.assertRaises(exception.DeviceMutationConflict,
                self.state.prepare_ceph_absent, ceph_share('umount'))
        self.restored_prior_boot()
        child = self.Child('umount')
        child.intent = self.state.prepare_ceph_absent(ceph_share('umount'))
        output = self.state.umount(uuids.share, '/nova/share', self.instance, mutation_scope=child)
        self.current_epoch['namespace'] = dict(dev=4, ino=999)
        self.assertRaises(exception.DeviceMutationConflict, child.acknowledge, self.state, output)
        self.assertEqual(2, len(self.state.mountpoints['/nova/share'].references))
        self.assertEqual([child.pending], self.state.pending_mounts['/nova/share'])

    def test_v1_pending_restoration_needs_no_ceph_epoch_or_binding(self):
        from unittest import mock
        old = self.Child('mount')
        with mock.patch('nova.privsep.ceph_mount_observation.epoch', side_effect=AssertionError('legacy probe')):
            manager = self.mount._HostMountStateManager()
            manager.restore_lifecycle([], [old.pending], 'compute1')
        self.assertEqual([old.pending], manager.pending_mounts[old.intent['mountpoint']])

    def test_local_lost_absence_ack_restores_binding_even_after_db_reference_removal(self):
        self.restored_prior_boot()
        child = self.Child('umount')
        child.intent = self.state.prepare_ceph_absent(ceph_share('umount'))
        self.state.umount(uuids.share, '/nova/share', self.instance, mutation_scope=child)
        manager = self.mount._HostMountStateManager()
        manager.pending_mounts = self.state.pending_mounts
        manager.owned_mounts = self.state.owned_mounts
        # SQL committed the removal, but this exact local owner lost its ack.
        manager.restore_lifecycle([], [], 'compute1')
        point = manager.owned_mounts['/nova/share']
        own = self.mount.reference_key(self.mount.runtime_reference(child.intent))
        self.assertEqual(self.witness, point.ceph_bindings[own])
        self.assertEqual([child.pending], manager.pending_mounts['/nova/share'])
        self.assertIsNone(point.ceph_mount)

    def test_binding_history_is_added_only_by_matched_confirmed_acknowledgement(self):
        attach = self.scope('mount')
        result = self.state.mount('ceph', attach.intent['export'], uuids.share,
            '/nova/share', self.instance, [], mutation_scope=attach)
        point = self.state.mountpoints['/nova/share']
        self.assertEqual({}, point.ceph_bindings)
        attach.acknowledge(self.state, result)
        self.assertEqual({self.mount.reference_key(self.mount.runtime_reference(attach.intent)): self.witness},
                         point.ceph_bindings)


class CephNeededContractTest(test.NoDBTestCase):
    def plan(self):
        from nova.compute import ceph_directory_contract as directory
        from nova.tests.unit.virt.libvirt.test_ceph_mount_profile import native_profile
        from nova import utils
        base = ceph_share()
        base['mountpoint'] = '/nova/' + utils.get_hash_str(base['export'])
        context = dict(boot_id=uuids.boot, namespace=dict(dev=4, ino=30),
            credentials=dict(uid=[1000]*4, gid=[1000]*4, groups=[1000],
                             umask=0o022, cap_effective='0000000000000000', no_new_privs=0))
        identity = dict(device=[0, 40], ino=9, mode=0o40755, uid=1000, gid=1000,
                        mount_unique_id=2**32 + 8)
        recipe = dict(version=1, base='/nova', path=base['mountpoint'], export=base['export'],
            context=context, existing=[dict(path=path, identity=dict(identity, ino=index + 1))
                for index, path in enumerate(['/', '/nova'])], missing=[base['mountpoint']])
        access = dict(id=uuids.rule, share_id=uuids.share, access_type='cephx',
                      access_to='nova', access_level='rw', state='active')
        parent = dict(version=1, boot_id=context['boot_id'], namespace=context['namespace'],
            mount_unique_id=identity['mount_unique_id'], mount=dict(version=1, id=33, parent=1,
                device=identity['device'], root='/', mountpoint='/nova',
                mount_options=['rw', 'relatime'], propagation=[], fstype='ext4'))
        return share_mount.needed(base, ceph_source(), access, native_profile(), recipe, parent)

    def record(self):
        return dict(id=uuids.operation, revision=4, owner_generation=1,
                    instance_uuid=uuids.instance, admitted_host='compute1', phases={}, phase_results={})

    def confirm(self, record, phase, intent, output):
        from nova.compute import device_mutation_contract as common
        envelope = dict(arguments=intent)
        grant = dict(id=uuids.grant, token_id=record['id'], phase=phase,
            seal_hash=common.digest(envelope), revision=3, owner_generation=1)
        record['phases'][phase] = dict(state='CONFIRMED', intent=envelope,
                                      hash=grant['seal_hash'], grant=grant)
        record['phase_results'][phase] = dict(phase=phase, grant=grant,
            seal_hash=grant['seal_hash'], dispatch_revision=3, owner_generation=1,
            output=output, output_hash=common.digest(output))

    def test_needed_template_realizes_only_own_confirmed_directory_child(self):
        from nova.compute import ceph_directory_contract as directory
        from nova.compute import device_mutation_contract as common
        plan, record = self.plan(), self.record()
        original = copy.deepcopy(plan)
        phases = share_mount.children(record, plan)
        self.assertEqual(['share_directory:' + uuids.mapping + ':0', 'mount:' + uuids.mapping],
                         [name for name, intent in phases])
        self.assertIsNone(phases[-1][1])
        phase, intent = phases[0]
        output = dict(recipe_sha256=common.digest(plan['ceph']['directory']), index=0,
            context=plan['ceph']['directory']['context'],
            node=dict(path=plan['mountpoint'], identity=dict(
                plan['ceph']['directory']['existing'][-1]['identity'], ino=90)))
        self.confirm(record, phase, intent, output)
        realized = share_mount.children(record, plan)[-1][1]
        self.assertEqual(output['node'], realized['ceph']['directory_ready']['node'])
        self.assertEqual(original, plan)
        record['phases'][phase]['grant']['token_id'] = uuids.foreign_operation
        self.assertRaises(exception.DeviceMutationConflict, share_mount.children, record, plan)

    def test_unknown_directory_cannot_be_adopted_as_ready_or_discarded(self):
        plan, record = self.plan(), self.record()
        phase, intent = share_mount.children(record, plan)[0]
        record['phases'][phase] = dict(state='UNKNOWN')
        self.assertIsNone(share_mount.children(record, plan)[-1][1])
        bad = copy.deepcopy(plan)
        bad['ceph']['directory_ready'] = dict(node=plan['ceph']['directory']['existing'][-1])
        self.assertRaises(exception.DeviceMutationConflict, share_mount.validate, bad)

    def test_needed_directory_and_privsep_namespace_must_agree_before_stop(self):
        plan = self.plan()
        plan['ceph']['native']['namespace']['ino'] += 1
        self.assertRaises(exception.DeviceMutationConflict, share_mount.validate, plan)

    def test_ready_binds_complete_existing_and_confirmed_directory_prefix(self):
        from nova.compute import device_mutation_contract as common
        plan, record = self.plan(), self.record()
        recipe = plan['ceph']['directory']
        leaf = plan['mountpoint'].rsplit('/', 1)[1]
        plan['mountpoint'] = '/nova/new/' + leaf
        recipe.update(base='/nova/new', path=plan['mountpoint'],
                      missing=['/nova/new', plan['mountpoint']])
        outputs = []
        for index in range(2):
            phase, intent = share_mount.children(record, plan)[index]
            output = dict(recipe_sha256=common.digest(recipe), index=index, context=recipe['context'],
                node=dict(path=recipe['missing'][index], identity=dict(recipe['existing'][-1]['identity'], ino=90 + index)))
            self.confirm(record, phase, intent, output)
            outputs.append(output)
        ready = share_mount.children(record, plan)[-1][1]['ceph']['directory_ready']
        self.assertIn('nodes', ready)
        self.assertEqual(recipe['existing'] + [value['node'] for value in outputs], ready['nodes'])
        self.assertEqual(outputs[-1]['node'], ready['node'])


class CephDirectoryReservationTest(test.NoDBTestCase):
    plan = CephNeededContractTest.plan
    record = CephNeededContractTest.record
    confirm = CephNeededContractTest.confirm

    def test_prepared_reserves_target_and_each_unsettled_component(self):
        from nova.compute import share_reservations as reservations
        from nova.compute import device_mutation_contract as common
        plan, record = self.plan(), self.record()
        record.update(kind='lifecycle_reboot_hard', flow_version=2, status='running',
                      closed_at=None, action_receipts=dict(start=dict(shares=[plan])))
        before = reservations.pending(record)
        self.assertEqual(['directory', 'mount'], [value['kind'] for value in before])
        self.assertTrue(all(value['state'] == 'NOT_SENT' for value in before))
        self.assertTrue(reservations.overlap(before[0]['path'], plan['mountpoint'] + '/child'))
        self.assertFalse(reservations.overlap(before[0]['path'], plan['mountpoint'] + '-sibling'))
        phase, intent = share_mount.children(record, plan)[0]
        output = dict(recipe_sha256=common.digest(plan['ceph']['directory']), index=0,
            context=plan['ceph']['directory']['context'], node=dict(path=plan['mountpoint'],
                identity=dict(plan['ceph']['directory']['existing'][-1]['identity'], ino=90)))
        self.confirm(record, phase, intent, output)
        current = reservations.pending(record)
        self.assertEqual(['mount'], [value['kind'] for value in current])
        self.assertEqual(output['node'], current[0]['anchor'])
        record['phases'][phase]['state'] = 'UNKNOWN'
        unknown = reservations.pending(record)
        self.assertEqual('UNKNOWN', unknown[0]['state'])
        self.assertEqual(record['phases'][phase]['grant'], unknown[0]['grant'])
        record['status'], record['closed_at'] = 'failed', 'not-release-authority'
        self.assertEqual(unknown, reservations.pending(record))

    def test_pending_reservation_rejects_foreign_grant_and_parent_escape(self):
        from nova.compute import share_reservations as reservations
        plan, record = self.plan(), self.record()
        record.update(kind='lifecycle_start', flow_version=2, status='running',
                      closed_at=None, action_receipts=dict(start=dict(shares=[plan])))
        value = reservations.pending(record)[0]
        escaped = copy.deepcopy(value)
        escaped['path'] = '/outside'
        self.assertRaises(exception.DeviceMutationConflict, reservations.validate, escaped)
        self.assertRaises(exception.DeviceMutationConflict, reservations.overlap, '/nova/../other', '/nova')

    def test_directory_result_cannot_introduce_another_containing_mount(self):
        from nova.compute import device_mutation_contract as common
        plan, record = self.plan(), self.record()
        phase, intent = share_mount.children(record, plan)[0]
        recipe = intent['creation']['recipe']
        output = dict(recipe_sha256=common.digest(recipe), index=0, context=recipe['context'],
            node=dict(path=recipe['path'], identity=dict(recipe['existing'][-1]['identity'],
                ino=90, mount_unique_id=2**32 + 100)))
        self.assertRaises(exception.DeviceMutationConflict, share_mount.directory_result, intent, output)


class CephNeededPreparationTest(test.NoDBTestCase):
    plan = CephNeededContractTest.plan

    def test_actual_driver_prepares_missing_target_with_public_rule_and_private_key_check(self):
        import base64
        import struct
        from types import SimpleNamespace
        from unittest import mock
        from nova import objects
        from nova.privsep import ceph_mount
        from nova.privsep import ceph_mount_observation
        from nova.share import ceph_access
        from nova.virt.libvirt import ceph_directory
        from nova.virt.libvirt import ceph_resolver
        from nova.virt.libvirt import driver
        self.flags(ceph_mount_point_base='/nova', ceph_mount_options=[], group='libvirt')
        expected = self.plan()
        mapping = objects.ShareMapping(**expected['mapping_before'])
        instance = SimpleNamespace(uuid=mapping.instance_uuid, host='compute1')
        libvirt = object.__new__(driver.LibvirtDriver)
        key = base64.b64encode(struct.pack('<HIIH', 1, 0, 0, 16) + b'x' * 16).decode()
        before = mapping.obj_to_primitive()
        with mock.patch.object(ceph_mount_observation, 'capture', return_value=None), \
                mock.patch.object(ceph_mount, 'candidate', return_value=expected['ceph']['native']), \
                mock.patch.object(ceph_directory, 'capture', return_value=expected['ceph']['directory']), \
                mock.patch.object(ceph_directory, 'parent', return_value=expected['ceph']['parent']), \
                mock.patch.object(ceph_resolver, 'resolve', return_value=expected['ceph']['source']), \
                mock.patch.object(ceph_access, 'read', return_value=(expected['ceph']['access'], key)), \
                mock.patch.object(libvirt, '_get_share_connection_info', side_effect=AssertionError('secret rendering')):
            value = share_mount.prepare_lifecycle(libvirt, instance, mapping, 'mount', context=object())
        self.assertEqual(expected, value)
        self.assertEqual(before, mapping.obj_to_primitive())
        self.assertNotIn(key, repr(value))


class CephNeededResultTest(test.NoDBTestCase):
    plan = CephNeededContractTest.plan
    record = CephNeededContractTest.record
    confirm = CephNeededContractTest.confirm

    def ready(self):
        from nova.compute import device_mutation_contract as common
        plan, record = self.plan(), self.record()
        recipe = plan['ceph']['directory']
        phase, intent = share_mount.children(record, plan)[0]
        output = dict(recipe_sha256=common.digest(recipe), index=0, context=recipe['context'],
            node=dict(path=recipe['path'], identity=dict(recipe['existing'][-1]['identity'], ino=90)))
        self.confirm(record, phase, intent, output)
        return share_mount.children(record, plan)[-1][1]

    def mounted(self, intent):
        native = intent['ceph']['native']
        options = native['options']
        raw = dict(version=1, boot_id=native['kernel']['boot_id'], namespace=native['namespace'],
            directory=dict(device=[0, 55], ino=5, mode=0o40755, uid=0, gid=0,
                           mount_unique_id=2**32 + 9),
            mount=dict(version=1, id=41, parent=33, device=[0, 55], root='/',
                mountpoint=intent['mountpoint'], mount_options=options['mount_flags'],
                propagation=[], fstype='ceph', source=intent['ceph']['source']['source'],
                super_options=options['super_flags'] + options['show']))
        return ceph_mount_state.bind(raw, native['kernel']['default_congestion_kb'])

    def test_fresh_mount_preserves_exact_policy_and_allocates_source_propagation(self):
        for tags in ([], ['master:2'], ['unbindable'], ['shared:9', 'master:2']):
            intent = self.ready()
            intent['ceph']['parent']['mount']['propagation'] = tags
            mounted = self.mounted(intent)
            if 'shared:9' in tags:
                mounted['witness']['mount']['propagation'] = ['shared:42']
            output = share_mount.result(intent, 'mounted', share_mount.expected_mount(intent), mounted)
            self.assertEqual(mounted, output['ceph_mount'])

    def test_fresh_result_rejects_wrong_parent_generation_flags_source_and_propagation(self):
        intent = self.ready()
        mutations = [('parent', 77), ('id', 33), ('root', '/wrong'),
            ('source', '192.0.2.2:/export'), ('mount_options', ['rw', 'noexec', 'relatime']),
            ('propagation', ['master:9']), ('super_options', ['rw', 'name=nova'])]
        for key, value in mutations:
            result = self.mounted(intent)
            result['witness']['mount'][key] = value
            self.assertRaises(exception.DeviceMutationConflict, share_mount.needed_mount_result, intent, result)
        result = self.mounted(intent)
        result['witness']['directory']['mount_unique_id'] = intent['ceph']['parent']['mount_unique_id']
        self.assertRaises(exception.DeviceMutationConflict, share_mount.needed_mount_result, intent, result)
        intent['ceph']['parent']['mount']['propagation'] = ['shared:9', 'master:2']
        for tags in ([], ['shared:9'], ['shared:2'], ['shared:42', 'master:2']):
            result = self.mounted(intent)
            result['witness']['mount']['propagation'] = tags
            self.assertRaises(exception.DeviceMutationConflict, share_mount.needed_mount_result, intent, result)

    def test_new_mount_can_reuse_ceph_root_but_not_underlying_mount_generation(self):
        intent = self.ready()
        result = self.mounted(intent)
        # Reused superblock/root is allowed, even same dev/inode as an existing
        # Ceph containing root. Fresh mount identity remains independently bound.
        result['witness']['directory']['device'] = intent['ceph']['parent']['mount']['device']
        result['witness']['mount']['device'] = intent['ceph']['parent']['mount']['device']
        result['witness']['directory']['ino'] = intent['ceph']['directory_ready']['node']['identity']['ino']
        share_mount.needed_mount_result(intent, result)

    def test_only_effective_congestion_normalizes_current_ram_dependent_printing(self):
        intent = self.ready()
        result = self.mounted(intent)
        raw = copy.deepcopy(result['witness'])
        effective = result['effective_congestion_kb']
        raw['mount']['super_options'].append('write_congestion_kb=' + str(effective))
        changed_ram = ceph_mount_state.bind(raw, effective + 1)
        share_mount.needed_mount_result(intent, changed_ram)
        raw['mount']['super_options'][-1] = 'write_congestion_kb=1'
        self.assertRaises(exception.DeviceMutationConflict, share_mount.needed_mount_result,
                          intent, ceph_mount_state.bind(raw, effective + 1))
        raw['mount']['super_options'][-1] = 'write_congestion_kb=' + str(effective)
        raw['mount']['super_options'].append('seclabel')
        self.assertRaises(exception.DeviceMutationConflict, share_mount.needed_mount_result,
                          intent, ceph_mount_state.bind(raw, effective + 1))

    def test_actual_kernel_option_order_preserves_full_raw_witness(self):
        intent = self.ready()
        result = self.mounted(intent)
        raw = result['witness']['mount']
        raw['super_options'] = ['rw', 'name=nova', 'secret=<hidden>',
            'fsid=' + intent['ceph']['native']['configuration']['fsid'], 'acl']
        output = share_mount.result(intent, 'mounted', share_mount.expected_mount(intent), result)
        self.assertEqual(raw['super_options'], output['ceph_mount']['witness']['mount']['super_options'])
