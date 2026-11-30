# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Original typed attach parent; no alternate incoming-operation authority."""
import contextlib
import copy
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import context, exception, objects, test
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as resources
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.tests.unit.db.main import test_device_mutation_v2 as original


def managed_fixture(context, running=False, xml=None):
    from lxml import etree
    from oslo_serialization import jsonutils
    from nova.db.main import models
    from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
    from nova.virt.libvirt import device_mutation as descriptors
    from nova.virt.libvirt import lun_hotplug, lun_topology
    complete = xml is not None
    xml = xml if complete else fixture.XML.replace(fixture.UUID, uuids.instance)
    empty = dict(instance_uuid=uuids.instance, controllers=[], allocations={},
                 machine=None, preserved_devices=[])
    topology, allocation = lun_topology.plan(xml, xml, empty, uuids.managed_volume, uuids.managed_bdm)
    adapter = object.__new__(lun_hotplug.NativeAdapter)
    root = etree.fromstring(xml)
    root.find('devices').append(adapter.controller_config(topology['controllers'][0]).format_dom())
    disk = etree.SubElement(root.find('devices'), 'disk', type='block', device='lun')
    if complete:
        etree.SubElement(disk, 'driver', name='qemu', type='raw')
    etree.SubElement(disk, 'source', dev='/dev/existing-lun')
    etree.SubElement(disk, 'target', dev='sdb', bus='scsi')
    etree.SubElement(disk, 'alias', name=allocation['alias'])
    etree.SubElement(disk, 'address', type='drive', **{key: str(allocation[key])
        for key in ('controller', 'bus', 'target', 'unit')})
    xml = etree.tostring(root).decode()
    unused, devices, unused, unused = lun_topology._snapshot(xml)
    topology.update(revision=7, preserved_devices=list(devices.values()))
    with db.get_context_manager(context).writer.using(context):
        context.session.add(models.InstanceLunTopology(instance_uuid=uuids.instance,
            schema_version=1, revision=7, **{key: jsonutils.dumps(topology[key])
                for key in ('machine', 'controllers', 'allocations', 'preserved_devices')}))
    baseline = descriptors.capture(uuids.instance, {'config': xml, 'live': xml}
        if running else {'config': xml}, running=running, topology=topology)
    return topology, xml, baseline


