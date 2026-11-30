# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import copy
from unittest import mock

from nova import context
from nova import exception
from nova import objects
from nova import test
from nova.compute import lun_startup
from nova.tests.unit.compute import test_lun_hotplug as core
from nova.tests.unit.compute import test_lun_startup as startup_test


class TargetContractTest(core.LunExecutorFixture, test.TestCase):
    NUMBER_OF_CELLS = 2
    initial_cell_name = 'cell2'
    admit = core.LunExecutorTest.admit
    execute = core.LunExecutorTest.execute
    executor = core.LunExecutorTest.executor
    bdm = core.LunExecutorTest.bdm
    completed = startup_test.ManagedStartupTest.completed

    def setUp(self):
        super().setUp()
        from nova.db.main import api as db
        # CellDatabases uses logical UUID keys for real SQLite managers. Give
        # this cell a persisted identity matching its actual engine, and add
        # that key to the fixture's routing registry; never replace engine.url.
        cell = self.cell_mappings['cell2']
        manager = db.create_context_manager(cell.database_connection)
        cell.database_connection = str(manager.writer.get_engine().url)
        db.create_context_manager.__self__._ctxt_mgrs[
            cell.database_connection] = manager
        cell.save()

    def admitted(self, action='cold_migrate', extra=False, boot_root=False):
        if boot_root:
            self.source_local_boot_root()
        self.completed()
        if extra:
            from nova.compute import storage_contract
            from nova.db.main import api as db
            from oslo_serialization import jsonutils
            from oslo_utils.fixture import uuidsentinel as uuids
            binding = storage_contract.bdm_binding(self.bdm())
            binding.update(uuid=uuids.extra_bdm, volume_id=uuids.extra_volume,
                           attachment_id=uuids.extra_attachment,
                           device_type='cdrom', device_name='/dev/sdc',
                           boot_index=0)
            binding['connection_info'].update(
                serial=uuids.extra_volume, volume_id=uuids.extra_volume)
            binding['connection_info'] = jsonutils.dumps(
                binding['connection_info'])
            db.block_device_mapping_create(self.context, binding, legacy=False)

        context.set_target_cell(self.context, self.cell_mappings['cell2'])
        return lun_startup.Session(
            self.context, self.instance, 'compute1', action)

    def source_local_boot_root(self):
        from nova.db.main import api as db
        from oslo_utils.fixture import uuidsentinel as uuids
        db.instance_update(self.context, core.UUID,
                           {'image_ref': uuids.root_image})
        self.instance.image_ref = uuids.root_image
        root = objects.BlockDeviceMapping(self.context, uuid=uuids.root_bdm,
            instance_uuid=core.UUID, source_type='image',
            destination_type='local', image_id=uuids.root_image,
            volume_id=None, device_name='/dev/sda', device_type='disk',
            disk_bus='scsi', boot_index=0, delete_on_termination=True,
            connection_info=None)
        root.create()
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '<target dev="sda"', '<boot order="1"/><target dev="sda"')

    def test_target_boot_bindings_are_read_from_source_cell_through_conductor(
            self):
        from nova.compute import lun_target
        from nova.conductor import rpcapi as conductor_rpcapi
        from nova.db.main import api as db
        from nova.tests.unit.compute import (
            test_lun_hotplug_conductor as remote)
        from nova.virt.libvirt import lun_hotplug as native
        from nova.virt.libvirt import lun_topology
        from oslo_utils.fixture import uuidsentinel as uuids
        session = self.admitted(boot_root=True)
        self.assertEqual(1,
            len(session.bindings))  # Connection list is volume-only.
        spec = objects.RequestSpec(instance_uuid=core.UUID,
            flavor=objects.Flavor(extra_specs={}), image=objects.ImageMeta(
                properties=objects.ImageMetaProps(hw_machine_type='pc')))
        target, report = self.target()
        self.manager.host = 'target'
        self.manager.reportclient = report
        self.manager.driver.get_lun_connector.return_value = dict(
            host='target', ip='192.0.2.2', initiator='iqn.2026-01.test:target',
            wwpns=['1000000000000002'], wwnns=['2000000000000002'])
        wire = remote.ConductorWire(self)
        transport = wire.call

        def routed(cctxt, method, **kwargs):
            if (kwargs.get('objname') == 'BlockDeviceMappingList' and
                    kwargs.get('objmethod') == 'get_by_instance_uuid'):
                self.assertEqual(self.cell_mappings['cell2'].uuid,
                                 cctxt.cell_uuid)
                self.assertEqual(core.UUID, kwargs['args'][0])
            return transport(cctxt, method, **kwargs)
        wire.call = routed
        from oslo_db import exception as db_exception
        mapped = objects.HostMapping.get_by_host

        def outside_cell_transaction(cls, cctxt, *args, **kwargs):
            self.assertRaises(db_exception.NoEngineContextEstablished,
                              lambda: cctxt.session)
            return mapped(cctxt, *args, **kwargs)
        self.stub_out('nova.objects.HostMapping.get_by_host',
                      outside_cell_transaction)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
            indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        authority = lun_target.reference(session, spec)
        lun_target.require_request(self.context, spec, authority)
        changed = copy.deepcopy(spec)
        changed.flavor.extra_specs = {'hw:cpu_policy': 'dedicated'}
        self.assertRaises(exception.DeviceMutationConflict,
            lun_target.require_request, self.context, changed, authority)
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.target_request, self.context,
            session.record['id'], session.record['revision'], session.owner,
            {'flavor': objects.ImageMeta(), 'image': None})
        wrong_cell = context.get_admin_context()
        context.set_target_cell(wrong_cell, self.cell_mappings['cell1'])

        def frontend(topology, bindings, image, flavor, boot_bindings=None):
            self.assertTrue(db.DISABLE_DB_ACCESS)
            self.assertFalse(wire.active)
            roots = [b for b in boot_bindings if b['uuid'] == uuids.root_bdm]
            self.assertEqual(1, len(roots))
            self.assertIsNone(roots[0]['volume_id'])
            self.assertEqual('local', roots[0]['destination_type'])
            xml = lun_topology.saved_frontend(topology, boot_bindings)
            self.assertIn('order="1"', xml)
            return {'version': 1}
        current, unused, cell = lun_target.source(wrong_cell, core.UUID,
            authority)
        self.assertEqual(current['action_receipts']['target_request'],
            lun_target.proposal(objects.RequestSpec(instance_uuid=core.UUID,
                image=spec.image, flavor=spec.flavor)))
        with mock.patch.object(self.manager.driver, 'supports_lun_target',
                               return_value=True), mock.patch.object(
                native.NativeAdapter, 'target_preflight',
                    side_effect=frontend):
            result = self.manager.check_lun_target(wrong_cell, core.UUID,
                authority, target, spec.image, spec.flavor)
            session.record = objects.InstanceDeviceMutation.target_delegate(
                self.context, session.record['id'], session.record['revision'],
                session.owner, target, session.bindings, result['connector'])
            authority = dict(token_id=session.record['id'],
                revision=session.record['revision'], owner=session.owner)
            receiving = lun_target.TargetSession(
                self.manager, wrong_cell, core.UUID, authority, target)
            receiving.preflight()
        self.assertEqual(1, result['version'])
        self.assertTrue(wire.contexts)
        self.assertTrue(all(c.cell_uuid is None for c in wire.contexts))
        self.assertEqual([], self.events)

    def _warm_serving_cell(self):
        from nova.compute import lun_target
        from nova.db.main import api as db
        from nova.db.main import lun_target as target_db
        session = self.admitted()
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        lun_target.reference(session, spec)
        target, unused = self.target()
        cell = objects.InstanceMapping.get_by_instance_uuid(
            self.context, core.UUID).cell_mapping
        context.set_target_cell(self.context, cell)
        verified, engine = target_db._serving_cell(
            self.context, session.record['id'], target)
        self.assertEqual(cell.database_connection, str(engine.url))
        self.assertIs(engine, db.get_engine(context=verified))
        self.assertIs(engine,
            context.CELL_CACHE[cell.uuid][0].writer.get_engine())
        return session, target, cell, engine

    def test_same_uuid_changed_mapping_refuses_cached_serving_helper(self):
        from nova.db.main import lun_target as target_db
        session, target, cell, engine = self._warm_serving_cell()
        cell.database_connection = 'sqlite:////never-opened-task5d-i4.sqlite'
        cell.save()
        fresh = objects.InstanceMapping.get_by_instance_uuid(
            self.context, core.UUID).cell_mapping
        self.assertEqual(cell.database_connection, fresh.database_connection)
        self.assertNotEqual(fresh.database_connection, str(engine.url))
        self.assertIs(engine,
            context.CELL_CACHE[cell.uuid][0].writer.get_engine())
        before = session.action('check')
        self.assertRaises(exception.DeviceMutationConflict,
            target_db._serving_cell, self.context,
            session.record['id'], target)
        self.assertEqual(before, session.action('check'))
        self.assertEqual([], self.events)

    def test_same_uuid_changed_mapping_refuses_conductor_receipt(self):
        from nova.conductor import rpcapi as conductor_rpcapi
        from nova.tests.unit.compute import (
            test_lun_hotplug_conductor as remote)
        session, target, cell, engine = self._warm_serving_cell()
        wire = remote.ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        connector = dict(host='target', ip='192.0.2.2',
            initiator='iqn.2026-01.test:target',
            wwpns=['1000000000000002'], wwnns=['2000000000000002'])
        from nova.compute import storage_contract
        connector = storage_contract.connector_evidence(connector, 'target')
        session.record = objects.InstanceDeviceMutation.target_delegate(
            self.context, session.record['id'], session.record['revision'],
            session.owner, target, session.bindings, connector)
        before = wire.encode(self.context, session.action('check'))
        cell.database_connection = 'sqlite:////never-opened-task5d-i4.sqlite'
        cell.save()
        fresh = objects.InstanceMapping.get_by_instance_uuid(
            self.context, core.UUID).cell_mapping
        self.assertEqual(cell.database_connection, fresh.database_connection)
        self.assertIs(engine,
            context.CELL_CACHE[cell.uuid][0].writer.get_engine())
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.target_claim, self.context,
            session.record['id'], session.record['revision'], target,
            lun_startup.EXECUTOR, connector)
        self.assertIsNone(wire.contexts[-1].cell_uuid)
        self.assertEqual(before,
            wire.encode(self.context, session.action('check')))
        self.assertEqual([], self.events)

    def test_invalid_current_mapping_refuses_without_url_in_error(self):
        from nova.db.main import lun_target as target_db
        session, target, cell, unused = self._warm_serving_cell()
        for invalid in ('not-a-url-private-sentinel',
                        'mysql://user:private-sentinel@host:bad/database', ''):
            with self.subTest(invalid_kind=invalid.split(':')[0]):
                cell.database_connection = invalid
                cell.save()
                error = self.assertRaises(exception.DeviceMutationConflict,
                    target_db._serving_cell, self.context,
                    session.record['id'], target)
                self.assertNotIn('private-sentinel', str(error))
                self.assertIsNone(error.__context__)
        self.assertNotIn('destination',
                         session.action('check')['action_receipts'])
        self.assertEqual([], self.events)

    def _reject_cell_binding(self, drift):
        from nova.compute import lun_target
        from nova.conductor import rpcapi as conductor_rpcapi
        from nova.tests.unit.compute import (
            test_lun_hotplug_conductor as remote)
        session = self.admitted()
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        lun_target.reference(session, spec)
        target, unused_report = self.target()
        other = self.cell_mappings['cell1']
        from nova.db.main import api as db
        other_context = context.get_admin_context()
        context.set_target_cell(other_context, other)
        other_engine = db.get_engine(context=other_context)
        other.database_connection = str(other_engine.url)
        other.save()
        # The two independent SQLite DBs have equal URLs; only their actual
        # engine identities distinguish them. Both persisted URLs are valid.
        self.assertEqual(other_engine.url, db.get_engine(
            context=self.context).url)
        self.assertIsNot(other_engine, db.get_engine(context=self.context))
        if drift in ('source', 'serving'):
            mapping = objects.InstanceMapping.get_by_instance_uuid(
                self.context, core.UUID)
            mapping.cell_mapping = other
            mapping.save()
        hosts = ('target', 'compute1') if drift == 'serving' else (drift,)
        for host in hosts:
            if host in ('target', 'compute1'):
                mapping = objects.HostMapping.get_by_host(self.context, host)
                mapping.cell_mapping = other
                mapping.save()
        if drift == 'missing':
            objects.HostMapping.get_by_host(
                self.context, 'target').destroy()
        if drift == 'serving':
            target['cell_uuid'] = other.uuid
        connector = dict(host='target', ip='192.0.2.2',
            initiator='iqn.2026-01.test:target',
            wwpns=['1000000000000002'], wwnns=['2000000000000002'])
        from nova.compute import storage_contract
        connector = storage_contract.connector_evidence(connector, 'target')
        wire = remote.ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.target_delegate, self.context,
            session.record['id'], session.record['revision'], session.owner,
            target, session.bindings, connector)
        self.assertIsNone(wire.contexts[-1].cell_uuid)
        current = session.action('check')
        self.assertEqual(session.record['revision'], current['revision'])
        self.assertNotIn('destination', current['action_receipts'])
        self.assertEqual([], self.events)

    def test_target_conductor_rejects_missing_host_mapping(self):
        self._reject_cell_binding('missing')

    def test_target_conductor_rejects_wrong_serving_database(self):
        self._reject_cell_binding('serving')

    def test_target_conductor_rejects_changed_instance_cell(self):
        self._reject_cell_binding('source')

    def test_target_conductor_rejects_changed_target_host_cell(self):
        self._reject_cell_binding('target')

    def test_target_conductor_rejects_changed_source_host_cell(self):
        self._reject_cell_binding('compute1')

    def test_target_proposal_rejects_wrong_version_without_receipt(self):
        from nova.compute import lun_target
        session = self.admitted()
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        proposal = lun_target.proposal(spec)
        proposal['flavor']['nova_object.version'] = '999.0'
        revision = session.record['revision']
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.target_request, self.context,
            session.record['id'], revision, session.owner, proposal)
        current = session.action('check')
        self.assertEqual(revision, current['revision'])
        self.assertNotIn('target_request', current['action_receipts'])
        self.assertEqual([], self.events)

    def offloaded(self):
        from nova.db.main import api as db
        from nova.compute import lun_target
        self.completed()
        context.set_target_cell(self.context, self.cell_mappings['cell2'])
        db.service_create(self.context, dict(
            host='conductor1', binary='nova-conductor', topic='conductor',
            version=lun_target.SERVICE_VERSION, disabled=False))
        self.instance.host = None
        self.instance.node = None
        self.instance.compute_id = None
        self.instance.vm_state = 'shelved_offloaded'
        self.instance.save()

    def test_offloaded_unshelve_has_real_conductor_owner(self):
        from nova.compute import lun_target
        self.offloaded()
        session = lun_target.offloaded_unshelve(
            self.context, core.UUID, 'conductor1')
        self.assertEqual('conductor', session.owner['role'])
        self.assertEqual('conductor1', session.owner['host'])
        self.assertEqual(self.cell_mappings['cell2'].uuid,
                         session.record['request']['source_cell_uuid'])
        session.action('check')
        self.assertRaises(exception.DeviceMutationConflict,
                          session.native, 'resume', {}, mock.Mock(),
                          self.instance)

    def test_hostless_compute_cannot_admit_unshelve(self):
        self.offloaded()
        self.assertRaises(exception.DeviceMutationConflict,
                          lun_startup.Session, self.context, self.instance,
                          None, 'unshelve')

    def test_offloaded_wrong_role_service_refuses(self):
        from nova.compute import lun_target
        self.offloaded()
        self.assertRaises(exception.DeviceMutationConflict,
                          lun_target.offloaded_unshelve,
                          self.context, core.UUID, 'compute1')

    def test_offloaded_wrong_state_node_task_refuse(self):
        from nova.compute import lun_target
        self.offloaded()
        from nova.db.main import api as db
        for key, value in (('vm_state', 'shelved'), ('node', 'old-node'),
                           ('task_state', 'unshelving')):
            original = getattr(self.instance, key)
            db.instance_update(self.context, core.UUID, {key: value})
            self.assertRaises(exception.DeviceMutationConflict,
                              lun_target.offloaded_unshelve,
                              self.context, core.UUID, 'conductor1')
            db.instance_update(self.context, core.UUID, {key: original})

    def test_offloaded_old_service_and_wrong_cell_refuse(self):
        from nova.compute import lun_target
        from nova.db.main import api as db
        from oslo_utils.fixture import uuidsentinel as uuids
        self.offloaded()
        service = objects.Service.get_by_host_and_binary(
            self.context, 'conductor1', 'nova-conductor')
        db.service_update(self.context, service.id, {'version': 80})
        self.assertRaises(exception.DeviceMutationConflict,
                          lun_target.offloaded_unshelve,
                          self.context, core.UUID, 'conductor1')
        self.assertRaises(exception.DeviceMutationConflict,
                          objects.InstanceDeviceMutation.unshelve_admit,
                          self.context, uuids.token, core.UUID, 'project',
                          'conductor1', lun_startup.EXECUTOR,
                          self.cell_mappings['cell1'].uuid, True)

    def test_offloaded_source_receipt_cannot_dispatch_native(self):
        from nova.compute import lun_target
        self.offloaded()
        session = lun_target.offloaded_unshelve(
            self.context, core.UUID, 'conductor1')
        self.assertRaises(exception.DeviceMutationConflict,
                          objects.InstanceDeviceMutation.startup_dispatch,
                          session.context, session.record['id'],
                          session.record['revision'], session.owner,
                          'resume', {})
        self.assertEqual({}, session.action('check')['phases'])
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        authority = lun_target.reference(session, spec)
        target, report = self.target()
        rpc = mock.Mock()
        rpc.check_lun_target.return_value = {'version': 1,
                                            'guest_plan_version': 3}
        lun_target.qualify_target(self.context, spec, authority, target,
                                  report, rpc)
        rpc.check_lun_target.assert_called_once()
        foreign = dict(target, cell_uuid=self.cell_mappings['cell1'].uuid)
        self.assertRaises(exception.LunHotplugConflict,
                          lun_target.qualify_target, self.context, spec,
                          authority, foreign, report, rpc)
        self.assertEqual([], self.events)

    def test_target_contract_versions_refuse_old_object(self):
        from nova.compute import lun_target
        from nova.compute import manager
        from nova.scheduler import manager as scheduler
        self.assertEqual('1.21', objects.InstanceDeviceMutation.VERSION)
        self.assertEqual('1.21', objects.InstanceDeviceMutation.MIN_VERSION)
        self.assertEqual(83, objects.service.SERVICE_VERSION)
        self.assertEqual('6.14', manager.ComputeManager.target.version)
        self.assertEqual('4.6', scheduler.SchedulerManager.target.version)
        self.assertEqual('CUSTOM_NOVA_LUN_TARGET_V1', lun_target.TRAIT)
        for version in ('1.19', '1.20'):
            self.assertRaises(exception.ObjectActionError,
                              objects.InstanceDeviceMutation().obj_to_primitive,
                              target_version=version)

    def test_cross_cell_entry_refuses_before_migration_save(self):
        self.admitted()
        from nova.conductor.tasks import cross_cell_migrate
        task = object.__new__(cross_cell_migrate.CrossCellMigrationTask)
        task.context = self.context
        task.instance = self.instance
        task.source_migration = mock.Mock()
        task._perform_external_api_checks = mock.Mock()
        self.assertRaises(exception.LunHotplugUnsupported, task._execute)
        task.source_migration.save.assert_not_called()
        task._perform_external_api_checks.assert_not_called()

    def test_fixed_target_intent_uses_real_source_cell_and_survives_network(
        self):
        session = self.admitted()
        from nova.compute import lun_target
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        original = copy.deepcopy(spec.flavor.extra_specs)
        authority = lun_target.reference(session, spec)
        wrong_cell = context.get_admin_context()
        context.set_target_cell(wrong_cell, self.cell_mappings['cell1'])
        record, instance, cell = lun_target.require_request(
            wrong_cell, spec, authority)
        self.assertEqual(self.cell_mappings['cell2'].uuid, cell.uuid)
        self.assertEqual(session.record['id'], record['id'])
        self.assertEqual(core.UUID, instance.uuid)
        self.assertIn(lun_target.TRAIT, spec.root_required)
        spec.request_level_params = objects.RequestLevelParams()
        lun_target.require_request(self.context, spec, authority)
        restored = objects.RequestSpec.obj_from_primitive(
            spec.obj_to_primitive(), self.context)
        self.assertIn(lun_target.TRAIT, restored.root_required)
        self.assertEqual(original, spec.flavor.extra_specs)

    def test_stale_target_reference_never_becomes_unmanaged(self):
        session = self.admitted()
        from nova.compute import lun_target
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        authority = lun_target.reference(session, spec)
        authority['revision'] += 1
        self.assertRaises(exception.DeviceMutationConflict,
                          lun_target.require_request,
                          self.context, spec, authority)
        with mock.patch.object(objects.InstanceMapping, 'get_by_instance_uuid',
                               side_effect=RuntimeError('mapping DB')):
            self.assertRaises(RuntimeError, lun_target.require_request,
                              self.context, spec, authority)

    def test_target_request_change_after_admission_refuses(self):
        session = self.admitted()
        from nova.compute import lun_target
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        authority = lun_target.reference(session, spec)
        spec.flavor.extra_specs = {'hw:disk_bus': 'sata'}
        self.assertRaises(exception.DeviceMutationConflict,
                          lun_target.require_request,
                          self.context, spec, authority)

    def target(self):
        from types import SimpleNamespace
        from nova.compute import lun_target
        from nova.db.main import api as db
        from oslo_utils.fixture import uuidsentinel as uuids

        service = db.service_create(self.context, dict(
            host='target', binary='nova-compute', topic='compute',
            version=lun_target.SERVICE_VERSION, disabled=False))
        db.compute_node_create(self.context, dict(
            uuid=uuids.target_node, host='target',
            hypervisor_hostname='target-node', service_id=service.id,
            vcpus=8, memory_mb=8192, local_gb=100, vcpus_used=0,
            memory_mb_used=0, local_gb_used=0, hypervisor_type='QEMU',
            hypervisor_version=8000000, cpu_info='{}'))
        objects.HostMapping(self.context, host='target',
                            cell_mapping=self.cell_mappings['cell2']).create()
        target = dict(host='target', node='target-node',
                      cell_uuid=self.cell_mappings['cell2'].uuid,
                      root_provider_uuid=uuids.target_node)
        report = mock.Mock()
        report._get_resource_provider.return_value = dict(
            uuid=uuids.target_node, root_provider_uuid=uuids.target_node,
            parent_provider_uuid=None, name='target-node')
        report.get_provider_traits.return_value = SimpleNamespace(
            traits={lun_target.TRAIT})
        return target, report

    def test_same_cell_target_qualifies_before_any_allocation_write(self):
        self._qualifies('cold_migrate')

    def test_live_target_qualifies(self):
        self._qualifies('live_migrate')

    def test_evacuate_target_qualifies(self):
        self._qualifies('evacuate')

    def test_unshelve_target_qualifies(self):
        self._qualifies('unshelve')

    def _qualifies(self, action):
        session = self.admitted(action)
        from nova.compute import lun_target
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        authority = lun_target.reference(session, spec)
        target, report = self.target()
        rpc = mock.Mock()
        reply = {'version': 1, 'guest_plan_version': 3}
        rpc.check_lun_target.return_value = reply
        self.assertEqual(reply, lun_target.qualify_target(
            self.context, spec, authority, target, report, rpc))
        rpc.check_lun_target.assert_called_once()
        report.claim_resources.assert_not_called()
        report.set_and_clear_allocations.assert_not_called()
        report.move_allocations.assert_not_called()

    def test_wrong_cell_child_trait_and_old_service_refuse_before_rpc(self):
        session = self.admitted()
        from nova.compute import lun_target
        from nova.db.main import api as db
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        authority = lun_target.reference(session, spec)
        target, report = self.target()
        rpc = mock.Mock()
        bad = dict(target, cell_uuid=self.cell_mappings['cell1'].uuid)
        self.assertRaises(exception.LunHotplugConflict,
                          lun_target.qualify_target, self.context, spec,
                          authority, bad, report, rpc)
        report._get_resource_provider.return_value['parent_provider_uuid'] = (
            target['root_provider_uuid'])
        self.assertRaises(exception.LunHotplugConflict,
                          lun_target.qualify_target, self.context, spec,
                          authority, target, report, rpc)
        provider = report._get_resource_provider.return_value
        provider['parent_provider_uuid'] = None
        service = objects.Service.get_by_host_and_binary(
            self.context, 'target', 'nova-compute')
        db.service_update(self.context, service.id, {'version': 80})
        self.assertRaises(exception.LunHotplugUnsupported,
                          lun_target.qualify_target, self.context, spec,
                          authority, target, report, rpc)
        rpc.check_lun_target.assert_not_called()
        report.claim_resources.assert_not_called()
        report.set_and_clear_allocations.assert_not_called()

    def test_old_compute_wire_refuses_before_send(self):
        from nova.compute import rpcapi
        client = rpcapi.ComputeAPI()
        wire = mock.Mock()
        wire.can_send_version.return_value = False
        with mock.patch.object(client.router, 'client', return_value=wire):
            self.assertRaises(exception.LunHotplugUnsupported,
                client.check_lun_target, self.context, 'target', core.UUID,
                {}, {}, None, objects.Flavor(extra_specs={}))
        wire.prepare.assert_not_called()

    def test_receiving_preflight_keeps_source_host_and_requires_exact_target(
        self):
        session = self.admitted()
        from nova.compute import lun_target
        from nova.virt.libvirt import lun_hotplug as native
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        authority = lun_target.reference(session, spec)
        target, report = self.target()
        self.manager.host = 'target'
        self.manager.driver.get_lun_connector.return_value = dict(
            host='target', ip='192.0.2.2', initiator='iqn.2026-01.test:target',
            wwpns=['1000000000000002'], wwnns=['2000000000000002'])
        self.manager.reportclient = report
        with mock.patch.object(self.manager.driver, 'supports_lun_target',
                               return_value=True), mock.patch.object(
                native.NativeAdapter, 'target_preflight',
                return_value={'version': 1}) as preflight:
            result = self.manager.check_lun_target(
                self.context, core.UUID, authority, target, None, spec.flavor)
        self.assertEqual(1, result['version'])
        self.assertEqual('compute1', objects.Instance.get_by_uuid(
            self.context, core.UUID).host)
        self.assertEqual(session.record['request']['topology'],
                         preflight.call_args.args[0])
        self.assertEqual([], self.events)
        self.manager.host = 'wrong-receiver'
        self.assertRaises(exception.LunHotplugConflict,
                          self.manager.check_lun_target, self.context,
                          core.UUID, authority, target, None, spec.flavor)

    def test_destination_connection_receipt_never_rewrites_source_bdm(self):
        self._destination_connection()

    def test_actual_pre_live_migration_uses_destination_receipt(self):
        self._destination_connection(pre_live=True)

    def test_offloaded_new_target_attachment_preserves_empty_source(self):
        self._destination_connection(offloaded=True)

    def test_target_native_resources_use_destination_host_gate(self):
        from nova.compute import volume_secret_contract
        with mock.patch.object(volume_secret_contract, 'gate',
                               wraps=volume_secret_contract.gate) as gate:
            self._destination_connection()
        self.assertEqual(['target'], [call.args[0]
                                      for call in gate.call_args_list])

    def test_pre_live_missing_binding_refuses_before_connect(self):
        self._destination_connection(pre_live=True, missing=True)

    def test_pre_live_device_drift_refuses_before_connect(self):
        self._destination_connection(
            pre_live=True, frontend_drift={'mount_device': '/dev/vdz'})

    def test_pre_live_type_drift_refuses_before_connect(self):
        self._destination_connection(pre_live=True,
                                     frontend_drift={'device_type': 'disk'})

    def test_pre_live_bus_drift_refuses_before_connect(self):
        self._destination_connection(pre_live=True,
                                     frontend_drift={'disk_bus': 'virtio'})

    def test_pre_live_boot_drift_refuses_before_connect(self):
        self._destination_connection(pre_live=True,
                                     frontend_drift={'boot_index': 9})

    def test_target_wrong_host_connector_refuses_before_connect(self):
        self._destination_connection(connector_drift='host')

    def test_target_wrong_fc_connector_refuses_before_connect(self):
        self._destination_connection(connector_drift='wwpns')

    def test_target_missing_connector_refuses_before_connect(self):
        self._destination_connection(connector_drift='missing')

    def test_pre_live_later_frontend_drift_precedes_all_connections(self):
        self._destination_connection(pre_live=True, extra=True,
                                     frontend_drift={'boot_index': 9})

    def test_pre_live_lun_and_ordinary_boot_cdrom_frontend(self):
        self._destination_connection(pre_live=True, extra=True)

    def test_target_local_connector_drift_before_dispatch_refuses(self):
        self._destination_connection(connector_drift='local')

    def test_target_uses_actual_readonly_selected_connector(self):
        from nova.tests.unit.virt.libvirt import test_lun_connector
        connector = dict(
            host='target', ip='192.0.2.2', initiator='iqn.2026-01.test:target',
            wwpns=['1000000000000002'], wwnns=['2000000000000002'])
        with test_lun_connector.read_peers(self, connector):
            self._destination_connection(actual_collector=True)

    def test_target_wrong_wwid_retains_without_rewriting_source(self):
        self._destination_connection(wrong_wwid=True)

    def test_target_connect_unknown_retains_without_rewriting_source(self):
        self._destination_connection(lost=True)

    def _destination_connection(self, pre_live=False, wrong_wwid=False,
                                lost=False, missing=False, offloaded=False,
                                frontend_drift=None, connector_drift=None,
                                extra=False, actual_collector=False):
        if offloaded:
            from nova.compute import lun_target
            self.offloaded()
            bdm = self.bdm()
            bdm.attachment_id = None
            bdm.save()
            session = lun_target.offloaded_unshelve(
                self.context, core.UUID, 'conductor1')
        else:
            session = self.admitted('live_migrate', extra=extra)
        from nova.compute import lun_target
        from nova.compute import storage_contract
        from nova.virt.libvirt import lun_hotplug as native
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.volume import cinder

        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        lun_target.reference(session, spec)
        target, report = self.target()
        original = storage_contract.bdm_binding(self.bdm())
        destination = copy.deepcopy(original)
        destination['attachment_id'] = uuids.destination_attachment
        destination['connection_info']['data'].pop('device_path', None)
        target_connector = dict(
            host='target', ip='192.0.2.2', initiator='iqn.2026-01.test:target',
            wwpns=['1000000000000002'], wwnns=['2000000000000002'])
        destinations = [destination]
        if extra:
            extra_binding = next(b for b in session.bindings
                                 if b['uuid'] != original['uuid'])
            extra_destination = copy.deepcopy(extra_binding)
            extra_destination['attachment_id'] = uuids.extra_target_attachment
            destinations.append(extra_destination)
        session.record = objects.InstanceDeviceMutation.target_delegate(
            self.context, session.record['id'], session.record['revision'],
            session.owner, target, destinations,
            storage_contract.connector_evidence(target_connector, 'target'))
        authority = lun_target.reference(session, spec)
        attachment = copy.deepcopy(self.volume_api.records[uuids.attachment])
        attachment['id'] = uuids.destination_attachment
        attachment['connector'] = copy.deepcopy(target_connector)
        self.volume_api.records[uuids.destination_attachment] = attachment
        if extra:
            from os_brick.initiator.connectors import fibre_channel
            # Exercise the owned ordinary wrapper and frontend, replacing
            # only the os-brick connect body that would access the test SAN.
            ordinary_connect = mock.Mock(
                return_value={'path': '/dev/mapper/test-cdrom'})

            def connect_volume(self, connection_properties):
                # Preserve the explicitly qualified os-brick signature.
                return ordinary_connect(self, connection_properties)

            self.patch(fibre_channel.FibreChannelConnector, 'connect_volume',
                       connect_volume)
            extra_attachment = copy.deepcopy(attachment)
            extra_attachment.update(id=uuids.extra_target_attachment,
                                    volume_id=uuids.extra_volume)
            self.volume_api.records[uuids.extra_target_attachment] = (
                extra_attachment)
            self.volume_api.get_volume_encryption_metadata = lambda *args: {}
            self.manager.driver._volume_api = self.volume_api
        self.manager.host = 'target'
        self.manager.driver.get_lun_connector.return_value = dict(
            host='target', ip='192.0.2.2', initiator='iqn.2026-01.test:target',
            wwpns=['1000000000000002'], wwnns=['2000000000000002'])
        self.manager.reportclient = report
        self.flags(host='target')
        if actual_collector:
            self.manager.driver.__dict__.pop('get_volume_connector', None)
            self.manager.driver.__dict__.pop('get_lun_connector', None)
        with mock.patch.object(self.manager.driver, 'supports_lun_target',
                               return_value=True), mock.patch.object(
                native.NativeAdapter, 'target_preflight', return_value={
                    'version': 1}), mock.patch.object(cinder, 'API',
                return_value=self.volume_api):
            receiving = lun_target.TargetSession(
                self.manager, self.context, core.UUID, authority, target)
            if connector_drift:
                connector = attachment['connector']
                if connector_drift == 'host':
                    connector['host'] = 'compute1'
                elif connector_drift == 'local':
                    wrong = dict(target_connector, wwpns=['1000000000000099'])
                    self.manager.driver.get_lun_connector.side_effect = [
                        target_connector, target_connector, wrong]
                elif connector_drift == 'wwpns':
                    connector['wwpns'] = ['1000000000000001']
                else:
                    attachment.pop('connector')
                self.assertRaises(exception.DeviceMutationConflict,
                    lun_startup.connect_volume, self.manager.driver,
                    self.instance, receiving, destination)
                self.assertEqual([], self.events)
                self.assertEqual({}, receiving.action('check')['phases'])
                self.assertEqual(original,
                                 storage_contract.bdm_binding(self.bdm()))
                return
            if wrong_wwid or lost:
                if wrong_wwid:
                    self.patch(native.identity, 'inspect_device', mock.Mock(
                        return_value={
                        'protocol': 'fibre_channel', 'wwid': '3' + '1' * 32,
                        'paths': native.connection_identity(destination[
                            'connection_info'])['paths'], 'multipath': True}))
                    error = exception.LunHotplugConflict
                else:
                    backend = self.driver._get_volume_driver.return_value
                    backend.connect_volume = (
                        mock.Mock(side_effect=TimeoutError()))
                    error = TimeoutError
                self.assertRaises(error, lun_startup.connect_volume,
                    self.manager.driver, self.instance, receiving, destination)
                self.assertEqual(original, storage_contract.bdm_binding(
                    self.bdm()))
                self.assertEqual('UNKNOWN', receiving.record['phases'][
                    'target_connect:' + original['uuid']]['state'])
                self.assertNotIn('disconnect', self.events)
                self.assertNotIn('start', self.events)
                return
            if pre_live:
                from nova.virt import block_device
                device = block_device.DriverVolumeBlockDevice(self.bdm())
                device['connection_info'] = destination['connection_info']
                devices = [device]
                if extra:
                    extra_device = block_device.DriverVolumeBlockDevice(
                        objects.BlockDeviceMapping.get_by_volume_and_instance(
                            self.context, uuids.extra_volume, core.UUID))
                    extra_device['connection_info'] = extra_destination[
                        'connection_info']
                    devices.append(extra_device)
                devices[-1].update(frontend_drift or {})
                migration = objects.LibvirtLiveMigrateData(
                    is_shared_block_storage=False,
                    is_shared_instance_path=False,
                    block_migration=False)
                self.manager.driver._supported_perf_events = []
                self.manager.driver._host.find_secret.return_value = None
                with mock.patch.object(self.manager.driver,
                        '_pre_live_migration_plug_vifs') as vifs:
                    if missing or frontend_drift:
                        self.assertRaises(exception.LunHotplugConflict,
                            self.manager.driver.pre_live_migration,
                            self.context, self.instance,
                            {'block_device_mapping':
                                [] if missing else devices},
                            [], None, migration,
                            lun_session=receiving)
                        self.assertEqual([], self.events)
                        self.assertEqual(original,
                            storage_contract.bdm_binding(self.bdm()))
                        return
                    prepared = self.manager.driver.pre_live_migration(
                        self.context, self.instance,
                        {'block_device_mapping': devices}, [], None, migration,
                        lun_session=receiving)
                self.assertIsInstance(prepared, lun_target.PreparedVolumes)
                self.assertNotIsInstance(
    prepared, objects.LibvirtLiveMigrateData)
                self.assertEqual(
    receiving.record['revision'],
     prepared.revision)
                vifs.assert_not_called()
                self.assertEqual(('sdb', 'scsi', 'lun'),
                    (prepared.bdms[0].dev, prepared.bdms[0].bus,
                     prepared.bdms[0].type))
                if extra:
                    ordinary_connect.assert_called_once()
                    self.assertEqual(('sdc', 'scsi', 'cdrom', 1),
                        (prepared.bdms[1].dev, prepared.bdms[1].bus,
                         prepared.bdms[1].type, prepared.bdms[1].boot_index))
                result = device['connection_info']
            else:
                result = lun_startup.connect_volume(
                    self.manager.driver, self.instance, receiving, destination)
        self.assertEqual('/dev/mapper/test-lun', result['data']['device_path'])
        self.assertEqual(original, storage_contract.bdm_binding(self.bdm()))
        self.assertEqual(None if offloaded else 'compute1',
                         objects.Instance.get_by_uuid(
                             self.context, core.UUID).host)
        phase = 'target_connect:' + original['uuid']
        self.assertEqual(
    'CONFIRMED',
     receiving.record['phases'][phase]['state'])
        self.assertEqual(result, receiving.record['phase_results'][phase][
            'output']['connection_info'])
        # The ordinary CD-ROM uses its own os-brick connector, asserted above.
        self.assertEqual(['connect'], self.events)
        provenance = receiving.record['action_receipts'][
            'destination']['connections'][original['uuid']]
        self.assertEqual('target', provenance['connector']['host'])
        self.assertEqual(['1000000000000002'],
                         provenance['connector']['initiators']['wwpns'])
        self.assertEqual(uuids.destination_attachment,
                         provenance['attachment_id'])

    def test_target_rejects_pre_v3_cache_plan_peer_before_target_effects(self):
        from nova.compute import lun_target
        session = self.admitted('cold_migrate')
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        authority = lun_target.reference(session, spec)
        target, report = self.target()
        for reply in ({'version': 1}, {'version': 1, 'guest_plan_version': 2},
                      {'version': 1, 'guest_plan_version': 3.0},
                      {'version': 1, 'guest_plan_version': True}):
            rpc = mock.Mock()
            rpc.check_lun_target.return_value = reply
            self.assertRaises(exception.LunHotplugUnsupported,
                lun_target.qualify_target, self.context, spec, authority,
                target, report, rpc)
        self.assertEqual([], self.events)
        report.claim_resources.assert_not_called()
