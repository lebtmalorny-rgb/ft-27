# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Actual host/cell reservation projection, no native execution or RR claim."""
from oslo_utils.fixture import uuidsentinel as uuids
from nova import context
from nova import exception
from nova import objects
from nova import test
from nova.compute import device_mutation_contract as common
from nova.db.main import api as db
from nova.db.main import models
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededContractTest


class ShareReservationDBTest(test.TestCase):
    NUMBER_OF_CELLS = 2
    plan = CephNeededContractTest.plan

    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1', binary='nova-compute',
            topic='compute', version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        self.cell = bind_test_cell(self, uuids.instance)

    def startup_share_plan(self):
        from nova.compute import device_mutation
        plan = self.plan()
        objects.ShareMapping(self.context, **plan['mapping_before']).create()
        record = objects.InstanceDeviceMutation.startup_admit(self.context, uuids.startup,
            uuids.instance, 'project', 'compute1', uuids.executor, 'resume', True)
        return plan, record, device_mutation.owner(record)

    def test_actual_startup_publishes_immutable_plan_before_any_effect_and_restores_reservations(self):
        plan, record, owner = self.startup_share_plan()
        saved = objects.InstanceDeviceMutation.startup_prepare_shares(self.context,
            record['id'], record['revision'], owner, [plan])
        self.assertEqual([plan], saved['action_receipts']['share_plan'])
        self.assertEqual(self.cell.uuid, saved['action_receipts']['share_cell'])
        self.assertEqual({}, saved['phases'])
        current = objects.InstanceDeviceMutation.startup_check(self.context,
            saved['id'], saved['revision'], owner)
        self.assertEqual(saved, current)
        refs = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual(['NOT_SENT', 'NOT_SENT'], [value['state'] for value in refs['reservations']])
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_finish, self.context,
            saved['id'], saved['revision'], owner, None)

    def test_startup_derived_directory_mount_order_and_terminal_plan_survive_conductor(self):
        from unittest import mock
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        from nova.tests.unit.virt.libvirt.test_ceph_share_contract import CephNeededResultTest
        from nova.virt.libvirt import share_mount
        plan, record, owner = self.startup_share_plan()
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        saved = objects.InstanceDeviceMutation.startup_prepare_shares(self.context,
            record['id'], record['revision'], owner, [plan])
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_dispatch, self.context,
            saved['id'], saved['revision'], owner, 'resume', {})
        for index in range(2):
            phase, intent = share_mount.children(saved, plan)[index]
            saved, grant = objects.InstanceDeviceMutation.startup_dispatch(self.context,
                saved['id'], saved['revision'], owner, phase, intent)
            if index == 0:
                recipe = plan['ceph']['directory']
                output = dict(recipe_sha256=common.digest(recipe), index=0, context=recipe['context'],
                    node=dict(path=recipe['path'], identity=dict(recipe['existing'][-1]['identity'], ino=90)))
            else:
                output = share_mount.result(intent, 'mounted', share_mount.expected_mount(intent),
                                            CephNeededResultTest.mounted(self, intent))
            saved = objects.InstanceDeviceMutation.startup_confirm(self.context,
                saved['id'], saved['revision'], owner, grant, output)
        saved, grant = objects.InstanceDeviceMutation.startup_dispatch(self.context,
            saved['id'], saved['revision'], owner, 'resume', {})
        saved = objects.InstanceDeviceMutation.startup_confirm(self.context,
            saved['id'], saved['revision'], owner, grant, dict(completed=True))
        saved = objects.InstanceDeviceMutation.startup_finish(self.context,
            saved['id'], saved['revision'], owner, None)
        self.assertEqual('succeeded', saved['status'])
        self.assertEqual([plan], saved['action_receipts']['share_plan'])
        self.assertEqual(self.cell.uuid, saved['action_receipts']['share_cell'])
        self.assertEqual([], objects.InstanceDeviceMutation.startup_mount_reservations(
            self.context, 'compute1', None)['reservations'])
        self.assertEqual(1, len(objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')['current']))

    def test_startup_share_publication_requires_full_unique_current_mapping_and_service(self):
        import copy
        plan, record, owner = self.startup_share_plan()
        for values in ([], [plan, plan]):
            self.assertRaises(exception.DeviceMutationConflict,
                objects.InstanceDeviceMutation.startup_prepare_shares, self.context,
                record['id'], record['revision'], owner, values)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(host='compute1').update(dict(version=81))
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_prepare_shares, self.context,
            record['id'], record['revision'], owner, [plan])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(host='compute1').update(dict(version=82))
        saved = objects.InstanceDeviceMutation.startup_prepare_shares(self.context,
            record['id'], record['revision'], owner, [plan])
        changed = copy.deepcopy(plan)
        changed['ceph']['parent']['mount']['id'] += 1
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_prepare_shares, self.context,
            saved['id'], saved['revision'], owner, [changed])
        mapping = objects.ShareMapping.get_by_instance_uuid_and_share_id(
            self.context, uuids.instance, uuids.share)
        mapping.tag = 'changed'
        self.assertRaises(exception.DeviceMutationConflict, mapping.save)
        # Simulate out-of-band drift; the real legacy writer was excluded.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.ShareMapping).filter_by(uuid=mapping.uuid).update(dict(tag='changed'))
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_check, self.context,
            saved['id'], saved['revision'], owner)

    def test_startup_share_plan_revalidates_actual_source_cell_before_later_writer(self):
        plan, record, owner = self.startup_share_plan()
        saved = objects.InstanceDeviceMutation.startup_prepare_shares(self.context,
            record['id'], record['revision'], owner, [plan])
        self.cell.database_connection = 'sqlite:////never-open-startup-shares.sqlite'
        self.cell.save()
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_check, self.context,
            saved['id'], saved['revision'], owner)

    def startup_two_owner_reservation(self, peer_base):
        import copy
        from unittest import mock
        from nova import utils
        from nova.compute import device_mutation
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        from nova.virt.libvirt import share_mount
        plan, record, owner = self.startup_share_plan()
        if peer_base is not None:
            recipe = plan['ceph']['directory']
            recipe['existing'] = recipe['existing'][:1]
            recipe['missing'] = ['/nova', recipe['path']]
            plan['ceph']['parent']['mount']['mountpoint'] = '/'
        peer = copy.deepcopy(plan)
        peer.update(instance_uuid=uuids.other_instance, mapping_uuid=uuids.other_mapping)
        peer['mapping_before'].update(instance_uuid=uuids.other_instance, uuid=uuids.other_mapping)
        if peer_base is not None:
            peer['mountpoint'] = peer_base + '/' + utils.get_hash_str(peer['export'])
            peer['ceph']['directory'].update(base=peer_base, path=peer['mountpoint'],
                missing=['/nova', peer_base, peer['mountpoint']])
        share_mount.validate_template(plan)
        share_mount.validate_template(peer)
        db.instance_create(self.context, dict(uuid=uuids.other_instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        objects.InstanceMapping(self.context, instance_uuid=uuids.other_instance,
            project_id='project', cell_mapping=self.cell).create()
        objects.ShareMapping(self.context, **peer['mapping_before']).create()
        other = objects.InstanceDeviceMutation.startup_admit(self.context, uuids.other_startup,
            uuids.other_instance, 'project', 'compute1', uuids.other_executor, 'startup', True)
        other_owner = device_mutation.owner(other)
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        saved = objects.InstanceDeviceMutation.startup_prepare_shares(self.context,
            record['id'], record['revision'], owner, [plan])
        for state in ('NOT_SENT', 'UNKNOWN'):
            if state == 'UNKNOWN':
                phase, intent = share_mount.children(saved, plan)[0]
                saved, grant = objects.InstanceDeviceMutation.startup_dispatch(self.context,
                    saved['id'], saved['revision'], owner, phase, intent)
                saved = objects.InstanceDeviceMutation.startup_unknown(self.context,
                    saved['id'], saved['revision'], owner, grant)
            self.assertRaises(exception.DeviceMutationConflict,
                objects.InstanceDeviceMutation.startup_prepare_shares, self.context,
                other['id'], other['revision'], other_owner, [peer])
            current = objects.InstanceDeviceMutation.startup_check(self.context,
                other['id'], other['revision'], other_owner)
            self.assertNotIn('share_plan', current['action_receipts'])
            self.assertEqual({}, current['phases'])
            refs = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
            self.assertTrue(refs['reservations'])
            self.assertEqual({saved['id']}, {value['operation_id'] for value in refs['reservations']})

    def test_actual_two_startup_owners_cannot_publish_equal_needed_target(self):
        self.startup_two_owner_reservation(None)

    def test_actual_two_startup_owners_cannot_publish_shared_missing_ancestor(self):
        self.startup_two_owner_reservation('/nova/other')

    def publish_fixture(self):
        plan = self.plan()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceDeviceMutation(
                id=uuids.operation, instance_uuid=uuids.instance, project_id='project',
                kind='lifecycle_reboot_hard', flow_version=2, admitted_host='compute1',
                request='{}', request_hash=common.digest({}), admission_generation=1,
                revision=4, owner_generation=1, owner_role='compute', owner_id=uuids.owner,
                owner_host='compute1', status='compute_in_progress', phases='{}', phase_results='{}',
                action_receipts=common.canonical(dict(start=dict(shares=[plan])))))
        return plan

    def test_fixed_reader_restores_prepared_not_sent_from_actual_cell(self):
        plan = self.publish_fixture()
        result = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual(self.cell.uuid, result['cell_uuid'])
        self.assertEqual(['directory', 'mount'], [value['kind'] for value in result['reservations']])
        self.assertEqual(plan['mountpoint'], result['reservations'][0]['path'])
        self.assertEqual(result, objects.InstanceDeviceMutation.startup_mount_reservations(
            self.context, 'compute1', self.cell.uuid))
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_mount_reservations, self.context, 'compute1', uuids.foreign_cell)

    def test_fixed_reader_rejects_stale_host_mapping_before_cell_query(self):
        self.publish_fixture()
        self.cell.database_connection = 'sqlite:////must-not-open-share-reservation.sqlite'
        self.cell.save()
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_mount_reservations, self.context, 'compute1', None)

    def test_current_reader_crosses_empty_history_page_without_losing_later_reservation(self):
        from unittest import mock
        from nova.db.main import share_reservations
        self.publish_fixture()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceDeviceMutation(
                id='00000000-0000-4000-8000-000000000001', instance_uuid=uuids.instance,
                project_id='project', kind='lifecycle_start', flow_version=2,
                admitted_host='compute1', request='{}', request_hash=common.digest({}),
                admission_generation=0, revision=1, owner_generation=1, owner_role='compute',
                owner_id=uuids.old_owner, owner_host='compute1', status='completed',
                phases='{}', phase_results='{}', action_receipts=common.canonical(dict(start=dict(shares=[])))))
        with mock.patch.object(share_reservations, 'MAX_RECORDS', 1):
            value = objects.InstanceDeviceMutation.startup_mount_reservations(self.context, 'compute1', None)
        self.assertEqual(2, len(value['reservations']))
        self.assertTrue(all(item['operation_id'] == uuids.operation for item in value['reservations']))

    def test_real_conductor_reader_honors_existing_reservations_when_feature_off(self):
        from unittest import mock
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        self.publish_fixture()
        self.flags(device_mutation_enabled=False, group='compute')
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        result = objects.InstanceDeviceMutation.startup_mount_reservations(
            self.context, 'compute1', self.cell.uuid)
        self.assertEqual(2, len(result['reservations']))
        self.assertEqual(self.cell.uuid, result['cell_uuid'])
        self.assertTrue(wire.calls)

    def test_restore_and_legacy_mount_refresh_prepared_reservation_before_effect(self):
        import contextlib
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        plan = self.publish_fixture()
        self.flags(device_mutation_enabled=False, group='compute')
        singleton = mount._HostMountStateManager()
        host = SimpleNamespace(list_guests=lambda **kw: [])
        instance = SimpleNamespace(uuid=uuids.other_instance, host='compute1')
        with mock.patch.object(lun_startup, 'mount_gate', return_value=contextlib.nullcontext()), \
                mock.patch.object(mount, '__manager__', singleton), \
                mock.patch.object(mount, 'read_mount', return_value=None), \
                mock.patch.object(mount.fileutils, 'ensure_tree') as directory, \
                mock.patch('nova.privsep.fs.mount') as effect:
            lun_startup.restore_mounts(self.context, 'compute1', singleton, host)
            self.assertRaises(exception.DeviceMutationConflict, mount.mount,
                'nfs', 'other:/export', 'other-volume', plan['mountpoint'], instance)
        directory.assert_not_called()
        effect.assert_not_called()

    def test_legacy_refresh_sees_publication_after_restore_and_allows_disjoint_path(self):
        import contextlib
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        singleton = mount._HostMountStateManager()
        host = SimpleNamespace(list_guests=lambda **kw: [])
        instance = SimpleNamespace(uuid=uuids.other_instance, host='compute1')
        with mock.patch.object(lun_startup, 'mount_gate', return_value=contextlib.nullcontext()), \
                mock.patch.object(mount, '__manager__', singleton):
            lun_startup.restore_mounts(self.context, 'compute1', singleton, host)
            plan = self.publish_fixture()  # Commit succeeded; publisher never registered locally.
            with mock.patch.object(singleton.state, 'mount') as effect:
                self.assertRaises(exception.DeviceMutationConflict, mount.mount,
                    'nfs', 'other:/export', 'other-volume', plan['mountpoint'], instance)
                effect.assert_not_called()
                mount.mount('nfs', 'other:/export', 'other-volume', '/disjoint/path', instance)
                effect.assert_called_once()

    def test_reader_allows_exact_own_plan_but_not_stale_owner_or_unknown(self):
        import copy
        from nova.compute import share_reservations
        from nova.db.main import device_mutation as journal
        from nova.virt.libvirt import share_mount
        self.publish_fixture()
        with db.get_context_manager(self.context).reader.using(self.context):
            record = journal._dict(journal._row(self.context, uuids.operation))
        reader = share_reservations.Reader(self.context, 'compute1')
        reader.refresh()
        path = self.plan()['mountpoint']
        reader.require_available(path, record)
        stale = copy.deepcopy(record)
        stale['owner_generation'] += 1
        self.assertRaises(exception.DeviceMutationConflict, reader.require_available, path, stale)
        phase, intent = share_mount.children(record, self.plan())[0]
        CephNeededContractTest.confirm(self, record, phase, intent, {})
        record['phases'][phase]['state'] = 'UNKNOWN'
        with db.get_context_manager(self.context).writer.using(self.context):
            journal._row(self.context, record['id']).phases = common.canonical(record['phases'])
        reader.refresh()
        self.assertRaises(exception.DeviceMutationConflict, reader.require_available, path, record)

    def _service_update_restoration(self, disconnect):
        import contextlib
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import lun_startup
        from nova.tests.unit.virt.libvirt.volume.test_owned_share_mount import Child
        from nova.virt.libvirt.volume import mount
        singleton = mount._HostMountStateManager()
        pending = Child('mount').pending
        singleton.restore_pending([pending], 'compute1')
        host = SimpleNamespace(list_guests=mock.Mock(return_value=[]))
        instance = SimpleNamespace(uuid=uuids.instance, host='compute1')
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(host='compute1').update({'version': 81})
        with mock.patch.object(lun_startup, 'mount_gate', return_value=contextlib.nullcontext()), \
                mock.patch.object(mount, '__manager__', singleton), \
                mock.patch.object(mount.os.path, 'ismount', return_value=False), \
                mock.patch.object(mount.fileutils, 'ensure_tree'), \
                mock.patch('nova.privsep.fs.mount') as effect:
            self.assertRaises(exception.DeviceMutationConflict, lun_startup.restore_mounts,
                              self.context, 'compute1', singleton, host)
            self.assertEqual([pending], singleton.pending_resources())
            if disconnect:
                singleton.host_down()
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).filter_by(host='compute1').update({'version': 82})
            if disconnect:
                self.assertRaises(exception.HypervisorUnavailable, mount.mount,
                    'nfs', 'other:/export', 'volume', '/disjoint/path', instance)
                effect.assert_not_called()
                host.list_guests.assert_not_called()
            else:
                mount.mount('nfs', 'other:/export', 'volume', '/disjoint/path', instance)
                effect.assert_called_once()
                self.assertIsNone(singleton.restore_retry)
            self.assertEqual([pending], singleton.pending_resources())

    def test_normal_service_version_update_allows_readonly_restoration(self):
        self._service_update_restoration(False)

    def test_real_disconnect_cancels_restore_retry_without_erasing_quarantine(self):
        self._service_update_restoration(True)

    def test_disconnect_after_retry_copy_cannot_republish_cancelled_context(self):
        import contextlib
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        singleton = mount._HostMountStateManager()
        host = SimpleNamespace(list_guests=mock.Mock(return_value=[]))
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(host='compute1').update({'version': 81})
        with mock.patch.object(lun_startup, 'mount_gate', return_value=contextlib.nullcontext()):
            self.assertRaises(exception.DeviceMutationConflict, lun_startup.restore_mounts,
                              self.context, 'compute1', singleton, host)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(host='compute1').update({'version': 82})
        original = lun_startup._restore_mounts
        def disconnected(*args, **kwargs):
            singleton.host_down()
            return original(*args, **kwargs)
        with mock.patch.object(lun_startup, '_restore_mounts', side_effect=disconnected):
            self.assertRaises(exception.DeviceMutationConflict, singleton.refresh_reservations,
                              'compute1', '/disjoint/path')
        self.assertIsNone(singleton.restore_retry)
        self.assertIsNone(singleton.state)
        host.list_guests.assert_not_called()

    def test_session_mount_refresh_refuses_foreign_prepared_before_dispatch(self):
        import contextlib
        import copy
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import lun_startup
        from nova.db.main import device_mutation as journal
        from nova.virt.libvirt.volume import mount
        plan = self.publish_fixture()
        with db.get_context_manager(self.context).reader.using(self.context):
            record = journal._dict(journal._row(self.context, uuids.operation))
        singleton = mount._HostMountStateManager()
        singleton.bind_reservations(self.context, 'compute1')
        session = object.__new__(lun_startup.Session)
        session.context, session.record = self.context, copy.deepcopy(record)
        session.record.update(id=uuids.foreign_operation,
                              action_receipts=dict(local_power=dict(bindings=[])))
        instance = SimpleNamespace(uuid=uuids.instance, host='compute1')
        with mock.patch.object(lun_startup, 'mount_gate', return_value=contextlib.nullcontext()), \
                mock.patch.object(mount, '__manager__', singleton), \
                mock.patch.object(session, '_native') as dispatch:
            self.assertRaises(exception.DeviceMutationConflict, session.native,
                'mount:' + uuids.mapping, plan, lambda scope: None, instance)
        dispatch.assert_not_called()

    def test_current_publication_excludes_both_owner_orders_and_shared_missing_ancestor(self):
        import copy
        from nova import utils
        from nova.compute import ceph_mount_source
        from nova.db.main import device_mutation as journal
        from nova.db.main import local_power
        from nova.db.main import share_reservations
        from nova.virt.libvirt import share_mount
        self.publish_fixture()
        db.instance_create(self.context, dict(uuid=uuids.other_instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        def plan(other=False, base='/nova/new', same_export=False):
            value = self.plan()
            if other:
                value.update(instance_uuid=uuids.other_instance, mapping_uuid=uuids.other_mapping,
                             share_id=uuids.other_share)
                value['mapping_before'].update(instance_uuid=value['instance_uuid'],
                    uuid=value['mapping_uuid'], share_id=value['share_id'])
                value['ceph']['access'].update(id=uuids.other_rule, share_id=value['share_id'])
            export = '192.0.2.1:/other' if other and not same_export else value['export']
            path = base + '/' + utils.get_hash_str(export)
            value.update(export=export, mountpoint=path)
            value['mapping_before']['export_location'] = export
            value['ceph']['source'] = ceph_mount_source.realization(export,
                [[dict(family='ipv4', address='192.0.2.1', port=0)]])
            recipe = value['ceph']['directory']
            recipe.update(base=base, path=path, export=export, missing=[base, path])
            if base == '/disjoint':
                recipe['existing'] = recipe['existing'][:1]
                value['ceph']['parent']['mount']['mountpoint'] = '/'
            share_mount.validate_template(value)
            return value
        for same_export in (False, True):
            first, second = plan(), plan(True, same_export=same_export)
            for existing, requested in ((first, second), (second, first)):
                with db.get_context_manager(self.context).writer.using(self.context):
                    local_power.publication_barrier(self.context, 'compute1')
                    row = journal._row(self.context, uuids.operation)
                    row.instance_uuid = existing['instance_uuid']
                    row.action_receipts = common.canonical(dict(start=dict(shares=[existing])))
                    self.context.session.flush()
                    record = journal._dict(row)
                    candidate = copy.deepcopy(record)
                    candidate.update(id=uuids.other_operation, instance_uuid=requested['instance_uuid'],
                                     owner_id=uuids.other_owner, action_receipts={})
                    self.assertRaises(exception.DeviceMutationConflict, share_reservations.check,
                                      self.context, candidate, [requested])
                    disjoint = plan(requested['instance_uuid'] == uuids.other_instance, '/disjoint')
                    share_reservations.check(self.context, candidate, [disjoint])


class ShareReservationFirstHostTest(test.TestCase):
    NUMBER_OF_CELLS = 2

    def test_first_consumer_restores_after_normal_service_and_mapping_discovery(self):
        import contextlib
        from types import SimpleNamespace
        from unittest import mock
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        self.context = ctxt = context.get_admin_context()
        singleton = mount._HostMountStateManager()
        guests = mock.Mock(return_value=[])
        host = SimpleNamespace(list_guests=guests)
        instance = SimpleNamespace(uuid=uuids.instance, host='compute1')
        with mock.patch.object(lun_startup, 'mount_gate', return_value=contextlib.nullcontext()), \
                mock.patch.object(mount, '__manager__', singleton), \
                mock.patch.object(mount.os.path, 'ismount', return_value=False), \
                mock.patch.object(mount.fileutils, 'ensure_tree') as directory, \
                mock.patch('nova.privsep.fs.mount') as effect:
            self.assertRaises(exception.DeviceMutationConflict, lun_startup.restore_mounts,
                              ctxt, 'compute1', singleton, host)
            self.assertIsNone(singleton.state)
            self.assertRaises(exception.DeviceMutationConflict, mount.mount,
                'nfs', 'server:/export', 'volume', '/nova/share', instance)
            guests.assert_not_called()
            directory.assert_not_called()
            effect.assert_not_called()
            db.service_create(ctxt, dict(host='compute1', binary='nova-compute',
                topic='compute', version=objects.service.SERVICE_VERSION))
            db.instance_create(ctxt, dict(uuid=uuids.instance, project_id='project',
                user_id='user', host='compute1', vm_state='active', task_state=None))
            bind_test_cell(self, uuids.instance)
            mount.mount('nfs', 'server:/export', 'volume', '/nova/share', instance)
        guests.assert_called_once()
        directory.assert_called_once_with('/nova/share')
        effect.assert_called_once()
        self.assertIsNotNone(singleton.state)