class ScopedAttachDBTest(test.TestCase):
    repo = original.DeviceMutationV2Test.repo
    get = original.DeviceMutationV2Test.get
    owner = original.DeviceMutationV2Test.owner
    action = original.DeviceMutationV2Test.action
    handoff = original.DeviceMutationV2Test.handoff
    begin = original.DeviceMutationV2Test.begin
    reserve = original.DeviceMutationV2Test.reserve
    dispatched = original.DeviceMutationV2Test.dispatched
    bdm = original.DeviceMutationV2Test.bdm

    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1', binary='nova-compute',
            topic='compute', version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None,
            root_device_name='/dev/vda'))

    def marked(self, unknown=False):
        # Actual original publication/dispatch; the copied record adds the new
        # immutable wire shape for reader tests, never grants native authority.
        row, grant = self.dispatched()
        if unknown:
            row = self.action(row, 'mark_unknown', grant=grant, reason_code='helper_uncertain')
        marked = copy.deepcopy(row)
        state = marked['phases']['compute_volume_attach']
        state['intent']['arguments']['ordinary_incoming'] = dict(version=1,
            source_cell_uuid=uuids.cell, binding_sha256=common.digest(
                storage_contract.bdm_binding(self.bdm())))
        state['hash'] = common.digest(state['intent'])
        state['grant']['seal_hash'] = state['hash']
        return row, marked

    def test_marked_original_parent_is_hostwide_potential_before_discovery(self):
        old, row = self.marked()
        self.assertEqual([], resources.pending(old))
        values = resources.pending(row)
        self.assertEqual(1, len(values))
        self.assertEqual(6, values[0]['version'])
        self.assertEqual(row['id'], values[0]['operation_id'])
        self.assertEqual([row['phases']['compute_volume_attach']['grant']], values[0]['grants'])
        self.assertIn(['all_host', '*'], values[0]['keys'])
        resources.validate(values[0])
        self.assertTrue(resources.overlap(values[0], dict(version=5, keys=[['volume', uuids.other]])))

    def test_unknown_without_selection_retains_original_potential(self):
        unused, row = self.marked(unknown=True)
        self.assertEqual('UNKNOWN', self.get()['phases']['compute_volume_attach']['state'])
        values = resources.pending(row)
        self.assertEqual(1, len(values))
        self.assertEqual(6, values[0]['version'])

    def scoped(self, marked=True, before_seal=None):
        from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
        self.cell = bind_test_cell(self, uuids.instance)
        original_action = self.action

        def action(row, method, **kwargs):
            if marked and method == 'seal' and kwargs['phase'] == 'compute_volume_attach':
                intent = copy.deepcopy(kwargs['intent'])
                if getattr(self, 'previous_ci', None) is not None:
                    from nova.db.main import models
                    from oslo_serialization import jsonutils
                    with db.get_context_manager(self.context).writer.using(self.context):
                        self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(
                            dict(connection_info=jsonutils.dumps(self.previous_ci)))
                    intent['bdm_before']['connection_info'] = copy.deepcopy(self.previous_ci)
                expected = storage_contract.bdm_binding(self.bdm())
                intent['ordinary_incoming'] = dict(version=1,
                    source_cell_uuid=self.cell.uuid, binding_sha256=common.digest(expected))
                self.assertRaises(exception.DeviceMutationConflict, original_action,
                    row, method, **dict(kwargs, intent=intent))
                if before_seal is not None:
                    before_seal(row)
                return objects.InstanceDeviceMutation.ordinary_scoped_attach_seal(
                    self.context, row['id'], 'compute1', self.cell.uuid,
                    row['revision'], self.owner(row), intent, expected)
            if (getattr(self, 'capture_scope', False) and method == 'dispatch' and
                    kwargs['phase'] == 'compute_volume_attach'):
                from nova.compute import device_mutation
                self.live_scope = device_mutation.dispatch_attach(self.context, row['id'],
                    instance_uuid=uuids.instance, project_id='project', expected_revision=row['revision'],
                    owner=self.owner(row), **kwargs)
                return self.live_scope.snapshot, self.live_scope.grant
            return original_action(row, method, **kwargs)
        self.action = action
        try:
            return self.dispatched()
        finally:
            self.action = original_action

    def test_fixed_serving_seal_publishes_original_parent_before_dispatch(self):
        row, grant = self.scoped()
        self.assertEqual('volume_attach', row['kind'])
        self.assertEqual(row['id'], grant['token_id'])
        self.assertEqual(1, len(resources.pending(row)))
        self.assertIsNone(self.bdm().connection_info)
        self.assertEqual(row, self.get())

    def test_unselected_scoped_attach_blocks_fixed_mount_reader(self):
        from nova.compute import share_reservations
        row, grant = self.scoped()
        reader = share_reservations.Reader(self.context, 'compute1')
        reader.refresh()
        self.assertRaises(exception.DeviceMutationConflict, reader.require_unreserved, '/var/lib/nova/mnt')
        self.assertEqual([row['id']], [value['operation_id'] for value in reader.values])
        self.assertEqual([grant], [value['grant'] for value in reader.values])
        self.assertEqual([3], [value['version'] for value in reader.values])

    def test_unselected_scoped_attach_blocks_local_mounts(self):
        from nova.compute import ordinary_md_runtime
        self.capture_scope = True
        row, grant = self.scoped()
        state = ordinary_md_runtime.State()
        state.register('compute1', row, self.live_scope)
        self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1')
        self.assertIs(self.live_scope, state.pending[('compute1', grant['id'])]['invocation'])

    @contextlib.contextmanager
    def restored_mount_manager(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        singleton = mount._HostMountStateManager()
        native = SimpleNamespace(list_guests=lambda **kwargs: [])
        with mock.patch.object(lun_startup, 'mount_gate', side_effect=lambda host: contextlib.nullcontext()), \
                mock.patch.object(mount, '__manager__', singleton), \
                mock.patch.object(mount, 'read_mount', return_value=None):
            lun_startup.restore_mounts(self.context, 'compute1', singleton, native)
            yield singleton, native

    def mount_consumer_calls(self):
        from types import SimpleNamespace
        from nova.virt.libvirt.volume import mount
        instance = SimpleNamespace(uuid=uuids.other_instance, host='compute1')
        return ((mount.mount, ('nfs', 'other:/export', 'other-volume', '/other/mount', instance)),
                (mount.umount, ('other-volume', '/other/mount', instance)))

    def test_restored_public_mount_consumers_refuse_unselected_incoming_when_off(self):
        from nova.compute import ordinary_md_runtime
        self.scoped()
        self.flags(enable_lun_hotplug=False, device_mutation_enabled=False, group='compute')
        with mock.patch.object(ordinary_md_runtime, 'STATE', ordinary_md_runtime.State()), \
                self.restored_mount_manager() as (singleton, unused):
            self.assertEqual([3], [value['version'] for value in singleton.reservation_reader.values])
            with mock.patch.object(singleton.state, 'mount') as mounting, \
                    mock.patch.object(singleton.state, 'umount') as unmounting:
                for method, args in self.mount_consumer_calls():
                    self.assertRaises(exception.DeviceMutationConflict, method, *args)
                mounting.assert_not_called(); unmounting.assert_not_called()

    def test_restored_public_mount_consumers_refresh_actual_non_mount_selection(self):
        from nova.compute import ordinary_md_runtime
        row, grant = self.scoped()
        with mock.patch.object(ordinary_md_runtime, 'STATE', ordinary_md_runtime.State()), \
                self.restored_mount_manager() as (singleton, unused):
            for method, args in self.mount_consumer_calls():
                self.assertRaises(exception.DeviceMutationConflict, method, *args)
            self.select(row, grant, self.connection('nvmeof'))
            with mock.patch.object(singleton.state, 'mount') as mounting, \
                    mock.patch.object(singleton.state, 'umount') as unmounting:
                for method, args in self.mount_consumer_calls():
                    method(*args)
                mounting.assert_called_once(); unmounting.assert_called_once()
                self.assertEqual([], singleton.reservation_reader.values)

    def scoped_share_order(self, share_first):
        from nova.compute import device_mutation
        from nova.tests.unit.db.main.test_ordinary_nvme_swap import SwapDBTest
        peer = []
        def before_seal(row):
            plan, record = SwapDBTest.peer_share(self)
            peer.extend((plan, record))
            if share_first:
                peer[1] = objects.InstanceDeviceMutation.startup_prepare_shares(self.context,
                    record['id'], record['revision'], device_mutation.owner(record), [plan])
        if share_first:
            self.assertRaises(exception.DeviceMutationConflict, self.scoped, before_seal=before_seal)
            self.assertNotIn('compute_volume_attach', self.get()['phases'])
        else:
            row, unused = self.scoped(before_seal=before_seal)
            plan, record = peer
            self.assertRaises(exception.DeviceMutationConflict,
                objects.InstanceDeviceMutation.startup_prepare_shares, self.context,
                record['id'], record['revision'], device_mutation.owner(record), [plan])
            self.assertEqual(row, self.get())
        self.assertIsNone(self.bdm().connection_info)

    def test_scoped_attach_first_blocks_peer_share_preparation(self):
        self.scoped_share_order(False)

    def test_peer_share_first_blocks_scoped_attach_seal(self):
        self.scoped_share_order(True)

    def test_selected_non_mount_protocol_remains_known_after_parent_unknown(self):
        from nova.compute import share_reservations
        row, grant = self.scoped()
        row = self.select(row, grant, self.connection('nvmeof'))
        row = self.action(row, 'mark_unknown', grant=grant, reason_code='helper_uncertain')
        self.assertEqual(1, len(resources.pending(row)))
        reader = share_reservations.Reader(self.context, 'compute1')
        reader.refresh()
        self.assertEqual([], reader.values)
        reader.require_unreserved('/var/lib/nova/mnt')

    def test_actual_nvme_selection_releases_only_local_mount_potential(self):
        from nova.compute import ordinary_md_runtime
        def selected(call, driver, api):
            ordinary_md_runtime.STATE.require_mount_available('compute1')
            self.assertIs(call.scope, ordinary_md_runtime.STATE.pending[
                ('compute1', call.scope.grant['id'])]['invocation'])
        self.scoped_discovery(protocol='nvmeof', after_discovery=selected)

    def test_selected_nfs_retires_only_durable_md_potential_even_after_unknown(self):
        from nova.compute import share_reservations
        row, grant = self.scoped()
        row = self.select(row, grant, self.connection('nfs'))
        self.assertEqual([], resources.pending(row))
        reader = share_reservations.Reader(self.context, 'compute1')
        reader.refresh()
        self.assertEqual([row['id']], [value['operation_id'] for value in reader.values])
        self.assertRaises(exception.DeviceMutationConflict, reader.require_unreserved, '/other/mount')
        row = self.action(row, 'mark_unknown', grant=grant, reason_code='helper_uncertain')
        reader.refresh()
        self.assertEqual([], resources.pending(row))
        self.assertEqual(['UNKNOWN'], [value['state'] for value in reader.values])
        self.assertRaises(exception.DeviceMutationConflict, reader.require_unreserved, '/other/mount')

    def test_actual_nfs_selection_retires_md_but_retains_original_mount_owner(self):
        from nova.compute import ordinary_md_runtime
        held = []
        def selected(call, driver, api):
            state = ordinary_md_runtime.STATE
            self.assertEqual({}, state.pending)
            state.require_host_available('compute1')
            self.assertTrue(state.pending_instance('compute1', uuids.instance))
            self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1')
            self.assertIs(call.scope, state.scoped_mounts[('compute1', call.scope.grant['id'])]['invocation'])
            from types import SimpleNamespace
            from nova.compute import lun_startup
            self.flags(enable_lun_hotplug=False, device_mutation_enabled=False, group='compute')
            with mock.patch.object(lun_startup, 'Session') as admission:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, lun_startup.boundary,
                    SimpleNamespace(host='compute1'), self.context, call.instance, 'delete')
                admission.assert_not_called()
            held.append(state)
        self.scoped_discovery(protocol='nfs', after_discovery=selected)
        self.assertEqual(1, len(held))
        self.assertTrue(held[0].pending_instance('compute1', uuids.instance))
        self.assertRaises(exception.DeviceMutationConflict, held[0].require_mount_available, 'compute1')

    def test_actual_non_mount_selection_removes_separate_mount_registration(self):
        from nova.compute import ordinary_md_runtime
        def selected(call, driver, api):
            state = ordinary_md_runtime.STATE
            self.assertEqual({}, state.scoped_mounts)
            state.require_mount_available('compute1')
            self.assertTrue(state.pending_instance('compute1', uuids.instance))
        self.scoped_discovery(protocol='nvmeof', after_discovery=selected)

    def test_selected_nfs_mount_reader_exempts_only_current_original_continuation(self):
        from nova.compute import ordinary_md_runtime
        held = []
        def selected(call, driver, api):
            state = ordinary_md_runtime.STATE
            call.take_non_nvme_connection(driver, call.context, call.instance, call.bdm, api)
            with self.restored_mount_manager() as (singleton, unused):
                for foreign in (copy.copy(call), call.record):
                    self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                        'compute1', '/other/mount', call.record, incoming=foreign)
                stale = copy.deepcopy(call.record)
                stale['revision'] -= 1
                self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                    'compute1', '/other/mount', stale, incoming=call)
                with call.scope.worker():
                    self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                        'compute1', '/other/mount', call.record, incoming=call)
                with mock.patch.object(ordinary_md_runtime.THREAD, 'get_ident', return_value=call.scope._owner_thread + 1):
                    self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                        'compute1', '/other/mount', call.record, incoming=call)
                singleton.refresh_reservations('compute1', '/other/mount', call.record, incoming=call)
                self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                    'compute1', '/other/mount')
                self.assertIs(call.scope, state.scoped_mounts[('compute1', call.scope.grant['id'])]['invocation'])
            held.append(state)
        self.scoped_discovery(protocol='nfs', after_discovery=selected)
        self.assertRaises(exception.DeviceMutationConflict, held[0].require_mount_available,
            'compute1', incoming=self.scoped_call)

    def test_nfs_selection_lost_md_ack_keeps_both_original_exclusions(self):
        from nova.compute import ordinary_md_runtime
        reached = []
        def lost(state, call):
            self.assertEqual('nfs', call.connection['driver_volume_type'])
            key = ('compute1', call.scope.grant['id'])
            self.assertIs(state.pending[key], state.scoped_mounts[key])
            reached.append('original-entry')
            raise TimeoutError('MD selection acknowledgment lost')
        with mock.patch.object(ordinary_md_runtime.State, 'acknowledge_scoped_selection', new=lost):
            self.scoped_discovery(protocol='nfs', failure='md-ack-loss')
        self.assertEqual(['original-entry'], reached)

    def test_nfs_mount_exemption_refuses_actual_bdm_drift_before_native_effect(self):
        from nova.db.main import models
        def selected(call, driver, api):
            call.take_non_nvme_connection(driver, call.context, call.instance, call.bdm, api)
            with self.restored_mount_manager() as (singleton, unused):
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(
                        dict(attachment_id=uuids.changed_attachment))
                with mock.patch.object(call.scope, 'native_call') as effect:
                    self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                        'compute1', '/other/mount', call.record, incoming=call)
                    effect.assert_not_called()
                self.assertTrue(call.scope.uncertain)
                self.scoped_staged_expected = storage_contract.bdm_binding(self.bdm())
                call._failed()
        self.scoped_discovery(protocol='nfs', after_discovery=selected, failure='current-bdm-drift')

    def scoped_nfs_connection(self, failure=None, needed=False, defaults=False):
        import os
        import fixtures
        from nova.compute import ordinary_md_runtime
        from nova.privsep import ordinary_nfs_graph
        from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsPinnedABI
        from nova.virt.libvirt.volume import mount, nfs
        observed = []
        self.nfs_effects = []
        def selected(call, driver, api):
            call.take_non_nvme_connection(driver, call.context, call.instance, call.bdm, api)
            self.flags(nfs_mount_point_base=self.useFixture(fixtures.TempDir()).path,
                       nfs_mount_options=None, group='libvirt')
            helper = nfs.LibvirtNFSVolumeDriver(None)
            path = helper._get_device_path(call.connection)
            os.mkdir(os.path.dirname(path))
            with open(path, 'wb') as stream:
                stream.truncate(1024 ** 2)
            abi = self.useFixture(NfsPinnedABI())
            mounted = abi.mount(os.path.dirname(path), call.connection['data']['export'])
            created = [not needed]
            def observe(source, image_format, expected):
                self.assertEqual((path, 'raw', mounted), (source, image_format, expected))
                self.assertEqual(2, call.scope._workers)
                value = ordinary_nfs_graph._observe_swap(source, image_format, expected)
                observed.append(copy.deepcopy(value))
                if failure == 'observe-loss':
                    raise TimeoutError('NFS observation reply lost')
                if failure == 'policy-drift' and len(observed) > 1:
                    value['policy']['super_options'] += ',soft'
                if failure == 'point-replaced' and len(observed) == 1:
                    state = mount.get_manager().state
                    state.mountpoints[os.path.dirname(path)] = state._MountPoint()
                return value
            if needed:
                self.scoped_nfs_creation(call, helper, mounted, created, observe, failure, defaults=defaults)
            with self.restored_mount_manager() as (singleton, unused), \
                    mock.patch.object(mount, 'read_mount', new=lambda path: mounted if created[0] else None), \
                    mock.patch.object(ordinary_nfs_graph, 'observe_swap', side_effect=observe), \
                    mock.patch.object(driver, '_attach_encryptor', side_effect=AssertionError('unowned encryptor')), \
                    mock.patch('nova.privsep.fs.mount', side_effect=AssertionError('generic mount')), \
                    mock.patch('nova.privsep.fs.umount', side_effect=AssertionError('generic umount')):
                try:
                    driver._connect_volume(call.context, call.connection, call.instance, encryption={})
                except exception.OrdinaryNVMeConsumerIncomplete:
                    effects_before, reads_before = list(self.nfs_effects), len(observed)
                    self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                        driver._connect_volume, call.context, call.connection, call.instance, encryption={})
                    self.assertEqual((effects_before, reads_before), (self.nfs_effects, len(observed)))
                    raise
                self.assertEqual(path, call.connection['data']['device_path'])
                self.assertTrue(call._connect_complete)
                self.assertEqual({}, ordinary_md_runtime.STATE.pending)
                self.assertTrue(ordinary_md_runtime.STATE.scoped_mounts)
                self.assertEqual({}, singleton.state.mountpoints[os.path.dirname(path)].references)
                self.assertIsNone(self.bdm().connection_info)
                if failure == 'repeat':
                    driver._connect_volume(call.context, call.connection, call.instance, encryption={})
        self.scoped_discovery(protocol='nfs', after_discovery=selected,
                              failure='nfs-' + failure if failure else None)
        if not needed or failure is None:
            self.assertTrue(observed)
        return observed

    def scoped_nfs_creation(self, call, backend, mounted, created, observe, failure, defaults=False):
        import os
        from nova.compute import ceph_directory_contract as directories
        from nova.compute import ordinary_md_runtime
        from nova.privsep import ordinary_nfs_create as creation
        from nova.privsep import ordinary_nfs_graph
        options = 'rw,hard,vers=4.2,proto=tcp,sec=sys,port=2049,clientaddr=192.0.2.60,timeo=600,retrans=2'
        self.flags(nfs_mount_options=(None if defaults is True else defaults) if defaults is not False else options, group='libvirt')
        mounted['fstype'] = 'nfs4'
        policy = 'rw,vers=4.2,hard,proto=tcp,timeo=600,retrans=2,sec=sys,clientaddr=192.0.2.60,addr=192.0.2.20'
        original_kernel = ordinary_nfs_graph._kernel_text
        def kernel(path):
            value = original_kernel(path)
            return value.rsplit(' ', 1)[0] + ' ' + policy if path == '/proc/self/mountinfo' else value
        self.stub_out('nova.privsep.ordinary_nfs_graph._kernel_text', kernel)
        ctx = dict(version=1, directory=dict(boot_id=uuids.boot, namespace=dict(dev=7, ino=8),
            credentials=dict(uid=[0]*4, gid=[0]*4, groups=[0], umask=0o022,
                             cap_effective='0000000000200000', no_new_privs=0)),
            network_namespace=dict(dev=9, ino=10))
        caller = dict(boot_id=uuids.boot, namespace=dict(dev=7, ino=8), network_namespace=dict(dev=9, ino=10))
        def identity(ino):
            return dict(device=[0, 3], ino=ino, mode=0o40755, uid=0, gid=0, mount_unique_id=2**32+3)
        nodes = [dict(path=path, identity=identity(i+1))
                 for i, path in enumerate(directories.paths(mounted['mountpoint']))]
        recipe = dict(version=1, base=backend._get_mount_point_base(), path=mounted['mountpoint'],
            export=mounted['export'], context=ctx['directory'], existing=nodes[:-2],
            missing=[node['path'] for node in nodes[-2:]])
        parent = dict(version=1, boot_id=uuids.boot, namespace=dict(dev=7, ino=8), mount_unique_id=2**32+3,
            mount=dict(version=1, id=1, parent=2, device=[0, 3], root='/', mountpoint='/',
                       mount_options=['rw'], propagation=[], fstype='ext4'))
        ci = call.connection
        plan = dict(version=1, context=ctx, parent=parent, recipe=recipe,
            policy=creation.policy(mounted['export'], backend._mount_options(ci)), filename=ci['data']['name'], format='raw')
        creation.validate_plan(plan)
        confirmed = []
        def inspect(base, export, argv, filename, fmt, expected):
            self.assertEqual(2, call.scope._workers)
            self.assertEqual((recipe['base'], mounted['export'], backend._mount_options(ci), ci['data']['name'], 'raw', ctx),
                             (base, export, argv, filename, fmt, expected))
            self.assertEqual([], self.nfs_effects)
            value = copy.deepcopy(plan)
            if failure == 'plan-mismatch':
                value['filename'] = 'another-file'
            return value
        def mkdir(selected, index, previous):
            self.assertEqual(2, call.scope._workers)
            self.assertEqual((plan, confirmed), (selected, previous))
            directories.creation(recipe, index, previous)
            self.nfs_effects.append('mkdir')
            if failure == 'mkdir-loss':
                raise TimeoutError('owned mkdir result lost')
            value = dict(recipe_sha256=common.digest(recipe), index=index, context=ctx['directory'],
                         node=dict(path=recipe['missing'][index], identity=identity(index+50)))
            confirmed.append(copy.deepcopy(value))
            if failure == 'namespace-drift':
                caller['network_namespace']['ino'] += 1
            if failure == 'configuration-drift':
                self.flags(nfs_mount_options=options.replace('timeo=600', 'timeo=700'), group='libvirt')
            return value
        def create(selected, previous):
            self.assertEqual(2, call.scope._workers)
            self.assertEqual((plan, confirmed), (selected, previous))
            directories.ready(recipe, previous)
            self.assertFalse(created[0])
            self.assertTrue(ordinary_md_runtime.STATE.scoped_mounts)
            self.assertEqual({}, ordinary_md_runtime.STATE.pending)
            created[0] = True
            self.nfs_effects.append('mount')
            if failure == 'mount-loss':
                raise TimeoutError('owned mount result lost')
            observed = observe(os.path.join(mounted['mountpoint'], ci['data']['name']), 'raw', mounted)
            selected_file = observed['graph']['directory']['file']
            value = dict(version=plan['policy']['version'], context=ctx, parent=parent, observed=observed,
                directory=dict(identity(selected_file['ino']),
                    device=[os.major(selected_file['dev']), os.minor(selected_file['dev'])], mount_unique_id=2**32+77))
            if defaults is not False:
                value['selection'] = dict(minor='4.2', clientaddr='192.0.2.60')
            creation.validate_result(plan, value)
            if failure == 'result-mismatch':
                value['directory']['ino'] += 1
            return copy.deepcopy(value)
        self.stub_out('nova.privsep.ordinary_nfs_create.caller_namespace', lambda: copy.deepcopy(caller))
        self.stub_out('nova.privsep.ordinary_nfs_create.capture_context', lambda: copy.deepcopy(ctx))
        self.stub_out('nova.privsep.ordinary_nfs_create.inspect_create', inspect)
        self.stub_out('nova.privsep.ordinary_nfs_create.mkdir_owned', mkdir)
        self.stub_out('nova.privsep.ordinary_nfs_create.mount_owned', create)

    def test_scoped_nfs_connect_uses_actual_existing_file_graph_under_original_owner(self):
        self.assertGreaterEqual(len(self.scoped_nfs_connection()), 2)

    def test_scoped_nfs_default_creation_uses_original_owner(self):
        self.assertGreaterEqual(len(self.scoped_nfs_connection(needed=True, defaults=True)), 2)
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_empty_option_creation_uses_original_owner(self):
        self.assertGreaterEqual(len(self.scoped_nfs_connection(needed=True, defaults='')), 2)
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_defaults_keyword_creation_uses_original_owner(self):
        self.assertGreaterEqual(len(self.scoped_nfs_connection(needed=True, defaults='defaults')), 2)
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_default_mount_loss_retains_owner_without_retry(self):
        self.scoped_nfs_connection(needed=True, defaults=True, failure='mount-loss')
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_default_mkdir_loss_never_mounts(self):
        self.scoped_nfs_connection(needed=True, defaults=True, failure='mkdir-loss')
        self.assertEqual(['mkdir'], self.nfs_effects)

    def test_scoped_nfs_default_result_mismatch_retains_owner(self):
        self.scoped_nfs_connection(needed=True, defaults=True, failure='result-mismatch')
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_observation_loss_retains_owner_without_replay(self):
        self.assertEqual(1, len(self.scoped_nfs_connection(failure='observe-loss')))

    def test_scoped_nfs_literal_policy_drift_retains_owner(self):
        self.assertEqual(2, len(self.scoped_nfs_connection(failure='policy-drift')))

    def test_scoped_nfs_connect_is_once_only_under_original_owner(self):
        self.scoped_nfs_connection(failure='repeat')

    def test_scoped_nfs_creates_needed_directories_and_mount_under_original_owner(self):
        self.assertGreaterEqual(len(self.scoped_nfs_connection(needed=True)), 2)
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_replaced_registry_point_cannot_complete_connection(self):
        self.scoped_nfs_connection(failure='point-replaced')

    def test_scoped_nfs_needed_mkdir_loss_retains_owner_without_mount_or_retry(self):
        self.scoped_nfs_connection(needed=True, failure='mkdir-loss')
        self.assertEqual(['mkdir'], self.nfs_effects)

    def test_scoped_nfs_needed_mount_loss_retains_owner_without_cleanup_or_retry(self):
        self.scoped_nfs_connection(needed=True, failure='mount-loss')
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_needed_plan_must_match_original_discovery(self):
        self.scoped_nfs_connection(needed=True, failure='plan-mismatch')
        self.assertEqual([], self.nfs_effects)

    def test_scoped_nfs_needed_namespace_drift_stops_next_effect(self):
        self.scoped_nfs_connection(needed=True, failure='namespace-drift')
        self.assertEqual(['mkdir'], self.nfs_effects)

    def test_scoped_nfs_needed_configuration_drift_stops_next_effect(self):
        self.scoped_nfs_connection(needed=True, failure='configuration-drift')
        self.assertEqual(['mkdir'], self.nfs_effects)

    def test_scoped_nfs_needed_mount_result_must_match_observed_directory(self):
        self.scoped_nfs_connection(needed=True, failure='result-mismatch')
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_lost_selection_reply_retains_local_mount_potential(self):
        self.scoped_discovery(failure='selection-loss', mount_checks=True)
        self.assertTrue(self.live_scope.uncertain)

    def test_unselected_unknown_blocks_fixed_mount_reader_when_feature_off(self):
        from nova.compute import share_reservations
        row, grant = self.scoped()
        row = self.action(row, 'mark_unknown', grant=grant, reason_code='helper_uncertain')
        self.flags(enable_lun_hotplug=False, device_mutation_enabled=False, group='compute')
        reader = share_reservations.Reader(self.context, 'compute1')
        reader.refresh()
        self.assertEqual(['UNKNOWN'], [value['state'] for value in reader.values])
        self.assertRaises(exception.DeviceMutationConflict, reader.require_unreserved, '/var/lib/nova/mnt')

    def test_mount_selection_ack_requires_original_owner_and_settled_workers_once(self):
        from nova.compute import ordinary_md_runtime
        original_ack = ordinary_md_runtime.State.acknowledge_scoped_mount_selection
        reached = []
        def acknowledge(state, call):
            scope = call.scope
            self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1')
            for foreign in (copy.copy(call), call.record):
                self.assertRaises(exception.DeviceMutationConflict, original_ack, state, foreign)
            with scope.worker():
                self.assertRaises(exception.DeviceMutationConflict, original_ack, state, call)
            with mock.patch.object(ordinary_md_runtime.THREAD, 'get_ident', return_value=scope._owner_thread + 1):
                self.assertRaises(exception.DeviceMutationConflict, original_ack, state, call)
            self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1')
            original_ack(state, call)
            self.assertRaises(exception.DeviceMutationConflict, original_ack, state, call)
            state.require_mount_available('compute1')
            self.assertIs(scope, state.pending[('compute1', scope.grant['id'])]['invocation'])
            reached.append('original-only')
        with mock.patch.object(ordinary_md_runtime.State, 'acknowledge_scoped_mount_selection', new=acknowledge):
            self.scoped_discovery(protocol='nvmeof')
        self.assertEqual(['original-only'], reached)

    def test_lost_local_mount_ack_retains_potential_after_selection_commit(self):
        from nova.compute import ordinary_md_runtime
        def lost(state, call):
            self.assertTrue(call._selection_started)
            self.assertEqual(call.record, call._selection_saved)
            raise TimeoutError('mount selection acknowledgment lost')
        with mock.patch.object(ordinary_md_runtime.State, 'acknowledge_scoped_mount_selection', new=lost):
            self.scoped_discovery(protocol='nvmeof', failure='mount-ack-loss', mount_checks=True)

    def test_incoming_mount_projection_refuses_malformed_versions_grants_and_scope(self):
        from nova.compute import share_reservations
        row, unused = self.scoped()
        value = share_reservations.pending(row)[0]
        for changes in (dict(version=3.0), dict(kind='volume_detach'), dict(potential_host_mount=False),
                        dict(state='NOT_SENT'), dict(grant=None), dict(owner_generation=True),
                        dict(plan_sha256='bad'), dict(phase='other'), dict(path='/invented')):
            with self.subTest(changes=changes):
                self.assertRaises(exception.DeviceMutationConflict, share_reservations.validate,
                                  dict(value, **changes))

    def test_managed_lun_fixed_scoped_seal_and_selection_keep_topology(self):
        from nova.db.main import lun_hotplug
        topology, unused, baseline = managed_fixture(self.context)
        with mock.patch.dict(original.BASELINE, baseline, clear=True):
            row, grant = self.scoped()
        self.assertEqual(7, row['phases']['compute_volume_attach']['intent']['topology_revision'])
        saved = self.select(row, grant, self.connection('iscsi'))
        self.assertEqual(grant, saved['phases']['compute_volume_attach']['grant'])
        self.assertEqual([], resources.pending(saved))
        current = lun_hotplug.get_topology(self.context, uuids.instance)
        self.assertEqual(7, current['revision'])
        for key in ('machine', 'controllers', 'allocations', 'preserved_devices'):
            self.assertEqual(topology[key], current[key])

    def managed_topology_drift(self, change, selecting=False):
        from oslo_serialization import jsonutils
        from nova.db.main import models
        if change == 'appeared':
            row, grant = self.scoped()
            managed_fixture(self.context)
        else:
            unused, unused, baseline = managed_fixture(self.context)
            with mock.patch.dict(original.BASELINE, baseline, clear=True):
                row, grant = self.scoped()
            with db.get_context_manager(self.context).writer.using(self.context):
                topology = self.context.session.query(models.InstanceLunTopology).filter_by(
                    instance_uuid=uuids.instance).one()
                if change == 'revision': topology.revision += 1
                elif change == 'removed': self.context.session.delete(topology)
                elif change == 'allocation':
                    values = jsonutils.loads(topology.allocations)
                    values[uuids.managed_volume]['unit'] += 1
                    topology.allocations = jsonutils.dumps(values)
                else: self.fail('unknown topology mutation')
        function = self.select if selecting else self.current
        self.assertRaises(exception.DeviceMutationConflict, function, row, grant)
        self.assertEqual(row, self.get())
        self.assertIsNone(self.bdm().connection_info)
        self.assertEqual(1, len(resources.pending(row)))

    def test_managed_scoped_current_refuses_changed_topology_revision(self):
        self.managed_topology_drift('revision')

    def test_managed_scoped_current_refuses_allocation_change_at_same_revision(self):
        self.managed_topology_drift('allocation')

    def test_managed_scoped_selection_refuses_allocation_change_at_same_revision(self):
        self.managed_topology_drift('allocation', selecting=True)

    def test_managed_scoped_current_refuses_removed_topology(self):
        self.managed_topology_drift('removed')

    def test_unmanaged_scoped_current_refuses_appearing_topology(self):
        self.managed_topology_drift('appeared')

    def connection(self, protocol='nvmeof'):
        if protocol == 'nfs':
            return dict(driver_volume_type='nfs', serial=uuids.volume,
                data=dict(export='192.0.2.20:/volumes', name='volume-' + uuids.volume, format='raw'))
        return dict(driver_volume_type=protocol, serial=uuids.volume,
                    data=dict(volume_id=uuids.volume, secret='private-canary'))

    def select(self, row, grant, connection=None):
        return objects.InstanceDeviceMutation.ordinary_scoped_attach_selected(
            self.context, row['id'], 'compute1', self.cell.uuid, row['revision'],
            self.owner(row), grant, storage_contract.bdm_binding(self.bdm()),
            self.connection() if connection is None else connection)

    def test_actual_non_nvme_selection_remains_known_after_later_unknown(self):
        row, grant = self.scoped()
        saved = self.select(row, grant, self.connection('iscsi'))
        self.assertEqual(grant, saved['phases']['compute_volume_attach']['grant'])
        self.assertEqual(row['revision'] + 1, saved['revision'])
        self.assertEqual([], resources.pending(saved))
        self.assertNotIn('private-canary', common.canonical({key: saved[key] for key in ('request', 'phases', 'phase_results', 'action_receipts')}))
        unknown = self.action(saved, 'mark_unknown', grant=grant, reason_code='helper_uncertain')
        self.assertEqual(saved['revision'] + 1, unknown['revision'])
        self.assertEqual('UNKNOWN', unknown['phases']['compute_volume_attach']['state'])
        self.assertEqual([], resources.pending(unknown))
        self.assertRaises(exception.DeviceMutationConflict, self.select, unknown, grant, self.connection('iscsi'))

    def test_actual_nvme_selection_stays_pending_with_same_grant(self):
        row, grant = self.scoped()
        saved = self.select(row, grant)
        self.assertEqual(1, len(resources.pending(saved)))
        unknown = self.action(saved, 'mark_unknown', grant=grant, reason_code='helper_uncertain')
        self.assertEqual(1, len(resources.pending(unknown)))
        self.assertIsNone(self.bdm().connection_info)

    def test_checkpoint_rejects_protocol_volume_and_ci_substitution(self):
        row, grant = self.scoped()
        for ci in (self.connection('unknown'), dict(self.connection(), data={'volume_id': uuids.other}),
                   dict(self.connection(), data=None)):
            self.assertRaises((exception.DeviceMutationConflict, exception.DeviceMutationUnsupported),
                self.select, row, grant, ci)
            self.assertEqual(row, self.get())
        saved = self.select(row, grant)
        self.assertEqual(saved, self.select(saved, grant))
        changed = self.connection(); changed['data']['secret'] = 'other-private-canary'
        self.assertRaises(exception.DeviceMutationConflict, self.select, saved, grant, changed)
        self.assertRaises(exception.DeviceMutationConflict, self.select, saved, grant, self.connection('iscsi'))
        self.assertEqual(saved, self.get())

    def test_selected_hash_allows_only_closed_native_enrichment(self):
        from nova.compute import ordinary_scoped_attach as contract
        unused, row = self.marked()
        for protocol in ('nvmeof', 'iscsi', 'fibre_channel'):
            ci = self.connection(protocol)
            selected = contract.selected_output(row, ci)
            realized = copy.deepcopy(ci); realized['data']['device_path'] = '/dev/own-path'
            enriched = contract.selected_output(row, realized)
            self.assertEqual(selected['stable_ci_hash'], enriched['stable_ci_hash'])
            self.assertNotEqual(selected['connection_info_hash'], enriched['connection_info_hash'])
            realized['data']['multipath_id'] = 'own-multipath'
            current = contract.selected_output(row, realized)
            if protocol == 'fibre_channel':
                self.assertEqual(selected['stable_ci_hash'], current['stable_ci_hash'])
            else:
                self.assertNotEqual(selected['stable_ci_hash'], current['stable_ci_hash'])
            realized['encrypted'] = True
            self.assertNotEqual(selected['stable_ci_hash'], contract.selected_output(row, realized)['stable_ci_hash'])

    def current(self, row, grant, expected=None):
        return objects.InstanceDeviceMutation.ordinary_scoped_attach_current(
            self.context, row['id'], 'compute1', self.cell.uuid, row['revision'],
            self.owner(row), grant, storage_contract.bdm_binding(self.bdm()) if expected is None else expected)

    def test_current_does_not_advance_original_instance_counter(self):
        row, grant = self.scoped()
        generation = db.instance_get_by_uuid(self.context, uuids.instance).device_admission_generation
        self.assertEqual(row, self.current(row, grant)['record'])
        self.assertEqual(generation, db.instance_get_by_uuid(self.context, uuids.instance).device_admission_generation)
        saved = self.select(row, grant)
        generation = db.instance_get_by_uuid(self.context, uuids.instance).device_admission_generation
        self.assertEqual(saved, self.current(saved, grant)['record'])
        self.assertEqual(generation, db.instance_get_by_uuid(self.context, uuids.instance).device_admission_generation)
        db.instance_update(self.context, uuids.instance, {'task_state': 'deleting'})
        db.instance_update(self.context, uuids.instance, {'task_state': None})
        invalid = self.get()
        self.assertEqual('needs_reconciliation', invalid['status'])
        self.assertRaises(exception.DeviceMutationConflict, self.current, invalid, grant)

    def test_actual_metadata_noop_keeps_connector_prefix(self):
        row, grant = self.scoped()
        saved = self.select(row, grant)
        result = self.action(saved, 'write_volume_device_metadata', grant=grant,
            before='null', after='null')
        self.assertEqual(saved, result)
        self.assertEqual({'connector_selected'}, set(result['phases']['compute_volume_attach']['local_receipts']))
        self.assertEqual(grant, result['phases']['compute_volume_attach']['grant'])

    def metadata_selection(self):
        with mock.patch.dict(original.REQUEST, tag='data'):
            row, grant = self.scoped()
        selected = self.select(row, grant)
        metadata = objects.InstanceDeviceMetadata(devices=[
            objects.DiskMetadata(serial=uuids.volume, tags=['data'],
                bus=objects.PCIDeviceBus(address='0000:00:07.0'))])
        after = common.canonical(metadata.obj_to_primitive())
        return selected, grant, after

    def read_metadata(self):
        return objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['device_metadata']).device_metadata

    def test_metadata_addition_and_replay_preserve_selection_receipt(self):
        selected, grant, after = self.metadata_selection()
        saved = self.action(selected, 'write_volume_device_metadata', grant=grant,
                            before='null', after=after)
        receipts = saved['phases']['compute_volume_attach']['local_receipts']
        self.assertEqual({'connector_selected', 'device_metadata_updated'}, set(receipts))
        self.assertEqual(selected['phases']['compute_volume_attach']['local_receipts']['connector_selected'],
                         receipts['connector_selected'])
        self.assertEqual(selected['revision'] + 1, saved['revision'])
        self.assertEqual(saved, self.action(saved, 'write_volume_device_metadata', grant=grant,
                                           before='null', after=after))
        self.assertEqual(['data'], self.read_metadata().devices[0].tags)
        self.assertEqual(saved, self.get())
        self.assertEqual(saved, self.current(saved, grant)['record'])

    def test_metadata_rollback_preserves_selection_and_original_metadata(self):
        selected, grant, after = self.metadata_selection()
        reached = []
        cas = self.repo._cas
        def abort(*args, **kwargs):
            result = cas(*args, **kwargs)
            self.assertIn('device_metadata_updated', result['phases']['compute_volume_attach']['local_receipts'])
            reached.append('metadata-and-receipt-written')
            raise RuntimeError('injected transaction abort')
        with mock.patch.object(self.repo, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self.action, selected, 'write_volume_device_metadata',
                              grant=grant, before='null', after=after)
        self.assertEqual(['metadata-and-receipt-written'], reached)
        self.assertIsNone(self.read_metadata())
        self.assertEqual(selected, self.get())
        self.assertEqual(selected, self.current(selected, grant)['record'])

    def test_metadata_committed_wire_loss_keeps_selection_prefix(self):
        import oslo_messaging as messaging
        from oslo_serialization import jsonutils
        from nova.compute import device_mutation_repository as repository
        selected, grant, after = self.metadata_selection()
        wire = self.wire(); reached = []
        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'write_volume_device_metadata':
                reached.append('metadata-committed'); wire.after = None
                raise messaging.MessagingTimeout('metadata reply lost')
        wire.after = lose
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            self.assertRaises(messaging.MessagingTimeout, repository.write_volume_device_metadata,
                self.context, selected['id'], expected_revision=selected['revision'],
                owner=self.owner(selected), grant=grant, before='null', after=after)
        self.assertEqual(['metadata-committed'], reached)
        saved = self.get()
        receipts = saved['phases']['compute_volume_attach']['local_receipts']
        self.assertEqual({'connector_selected', 'device_metadata_updated'}, set(receipts))
        self.assertEqual(selected['phases']['compute_volume_attach']['local_receipts']['connector_selected'],
                         receipts['connector_selected'])
        self.assertEqual(selected['revision'] + 1, saved['revision'])
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            self.assertEqual(uuids.volume, self.read_metadata().devices[0].serial)

    def test_selected_reply_route_drift_refuses_after_actual_commit(self):
        from nova.db.main import ordinary_scoped_attach
        row, grant = self.scoped()
        returned = ordinary_scoped_attach._returned
        reached = []
        def move(context, initial, host, cell, route, reply):
            mapping = objects.InstanceMapping.get_by_instance_uuid(context, uuids.instance)
            mapping.project_id = 'moved-project'
            mapping.save()
            reached.append('selected-committed-route-moved')
            return returned(context, initial, host, cell, route, reply)
        with mock.patch.object(ordinary_scoped_attach, '_returned', side_effect=move):
            self.assertRaises(exception.DeviceMutationConflict, self.select, row, grant)
        self.assertEqual(['selected-committed-route-moved'], reached)
        saved = self.get()
        self.assertEqual(row['revision'] + 1, saved['revision'])
        self.assertEqual({'connector_selected'}, set(saved['phases']['compute_volume_attach']['local_receipts']))
        self.assertEqual(1, len(resources.pending(saved)))
        self.assertRaises(exception.DeviceMutationConflict, self.current, saved, grant)

    def test_seal_reply_route_drift_keeps_durable_undispatched_potential(self):
        from nova.db.main import ordinary_scoped_attach
        returned = ordinary_scoped_attach._returned
        reached = []
        def move(context, initial, host, cell, route, reply):
            mapping = objects.InstanceMapping.get_by_instance_uuid(context, uuids.instance)
            mapping.project_id = 'moved-project'
            mapping.save()
            reached.append('seal-committed-route-moved')
            return returned(context, initial, host, cell, route, reply)
        with mock.patch.object(ordinary_scoped_attach, '_returned', side_effect=move):
            self.assertRaises(exception.DeviceMutationConflict, self.scoped)
        self.assertEqual(['seal-committed-route-moved'], reached)
        saved = self.get()
        phase = saved['phases']['compute_volume_attach']
        self.assertEqual('NOT_SENT', phase['state'])
        self.assertIsNone(phase['grant'])
        pending = resources.pending(saved)
        self.assertEqual(1, len(pending))
        self.assertEqual([], pending[0]['grants'])

    def test_stale_current_and_selected_never_advance_committed_selection(self):
        row, grant = self.scoped()
        selected = self.select(row, grant)
        for stale in (row, dict(selected, revision=selected['revision'] + 1)):
            self.assertRaises(exception.DeviceMutationConflict, self.current, stale, grant)
            self.assertRaises(exception.DeviceMutationConflict, self.select, stale, grant)
            self.assertEqual(selected, self.get())
        self.assertEqual(selected, self.current(selected, grant)['record'])

    def test_fixed_writer_orders_service_instance_journal_then_bdm(self):
        from sqlalchemy import event
        from nova.db.main import ordinary_scoped_attach
        engine = db.get_engine(context=self.context)
        def observed(function, *args, **kwargs):
            statements = []
            def capture(conn, cursor, statement, parameters, context_, executemany):
                statements.append(statement.lower())
            event.listen(engine, 'before_cursor_execute', capture)
            try:
                result = function(*args, **kwargs)
            finally:
                event.remove(engine, 'before_cursor_execute', capture)
            barrier = next(i for i, text in enumerate(statements) if text.startswith('update services'))
            instance = next(i for i, text in enumerate(statements) if i > barrier and 'from instances' in text)
            # _cas refreshes the already locked own row after its UPDATE.
            # That refresh acquires no new peer lock. Check all acquisition
            # reads before the CAS, then constrain the later refresh shape.
            update = next((i for i, text in enumerate(statements) if i > barrier and
                           text.startswith('update instance_device_mutations')), len(statements))
            journals = [i for i, text in enumerate(statements) if barrier < i < update and
                        'from instance_device_mutations' in text]
            for text in statements[update + 1:]:
                if 'from instance_device_mutations' in text:
                    self.assertEqual('instance_device_mutations.id = ?', text.split('where ')[1].strip())
            bdm = next(i for i, text in enumerate(statements) if i > barrier and 'from block_device_mapping' in text)
            self.assertLess(barrier, instance)
            self.assertLess(instance, min(journals))
            self.assertLess(max(journals), bdm)
            return result
        seal = ordinary_scoped_attach._seal
        with mock.patch.object(ordinary_scoped_attach, '_seal', side_effect=lambda *a, **k: observed(seal, *a, **k)):
            row, grant = self.scoped()
        observed(self.current, row, grant)
        observed(self.select, row, grant)

    def test_scoped_first_blocks_actual_first_lun_admission(self):
        row, grant = self.scoped()
        from nova.db.main import models
        # The original shared fixture selects a stopped guest. Make ACTIVE a
        # valid first-LUN precondition without invalidating this test's journal.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(
                dict(vm_state='active'))
        self.assertRaises(exception.LunHotplugConflict, original.DeviceMutationV2Test.lun, self)
        self.assertEqual(row, self.get())
        self.assertEqual(1, len(resources.pending(row)))

    def test_first_lun_first_blocks_scoped_original_admission(self):
        result = original.DeviceMutationV2Test.lun(self)
        self.assertFalse(result[1])
        self.assertRaises(exception.DeviceMutationConflict, self.scoped)
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(self.context, uuids.instance))

    def secret_peer(self, volume_id=uuids.volume):
        from nova.compute import ordinary_nvme_legacy
        db.instance_create(self.context, dict(uuid=uuids.secret_peer, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state='spawning'))
        ci = dict(driver_volume_type='nvmeof', serial=volume_id,
                  data=dict(target_nqn='nqn.test:peer', vol_uuid=uuids.peer_namespace))
        request = ordinary_nvme_legacy.request('connect', uuids.secret_peer, 'project', self.cell.uuid, ci, {})
        return objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, uuids.peer_operation,
            'compute1', self.cell.uuid, uuids.peer_executor, request)

    def test_secret_peer_first_blocks_scoped_seal_before_discovery(self):
        reached = []
        def publish_peer(row):
            peer = self.secret_peer()
            reached.append(peer['id'])
        self.assertRaises(exception.DeviceMutationConflict, self.scoped, before_seal=publish_peer)
        self.assertEqual([uuids.peer_operation], reached)
        self.assertNotIn('compute_volume_attach', self.get()['phases'])
        self.assertIsNone(self.bdm().connection_info)

    def test_scoped_first_blocks_secret_peer_before_native_effects(self):
        row, grant = self.scoped()
        self.assertRaises(exception.DeviceMutationConflict, self.secret_peer)
        self.assertEqual(row, self.get())
        self.assertEqual(1, len(resources.pending(row)))

    def test_selected_receipt_without_marker_cannot_downgrade_to_old_record(self):
        row, grant = self.scoped()
        selected = self.select(row, grant)
        damaged = copy.deepcopy(selected)
        del damaged['phases']['compute_volume_attach']['intent']['arguments']['ordinary_incoming']
        self.assertRaises(exception.DeviceMutationConflict, resources.pending, damaged)
        self.assertEqual(1, len(resources.pending(selected)))

    def test_malformed_marker_and_selection_never_prove_absence(self):
        row, grant = self.scoped()
        selected = self.select(row, grant)
        for mutation in ('bool-version', 'future-version', 'bad-binding', 'extra-field', 'protocol', 'receipt-grant'):
            damaged = copy.deepcopy(selected)
            phase = damaged['phases']['compute_volume_attach']
            marker = phase['intent']['arguments']['ordinary_incoming']
            if mutation == 'bool-version': marker['version'] = True
            elif mutation == 'future-version': marker['version'] = 2
            elif mutation == 'bad-binding': marker['binding_sha256'] = 'bad'
            elif mutation == 'extra-field': marker['caller_authority'] = True
            elif mutation == 'protocol': phase['local_receipts']['connector_selected']['output']['protocol'] = 'iscsi'
            else: phase['local_receipts']['connector_selected']['grant']['id'] = uuids.foreign_grant
            self.assertRaises(exception.DeviceMutationConflict, resources.pending, damaged)
        self.assertEqual(selected, self.get())

    def test_fresh_reader_restores_unknown_nvme_potential_and_outage_never_proves_absence(self):
        from nova.compute import ordinary_md_runtime as runtime
        row, grant = self.scoped()
        selected = self.select(row, grant)
        unknown = self.action(selected, 'mark_unknown', grant=grant, reason_code='helper_uncertain')
        reader = runtime.Reader(self.context, 'compute1')
        with mock.patch.object(runtime, 'STATE', runtime.State()):
            reader.refresh()
            self.assertEqual([unknown['id']], [value['operation_id'] for value in reader.values])
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, runtime.failed_authority,
                              self.context, 'compute1', uuids.instance)
            def unavailable(*args):
                raise TimeoutError('conductor unavailable')
            with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_md_reservations', side_effect=unavailable):
                self.assertRaises(TimeoutError, reader.refresh)
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, runtime.failed_authority,
                                  self.context, 'compute1', uuids.instance)
            self.assertEqual([unknown['id']], [value['operation_id'] for value in reader.values])

    def test_new_marker_cannot_write_unrelated_connected_ci(self):
        row, grant = self.scoped()
        saved = self.select(row, grant)
        changed = self.connection('iscsi')
        self.assertRaises(exception.DeviceMutationConflict, self.action, saved,
            'write_volume_attach_state', grant=grant, bdm_uuid=uuids.bdm, volume_id=uuids.volume,
            attachment_id=uuids.attachment, connection_info=changed, volume_size=4)
        self.assertIsNone(self.bdm().connection_info)
        self.assertEqual(saved, self.get())

    def wire(self):
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        return wire

    def write_realized(self, row, grant, discovery, realized):
        from nova.compute import device_mutation_repository as repository
        return repository.write_volume_attach_state(self.context, row['id'],
            expected_revision=row['revision'], owner=self.owner(row), grant=grant,
            bdm_uuid=uuids.bdm, volume_id=uuids.volume, attachment_id=uuids.attachment,
            connection_info=realized, volume_size=4, discovery_connection_info=discovery,
            realized_connection_info=realized)

    def test_serialized_realization_binds_exact_discovery_and_final_ci(self):
        row, grant = self.scoped()
        discovery = self.connection(); saved = self.select(row, grant, discovery)
        realized = copy.deepcopy(discovery); realized['data']['device_path'] = '/dev/owned-path'
        wire = self.wire()
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            connected = self.write_realized(saved, grant, discovery, realized)
        self.assertTrue(wire.calls)
        receipts = connected['phases']['compute_volume_attach']['local_receipts']
        self.assertEqual({'connector_selected', 'bdm_connected'}, set(receipts))
        self.assertEqual(saved['phases']['compute_volume_attach']['local_receipts']['connector_selected'],
                         receipts['connector_selected'])
        self.assertEqual(common.digest(realized), receipts['bdm_connected']['output']['connection_info_hash'])
        self.assertEqual(grant, connected['phases']['compute_volume_attach']['grant'])
        self.assertEqual(1, len(resources.pending(connected)))

    def test_serialized_bdm_loss_keeps_original_prefix_and_exact_private_relation(self):
        import oslo_messaging as messaging
        from oslo_serialization import jsonutils
        row, grant = self.scoped()
        discovery = self.connection(); saved = self.select(row, grant, discovery)
        realized = copy.deepcopy(discovery); realized['data']['device_path'] = '/dev/owned-path'
        wire = self.wire(); reached = []
        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'write_volume_attach_state':
                reached.append('committed'); wire.after = None
                raise messaging.MessagingTimeout('fixed reply lost')
        wire.after = lose
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            self.assertRaises(messaging.MessagingTimeout, self.write_realized, saved, grant, discovery, realized)
        self.assertEqual(['committed'], reached)
        current = self.get()
        self.assertEqual(saved['revision'] + 1, current['revision'])
        self.assertEqual({'connector_selected', 'bdm_connected'}, set(current['phases']['compute_volume_attach']['local_receipts']))
        self.assertEqual(realized, jsonutils.loads(self.bdm().connection_info))
        self.assertEqual(1, len(resources.pending(current)))
        for mutation in ('protocol', 'secret', 'discovery'):
            before = copy.deepcopy(discovery); final = copy.deepcopy(realized)
            if mutation == 'protocol': final['driver_volume_type'] = 'iscsi'
            elif mutation == 'secret': final['data']['secret'] = 'replacement-canary'
            else: before['data']['device_path'] = '/dev/another-discovery'
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                self.assertRaises(exception.DeviceMutationConflict, self.write_realized, current, grant, before, final)
        self.assertEqual(current, self.get())

    def invalidated_projection(self, protocol):
        row, grant = self.scoped()
        if protocol is not None:
            row = self.select(row, grant, self.connection(protocol))
        db.instance_update(self.context, uuids.instance, {'task_state': 'deleting'})
        db.instance_update(self.context, uuids.instance, {'task_state': None})
        current = self.get()
        self.assertEqual('DISPATCHED', current['phases']['compute_volume_attach']['state'])
        self.assertEqual('needs_reconciliation', current['status'])
        self.assertEqual(row['revision'] + 2, current['revision'])
        self.assertRaises(exception.DeviceMutationConflict, self.current, current, grant)
        return resources.pending(current)

    def test_protected_invalidation_preserves_known_non_nvme_selection(self):
        self.assertEqual([], self.invalidated_projection('iscsi'))

    def test_protected_invalidation_retains_unselected_potential(self):
        self.assertEqual(1, len(self.invalidated_projection(None)))

    def test_protected_invalidation_retains_selected_nvme_potential(self):
        self.assertEqual(1, len(self.invalidated_projection('nvmeof')))

    def completed_nvme(self):
        from nova.virt.libvirt import device_mutation as descriptors
        from nova.tests.unit.virt.libvirt import test_device_mutation as fixture
        from nova.tests.unit.virt.libvirt import test_lun_topology as xml_fixture
        xml = xml_fixture.XML.replace(xml_fixture.UUID, uuids.instance)
        baseline = descriptors.capture(uuids.instance, {'config': xml}, running=False, topology=None)
        with mock.patch.dict(original.BASELINE, baseline, clear=True):
            row, grant = self.scoped()
        discovery = self.connection(); row = self.select(row, grant, discovery)
        realized = copy.deepcopy(discovery); realized['data']['device_path'] = '/dev/owned-path'
        row = self.write_realized(row, grant, discovery, realized)
        disk = fixture.DISK.replace('type="file"', 'type="block"').replace('file="/fake/volume"', 'dev="/dev/owned-path"')
        binding = dict(fixture.BINDING, volume_id=uuids.volume, bdm_uuid=uuids.bdm,
            attachment_id=uuids.attachment, disk_bus=None, device_type=None,
            connection_info_hash=common.digest(realized))
        verification = descriptors.disk_attach(baseline,
            {'config': xml.replace('</devices>', disk + '</devices>')}, binding,
            dict(type='block', attributes={'dev': '/dev/owned-path'}, children=[]))
        result = dict(volume_id=uuids.volume, bdm_uuid=uuids.bdm, attachment_id=uuids.attachment,
                      attached=True, verification=verification)
        confirmed = self.action(row, 'confirm', grant=grant, result=result)
        self.assertEqual(1, len(resources.pending(confirmed)))
        final = self.action(confirmed, 'finish', outcome='succeeded', completion=result)
        return confirmed, final

    def test_closed_nvme_requires_actual_confirm_and_finish_proof(self):
        confirmed, final = self.completed_nvme()
        self.assertEqual('succeeded', final['status'])
        self.assertEqual(confirmed['revision'] + 1, final['revision'])
        self.assertEqual([], resources.pending(final))
        for field in ('local_receipt_hash', 'dispatch_revision', 'grant'):
            changed = copy.deepcopy(final)
            changed['phase_results']['compute_volume_attach'][field] = None
            self.assertRaises(exception.DeviceMutationConflict, resources.pending, changed)
        missing = copy.deepcopy(final); del missing['phase_results']['completion']
        self.assertRaises(exception.DeviceMutationConflict, resources.pending, missing)

    def test_old_unmarked_writer_keeps_original_remotable_signature(self):
        from nova.compute import device_mutation_repository as repository
        from oslo_serialization import jsonutils
        row, grant = self.dispatched()
        wire = self.wire(); reached = []
        def old_signature(*, expected_revision, owner, grant, bdm_uuid,
                          volume_id, attachment_id, connection_info, volume_size):
            reached.append('old-signature')
        def before(method, request):
            decoded = jsonutils.loads(request)
            if decoded.get('objmethod') == 'write_volume_attach_state':
                old_signature(**decoded['kwargs'])
            return request
        wire.before = before
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            result = repository.write_volume_attach_state(self.context, row['id'],
                expected_revision=row['revision'], owner=self.owner(row), grant=grant,
                bdm_uuid=uuids.bdm, volume_id=uuids.volume, attachment_id=uuids.attachment,
                connection_info={'serial': uuids.volume, 'data': {}}, volume_size=4)
        self.assertEqual(['old-signature'], reached)
        self.assertEqual({'bdm_connected'}, set(result['phases']['compute_volume_attach']['local_receipts']))

    def test_current_refuses_changed_actual_instance_mapping(self):
        row, grant = self.scoped()
        mapping = objects.InstanceMapping.get_by_instance_uuid(self.context, uuids.instance)
        mapping.project_id = 'another-project'; mapping.save()
        self.assertEqual('another-project', objects.InstanceMapping.get_by_instance_uuid(
            self.context, uuids.instance).project_id)
        self.assertRaises(exception.DeviceMutationConflict, self.current, row, grant)
        self.assertEqual(row, self.get())
        self.assertIsNone(self.bdm().connection_info)

    def test_actual_original_scope_registers_and_current_uses_original_owner(self):
        from nova.compute import ordinary_md_runtime as runtime
        self.capture_scope = True
        row, grant = self.scoped(); scope = self.live_scope
        state = runtime.State()
        with mock.patch.object(runtime, 'STATE', state):
            state.register('compute1', row, scope)
            self.assertTrue(state.pending_instance('compute1', uuids.instance))
            entry = state.pending[('compute1', grant['id'])]
            self.assertIs(scope, entry['invocation'])
            self.assertEqual(6, entry['projections'][0]['version'])
            expected = storage_contract.bdm_binding(self.bdm())
            reached = []
            endpoint = objects.InstanceDeviceMutation.ordinary_scoped_attach_current
            def observe(*args):
                reply = endpoint(*args)
                from nova.compute import ordinary_scoped_attach
                current = ordinary_scoped_attach.owner_record(reply['record'], row)
                self.assertEqual([], [key for key in row if current[key] != row[key]])
                self.assertEqual([], [key for key in expected if reply['binding'][key] != expected[key]])
                return reply
            self.useFixture(__import__('fixtures').MockPatchObject(
                objects.InstanceDeviceMutation, 'ordinary_scoped_attach_current', side_effect=observe))
            def helper():
                scope.incoming_current(expected)
                reached.append('current')
                self.assertEqual(1, scope._workers)
            scope.run_helper(helper)
            self.assertEqual(['current'], reached)
            self.assertTrue(scope._settled)
            self.assertEqual(0, scope._workers)
            self.assertTrue(state.pending_instance('compute1', uuids.instance))

    def test_reconstructed_scope_cannot_register_stored_dispatched_row(self):
        from nova.compute import device_mutation, ordinary_md_runtime as runtime
        self.capture_scope = True
        row, grant = self.scoped()
        forged = device_mutation._AttachInvocation(self.context, row, self.owner(row), grant)
        state = runtime.State()
        self.assertRaises(exception.DeviceMutationConflict, state.register, 'compute1', row, forged)
        self.assertEqual({}, state.pending)
        state.register('compute1', row, self.live_scope)
        self.assertIs(self.live_scope, state.pending[('compute1', grant['id'])]['invocation'])

    def test_copied_original_scope_cannot_register(self):
        from nova.compute import ordinary_md_runtime as runtime
        self.capture_scope = True
        row, grant = self.scoped()
        forged = copy.copy(self.live_scope)
        state = runtime.State()
        self.assertRaises(exception.DeviceMutationConflict, state.register, 'compute1', row, forged)
        self.assertEqual({}, state.pending)
        state.register('compute1', row, self.live_scope)
        self.assertIs(self.live_scope, state.pending[('compute1', grant['id'])]['invocation'])

    def test_foreign_pid_and_native_thread_refuse_before_scope_or_registry_locks(self):
        from nova.compute import device_mutation, ordinary_md_runtime as runtime
        self.capture_scope = True
        row, unused = self.scoped(); scope = self.live_scope
        state = runtime.State(); touched = []
        class ForbiddenLock:
            def __enter__(lock):
                touched.append('lock')
                raise AssertionError('foreign scope lock entered')
            def __exit__(lock, *args):
                pass
        with mock.patch.object(scope, '_lock', ForbiddenLock()), mock.patch.object(state, 'lock', ForbiddenLock()):
            with mock.patch.object(scope, '_incoming_pid', scope._incoming_pid + 1):
                self.assertRaises(exception.DeviceMutationConflict, state.register, 'compute1', row, scope)
                self.assertRaises(exception.DeviceMutationConflict, scope.incoming_current, {})
            with mock.patch.object(device_mutation._NATIVE_THREAD, 'get_ident', return_value=scope._owner_thread + 1):
                self.assertRaises(exception.DeviceMutationConflict, state.register, 'compute1', row, scope)
                self.assertRaises(exception.DeviceMutationConflict, scope.incoming_current, {})
        self.assertEqual([], touched)
        self.assertEqual({}, state.pending)
        state.register('compute1', row, scope)

    def current_live_failure(self, failure):
        from nova.compute import ordinary_md_runtime as runtime
        self.capture_scope = True
        row, grant = self.scoped(); scope = self.live_scope
        state = runtime.State(); reached = []
        endpoint = objects.InstanceDeviceMutation.ordinary_scoped_attach_current
        expected = storage_contract.bdm_binding(self.bdm())
        def reply(*args):
            result = endpoint(*args)
            reached.append('current-returned')
            if failure == 'reply':
                result['record']['revision'] += 1
            elif failure == 'binding':
                result['binding']['attachment_id'] = uuids.other
            elif failure == 'loss':
                raise TimeoutError('fixed current reply lost')
            return result
        def helper():
            reached.append('helper')
            if failure == 'db':
                db.block_device_mapping_update(self.context, self.bdm().id, {'attachment_id': uuids.other})
                self.assertEqual(uuids.other, self.bdm().attachment_id)
                reached.append('changed-current-bdm')
            scope.incoming_current(expected)
            reached.append('next-effect')
        with mock.patch.object(runtime, 'STATE', state), mock.patch.object(
                objects.InstanceDeviceMutation, 'ordinary_scoped_attach_current', side_effect=reply):
            state.register('compute1', row, scope)
            self.assertRaises((exception.DeviceMutationConflict, TimeoutError), scope.run_helper, helper)
        self.assertEqual(['helper', 'changed-current-bdm'] if failure == 'db' else
                         ['helper', 'current-returned'], reached)
        self.assertTrue(scope.uncertain)
        self.assertFalse(scope._settled)
        self.assertEqual(0, scope._workers)
        self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
        self.assertIsNone(self.bdm().connection_info)

    def test_live_current_rejects_actual_bdm_drift_before_next_effect(self):
        self.current_live_failure('db')

    def test_live_current_rejects_changed_record_reply(self):
        self.current_live_failure('reply')

    def test_live_current_rejects_changed_binding_reply(self):
        self.current_live_failure('binding')

    def test_live_current_reply_loss_retains_exact_parent(self):
        self.current_live_failure('loss')

    def test_live_current_serialized_ovo_uses_same_original_scope(self):
        from nova.compute import ordinary_md_runtime as runtime
        self.capture_scope = True
        row, grant = self.scoped(); scope = self.live_scope
        self.wire(); reached = []
        state = runtime.State()
        expected = storage_contract.bdm_binding(self.bdm())
        def helper():
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                actual = scope.incoming_current(expected)
            self.assertEqual(expected, actual)
            reached.append('serialized-current')
        with mock.patch.object(runtime, 'STATE', state):
            state.register('compute1', row, scope)
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                scope.run_helper(helper)
        self.assertEqual(['serialized-current'], reached)
        self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])

    def test_unmarked_original_dispatch_cannot_enter_new_registration(self):
        from nova.compute import ordinary_md_runtime as runtime
        self.capture_scope = True
        row, unused = self.scoped(marked=False)
        state = runtime.State()
        self.assertRaises(exception.DeviceMutationConflict, state.register,
                          'compute1', row, self.live_scope)
        self.assertEqual({}, state.pending)
        self.assertEqual([], resources.pending(row))

    def test_current_timestamp_projection_rejects_full_second_change(self):
        from datetime import timedelta
        from nova.compute import ordinary_scoped_attach
        from oslo_versionedobjects import fields
        self.capture_scope = True
        row, unused = self.scoped()
        for key in ('created_at', 'updated_at'):
            changed = copy.deepcopy(row)
            changed[key] += timedelta(seconds=1)
            self.assertRaises(exception.DeviceMutationConflict,
                              ordinary_scoped_attach.owner_record, changed, row)
            same = copy.deepcopy(row)
            same[key] = fields.DateTimeField().to_primitive(None, key, row[key])
            self.assertEqual(row, ordinary_scoped_attach.owner_record(same, row))

    def test_new_capability_wire_is_distinct_and_rejects_old_or_boolean_peer(self):
        from nova.compute import device_mutation_repository as repository
        self.wire()
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            repository.require_scoped_attach(self.context)
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            self.assertRaises(exception.DeviceMutationUnsupported,
                objects.InstanceDeviceMutation.require_scoped_attach_contract, self.context, True)
        for value in (None, True, 0, 2, {}):
            with mock.patch.object(objects.InstanceDeviceMutation,
                    'require_scoped_attach_contract', return_value=value):
                self.assertRaises(exception.DeviceMutationUnsupported,
                                  repository.require_scoped_attach, self.context)
        with mock.patch.object(objects.InstanceDeviceMutation,
                'require_scoped_attach_contract', side_effect=AttributeError('old peer')):
            self.assertRaises(exception.DeviceMutationUnsupported,
                              repository.require_scoped_attach, self.context)

    def scoped_discovery(self, protocol="iscsi", failure=None, previous=False, delayed=False, ack_checks=False,
                         after_discovery=None, before_seal=None, mount_checks=False):
        from nova.compute import ordinary_md_runtime as runtime
        from nova.tests.unit.db.main import test_ordinary_nvme_legacy
        from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
        from nova.virt.libvirt import ordinary_scoped_attach as native
        from nova.virt import block_device
        from nova.volume import cinder
        self.capture_scope = True
        if previous:
            self.previous_ci = self.connection(protocol)
            self.previous_ci['data']['multipath_id'] = 'original-multipath-identifier'
        row, grant = self.scoped(before_seal=before_seal); scope = self.live_scope
        guard = test_ordinary_nvme_legacy.LegacyDBTest.make_guard(self)
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        bdm = block_device.DriverVolumeBlockDevice(objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance))
        api = cinder.API(); state = runtime.State(); effects = []
        if after_discovery is not None:
            from nova.virt.libvirt import storage_adapters
            guard._driver._volume_api = api
            self.scoped_owned_driver = storage_adapters.driver_for_attach(guard._driver, scope)
            self.scoped_owned_api = storage_adapters.CinderAPI(api, scope)
        selection_inputs = []; ack_witness = []
        expected = storage_contract.bdm_binding(bdm._bdm_obj)
        def helper():
            scope.bind_device(bdm)
            selected_guard = guard
            if failure == 'counterfeit-guard':
                from types import SimpleNamespace
                def counterfeit_qualify(*args):
                    effects.append('counterfeit-qualify')
                    return guard.qualify(*args)
                selected_guard = SimpleNamespace(host=guard.host, qualify=counterfeit_qualify, require_driver=guard.require_driver)
            elif failure == 'copied-guard':
                selected_guard = copy.copy(guard)
            if failure == 'old-peer':
                def old_peer(*args):
                    effects.append('old-peer-refused')
                    raise AttributeError('old conductor lacks scoped attach contract')
                with mock.patch.object(objects.InstanceDeviceMutation, 'require_scoped_attach_contract', side_effect=old_peer), \
                        mock.patch.object(guard, 'qualify', side_effect=lambda *a: effects.append('qualification')):
                    native.ScopedCall(scope, selected_guard, self.context, guard._driver, instance, bdm, api)
                self.fail('old peer must refuse before collector construction')
            call = native.ScopedCall(scope, selected_guard, self.context, guard._driver, instance, bdm, api)
            self.scoped_call = call
            connector, events = ordinary_connector_fixture.install(self, call, program=True)
            ci = self.connection(protocol)
            def update(context, attachment, received, mountpoint):
                effects.append('export')
                self.assertIs(self.context, context)
                self.assertEqual((uuids.attachment, connector, '/dev/vdb'), (attachment, received, mountpoint))
                self.assertEqual(2, scope._workers)
                self.assertTrue(call._discovery_collector._consumed)
                self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
                if failure == 'export-loss':
                    raise TimeoutError('export completed but reply lost')
                return dict(connection_info=ci)
            endpoint = objects.InstanceDeviceMutation.ordinary_scoped_attach_selected
            def selected(*args):
                selection_inputs.append(copy.deepcopy(args[-1]))
                if delayed:
                    from datetime import timedelta
                    from nova.db.main import device_mutation as journal
                    from oslo_utils import timeutils
                    later = timeutils.normalize_time(row['updated_at']) + timedelta(seconds=10)
                    with mock.patch.object(journal.timeutils, 'utcnow', return_value=later):
                        result = endpoint(*args)
                    self.assertEqual(later, result['updated_at'])
                    ack_witness.append('delayed-commit')
                else:
                    result = endpoint(*args)
                effects.append('selected-committed')
                if failure == 'selection-loss':
                    raise TimeoutError('selection committed but reply lost')
                if failure == 'selection-ci':
                    ci['data']['volume_id'] = uuids.foreign_volume
                if failure == 'forged-selection':
                    from nova.compute import ordinary_scoped_attach
                    wrong = self.connection('nvmeof')
                    receipt = result['phases'][scope._phase]['local_receipts']['connector_selected']
                    receipt['output'] = ordinary_scoped_attach.selected_output(row, wrong)
                    receipt['input_hash'] = receipt['output_hash'] = common.digest(receipt['output'])
                    receipt['hash'] = common.digest({key: value for key, value in receipt.items() if key != 'hash'})
                    ordinary_scoped_attach.state(result)
                    ack_witness.append('valid-forged-reply')
                if previous:
                    self.assertEqual('original-multipath-identifier', args[-1]['data'].get('multipath_id'))
                return result
            acknowledge = state.acknowledge_scoped_selection
            def ack(selected_call):
                if ack_checks:
                    with scope.worker():
                        self.assertEqual(2, scope._workers)
                        self.assertRaises(exception.DeviceMutationConflict, acknowledge, selected_call)
                        self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
                    ack_witness.append('active-worker-refused')
                    for wrong in (copy.copy(selected_call), selected_call.record):
                        self.assertRaises(exception.DeviceMutationConflict, acknowledge, wrong)
                        self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
                    ack_witness.append('foreign-ack-refused')
                acknowledge(selected_call)
            with mock.patch.object(api, 'attachment_update_once', side_effect=update), mock.patch.object(
                    objects.InstanceDeviceMutation, 'ordinary_scoped_attach_selected', side_effect=selected), mock.patch.object(
                    state, 'acknowledge_scoped_selection', side_effect=ack):
                result = call.discover(dict(id=uuids.volume, size=4, multiattach=False))
            self.assertIs(ci, result)
            if after_discovery is not None:
                after_discovery(call, self.scoped_owned_driver, self.scoped_owned_api)
            if ack_checks:
                self.assertRaises(exception.DeviceMutationConflict, acknowledge, call)
                ack_witness.append('repeated-ack-refused')
            self.assertEqual(1, scope._workers)
            self.assertFalse(scope._settled)
            if protocol == 'nvmeof':
                self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
                self.assertEqual(1, len(resources.pending(scope.snapshot)))
                self.assertRaises(exception.DeviceMutationConflict, state.acknowledge_scoped_selection, call)
                self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
            else:
                self.assertEqual({}, state.pending)
                self.assertEqual([], resources.pending(scope.snapshot))
            self.assertEqual('DISPATCHED', scope.snapshot['phases'][scope._phase]['state'])
            self.assertEqual('open', scope.snapshot['status'])
            self.assertGreater(events.count('compute-origin'), 0)
            self.assertIn('search', events)
            local_expected = dict(expected)
            if hasattr(self, 'scoped_staged_expected'):
                local_expected['volume_size'] = self.scoped_staged_expected['volume_size']
            self.assertEqual(local_expected, storage_contract.bdm_binding(bdm._bdm_obj))
            effects.append('same-parent-retained')
        with mock.patch.object(runtime, 'STATE', state):
            state.register('compute1', row, scope)
            if failure:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, scope.run_helper, helper)
                self.assertTrue(scope.uncertain)
                held = (state.scoped_mounts if protocol == 'nfs' and
                        getattr(self.scoped_call, '_md_acknowledged', False) else state.pending)
                self.assertIs(scope, held[('compute1', grant['id'])]['invocation'])
                if mount_checks:
                    self.assertRaises(exception.DeviceMutationConflict, state.require_mount_available, 'compute1')
                    from nova.compute import lun_startup
                    with self.restored_mount_manager() as (singleton, native_host):
                        self.assertEqual([], singleton.reservation_reader.values)
                        first_generation = singleton.generation
                        for disconnected in (False, True):
                            if disconnected:
                                singleton.host_down()
                                lun_startup.restore_mounts(self.context, 'compute1', singleton, native_host)
                                self.assertGreater(singleton.generation, first_generation)
                            with mock.patch.object(singleton.state, 'mount') as mounting, \
                                    mock.patch.object(singleton.state, 'umount') as unmounting:
                                for method, args in self.mount_consumer_calls():
                                    self.assertRaises(exception.DeviceMutationConflict, method, *args)
                                mounting.assert_not_called(); unmounting.assert_not_called()
                        self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
            else:
                scope.run_helper(helper)
        early = ('counterfeit-guard', 'copied-guard', 'old-peer')
        wanted = [] if failure in early else ['export']
        if failure == 'old-peer':
            wanted.append('old-peer-refused')
        if failure not in early + ('export-loss',):
            wanted.append('selected-committed')
        if not failure:
            wanted.append('same-parent-retained')
        self.assertEqual(wanted, effects)
        if previous:
            self.assertEqual(1, len(selection_inputs))
            self.assertEqual('original-multipath-identifier', selection_inputs[0]['data'].get('multipath_id'))
        if delayed:
            self.assertIn('delayed-commit', ack_witness)
        if ack_checks:
            self.assertEqual(['active-worker-refused', 'foreign-ack-refused', 'repeated-ack-refused'], ack_witness)
        if failure == 'forged-selection':
            self.assertEqual(['valid-forged-reply'], ack_witness)
        if failure in ('selection-loss', 'selection-ci', 'forged-selection'):
            durable = self.get()
            self.assertEqual(row['revision'] + 1, durable['revision'])
            self.assertEqual('iscsi', durable['phases'][scope._phase]['local_receipts']['connector_selected']['output']['protocol'])
            self.assertEqual(row['revision'], scope.snapshot['revision'])
        self.assertEqual(grant, scope.grant)
        self.assertEqual(getattr(self, 'scoped_staged_expected', expected),
                         storage_contract.bdm_binding(self.bdm()))

    def test_actual_scoped_collector_selects_non_nvme_and_retires_only_md_entry(self):
        self.scoped_discovery()

    def test_actual_scoped_nvme_discovery_keeps_original_parent_and_md(self):
        self.scoped_discovery(protocol='nvmeof')

    def test_scoped_collector_rejects_counterfeit_guard_before_its_methods(self):
        self.scoped_discovery(failure='counterfeit-guard')

    def test_scoped_collector_rejects_copied_uninstalled_guard(self):
        self.scoped_discovery(failure='copied-guard')

    def test_scoped_selection_contains_original_preserved_fc_multipath_id(self):
        self.scoped_discovery(protocol='fibre_channel', previous=True)

    def test_scoped_export_reply_loss_keeps_exact_parent_pending(self):
        self.scoped_discovery(failure='export-loss')

    def test_scoped_committed_selection_reply_loss_keeps_exact_parent_pending(self):
        self.scoped_discovery(failure='selection-loss')

    def test_scoped_ci_drift_after_selection_prevents_local_ack(self):
        self.scoped_discovery(failure='selection-ci')

    def test_scoped_selected_write_can_advance_timestamp_across_seconds(self):
        self.scoped_discovery(delayed=True)

    def test_scoped_selection_ack_rejects_copy_dto_and_repeated_consumption(self):
        self.scoped_discovery(ack_checks=True)

    def test_scoped_forged_valid_selection_reply_cannot_retire_pending(self):
        self.scoped_discovery(failure='forged-selection')

    def test_scoped_old_peer_refuses_before_qualification_or_collector(self):
        self.scoped_discovery(failure='old-peer')

    def test_non_nvme_handoff_uses_original_factory_copy_and_exact_ci(self):
        reached = []
        def handoff(call, driver, api):
            before = call.scope.snapshot
            result = call.take_non_nvme_connection(driver, call.context, call.instance, call.bdm, api)
            self.assertIs(call.connection, result)
            self.assertIsNot(call.driver, driver)
            call.guard.require_driver(call.driver)
            self.assertEqual(before, call.scope.snapshot)
            reached.append('same-owner-handoff')
        self.scoped_discovery(after_discovery=handoff)
        self.assertEqual(['same-owner-handoff'], reached)

    def test_nvme_handoff_keeps_original_factory_scope_and_pending_entry(self):
        from nova.compute import ordinary_md_runtime as runtime
        reached = []
        def handoff(call, driver, api):
            before = call.scope.snapshot
            state = runtime.STATE
            key = call.guard.host, call.scope.grant['id']
            entry = state.pending[key]
            wire = self.wire()
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                result = call.take_nvme_connection(driver, call.context,
                    call.instance, call.bdm, api)
            self.assertIs(call.connection, result)
            self.assertIs(entry, state.pending[key])
            self.assertIs(call.scope, entry['invocation'])
            self.assertFalse(call._md_acknowledged)
            self.assertEqual(before, call.scope.snapshot)
            self.assertEqual(1, len(resources.pending(before)))
            call.guard.require_driver(call.driver)
            self.assertTrue(wire.calls)
            reached.append('nvme-retained')
        self.scoped_discovery(protocol='nvmeof', after_discovery=handoff)
        self.assertEqual(['nvme-retained'], reached)

    def test_nvme_context_binds_original_initialization_and_keeps_md_on_exit(self):
        import fixtures
        from nova.compute import ordinary_md_runtime as runtime
        from nova.virt.libvirt import ordinary_nvme_guard
        from nova.virt.libvirt import ordinary_nvme_initialization
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        reached = []
        def handoff(call, driver, api):
            ci = call.take_nvme_connection(driver, call.context,
                call.instance, call.bdm, api)
            key = call.guard.host, call.scope.grant['id']
            entry = runtime.STATE.pending[key]
            with call.nvme_context(driver, call.context, ci, call.instance) as permit:
                self.assertIs(call.scope, permit.scope)
                self.assertIs(permit, call.scope._ordinary_nvme_permit)
                self.assertIs(call.scope, call.instance._ordinary_nvme_invocation)
                self.assertIs(type(permit.initialization), ordinary_nvme_initialization._Claim)
                permit.initialization.check(call.driver, call.instance, call.scope)
                self.assertFalse(hasattr(call.scope, 'intent'))
                self.assertFalse(hasattr(call.scope, 'session'))
                self.assertRaises(exception.DeviceMutationConflict,
                    ordinary_nvme_guard.owned, driver._host, call.instance, ci, 'connect')
                self.assertIs(entry, runtime.STATE.pending[key])
                reached.append('prepared-without-connect')
            self.assertIsNone(getattr(call.scope, '_ordinary_nvme_permit', None))
            self.assertIsNone(getattr(call.instance, '_ordinary_nvme_invocation', None))
            self.assertFalse(permit.initialization.context.active)
            self.assertIs(entry, runtime.STATE.pending[key])
            self.assertFalse(call.scope.uncertain)
            self.assertRaises(exception.DeviceMutationConflict,
                permit.check, driver._host, call.instance, ci, 'connect')
            reached.append('closed-with-pending')
        self.scoped_discovery(protocol='nvmeof', after_discovery=handoff)
        self.assertEqual(['prepared-without-connect', 'closed-with-pending'], reached)

    def scoped_nvme_lower(self, failure=None, crypto=None):
        import fixtures
        from types import SimpleNamespace
        from os_brick.initiator import linuxscsi
        from os_brick.initiator.connectors import nvmeof
        from os_brick import utils as brick_utils
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.virt.libvirt import ordinary_nvme_guard
        from nova.virt.libvirt import ordinary_nvme_native as native
        from nova.virt.libvirt.volume import nvme
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        data = dict(volume_id=uuids.volume, target_nqn='nqn.test:volume',
            host_nqn='nqn.test:host', vol_uuid=uuids.namespace,
            portals=[['192.0.2.70', '4420', 'tcp']])
        if crypto is not None:
            data['encrypted'] = True
        selected_path = (brick_utils._symlink_name_from_device_path('/dev/nvme4n2')
                         if crypto is not None else '/dev/nvme4n2')
        self.patch(self, 'connection', lambda protocol: dict(
            driver_volume_type='nvmeof', serial=uuids.volume,
            data=copy.deepcopy(data)))
        connector = object.__new__(nvmeof.NVMeOFConnector)
        connector._root_helper = 'fixed-test-helper'
        connector._execute = lambda *a, **kw: ('', '')
        connector.check_multipath = lambda props: None
        connector._linuxscsi = object.__new__(linuxscsi.LinuxSCSI)
        connector._linuxscsi._execute = connector._execute
        connector._linuxscsi._root_helper = connector._root_helper
        reached = []
        def lower(target):
            reached.append('lower-connect')
            if failure == 'lower-loss':
                raise TimeoutError('connect reply lost')
            return '/dev/nvme4n2'
        connector._connect_target = lower
        self.patch(nvmeof.Target, 'set_portals_controllers', lambda target: None)
        missing = fakelibvirt.libvirtError('no secret')
        missing.err = [fakelibvirt.VIR_ERR_NO_SECRET]
        connection = SimpleNamespace(secretLookupByUsage=mock.Mock())
        def handoff(call, driver, api):
            import traceback
            from testtools import content
            original_failed, first_error = call._failed, []
            def failed():
                if not first_error:
                    first_error.append(traceback.format_exc())
                    self.addDetail('scoped-first-error', content.text_content(first_error[0]))
                return original_failed()
            call._failed = failed
            ci = call.take_nvme_connection(driver, call.context,
                call.instance, call.bdm, api)
            original_native = native.call
            def native_result(*args, **kwargs):
                result = original_native(*args, **kwargs)
                return dict(result) if failure == 'result-copy' else result
            def lookup(*args):
                reached.append('secret-read')
                if failure == 'secret-error':
                    error = fakelibvirt.libvirtError('lookup failed')
                    error.err = [fakelibvirt.VIR_ERR_INTERNAL_ERROR]
                    raise error
                if failure == 'result-drift':
                    call._lower_result._raw_path = '/dev/nvme9n9'
                if failure == 'ci-drift':
                    ci['data']['device_path'] = '/dev/nvme9n9'
                raise missing
            connection.secretLookupByUsage.side_effect = lookup
            before = ordinary_nvme_guard.ScopedAttachPermit.before_connect
            def checked(permit, backend, connection_info):
                before(permit, backend, connection_info)
                reached.append('before-connect')
                selected = copy.copy(permit) if failure == 'copied-permit' else permit
                if failure == 'copied-claim':
                    selected.initialization = copy.copy(selected.initialization)
                selected.check(copy.copy(driver._host) if failure == 'copied-host' else driver._host,
                    copy.copy(call.instance) if failure == 'copied-instance' else call.instance,
                    copy.deepcopy(ci) if failure == 'copied-ci' else ci,
                    'disconnect' if failure == 'wrong-action' else 'connect')
            def perform():
                with call.nvme_context(driver, call.context, ci, call.instance) as permit:
                    driver._connect_volume(call.context, ci, call.instance,
                                           encryption={} if crypto is None else None)
                    if failure == 'repeated':
                        driver._connect_volume(call.context, ci, call.instance, encryption={})
                    original, realized = call.native_realization()
                    self.assertEqual(data, original['data'])
                    self.assertEqual(dict(data, device_path=selected_path), realized['data'])
                    self.assertIs(type(call._lower_result), native._ConnectedResult)
                    self.assertIs(call.scope, call._lower_result._scope)
                    self.assertEqual('/dev/nvme4n2', call._lower_result._raw_path)
                    self.assertIs(permit, call._nvme_permit)
            with mock.patch.object(nvme.connector.InitiatorConnector, 'factory', return_value=connector), \
                    mock.patch.object(call.guard.native_host, 'get_connection', return_value=connection), \
                    mock.patch.object(native, 'call', side_effect=native_result), \
                    mock.patch.object(ordinary_nvme_guard.ScopedAttachPermit, 'before_connect', new=checked), \
                    contextlib.ExitStack() as stack:
                if crypto is not None:
                    stack.enter_context(self.scoped_crypto_leaves(call, driver, connection, crypto, failure))
                if failure:
                    self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, perform)
                else:
                    perform()
            self.assertEqual(bool(failure), call.scope.uncertain)
            self.assertIsNone(getattr(call.scope, '_ordinary_nvme_permit', None))
            self.assertIsNone(getattr(call.instance, '_ordinary_nvme_invocation', None))
            self.assertIsNone(self.bdm().connection_info)
            reached.append('refused' if failure else 'realized')
        self.scoped_discovery(protocol='nvmeof', after_discovery=handoff)
        expected = ['before-connect']
        if failure not in ('copied-permit', 'copied-claim', 'copied-host', 'copied-instance', 'copied-ci', 'wrong-action'):
            expected.append('lower-connect')
            if failure not in ('lower-loss', 'result-copy') and crypto is None:
                expected.append('secret-read')
        self.assertEqual(expected + ['refused' if failure else 'realized'], reached)

    @contextlib.contextmanager
    def scoped_crypto_leaves(self, call, driver, connection, kind, failure, receiver=False, scsi_source=None):
        from types import SimpleNamespace
        from lxml import etree
        from os_brick import utils as brick_utils
        from os_brick.initiator.connectors import nvmeof
        from nova.compute import volume_secret_contract
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        from nova.privsep import ordinary_nvme_header as header
        from nova.privsep import ordinary_nvme_crypto as privileged
        from nova.virt.libvirt import driver as module
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto_module
        events, reads, state = [], [], {}
        substituted = ('copied-crypto-driver', 'copied-crypto-context', 'subclass-crypto-permit', 'copied-crypto-permit')
        metadata = dict(provider='luks', control_location='back-end', encryption_key_id=uuids.key)
        external = kind.startswith('external-')
        format = 'plain' if kind == 'external-plain' else 'luks2' if external else 'luks1'
        initialize_required = kind in ('native-zero', 'external-zero')
        if external:
            metadata.update(provider=format, control_location='front-end')
        missing = fakelibvirt.make_libvirtError(fakelibvirt.libvirtError, 'absent',
            error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        secret = mock.Mock()
        secret.usageType.return_value = fakelibvirt.VIR_SECRET_USAGE_TYPE_VOLUME
        secret.usageID.return_value = uuids.volume
        def set_identity(xml):
            state['xml'] = xml
            secret.XMLDesc.return_value = xml
            secret.UUIDString.return_value = etree.fromstring(xml.encode()).findtext('uuid')
        if kind == 'retained':
            set_identity(volume_secret_contract.secret_xml(uuids.secret, uuids.volume))
        def lookup(*args):
            reads.append('secret')
            call.scope.check_native()
            self.assertEqual(2, call.scope._workers)
            if not state:
                raise missing
            return secret
        def define(xml):
            events.append('define')
            set_identity(xml)
            if failure == 'define-loss':
                raise TimeoutError('secret definition reply lost')
            return secret
        def set_value(value):
            self.assertEqual(b'unit-test-key'.hex(), value)
            events.append('value')
            if failure == 'value-loss':
                raise TimeoutError('secret value reply lost')
            return 0
        def get_metadata(context, volume):
            if failure == 'copied-crypto-context' and not receiver:
                self.assertIsNot(call.context, context)
            else:
                self.assertIs(call.context, context)
            self.assertEqual(uuids.volume, volume)
            self.assertEqual(1, call.scope._workers)
            events.append('metadata')
            if failure == 'metadata-loss':
                raise TimeoutError('metadata reply lost')
            return metadata
        key = mock.Mock(id=uuids.key)
        key.get_encoded.return_value = b'unit-test-key'
        def get_key(*args):
            self.assertEqual(1, call.scope._workers)
            events.append('key')
            if failure == 'late-claim-copy':
                call._nvme_permit.initialization = copy.copy(call._initialization_claim)
            if failure == 'late-permit-copy':
                call._scsi_permit = copy.copy(call._scsi_permit)
            if failure == 'expired-origin':
                call._initialization.active = False
            return key
        backend = SimpleNamespace(get=mock.Mock(side_effect=get_key))
        ready = dict(version=1, source=dict(path='/dev/nvme4n2'), node={}, md=None, state=None)
        if scsi_source is not None:
            from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
            ready = SelectedHeaderTest().scsi_ready(capacity=1 << 24)
            ready['mapping'] = storage_contract.connection_mapping(scsi_source)
            ready['evidence']['protocol'] = scsi_source['driver_volume_type']
            ready['evidence']['graph']['transport'] = copy.deepcopy(ready['mapping']['paths'][0])
        proof = dict(version=1, ready=ready, capacity=1 << 24, kind='luks1', signature='luks1',
            header=OrdinaryLuksTest().parse(capacity=1 << 24, encryption=metadata), offsets=[])
        if scsi_source is not None: proof.update(version=2, uuid=uuids.header)
        raw = '/dev/nvme4n2' if scsi_source is None else '/dev/sda'
        link = brick_utils._symlink_name_from_device_path(raw)
        device = dict(number=[259, 2], dev=1, ino=2, mode=0o60600)
        if scsi_source is not None: device = copy.deepcopy(ready['source']['device'])
        before = dict(path=link, resolved=raw, device=device, source=dict(target=raw, mode=0o120777))
        paths = dict(version=1, source=before, candidates=[dict(device=None), dict(device=None)])
        name = 'crypt-' + link.rsplit('/', 1)[1]
        binding = dict(version=1, format=format, mapping=dict(name=name, number=[253, 0]),
            raw=dict(number=[259, 2]), table=dict(segments=[dict(cipher='aes-xts-plain64', key_size=512)]))
        if external:
            ready['source'].update(resolved=raw, device=device)
            proof.update(kind='recognized_header', signature='luks2', header=None, offsets=[0])
            if scsi_source is not None: proof['uuid'] = None
        current = {'proof': copy.deepcopy(proof)}
        if initialize_required:
            current['proof'].update(kind='zero_regions', signature=None, header=None,
                offsets=[0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000, 0x80000,
                         0x100000, 0x200000, 0x400000])
            if scsi_source is not None: current['proof']['uuid'] = None
        def initialize(profile, selected_format, before, options, value):
            self.assertEqual(format, selected_format)
            self.assertEqual(current['proof'], before)
            self.assertEqual(b'unit-test-key'.hex(), value)
            if scsi_source is None:
                self.assertIs(call.scope, call._initialization_claim.scope)
                self.assertIs(call.driver, call._initialization.driver)
                self.assertTrue(call._initialization_claim.formatted)
            else:
                self.assertIs(call.scope, call._scsi_permit.scope)
                self.assertTrue(call._scsi_permit.formatted)
            events.append('format')
            current['proof'] = copy.deepcopy(proof)
            if failure == 'format-loss':
                raise TimeoutError('format reply lost')
            return dict(version=1 if scsi_source is None else 2,
                        format=selected_format, header=copy.deepcopy(proof))
        def open_mapping(profile, request, expected, value):
            self.assertEqual(2, call.scope._workers)
            self.assertEqual(raw, request['path'])
            self.assertEqual(name, request['name'])
            self.assertEqual(format, request['kind'])
            self.assertEqual(ready, expected)
            self.assertEqual(b'unit-test-key'.hex(), value)
            events.append('open')
            if failure == 'open-loss':
                raise TimeoutError('mapping open reply lost')
            return copy.deepcopy(binding)
        absent = dict(path=link, resolved=link, source=None, device=None)
        published = dict(path=link, source=dict(target='/dev/mapper/' + name), device=dict(number=[253, 0]))
        def unlink(*args):
            events.append('unlink')
            if failure == 'unlink-loss':
                raise TimeoutError('unlink reply lost')
            return copy.deepcopy(absent)
        def publish(*args):
            events.append('publish')
            if failure == 'publish-loss':
                raise TimeoutError('publish reply lost')
            return copy.deepcopy(published)
        def raw_link(observed):
            self.assertEqual(ready, observed)
            events.append('link')
            return copy.deepcopy(before)
        scsi_header = dict(version=2, ready=ready, format=format)
        def project_scsi(*args):
            if format != 'plain' and current['proof']['kind'] == 'zero_regions':
                common.conflict()
            return copy.deepcopy(scsi_header)
        def open_scsi(profile, request, expected, encryption, value):
            self.assertEqual(scsi_header, expected)
            self.assertEqual(metadata, encryption)
            return open_mapping(profile, request, ready, value)
        def scsi_paths(path, names):
            self.assertEqual(link, path)
            return dict(paths, candidates=[dict(device=None) for name in names])
        original_attach = crypto_module.attach
        original_initialize = crypto_module._initialize
        def attach(selected, *args):
            args = list(args)
            if failure == 'copied-crypto-driver':
                selected = copy.copy(selected)
            elif failure == 'copied-crypto-context':
                args[0] = copy.copy(args[0])
            elif failure == 'subclass-crypto-permit':
                from nova.virt.libvirt import ordinary_nvme_guard, ordinary_scsi_attach
                base = ordinary_nvme_guard.ScopedAttachPermit if scsi_source is None else ordinary_scsi_attach.Permit
                class ForeignPermit(base):
                    def check(self, *unused):
                        pass
                permit = object.__new__(ForeignPermit)
                permit.__dict__.update(args[-1].__dict__)
                args[-1] = permit
            elif failure == 'copied-crypto-permit':
                args[-1] = copy.copy(args[-1])
            return original_attach(selected, *args)
        def initialize_once(*args):
            result = original_initialize(*args)
            if failure == 'repeated-format':
                original_initialize(*args)
            return result
        connection.secretLookupByUsage.side_effect = lookup
        connection.secretLookupByUUIDString = mock.Mock(side_effect=lookup)
        connection.secretDefineXML = mock.Mock(side_effect=define)
        secret.setValue.side_effect = set_value
        patches = (mock.patch.object(call.volume_api, 'get_volume_encryption_metadata', side_effect=get_metadata), \
                mock.patch.object(module.key_manager, 'API', return_value=backend), \
                mock.patch.object(header, 'ready', return_value=ready), \
                mock.patch.object(header, 'inspect', side_effect=lambda *args: copy.deepcopy(current['proof'])), \
                mock.patch.object(header, 'ready_scsi', return_value=ready), \
                mock.patch.object(header, 'inspect_scsi', side_effect=lambda *args: copy.deepcopy(current['proof'])), \
                mock.patch.object(privileged, 'candidate', return_value={'version': 1}), \
                mock.patch.object(privileged, 'initialize', side_effect=initialize), \
                mock.patch.object(privileged, 'initialize_scsi', side_effect=initialize), \
                mock.patch.object(privileged, 'paths', return_value=paths), \
                mock.patch.object(privileged, 'mapping', return_value=None), \
                mock.patch.object(privileged, 'open_mapping', side_effect=open_mapping), \
                mock.patch.object(privileged, 'unlink_link', side_effect=unlink), \
                mock.patch.object(privileged, 'publish_link', side_effect=publish), \
                mock.patch.object(privileged, 'prepare_scsi_link', side_effect=raw_link), \
                mock.patch.object(privileged, 'paths_scsi', side_effect=scsi_paths), \
                mock.patch.object(privileged, 'scsi_header', side_effect=project_scsi), \
                mock.patch.object(privileged, 'scsi_plain', side_effect=project_scsi), \
                mock.patch.object(privileged, 'open_mapping_scsi', side_effect=open_scsi), \
                mock.patch.object(privileged, 'unlink_scsi_link', side_effect=unlink), \
                mock.patch.object(privileged, 'publish_scsi_link', side_effect=publish), \
                mock.patch.object(crypto_module, '_initialize', side_effect=initialize_once), \
                mock.patch.object(crypto_module, 'attach', side_effect=attach), \
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root', side_effect=lambda *a, **kw: events.append('link')))
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            yield
        expected = ['metadata', 'link'] if receiver else ['link']
        if kind != 'retained' and failure not in substituted:
            if not receiver:
                expected.append('metadata')
            if failure != 'metadata-loss':
                expected.append('key')
                if initialize_required and failure not in ('late-claim-copy', 'late-permit-copy', 'expired-origin'):
                    expected.append('format')
                if failure not in ('format-loss', 'late-claim-copy', 'late-permit-copy', 'expired-origin', 'repeated-format'):
                    if external:
                        expected.append('open')
                        if failure != 'open-loss':
                            expected.append('unlink')
                            if failure != 'unlink-loss':
                                expected.append('publish')
                    else:
                        expected.append('define')
                        if failure != 'define-loss':
                            expected.append('value')
        self.assertEqual(expected, events)
        if failure in substituted:
            self.assertEqual([], reads)
        secret.undefine.assert_not_called()
        secret.value.assert_not_called()

    def test_nvme_scoped_retained_secret_precedes_metadata_and_key(self):
        self.scoped_nvme_lower(crypto='retained')

    def test_nvme_scoped_native_luks1_uses_actual_metadata_getter_and_owner(self):
        self.scoped_nvme_lower(crypto='native')

    def test_nvme_scoped_native_zero_format_uses_original_attach_claim_once(self):
        self.scoped_nvme_lower(crypto='native-zero')

    def test_nvme_scoped_copied_crypto_driver_refuses_before_metadata(self):
        self.scoped_nvme_lower('copied-crypto-driver', crypto='native')

    def test_nvme_scoped_copied_crypto_context_refuses_before_secret_or_key(self):
        self.scoped_nvme_lower('copied-crypto-context', crypto='native')

    def test_nvme_scoped_subclass_crypto_permit_refuses_before_secret_or_key(self):
        self.scoped_nvme_lower('subclass-crypto-permit', crypto='native')

    def test_nvme_scoped_native_metadata_loss_retains_without_key(self):
        self.scoped_nvme_lower('metadata-loss', crypto='native')

    def test_nvme_scoped_native_define_loss_never_sets_value_or_cleans(self):
        self.scoped_nvme_lower('define-loss', crypto='native')

    def test_nvme_scoped_native_value_loss_never_repeats_or_cleans(self):
        self.scoped_nvme_lower('value-loss', crypto='native')

    def test_nvme_scoped_native_format_loss_never_defines_secret(self):
        self.scoped_nvme_lower('format-loss', crypto='native-zero')

    def test_nvme_scoped_native_late_claim_copy_never_formats(self):
        self.scoped_nvme_lower('late-claim-copy', crypto='native-zero')

    def test_nvme_scoped_native_expired_origin_never_formats(self):
        self.scoped_nvme_lower('expired-origin', crypto='native-zero')

    def test_nvme_scoped_native_repeat_format_never_sends_twice(self):
        self.scoped_nvme_lower('repeated-format', crypto='native-zero')

    def test_nvme_scoped_external_luks2_uses_same_lower_and_publishes_link(self):
        self.scoped_nvme_lower(crypto='external-luks2')

    def test_nvme_scoped_external_plain_keeps_key_mapping_and_link_order(self):
        self.scoped_nvme_lower(crypto='external-plain')

    def test_nvme_scoped_external_zero_format_uses_original_attach_claim(self):
        self.scoped_nvme_lower(crypto='external-zero')

    def test_nvme_scoped_external_open_loss_never_unlinks_or_cleans(self):
        self.scoped_nvme_lower('open-loss', crypto='external-luks2')

    def test_nvme_scoped_external_unlink_loss_never_publishes_or_cleans(self):
        self.scoped_nvme_lower('unlink-loss', crypto='external-luks2')

    def test_nvme_scoped_external_publish_loss_never_repeats_or_cleans(self):
        self.scoped_nvme_lower('publish-loss', crypto='external-luks2')

    def test_nvme_scoped_external_format_loss_never_opens_or_cleans(self):
        self.scoped_nvme_lower('format-loss', crypto='external-zero')

    def test_nvme_scoped_actual_lower_produces_private_result_under_same_scope(self):
        self.scoped_nvme_lower()

    def test_nvme_scoped_lower_loss_retains_entry_without_retry(self):
        self.scoped_nvme_lower('lower-loss')

    def test_nvme_scoped_secret_error_is_not_absence(self):
        self.scoped_nvme_lower('secret-error')

    def test_nvme_scoped_result_copy_cannot_prove_connection(self):
        self.scoped_nvme_lower('result-copy')

    def test_nvme_scoped_late_raw_result_drift_refuses_completion(self):
        self.scoped_nvme_lower('result-drift')

    def test_nvme_scoped_late_ci_drift_refuses_completion(self):
        self.scoped_nvme_lower('ci-drift')

    def test_nvme_scoped_repeated_connect_never_sends_again(self):
        self.scoped_nvme_lower('repeated')

    def test_nvme_scoped_permit_copy_refuses_before_lower(self):
        self.scoped_nvme_lower('copied-permit')

    def test_nvme_scoped_initialization_claim_copy_refuses_before_lower(self):
        self.scoped_nvme_lower('copied-claim')

    def test_nvme_scoped_permit_checks_exact_owned_host(self):
        self.scoped_nvme_lower('copied-host')

    def test_nvme_scoped_permit_checks_exact_instance(self):
        self.scoped_nvme_lower('copied-instance')

    def test_nvme_scoped_permit_checks_exact_ci(self):
        self.scoped_nvme_lower('copied-ci')

    def test_nvme_scoped_permit_never_authorizes_disconnect(self):
        self.scoped_nvme_lower('wrong-action')

    def non_nvme_handoff_refusal(self, failure, protocol='iscsi'):
        reached = []
        def handoff(call, driver, api):
            original = call.scope.snapshot
            selected_call = copy.copy(call) if failure == 'copied-call' else call
            selected_driver = copy.copy(driver) if failure == 'copied-driver' else driver
            selected_context = call.context.elevated() if failure == 'copied-context' else call.context
            if failure == 'changed-ci':
                call.connection['data']['volume_id'] = uuids.foreign_volume
            if failure == 'wrong-api':
                from nova.virt.libvirt.storage_adapters import CinderAPI
                api = CinderAPI(object(), call.scope)
            if failure == 'bdm-drift':
                from nova.db.main import models
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(
                        dict(volume_size=99))
            endpoint = objects.InstanceDeviceMutation.ordinary_scoped_attach_current
            def observe(*args):
                reached.append('current')
                result = endpoint(*args)
                if failure == 'current-loss':
                    raise TimeoutError('current reply lost after observation')
                return result
            with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_scoped_attach_current', side_effect=observe):
                name = ('take_nvme_connection' if protocol == 'nvmeof'
                        else 'take_non_nvme_connection')
                if failure == 'wrong-entry':
                    name = ('take_non_nvme_connection' if protocol == 'nvmeof'
                            else 'take_nvme_connection')
                if failure == 'repeated':
                    self.assertIs(call.connection, getattr(call, name)(
                        driver, call.context, call.instance, call.bdm, api))
                    reached.append('consumed')
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                    getattr(selected_call, name), selected_driver, selected_context,
                    call.instance, call.bdm, api)
            self.assertTrue(call.scope.uncertain)
            self.assertEqual(original, call.scope.snapshot)
            call.guard.require_driver(call.driver)
            if failure == 'bdm-drift':
                # Restore the test fixture only; no production cleanup/retry.
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(
                        dict(volume_size=None))
            reached.append('refused')
        self.scoped_discovery(protocol=protocol, after_discovery=handoff)
        expected = ['current'] if failure in ('bdm-drift', 'current-loss', 'repeated') else []
        if failure == 'repeated': expected.append('consumed')
        self.assertEqual(expected + ['refused'], reached)

    def test_non_nvme_handoff_rejects_copied_driver(self):
        self.non_nvme_handoff_refusal('copied-driver')

    def test_non_nvme_handoff_rejects_copied_call(self):
        self.non_nvme_handoff_refusal('copied-call')

    def test_non_nvme_handoff_rejects_changed_ci_before_current(self):
        self.non_nvme_handoff_refusal('changed-ci')

    def test_non_nvme_handoff_rejects_copied_context(self):
        self.non_nvme_handoff_refusal('copied-context')

    def test_non_nvme_handoff_rejects_wrong_raw_api(self):
        self.non_nvme_handoff_refusal('wrong-api')

    def test_non_nvme_handoff_rechecks_actual_bdm_after_md_ack(self):
        self.non_nvme_handoff_refusal('bdm-drift')

    def test_non_nvme_handoff_reply_loss_cannot_retry(self):
        self.non_nvme_handoff_refusal('current-loss')

    def test_non_nvme_handoff_is_consumed_once(self):
        self.non_nvme_handoff_refusal('repeated')

    def test_nvme_handoff_refuses_copied_driver(self):
        self.non_nvme_handoff_refusal('copied-driver', protocol='nvmeof')

    def test_nvme_handoff_refuses_copied_call(self):
        self.non_nvme_handoff_refusal('copied-call', protocol='nvmeof')

    def test_nvme_handoff_refuses_changed_ci(self):
        self.non_nvme_handoff_refusal('changed-ci', protocol='nvmeof')

    def test_nvme_handoff_checks_actual_bdm(self):
        self.non_nvme_handoff_refusal('bdm-drift', protocol='nvmeof')

    def test_nvme_handoff_current_loss_cannot_retry(self):
        self.non_nvme_handoff_refusal('current-loss', protocol='nvmeof')

    def test_nvme_handoff_is_consumed_once(self):
        self.non_nvme_handoff_refusal('repeated', protocol='nvmeof')

    def test_nvme_selection_cannot_use_non_nvme_continuation(self):
        self.non_nvme_handoff_refusal('wrong-entry', protocol='nvmeof')

    def test_non_nvme_selection_cannot_keep_nvme_authority(self):
        self.non_nvme_handoff_refusal('wrong-entry')

    def test_non_nvme_handoff_current_uses_actual_ovo_wire(self):
        reached = []
        def handoff(call, driver, api):
            wire = self.wire()
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                self.assertIs(call.connection, call.take_non_nvme_connection(
                    driver, call.context, call.instance, call.bdm, api))
            self.assertTrue(wire.calls)
            reached.append('wire-current')
        self.scoped_discovery(after_discovery=handoff)
        self.assertEqual(['wire-current'], reached)

    def scoped_scsi_crypto(self, protocol='iscsi', failure=None, kind='retained', encrypted=True,
                          native_body=False):
        import fixtures
        from types import SimpleNamespace
        from os_brick import utils as brick_utils
        from os_brick.initiator.connectors import fibre_channel, iscsi
        from nova.compute import volume_secret_contract
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
        from nova.privsep import ordinary_nvme_crypto as privileged
        from nova.privsep import ordinary_nvme_header as header
        from nova.virt.libvirt import driver as module
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        from lxml import etree
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')
        if native_body: self.flags(volume_use_multipath=False, group='libvirt')
        data = dict(volume_id=uuids.volume, encrypted=encrypted, target_lun=7)
        data.update(dict(target_iqn='iqn.2024-01.test:volume', target_portal='192.0.2.70:3260')
                    if protocol == 'iscsi' else dict(target_wwn=['5006016843e00abc']))
        self.patch(self, 'connection', lambda protocol: dict(driver_volume_type=protocol,
            serial=uuids.volume, data=copy.deepcopy(data)))
        events = []
        def connect(call, driver, api):
            import traceback
            from testtools import content
            original_failed, first = call._failed, []
            def failed():
                if not first:
                    first.append(traceback.format_exc())
                    self.addDetail('scsi-first-error', content.text_content(first[0]))
                return original_failed()
            call._failed = failed
            ci = call.take_non_nvme_connection(driver, call.context, call.instance, call.bdm, api)
            raw, link = '/dev/sda', brick_utils._symlink_name_from_device_path('/dev/sda')
            result = dict(path=raw, type='block')
            if protocol == 'fibre_channel' and not native_body: result['multipath_id'] = 'actual-fc-id'
            ready = SelectedHeaderTest().scsi_ready()
            ready['mapping'] = storage_contract.connection_mapping(ci)
            ready['evidence']['protocol'] = protocol
            ready['evidence']['graph']['transport'] = copy.deepcopy(ready['mapping']['paths'][0])
            publication = dict(path=link, resolved=raw, device=copy.deepcopy(ready['source']['device']),
                source=dict(dev=1, ino=3, mode=0o120777, target=raw))
            secret = mock.Mock()
            secret.UUIDString.return_value = uuids.secret
            secret.usageType.return_value = fakelibvirt.VIR_SECRET_USAGE_TYPE_VOLUME
            secret.usageID.return_value = uuids.volume
            secret.XMLDesc.return_value = volume_secret_contract.secret_xml(uuids.secret, uuids.volume)
            defined = [kind == 'retained']
            absent = fakelibvirt.make_libvirtError(fakelibvirt.libvirtError, 'absent',
                error_code=fakelibvirt.VIR_ERR_NO_SECRET)
            connection = SimpleNamespace(secretLookupByUsage=mock.Mock(),
                secretLookupByUUIDString=mock.Mock())
            def by_uuid(*args):
                if not defined[0]: raise absent
                return secret
            def lookup(*args):
                events.append('secret')
                if failure == 'secret-loss': raise TimeoutError('secret lookup reply lost')
                return by_uuid(*args)
            connection.secretLookupByUsage.side_effect = lookup
            connection.secretLookupByUUIDString.side_effect = by_uuid
            metadata = dict(provider='luks', control_location='back-end', encryption_key_id=uuids.key)
            if kind == 'noop': metadata['provider'] = 'luks2'
            external = kind.startswith('external-')
            if external:
                metadata.update(provider=kind.removeprefix('external-'), control_location='front-end')
            def get_metadata(context, volume):
                self.assertIs(call.context, context)
                self.assertEqual(uuids.volume, volume)
                self.assertEqual(1, call.scope._workers)
                events.append('metadata')
                return metadata
            key = mock.Mock(id=uuids.key)
            key.get_encoded.return_value = b'scsi-test-key'
            def get_key(*args):
                events.append('key')
                self.assertEqual(1, call.scope._workers)
                if failure == 'key-loss': raise TimeoutError('key reply lost')
                return key
            key_backend = SimpleNamespace(get=mock.Mock(side_effect=get_key))
            capacity = ready['evidence']['graph']['sectors'] * 512
            proof = dict(version=2, ready=copy.deepcopy(ready), capacity=capacity,
                kind='luks1', signature='luks1', offsets=[], uuid=uuids.header,
                header=OrdinaryLuksTest().parse(capacity=capacity, encryption=metadata))
            if kind == 'external-luks2':
                proof.update(kind='recognized_header', signature='luks2',
                             offsets=[0], uuid=None, header=None)
            def inspect_header(path, before, options):
                self.assertEqual((raw, ready), (path, before))
                events.append('header')
                current = copy.deepcopy(proof)
                if failure == 'header-drift' and events.count('header') == 2:
                    current['uuid'] = uuids.other_header
                return current
            def define(xml):
                events.append('define')
                defined[0] = True
                secret.XMLDesc.return_value = xml
                secret.UUIDString.return_value = etree.fromstring(xml.encode()).findtext('uuid')
                if failure == 'define-loss': raise TimeoutError('definition reply lost')
                return secret
            def value(secret_value):
                events.append('value')
                self.assertEqual(b'scsi-test-key'.hex(), secret_value)
                if failure == 'value-loss': raise TimeoutError('value reply lost')
                return 0
            connection.secretDefineXML = mock.Mock(side_effect=define)
            secret.setValue.side_effect = value
            profile = {'version': 1}
            names = [link.rsplit('/', 1)[-1]]
            if protocol == 'fibre_channel' and not native_body: names.append('actual-fc-id')
            names.append('crypt-' + names[0])
            paths = dict(version=1, source=copy.deepcopy(publication),
                         candidates=[dict(device=None) for name in names])
            mapping = dict(mapping=dict(name=names[-1], number=[253, 0]))
            expected_header = dict(version=2, ready=ready, capacity=capacity,
                format=metadata['provider'], header={'fixture': 'qualified'}, uuid=uuids.header)
            def projected(qualified, observed, encryption):
                self.assertEqual((profile, ready, metadata), (qualified, observed, encryption))
                events.append('external-header')
                return copy.deepcopy(expected_header)
            def open_mapping(qualified, request, expected, encryption, passphrase):
                self.assertEqual((profile, expected_header, metadata), (qualified, expected, encryption))
                self.assertEqual((raw, names[-1]), (request['path'], request['name']))
                self.assertEqual(b'scsi-test-key'.hex(), passphrase)
                events.append('open')
                if failure == 'open-loss': raise TimeoutError('open reply lost')
                return copy.deepcopy(mapping)
            def unlink_crypto(*args):
                events.append('unlink')
                if failure == 'unlink-loss': raise TimeoutError('unlink reply lost')
                return dict(path=link, source=None, device=None, resolved=link)
            def publish_crypto(*args):
                events.append('crypt-link')
                if failure == 'crypto-link-loss': raise TimeoutError('crypto link reply lost')
                return dict(path=link, source=dict(target='/dev/mapper/' + names[-1]), device=dict(number=[253, 0]))
            testcase = self
            def lower(self, connection_properties):
                properties = connection_properties
                testcase.assertIs(call.scope, self._mutation_scope)
                if failure == 'malformed-encrypted':
                    events.append('lower')
                    raise AssertionError('malformed encryption reached connector')
                if encrypted or protocol == 'fibre_channel': testcase.assertIsNot(ci['data'], properties)
                elif not native_body: testcase.assertIs(ci['data'], properties)
                expected_properties = dict(data, encrypted=False)
                if native_body and protocol == 'fibre_channel':
                    expected_properties['targets'] = [(data['target_wwn'][0], data['target_lun'])]
                testcase.assertEqual(expected_properties, properties)
                testcase.assertIs(encrypted, ci['data']['encrypted'])
                events.append('lower')
                if failure == 'lower-loss': raise TimeoutError('lower reply lost')
                return result
            def observe(path, mapping):
                self.assertEqual((raw, ready['mapping']), (path, mapping))
                events.append('ready')
                current = copy.deepcopy(ready)
                if failure == 'wrong-source': current['source']['path'] = '/dev/sdb'
                return current
            def publish(observed):
                self.assertEqual(ready, observed)
                events.append('publish')
                if failure == 'publish-loss': raise TimeoutError('link reply lost')
                return copy.deepcopy(publication)
            connector = iscsi.ISCSIConnector if protocol == 'iscsi' else fibre_channel.FibreChannelConnector
            with contextlib.ExitStack() as native_patches, \
                    mock.patch.object(call.driver._host, 'get_connection', return_value=connection), \
                    mock.patch.object(call.driver._host, 'find_secret', side_effect=AssertionError('weak secret lookup')), \
                    mock.patch.object(call.volume_api, 'get_volume_encryption_metadata', side_effect=get_metadata), \
                    mock.patch.object(module.key_manager, 'API', return_value=key_backend), \
                    mock.patch.object(header, 'ready', side_effect=AssertionError('NVMe readiness for SCSI')), \
                    mock.patch.object(header, 'inspect_scsi', side_effect=inspect_header), \
                    mock.patch.object(header, 'ready_scsi', side_effect=observe), \
                    mock.patch.object(privileged, 'candidate', return_value=profile), \
                    mock.patch.object(privileged, 'paths_scsi', return_value=paths), \
                    mock.patch.object(privileged, 'mapping', return_value=None), \
                    mock.patch.object(privileged, 'scsi_header', side_effect=projected), \
                    mock.patch.object(privileged, 'scsi_plain', side_effect=projected), \
                    mock.patch.object(privileged, 'open_mapping_scsi', side_effect=open_mapping), \
                    mock.patch.object(privileged, 'unlink_scsi_link', side_effect=unlink_crypto), \
                    mock.patch.object(privileged, 'publish_scsi_link', side_effect=publish_crypto), \
                    mock.patch.object(privileged, 'prepare_scsi_link', side_effect=publish):
                if native_body:
                    from nova.virt.libvirt import storage_adapters
                    from os_brick.privileged import rootwrap
                    if protocol == 'iscsi':
                        native_patches.enter_context(mock.patch.object(connector, '_connect_single_volume', new=lower))
                    else:
                        from os_brick.initiator import linuxfc
                        hbas = [dict(host_device='host3', node_name='5006016843e00001',
                                     port_name='5006016843e00002', pci_name='0000:01:00.0')]
                        def fc_paths(self, connection_properties, hbas):
                            lower(self, connection_properties)
                            return [raw]
                        exists, realpath = fibre_channel.os.path.exists, fibre_channel.os.path.realpath
                        native_patches.enter_context(mock.patch.object(connector, '_get_possible_volume_paths', new=fc_paths))
                        native_patches.enter_context(mock.patch.object(linuxfc.LinuxFibreChannel,
                            'get_fc_hbas_info', return_value=hbas))
                        native_patches.enter_context(mock.patch.object(connector, 'check_valid_device', return_value=True))
                        native_patches.enter_context(mock.patch.object(fibre_channel.os.path, 'exists',
                            side_effect=lambda path: True if path == raw else exists(path)))
                        native_patches.enter_context(mock.patch.object(fibre_channel.os.path, 'realpath',
                            side_effect=lambda path: raw if path == raw else realpath(path)))
                        native_patches.enter_context(mock.patch.object(storage_adapters._StorageSCSI,
                            'get_scsi_wwn', return_value='actual-scsi-wwn'))
                    native_patches.enter_context(mock.patch.object(storage_adapters._StorageSCSI,
                        'is_multipath_running', return_value=True))
                    generic_link = native_patches.enter_context(mock.patch.object(rootwrap, 'link_root',
                        side_effect=AssertionError('generic encrypted link')))
                    cleanup = mock.Mock(side_effect=AssertionError('unowned cleanup'))
                    disconnect = mock.Mock(side_effect=AssertionError('unowned disconnect'))
                    def forbidden_cleanup(self, connection_properties, ips_iqns_luns=None,
                                          force=False, ignore_errors=False, device_info=None,
                                          is_disconnect_call=False):
                        return cleanup()
                    def forbidden_disconnect(self, connection_properties, device_info=None,
                                             force=False, ignore_errors=False):
                        return disconnect()
                    if protocol == 'iscsi':
                        native_patches.enter_context(mock.patch.object(connector, '_cleanup_connection', new=forbidden_cleanup))
                    native_patches.enter_context(mock.patch.object(connector, 'disconnect_volume', new=forbidden_disconnect))
                else:
                    native_patches.enter_context(mock.patch.object(connector, 'connect_volume', new=lower))
                def perform():
                    driver._connect_volume(call.context, ci, call.instance, encryption=None)
                    before, after = call.native_realization()
                    self.assertEqual(data, before['data'])
                    expected = dict(data, device_path=link if encrypted else raw)
                    if protocol == 'fibre_channel' and not native_body: expected['multipath_id'] = 'actual-fc-id'
                    self.assertEqual(expected, after['data'])
                    self.assertEqual(raw, result['path'])
                    if native_body and protocol == 'fibre_channel':
                        self.assertEqual(dict(path=raw, type='block', scsi_wwn='actual-scsi-wwn'),
                                         call._lower_result_snapshot)
                    self.assertIsNone(self.bdm().connection_info)
                    events.append('realized')
                if failure:
                    expected_error = TimeoutError if failure == 'lower-loss' else exception.OrdinaryNVMeConsumerIncomplete
                    if native_body and protocol == 'iscsi' and failure == 'lower-loss':
                        expected_error = exception.DeviceMutationConflict
                    self.assertRaises(expected_error, perform)
                else:
                    perform()
                if native_body:
                    generic_link.assert_not_called()
                    cleanup.assert_not_called()
                    disconnect.assert_not_called()
            self.assertEqual(bool(failure), call.scope.uncertain)
            secret.undefine.assert_not_called()
            if kind in ('retained', 'noop'): secret.setValue.assert_not_called()
        self.scoped_discovery(protocol=protocol, after_discovery=connect)
        if failure == 'malformed-encrypted':
            self.assertEqual([], events)
            return
        if not encrypted:
            self.assertEqual(['lower', 'secret', 'realized'], events)
            return
        expected = ['lower']
        if failure != 'lower-loss':
            expected.append('ready')
            if failure != 'wrong-source':
                expected.append('publish')
                if failure != 'publish-loss':
                    expected.append('secret')
                    if kind != 'retained' and failure != 'secret-loss':
                        expected.append('metadata')
                        if kind.startswith('external-'):
                            expected += ['ready']
                            if kind != 'external-plain': expected += ['ready', 'header']
                            expected += ['external-header', 'key', 'open']
                            if failure != 'open-loss':
                                expected.append('unlink')
                                if failure != 'unlink-loss': expected.append('crypt-link')
                        elif kind != 'noop':
                            expected += ['ready', 'header', 'key']
                            if failure != 'key-loss':
                                expected += ['ready', 'header']
                                if failure != 'header-drift':
                                    expected += ['secret', 'define']
                                    if failure != 'define-loss': expected += ['secret', 'value']
                    if not failure: expected.append('realized')
        self.assertEqual(expected, events)

    def test_scoped_iscsi_encrypted_result_binds_raw_link_and_retained_secret(self):
        self.scoped_scsi_crypto()

    def test_scoped_fc_encrypted_result_preserves_actual_multipath_id(self):
        self.scoped_scsi_crypto('fibre_channel')

    def test_scoped_scsi_plaintext_none_metadata_uses_strict_secret_lookup(self):
        self.scoped_scsi_crypto(kind='plaintext', encrypted=False)

    def test_scoped_scsi_existing_secret_precedes_false_encrypted_marker(self):
        self.scoped_scsi_crypto(encrypted=False)

    def test_scoped_scsi_string_encrypted_marker_refuses_before_lower(self):
        self.scoped_scsi_crypto(encrypted='true', failure='malformed-encrypted')

    def test_scoped_scsi_integer_encrypted_marker_refuses_before_lower(self):
        self.scoped_scsi_crypto(encrypted=1, failure='malformed-encrypted')

    def test_scoped_iscsi_actual_connector_body_uses_private_plaintext_copy(self):
        self.scoped_scsi_crypto(native_body=True)

    def test_scoped_iscsi_actual_connector_loss_never_cleans_connection(self):
        self.scoped_scsi_crypto(native_body=True, failure='lower-loss')

    def test_scoped_fc_actual_connector_normalizes_only_private_properties(self):
        self.scoped_scsi_crypto(protocol='fibre_channel', native_body=True)

    def test_scoped_fc_actual_plaintext_connector_preserves_cinder_properties(self):
        self.scoped_scsi_crypto(protocol='fibre_channel', native_body=True, kind='plaintext', encrypted=False)

    def test_scoped_fc_actual_connector_loss_never_disconnects(self):
        self.scoped_scsi_crypto(protocol='fibre_channel', native_body=True, failure='lower-loss')

    def test_scoped_iscsi_native_luks1_uses_graph_bound_header_and_new_secret(self):
        self.scoped_scsi_crypto(kind='native')

    def test_scoped_fc_native_luks1_uses_graph_bound_header_and_new_secret(self):
        self.scoped_scsi_crypto('fibre_channel', kind='native')

    def test_scoped_scsi_backend_non_native_metadata_remains_noop(self):
        self.scoped_scsi_crypto(kind='noop')

    def test_scoped_iscsi_external_luks2_uses_same_raw_graph_and_link(self):
        self.scoped_scsi_crypto(kind='external-luks2')

    def test_scoped_fc_external_plain_uses_same_raw_graph_and_link(self):
        self.scoped_scsi_crypto('fibre_channel', kind='external-plain')

    def test_scoped_scsi_native_header_drift_never_defines_secret(self):
        self.scoped_scsi_crypto(kind='native', failure='header-drift')

    def test_scoped_scsi_native_key_loss_never_defines_secret(self):
        self.scoped_scsi_crypto(kind='native', failure='key-loss')

    def test_scoped_scsi_native_define_loss_never_sets_value_or_cleans(self):
        self.scoped_scsi_crypto(kind='native', failure='define-loss')

    def test_scoped_scsi_native_value_loss_never_repeats_or_cleans(self):
        self.scoped_scsi_crypto(kind='native', failure='value-loss')

    def test_scoped_scsi_encrypted_lower_loss_never_publishes_or_reads_secret(self):
        self.scoped_scsi_crypto(failure='lower-loss')

    def test_scoped_scsi_encrypted_wrong_source_never_publishes(self):
        self.scoped_scsi_crypto(failure='wrong-source')

    def test_scoped_scsi_encrypted_publication_loss_never_reads_secret(self):
        self.scoped_scsi_crypto(failure='publish-loss')

    def test_scoped_scsi_encrypted_secret_loss_never_cleans_or_repeats(self):
        self.scoped_scsi_crypto(failure='secret-loss')

    def absent_secret_connection(self, observe=None, libvirt_fixture=False):
        from types import SimpleNamespace
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.fixtures import libvirt as fakelibvirt
        if libvirt_fixture: self.useFixture(nova_fixtures.LibvirtFixture())
        absent = fakelibvirt.make_libvirtError(fakelibvirt.libvirtError, 'absent',
            error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        def lookup(usage, volume):
            self.assertEqual((fakelibvirt.VIR_SECRET_USAGE_TYPE_VOLUME, uuids.volume),
                             (usage, volume))
            if observe is not None: observe()
            raise absent
        return SimpleNamespace(secretLookupByUsage=mock.Mock(side_effect=lookup))

    def scoped_scsi_realization(self, protocol='iscsi', failure=None, stage=False, stage_failure=None,
                                body=False, completion_failure=None, metadata=False):
        from os_brick.initiator.connectors import fibre_channel, iscsi
        from oslo_serialization import jsonutils
        from nova.virt.libvirt.volume import fibrechannel as volume_fc
        from nova.virt.libvirt.volume import iscsi as volume_iscsi
        reached = []
        def connect(call, driver, api):
            ci = call.connection if body else call.take_non_nvme_connection(
                driver, call.context, call.instance, call.bdm, api)
            result = dict(path='/dev/exact-returned-device', type='block')
            if protocol == 'fibre_channel': result['multipath_id'] = 'actual-returned-multipath'
            testcase = self
            def lower(self, connection_properties):
                testcase.assertIs(call.scope, self._mutation_scope)
                if protocol == 'fibre_channel':
                    testcase.assertIsNot(ci['data'], connection_properties)
                    testcase.assertEqual(ci['data'], connection_properties)
                else:
                    testcase.assertIs(ci['data'], connection_properties)
                testcase.assertEqual(2, call.scope._workers)
                reached.append('lower-connect')
                if failure == 'lower-loss': raise TimeoutError('lower connect reply lost')
                if failure == 'wrong-result': result['path'] = '/tmp/unrelated-path'
                if failure == 'changed-discovery': connection_properties['volume_id'] = uuids.foreign_volume
                return result
            connector = iscsi.ISCSIConnector if protocol == 'iscsi' else fibre_channel.FibreChannelConnector
            backend = volume_iscsi.LibvirtISCSIVolumeDriver if protocol == 'iscsi' else volume_fc.LibvirtFibreChannelVolumeDriver
            original = backend.connect_volume
            def upper(volume_driver, connection_info, instance):
                original(volume_driver, connection_info, instance)
                if failure == 'changed-upper-path': connection_info['data']['device_path'] = '/dev/unrelated'
            def secret(*args):
                reached.append('secret-read')
                if failure == 'changed-result-after-lower': result['path'] = '/dev/unrelated'
                if failure == 'changed-ci-after-lower': ci['data']['device_path'] = '/dev/unrelated'
                return None
            with mock.patch.object(connector, 'connect_volume', new=lower), \
                    mock.patch.object(backend, 'connect_volume', new=upper), \
                    mock.patch.object(call.guard.native_host, 'get_connection',
                        return_value=self.absent_secret_connection(secret, libvirt_fixture=True)), \
                    mock.patch.object(call.guard.native_host, 'find_secret', side_effect=AssertionError('weak lookup')):
                if body:
                    from nova.compute import device_mutation_repository as repository
                    from nova.db.main import models
                    def attach(actual_driver, context, connection_info, instance, mountpoint,
                               disk_bus=None, device_type=None, encryption=None):
                        self.assertIs(driver, actual_driver)
                        self.assertIs(call.context, context)
                        self.assertIs(call.connection, connection_info)
                        self.assertIs(call.instance, instance)
                        self.assertEqual((call.before['device_name'], call.before['disk_bus'], call.before['device_type']),
                                         (mountpoint, disk_bus, device_type))
                        reached.append('driver-attach-boundary')
                        actual_driver._connect_volume(context, connection_info, instance, encryption=encryption)
                        if metadata:
                            previous = instance.device_metadata
                            instance.obj_reset_changes(recursive=True)
                            instance.device_metadata = objects.InstanceDeviceMetadata(devices=[
                                objects.DiskMetadata(serial=uuids.volume, tags=['data'],
                                    bus=objects.PCIDeviceBus(address='0000:00:07.0'))])
                            call.scope.save_device_metadata(instance, previous)
                            call.scope.incoming_current(call.current_binding(), continuation=call)
                            reached.append('metadata-staged')
                    def complete(context, attachment):
                        self.assertIs(call.context, context)
                        self.assertEqual(call.before['attachment_id'], attachment)
                        self.assertEqual(2, call.scope._workers)
                        self.assertIn('bdm_connected', call.record['phases'][call.scope._phase]['local_receipts'])
                        reached.append('cinder-complete')
                        if completion_failure == 'loss': raise TimeoutError('complete effect; reply lost')
                    call.bdm._device_mutation_scope = call.scope
                    wire = self.wire()
                    write = repository.write_volume_attach_state
                    def write_bdm(*args, **kwargs):
                        saved = write(*args, **kwargs)
                        if completion_failure == 'stale-binding':
                            changed = copy.deepcopy(ci)
                            changed['data']['device_path'] = '/dev/changed-after-stage'
                            with db.get_context_manager(self.context).writer.using(self.context):
                                self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(
                                    dict(connection_info=jsonutils.dumps(changed)))
                            self.scoped_staged_expected = dict(call.before, connection_info=changed, volume_size=4)
                            reached.append('binding-drift')
                        return saved
                    with mock.patch.object(type(driver), 'attach_volume', new=attach), \
                            mock.patch.object(driver, 'get_volume_connector', side_effect=AssertionError('duplicate discovery')), \
                            mock.patch.object(call.volume_api, 'attachment_complete_once', side_effect=complete), \
                            mock.patch.object(repository, 'write_volume_attach_state', side_effect=write_bdm), \
                            mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                        arguments = (call.context, call.instance, copy.deepcopy(call.volume), api, driver, True)
                        if completion_failure in ('loss', 'stale-binding'):
                            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.bdm._do_attach, *arguments)
                            self.assertTrue(call.scope.uncertain)
                        else:
                            call.bdm._do_attach(*arguments)
                            self.assertTrue(call._cinder_complete)
                            # The decorator's final save sees the same committed BDM.
                            saved = call.scope.snapshot
                            call.bdm.save()
                            self.assertEqual(saved, call.scope.snapshot)
                            if completion_failure == 'repeat':
                                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                                    api.attachment_complete, call.context, call.before['attachment_id'])
                                self.assertTrue(call.scope.uncertain)
                    self.assertTrue(wire.calls)
                    if completion_failure != 'stale-binding':
                        self.scoped_staged_expected = dict(call.before, connection_info=copy.deepcopy(ci), volume_size=4)
                    if metadata:
                        self.assertEqual({'connector_selected', 'device_metadata_updated', 'bdm_connected'},
                            set(call.record['phases'][call.scope._phase]['local_receipts']))
                    if completion_failure:
                        reached.append('completion-refused')
                        return
                elif failure:
                    if failure == 'repeated':
                        driver._connect_volume(call.context, ci, call.instance, encryption={})
                    selected_driver = copy.copy(driver) if failure == 'copied-driver' else driver
                    expected_error = TimeoutError if failure == 'lower-loss' else exception.OrdinaryNVMeConsumerIncomplete
                    self.assertRaises(expected_error, selected_driver._connect_volume,
                                      call.context, ci, call.instance, encryption={})
                    self.assertTrue(call.scope.uncertain)
                    reached.append('refused')
                    return
                else:
                    driver._connect_volume(call.context, ci, call.instance, encryption={})
            discovery, realized = call.native_realization()
            self.assertNotIn('device_path', discovery['data'])
            self.assertEqual(result['path'], realized['data']['device_path'])
            if protocol == 'fibre_channel':
                self.assertEqual(result['multipath_id'], realized['data']['multipath_id'])
            self.assertEqual(ci, realized)
            self.assertEqual(call.scope.grant, call.record['phases'][call.scope._phase]['grant'])
            reached.append('realized')
            if stage:
                from nova.compute import device_mutation_repository as repository
                call.bdm._device_mutation_scope = call.scope
                call.bdm['connection_info'] = ci
                call.bdm.volume_size = 4
                if stage_failure == 'ci-substitution':
                    call.bdm['connection_info'] = copy.deepcopy(ci)
                    call.bdm['connection_info']['data']['device_path'] = '/dev/unrelated'
                if stage_failure == 'wrong-size': call.bdm.volume_size = 5
                wire = self.wire()
                before = call.scope.snapshot
                write = repository.write_volume_attach_state
                def writer(*args, **kwargs):
                    saved = write(*args, **kwargs)
                    reached.append('bdm-committed')
                    if stage_failure == 'committed-loss': raise TimeoutError('BDM committed; response lost')
                    if stage_failure == 'missing-receipt': return before
                    return saved
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', True), \
                        mock.patch.object(repository, 'write_volume_attach_state', side_effect=writer):
                    if stage_failure:
                        error = TimeoutError if stage_failure == 'committed-loss' else exception.DeviceMutationConflict
                        self.assertRaises(error, call.bdm.save)
                        self.assertTrue(call.scope.uncertain)
                        self.assertRaises(exception.DeviceMutationConflict, call.bdm.save)
                        if stage_failure in ('committed-loss', 'missing-receipt'):
                            self.scoped_staged_expected = dict(call.before, connection_info=realized, volume_size=4)
                            self.assertEqual(before, call.scope.snapshot)
                        else:
                            # The rejection must occur before any writer.
                            self.assertNotIn('bdm-committed', reached)
                            call.bdm.volume_size = call.before['volume_size']
                        reached.append('bdm-refused')
                        return
                    call.bdm.save()
                    saved = call.scope.snapshot
                    call.scope.incoming_current(call.current_binding(), continuation=call)
                    call.bdm.save()
                self.assertTrue(wire.calls)
                self.assertEqual(saved, call.scope.snapshot)
                self.assertEqual({'connector_selected', 'bdm_connected'},
                    set(saved['phases'][call.scope._phase]['local_receipts']))
                self.assertEqual(realized, jsonutils.loads(self.bdm().connection_info))
                self.scoped_staged_expected = dict(call.before, connection_info=realized, volume_size=4)
                reached.append('bdm-staged-once')
        with mock.patch.dict(original.REQUEST, tag='data' if metadata else original.REQUEST['tag']):
            self.scoped_discovery(protocol=protocol, after_discovery=connect)
        expected = [] if failure == 'copied-driver' else ['lower-connect']
        if body: expected.insert(0, 'driver-attach-boundary')
        if failure in (None, 'changed-result-after-lower', 'changed-ci-after-lower', 'repeated'):
            expected.append('secret-read')
        if metadata: expected.append('metadata-staged')
        if completion_failure == 'stale-binding': expected.append('binding-drift')
        elif body: expected.append('cinder-complete')
        expected.append('completion-refused' if completion_failure else ('refused' if failure else 'realized'))
        if stage:
            if stage_failure in ('committed-loss', 'missing-receipt'): expected.append('bdm-committed')
            elif stage_failure is None: expected.extend(['bdm-committed', 'bdm-committed'])
            expected.append('bdm-refused' if stage_failure else 'bdm-staged-once')
        self.assertEqual(expected, reached)

    def test_scoped_iscsi_realization_uses_actual_volume_helper_result(self):
        self.scoped_scsi_realization()

    def test_scoped_fc_realization_binds_actual_returned_multipath_id(self):
        self.scoped_scsi_realization(protocol='fibre_channel')

    def test_scoped_lower_reply_loss_stops_before_crypto(self):
        self.scoped_scsi_realization(failure='lower-loss')

    def test_scoped_lower_wrong_result_stops_before_crypto(self):
        self.scoped_scsi_realization(failure='wrong-result')

    def test_scoped_lower_changed_discovery_stops_before_crypto(self):
        self.scoped_scsi_realization(failure='changed-discovery')

    def test_scoped_upper_wrong_path_stops_before_crypto(self):
        self.scoped_scsi_realization(failure='changed-upper-path')

    def test_scoped_lower_result_drift_prevents_realization(self):
        self.scoped_scsi_realization(failure='changed-result-after-lower')

    def test_scoped_final_ci_drift_prevents_realization(self):
        self.scoped_scsi_realization(failure='changed-ci-after-lower')

    def test_scoped_lower_cannot_repeat_connect(self):
        self.scoped_scsi_realization(failure='repeated')

    def test_scoped_lower_rejects_copied_driver_before_effect(self):
        self.scoped_scsi_realization(failure='copied-driver')

    def test_scoped_actual_realization_stages_bdm_once_through_ovo(self):
        self.scoped_scsi_realization(stage=True)

    def test_scoped_realization_bdm_committed_reply_loss_stops_original_scope(self):
        self.scoped_scsi_realization(stage=True, stage_failure='committed-loss')

    def test_scoped_realization_bdm_reply_requires_receipt_before_next_effect(self):
        self.scoped_scsi_realization(stage=True, stage_failure='missing-receipt')

    def test_scoped_realization_bdm_substituted_ci_stops_before_writer(self):
        self.scoped_scsi_realization(stage=True, stage_failure='ci-substitution')

    def test_scoped_realization_bdm_size_drift_stops_before_writer(self):
        self.scoped_scsi_realization(stage=True, stage_failure='wrong-size')

    def test_scoped_original_bdm_body_uses_discovery_once_and_completes(self):
        self.scoped_scsi_realization(body=True)

    def test_scoped_original_bdm_cinder_reply_loss_preserves_connection(self):
        self.scoped_scsi_realization(body=True, completion_failure='loss')

    def test_scoped_original_bdm_cinder_completion_cannot_repeat(self):
        self.scoped_scsi_realization(body=True, completion_failure='repeat')

    def test_scoped_original_bdm_drift_prevents_cinder_completion(self):
        self.scoped_scsi_realization(body=True, completion_failure='stale-binding')

    def test_scoped_original_bdm_metadata_prefix_survives_stage_and_completion(self):
        self.scoped_scsi_realization(body=True, metadata=True)

    @contextlib.contextmanager
    def scoped_nfs_guest_backend(self, call, reached, needed=False, kernel_policy=False):
        import os
        import fixtures
        from nova.privsep import ordinary_nfs_graph
        from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsPinnedABI
        from nova.virt.libvirt.volume import mount, nfs
        self.flags(nfs_mount_point_base=self.useFixture(fixtures.TempDir()).path,
                   nfs_mount_options=None, group='libvirt')
        backend = nfs.LibvirtNFSVolumeDriver(None)
        path = backend._get_device_path(call.connection)
        os.mkdir(os.path.dirname(path))
        with open(path, 'wb') as stream:
            stream.truncate(1024 ** 2)
        abi = self.useFixture(NfsPinnedABI())
        self.nfs_pinned_abi = abi
        mounted = abi.mount(os.path.dirname(path), call.connection['data']['export'])
        if kernel_policy:
            abi.negotiated_policy(os.path.dirname(path), kernel_policy if isinstance(kernel_policy, str) else '4.2')
        created = [not needed]
        self.nfs_effects = []
        def observe(source, fmt, expected):
            self.assertEqual((path, 'raw', mounted), (source, fmt, expected))
            self.assertEqual(0 if call.scope._settled else 2, call.scope._workers)
            if 'lower' not in reached:
                reached.append('lower')
            return ordinary_nfs_graph._observe_swap(source, fmt, expected)
        if needed:
            ScopedAttachDBTest.scoped_nfs_creation(self, call, backend, mounted, created, observe, None, defaults=needed == 'defaults')
        with ScopedAttachDBTest.restored_mount_manager(self), \
                mock.patch.object(mount, 'read_mount', new=lambda path: mounted if created[0] else None), \
                mock.patch.object(ordinary_nfs_graph, 'observe_swap', side_effect=observe), \
                mock.patch('nova.privsep.fs.mount', side_effect=AssertionError('generic mount')), \
                mock.patch('nova.privsep.fs.umount', side_effect=AssertionError('generic umount')):
            yield path

    def scoped_guest_attach(self, failure=None, protocol='iscsi', nfs_needed=False, running=True):
        from lxml import etree
        from os_brick.initiator.connectors import iscsi
        from nova.network import model as network_model
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.unit import fake_flavor
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.virt.libvirt import device_mutation as descriptors
        from nova.virt.libvirt import guest as guest_module
        self.useFixture(nova_fixtures.LibvirtFixture())
        before = '<domain type="kvm"><uuid>%s</uuid><name>instance</name><devices/></domain>' % uuids.instance
        xml = dict(config=before, live=before) if running else dict(config=before)
        baseline = descriptors.capture_unmanaged(uuids.instance, xml, running=running)
        reached = []
        def attach(call, driver, api):
            import traceback
            from testtools.content import text_content
            failed = call._failed
            failures = []
            def diagnostic_failure():
                failures.append(traceback.format_exc())
                self.addDetail('scoped-guest-failure-%d' % len(failures), text_content(failures[-1]))
                failed()
            self.enterContext(mock.patch.object(call, '_failed', side_effect=diagnostic_failure))
            instance = call.instance
            instance.image_ref, instance.system_metadata = '', {'image_architecture': 'x86_64'}
            instance.flavor = fake_flavor.fake_flavor_obj(self.context, vcpus=1, memory_mb=128, root_gb=0)
            instance.info_cache = objects.InstanceInfoCache(self.context, instance_uuid=instance.uuid,
                network_info=network_model.NetworkInfo())
            instance.obj_reset_changes(recursive=True)
            driver.disk_cachemodes = {}
            call.guard.native_host._supports_amd_sev = False
            domain = mock.Mock()
            domain.UUIDString.return_value = instance.uuid
            domain.info.return_value = (1 if running else 5, 128, 128, 1, 0)
            domain.ID.return_value = 1 if running else -1
            domain.isPersistent.return_value = True
            domain.XMLDesc.side_effect = lambda flags=0: xml[
                'config' if not running or flags & fakelibvirt.VIR_DOMAIN_XML_INACTIVE else 'live']
            source_attribute, source_path = 'dev', '/dev/exact-returned-device'
            if protocol == 'nfs':
                source_attribute = 'file'
                source_path = self.enterContext(self.scoped_nfs_guest_backend(call, reached, nfs_needed))
                original_rpc, rpc_active = call.scope._rpc, [False]
                @contextlib.contextmanager
                def nonrecursive_rpc():
                    self.assertFalse(rpc_active[0], 'NFS proof recursively entered the original RPC gate')
                    with original_rpc():
                        rpc_active[0] = True
                        try:
                            yield
                        finally:
                            rpc_active[0] = False
                self.enterContext(mock.patch.object(call.scope, '_rpc', new=nonrecursive_rpc))
            if failure == 'wrong-guest': domain.UUIDString.return_value = uuids.foreign_instance
            if failure == 'nonpersistent': domain.isPersistent.return_value = False
            if failure == 'baseline-drift': xml['config'] = before.replace('<name>instance</name>', '<name>changed</name>')
            def replace_nfs_file():
                import os
                replacement = source_path + '.replacement'
                with open(replacement, 'wb') as stream:
                    stream.truncate(1024 ** 2)
                os.replace(replacement, source_path)
            def send(text, flags=0):
                reached.append('guest')
                self.assertGreater(call.scope._workers, 1)
                expected_flags = fakelibvirt.VIR_DOMAIN_AFFECT_CONFIG
                if running:
                    expected_flags |= fakelibvirt.VIR_DOMAIN_AFFECT_LIVE
                self.assertEqual(expected_flags, flags)
                for name in xml:
                    if failure == 'missing-config' and name == 'config': continue
                    root, disk = etree.fromstring(xml[name]), etree.fromstring(text)
                    self.assertEqual(source_path, disk.find('source').get(source_attribute))
                    self.assertEqual(uuids.volume, disk.findtext('serial'))
                    etree.SubElement(disk, 'address', type='pci', domain='0x0000', bus='0x00', slot='0x04', function='0x0')
                    if name == 'live': disk.find('source').set('index', '17')
                    if failure == 'wrong-source': disk.find('source').set(source_attribute, '/dev/unrelated')
                    root.find('devices').append(disk)
                    xml[name] = etree.tostring(root).decode()
                if failure == 'nfs-file-after-guest': replace_nfs_file()
                if failure == 'guest-loss': raise TimeoutError('Guest changed; reply lost')
            domain.attachDeviceFlags.side_effect = send
            testcase = self
            def lower(self, connection_properties):
                testcase.assertIs(call.scope, self._mutation_scope)
                testcase.assertIs(call.connection['data'], connection_properties)
                reached.append('lower')
                if failure == 'pre-guest-drift':
                    xml['config'] = before.replace('<name>instance</name>', '<name>changed</name>')
                if failure == 'power-drift': domain.info.return_value = (5, 128, 128, 1, 0)
                if failure == 'bdm-drift':
                    from nova.db.main import models
                    with db.get_context_manager(call.context).writer.using(call.context):
                        call.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(dict(tag='foreign'))
                    testcase.scoped_staged_expected = dict(call.before, tag='foreign')
                return dict(path='/dev/exact-returned-device', type='block')
            def complete(context, attachment):
                self.assertIs(call.context, context)
                self.assertEqual(call.before['attachment_id'], attachment)
                reached.append('cinder')
                if failure == 'after-cinder-drift': xml['config'] = before
                if failure == 'nfs-file-after-cinder': replace_nfs_file()
            call.bdm._device_mutation_scope = call.scope
            wire = self.wire()
            with mock.patch.object(iscsi.ISCSIConnector, 'connect_volume', new=lower), \
                    mock.patch.object(call.guard.native_host, 'get_guest', return_value=guest_module.Guest(domain)), \
                    mock.patch.object(call.guard.native_host, 'get_connection',
                        return_value=self.absent_secret_connection()), \
                    mock.patch.object(call.volume_api, 'attachment_complete_once', side_effect=complete), \
                    mock.patch.object(driver, 'get_volume_connector', side_effect=AssertionError('duplicate discovery')), \
                    mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                args = (call.context, instance, copy.deepcopy(call.volume), api, driver, True)
                if failure:
                    if failure == 'repeat-guest':
                        call.bdm._do_attach(*args)
                        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, driver.attach_volume,
                            call.context, call.connection, instance, call.before['device_name'],
                            disk_bus=call.before['disk_bus'], device_type=call.before['device_type'], encryption={})
                    else:
                        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.bdm._do_attach, *args)
                    self.assertTrue(call.scope.uncertain)
                    if 'bdm_connected' in call.record['phases'][call.scope._phase]['local_receipts']:
                        self.scoped_staged_expected = dict(call.before, connection_info=copy.deepcopy(call.connection), volume_size=4)
                    else:
                        call.bdm.volume_size = call.before['volume_size']
                else:
                    call.bdm._do_attach(*args)
                    self.assertTrue(call._guest_complete)
                    self.assertTrue(call._metadata_complete)
                    self.assertTrue(call._cinder_complete)
                    saved = call.scope.snapshot
                    call.bdm.save()
                    self.assertEqual(saved, call.scope.snapshot)
                    self.scoped_staged_expected = dict(call.before, connection_info=copy.deepcopy(call.connection), volume_size=4)
            self.assertTrue(wire.calls)
        def running_fixture(row):
            from nova.db.main import models
            # The shared original fixture initializes config-only/stopped.
            # Model the chosen domain power state before publication.
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(
                    {'vm_state': 'active' if running else 'stopped'})
        with mock.patch.dict(original.BASELINE, baseline, clear=True):
            self.scoped_discovery(protocol=protocol, after_discovery=attach, before_seal=running_fixture)
        expected = ['lower', 'guest', 'cinder']
        if failure in ('wrong-guest', 'nonpersistent', 'baseline-drift'): expected = []
        elif failure in ('pre-guest-drift', 'power-drift', 'bdm-drift'): expected = ['lower']
        elif failure in ('guest-loss', 'missing-config', 'wrong-source', 'nfs-file-after-guest'): expected = ['lower', 'guest']
        self.assertEqual(expected, reached)
        if 'guest' in reached: self.assertNotEqual(before, xml['live' if running else 'config'])

    def test_scoped_actual_guest_indexed_live_and_config_before_cinder(self):
        self.scoped_guest_attach()

    def test_scoped_nfs_actual_guest_file_source_bdm_and_cinder(self):
        self.scoped_guest_attach(protocol='nfs')

    def test_scoped_nfs_needed_mount_actual_guest_file_source_bdm_and_cinder(self):
        self.scoped_guest_attach(protocol='nfs', nfs_needed=True)
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_actual_file_replacement_after_guest_prevents_bdm_and_cinder(self):
        self.scoped_guest_attach(protocol='nfs', failure='nfs-file-after-guest')

    def test_scoped_nfs_actual_file_replacement_after_cinder_retains_bdm_and_mount(self):
        self.scoped_guest_attach(protocol='nfs', failure='nfs-file-after-cinder')

    def test_scoped_nfs_actual_guest_reply_loss_retains_mount_without_cleanup(self):
        self.scoped_guest_attach(protocol='nfs', failure='guest-loss')

    def test_scoped_nfs_actual_guest_wrong_file_source_cannot_complete(self):
        self.scoped_guest_attach(protocol='nfs', failure='wrong-source')

    def test_scoped_nfs_stopped_guest_attaches_only_persistent_configuration(self):
        self.scoped_guest_attach(protocol='nfs', running=False)

    def test_scoped_nfs_stopped_guest_creates_mount_and_keeps_original_bdm_chain(self):
        self.scoped_guest_attach(protocol='nfs', nfs_needed=True, running=False)
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_actual_guest_committed_reply_loss_retains_original_scope(self):
        self.scoped_guest_attach(failure='guest-loss')

    def test_scoped_actual_guest_wrong_identity_stops_before_connect(self):
        self.scoped_guest_attach(failure='wrong-guest')

    def test_scoped_actual_guest_missing_persistent_stops_before_connect(self):
        self.scoped_guest_attach(failure='nonpersistent')

    def test_scoped_actual_guest_baseline_drift_stops_before_connect(self):
        self.scoped_guest_attach(failure='baseline-drift')

    def test_scoped_actual_guest_pre_send_xml_drift_stops_after_lower(self):
        self.scoped_guest_attach(failure='pre-guest-drift')

    def test_scoped_actual_guest_pre_send_bdm_drift_stops_after_lower(self):
        self.scoped_guest_attach(failure='bdm-drift')

    def test_scoped_actual_guest_power_drift_stops_before_send(self):
        self.scoped_guest_attach(failure='power-drift')

    def test_scoped_actual_guest_live_only_effect_cannot_complete(self):
        self.scoped_guest_attach(failure='missing-config')

    def test_scoped_actual_guest_wrong_source_cannot_complete(self):
        self.scoped_guest_attach(failure='wrong-source')

    def test_scoped_actual_guest_drift_after_cinder_retains_committed_bdm(self):
        self.scoped_guest_attach(failure='after-cinder-drift')

    def test_scoped_actual_guest_cannot_repeat_after_completion(self):
        self.scoped_guest_attach(failure='repeat-guest')

    def scoped_manager_entry(self, pipeline=False, foreign_pid=False, failure=None, guest=False):
        import contextlib
        from os_brick.initiator.connectors import iscsi
        from oslo_serialization import jsonutils
        from nova.compute import manager, ordinary_md_runtime as runtime
        from nova.compute import utils as compute_utils
        from nova.tests.unit.db.main import test_ordinary_nvme_legacy
        from nova.virt import block_device
        from nova.virt.libvirt import ordinary_scoped_attach as native
        from nova.virt.libvirt import storage_adapters
        from nova.volume import cinder
        self.capture_scope = True
        guest_xml = {}
        if guest:
            from lxml import etree
            from nova.db.main import models
            from nova.tests import fixtures as nova_fixtures
            from nova.tests.fixtures import libvirt as fakelibvirt
            from nova.virt.libvirt import device_mutation as descriptors
            from nova.virt.libvirt import guest as guest_module
            self.useFixture(nova_fixtures.LibvirtFixture())
            before = '<domain type="kvm"><uuid>%s</uuid><name>instance</name><devices/></domain>' % uuids.instance
            guest_xml.update(config=before, live=before)
            baseline = descriptors.capture_unmanaged(uuids.instance, guest_xml, running=True)
            def running_fixture(row):
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(dict(vm_state='active'))
            with mock.patch.dict(original.BASELINE, baseline, clear=True):
                row, grant = self.scoped(before_seal=running_fixture)
        else:
            row, grant = self.scoped()
        scope = self.live_scope
        guard = test_ordinary_nvme_legacy.LegacyDBTest.make_guard(self)
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata'])
        device = block_device.DriverVolumeBlockDevice(objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance))
        api = cinder.API(); guard._driver._volume_api = api
        driver = storage_adapters.driver_for_attach(guard._driver, scope)
        owned_api = storage_adapters.CinderAPI(api, scope)
        compute = object.__new__(manager.ComputeManager)
        compute.host, compute.driver, compute.volume_api = 'compute1', guard._driver, api
        state = runtime.State(); reached = []
        if guest:
            from nova.network import model as network_model
            from nova.tests.unit import fake_flavor
            instance.image_ref, instance.system_metadata = '', {'image_architecture': 'x86_64'}
            instance.flavor = fake_flavor.fake_flavor_obj(self.context, vcpus=1, memory_mb=128, root_gb=0)
            instance.info_cache = objects.InstanceInfoCache(self.context, instance_uuid=instance.uuid,
                network_info=network_model.NetworkInfo())
            instance.obj_reset_changes(recursive=True)
            driver.disk_cachemodes = {}
            guard.native_host._supports_amd_sev = False
            domain = mock.Mock()
            domain.UUIDString.return_value = instance.uuid
            domain.info.return_value = (1, 128, 128, 1, 0)
            domain.ID.return_value = 1
            domain.isPersistent.return_value = True
            domain.XMLDesc.side_effect = lambda flags=0: guest_xml['config' if flags & fakelibvirt.VIR_DOMAIN_XML_INACTIVE else 'live']
            def send(text, flags=0):
                reached.append('guest')
                self.assertGreater(scope._workers, 1)
                self.assertEqual(fakelibvirt.VIR_DOMAIN_AFFECT_CONFIG | fakelibvirt.VIR_DOMAIN_AFFECT_LIVE, flags)
                for name in guest_xml:
                    root, disk = etree.fromstring(guest_xml[name]), etree.fromstring(text)
                    self.assertEqual('/dev/manager-returned-device', disk.find('source').get('dev'))
                    etree.SubElement(disk, 'address', type='pci', domain='0x0000', bus='0x00', slot='0x04', function='0x0')
                    if name == 'live': disk.find('source').set('index', '17')
                    root.find('devices').append(disk)
                    guest_xml[name] = etree.tostring(root).decode()
                if failure == 'guest': raise TimeoutError('Guest committed; reply lost')
            domain.attachDeviceFlags.side_effect = send
        def notify(context, notified, host, **kwargs):
            reached.append('notify-' + kwargs['phase'])
            call = native.current_call(scope)
            self.assertIs(call.context, context)
            self.assertIsNot(self.context, context)
            self.assertIs(self.context, scope._context)
            self.assertIs(instance, notified)
            self.assertIs(device, scope._device)
            self.assertEqual(kwargs['phase'] != 'start', call._discovered)
            if failure == 'notify-' + kwargs['phase']: raise TimeoutError('notification reply lost')
        def volume(context, volume_id, **kwargs):
            self.assertIs(native.current_call(scope).context, context)
            reached.append('get-volume')
            if failure == 'get-volume': raise TimeoutError('volume read lost')
            return dict(id=volume_id, size=4, multiattach=False)
        def zone(*args, **kwargs):
            reached.append('availability-zone')
            if failure == 'availability-zone': raise TimeoutError('availability zone read lost')
        testcase = self
        def body(self, context, selected_instance, selected_volume, selected_api, selected_driver, do_driver_attach):
            testcase.assertIs(scope, self.scope)
            testcase.assertIs(context, self.context)
            testcase.assertIs(instance, selected_instance)
            testcase.assertIs(owned_api, selected_api)
            testcase.assertIs(driver, selected_driver)
            testcase.assertIs(True, do_driver_attach)
            testcase.assertTrue(self._decorator_entered)
            testcase.assertIs(scope, device._device_mutation_scope)
            reached.append('original-bdm-entry')
            raise TimeoutError('stop fixture before discovery/native effects')
        initialized = native.ScopedCall.__init__
        connector_result = {}
        def initialize(call, *args, **kwargs):
            from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
            initialized(call, *args, **kwargs)
            connector, unused = ordinary_connector_fixture.install(testcase, call, program=True)
            connector_result.update(connector)
        def export(context, attachment, received, mountpoint):
            call = native.current_call(scope)
            self.assertIs(call.context, context)
            self.assertEqual((uuids.attachment, connector_result, '/dev/vdb'), (attachment, received, mountpoint))
            reached.append('export')
            if failure == 'export': raise TimeoutError('export effect; reply lost')
            return dict(connection_info=self.connection('iscsi'))
        def driver_attach(actual, context, ci, instance, mountpoint, **kwargs):
            self.assertIs(driver, actual)
            reached.append('driver-boundary')
            actual._connect_volume(context, ci, instance, encryption=kwargs['encryption'])
        def lower(self, connection_properties):
            testcase.assertIs(scope, self._mutation_scope)
            reached.append('lower')
            return dict(path='/dev/manager-returned-device', type='block')
        def complete(context, attachment):
            self.assertIs(native.current_call(scope).context, context)
            self.assertEqual(uuids.attachment, attachment)
            if guest:
                self.assertTrue(native.current_call(scope)._guest_complete)
                self.assertTrue(native.current_call(scope)._metadata_complete)
            reached.append('cinder-complete')
            if failure == 'cinder-complete': raise TimeoutError('complete effect; reply lost')
        def usage(context, instance, event, **kwargs):
            self.assertIs(native.current_call(scope).context, context)
            reached.append('usage')
            if failure == 'usage': raise TimeoutError('usage notification reply lost')
        self.wire()
        with contextlib.ExitStack() as patches, mock.patch.object(runtime, 'STATE', state), \
                mock.patch.object(compute_utils, 'notify_about_volume_attach_detach', side_effect=notify), \
                mock.patch.object(api, 'get', side_effect=volume), \
                mock.patch.object(api, 'check_availability_zone', side_effect=zone), \
                mock.patch.object(device, 'save', wraps=device.save) as save, \
                mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            state.register('compute1', row, scope)
            if pipeline:
                patches.enter_context(mock.patch.object(native.ScopedCall, '__init__', new=initialize))
                patches.enter_context(mock.patch.object(api, 'attachment_update_once', side_effect=export))
                patches.enter_context(mock.patch.object(api, 'attachment_complete_once', side_effect=complete))
                if guest:
                    patches.enter_context(mock.patch.object(guard.native_host, 'get_guest', return_value=guest_module.Guest(domain)))
                else:
                    patches.enter_context(mock.patch.object(type(driver), 'attach_volume', new=driver_attach))
                patches.enter_context(mock.patch.object(iscsi.ISCSIConnector, 'connect_volume', new=lower))
                patches.enter_context(mock.patch.object(guard.native_host, 'get_connection',
                    return_value=self.absent_secret_connection(libvirt_fixture=not guest)))
                patches.enter_context(mock.patch.object(compute, '_notify_about_instance_usage', side_effect=usage))
            else:
                patches.enter_context(mock.patch.object(native.ScopedCall, 'attach_from_bdm', new=body))
            if failure == 'bdm-context':
                original_attach = device.attach
                def changed_context(context, *args, **kwargs):
                    return original_attach(context.elevated(), *args, **kwargs)
                patches.enter_context(mock.patch.object(device, 'attach', side_effect=changed_context))
            helper = lambda: compute._attach_volume(
                self.context.elevated() if failure == 'source-context' else self.context,
                instance, device, device_mutation_scope=scope,
                volume_api=api if failure == 'raw-api' else owned_api,
                virt_driver=copy.copy(driver) if failure == 'copied-driver' else driver)
            if foreign_pid:
                class ForbiddenLock:
                    def __enter__(lock):
                        reached.append('inherited-lock')
                        raise AssertionError('foreign manager acquired scope lock')
                    def __exit__(lock, *args):
                        pass
                with mock.patch.object(scope, '_incoming_pid', scope._incoming_pid + 1), \
                        mock.patch.object(scope, '_lock', ForbiddenLock()):
                    self.assertRaises(exception.DeviceMutationConflict, helper)
                self.assertEqual([], reached)
                return
            if failure:
                error = (exception.DeviceMutationConflict if failure in ('source-context', 'raw-api', 'copied-driver')
                    else exception.OrdinaryNVMeConsumerIncomplete if failure in ('bdm-context', 'export', 'cinder-complete', 'guest')
                    else TimeoutError)
                self.assertRaises(error, scope.run_helper, helper)
            elif pipeline:
                scope.run_helper(helper)
                self.assertEqual(2, save.call_count)
            else:
                self.assertRaises(TimeoutError, scope.run_helper, helper)
                save.assert_not_called()
        if failure:
            sequence = ['notify-start', 'get-volume', 'availability-zone', 'export',
                        'driver-boundary', 'lower', 'cinder-complete', 'usage', 'notify-end']
            if guest: sequence[4:6] = ['lower', 'guest']
            expected = ([] if failure in ('source-context', 'raw-api', 'copied-driver') else
                        ['notify-start'] if failure == 'bdm-context' else sequence[:sequence.index(failure) + 1])
            self.assertEqual(expected, reached)
            self.assertTrue(scope.uncertain)
            self.assertFalse(scope._settled)
            committed = 'cinder-complete' in reached
            self.assertEqual(2 if failure in ('usage', 'notify-end') else 1 if committed else 0, save.call_count)
            if committed:
                self.assertEqual('/dev/manager-returned-device', jsonutils.loads(self.bdm().connection_info)['data']['device_path'])
            else:
                self.assertIsNone(self.bdm().connection_info)
            if failure in ('source-context', 'raw-api', 'copied-driver', 'bdm-context', 'notify-start', 'get-volume', 'availability-zone', 'export'):
                self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
            else:
                self.assertEqual({}, state.pending)
            return
        if pipeline:
            expected = ['notify-start', 'get-volume', 'availability-zone', 'export',
                        'driver-boundary', 'lower', 'cinder-complete', 'usage', 'notify-end']
            if guest: expected[4:6] = ['lower', 'guest']
            self.assertEqual(expected, reached)
            self.assertFalse(scope.uncertain)
            self.assertTrue(scope._settled)
            self.assertEqual(0, scope._workers)
            self.assertEqual({}, state.pending)
            self.assertEqual('DISPATCHED', scope.snapshot['phases'][scope._phase]['state'])
            self.assertEqual('/dev/manager-returned-device', jsonutils.loads(self.bdm().connection_info)['data']['device_path'])
            return
        self.assertEqual(['notify-start', 'get-volume', 'availability-zone', 'original-bdm-entry'], reached)
        self.assertTrue(scope.uncertain)
        self.assertFalse(scope._settled)
        self.assertIs(scope, state.pending[('compute1', grant['id'])]['invocation'])
        self.assertIsNone(self.bdm().connection_info)

    def test_scoped_actual_manager_prepares_owner_before_start_and_bdm_decorator(self):
        self.scoped_manager_entry()

    def test_scoped_actual_manager_decorator_discovery_lower_bdm_cinder_and_notifications(self):
        self.scoped_manager_entry(pipeline=True)

    def test_scoped_actual_manager_foreign_pid_rejects_before_inherited_scope_lock(self):
        self.scoped_manager_entry(foreign_pid=True)

    def test_scoped_manager_wrong_source_context_stops_before_start(self):
        self.scoped_manager_entry(pipeline=True, failure='source-context')

    def test_scoped_manager_copied_driver_stops_before_start(self):
        self.scoped_manager_entry(pipeline=True, failure='copied-driver')

    def test_scoped_manager_raw_api_stops_before_start(self):
        self.scoped_manager_entry(pipeline=True, failure='raw-api')

    def test_scoped_manager_wrong_decorator_context_stops_before_volume_read(self):
        self.scoped_manager_entry(pipeline=True, failure='bdm-context')

    def test_scoped_manager_start_notification_loss_keeps_original_potential(self):
        self.scoped_manager_entry(pipeline=True, failure='notify-start')

    def test_scoped_manager_volume_read_loss_prevents_final_save(self):
        self.scoped_manager_entry(pipeline=True, failure='get-volume')

    def test_scoped_manager_availability_zone_loss_prevents_final_save(self):
        self.scoped_manager_entry(pipeline=True, failure='availability-zone')

    def test_scoped_manager_export_loss_keeps_original_potential(self):
        self.scoped_manager_entry(pipeline=True, failure='export')

    def test_scoped_manager_cinder_loss_preserves_saved_bdm(self):
        self.scoped_manager_entry(pipeline=True, failure='cinder-complete')

    def test_scoped_manager_usage_loss_preserves_saved_bdm(self):
        self.scoped_manager_entry(pipeline=True, failure='usage')

    def test_scoped_manager_end_notification_loss_preserves_saved_bdm(self):
        self.scoped_manager_entry(pipeline=True, failure='notify-end')

    def test_scoped_manager_actual_guest_bdm_cinder_and_notifications(self):
        self.scoped_manager_entry(pipeline=True, guest=True)

    def test_scoped_manager_actual_guest_reply_loss_blocks_bdm_and_cinder(self):
        self.scoped_manager_entry(pipeline=True, guest=True, failure='guest')
