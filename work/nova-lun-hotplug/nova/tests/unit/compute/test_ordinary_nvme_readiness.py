# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Actual readiness endpoints; transport fake, no native qualification."""
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import context, exception, objects, test
from nova.compute import device_mutation_wire as wire
from nova.compute import manager, rpcapi
from nova.conductor import rpcapi as conductor_rpcapi
from nova.db.main import api as db, models
from nova.tests.unit.compute.test_device_mutation_wire import SerializedComputeWire
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
from nova.virt.libvirt import driver


class ReadinessWireTest(test.TestCase):
    NUMBER_OF_CELLS = 2

    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        self.cell = bind_test_cell(self, uuids.instance)
        db.service_create(self.context, dict(host='compute1', binary='nova-compute',
            topic='compute', version=objects.service.SERVICE_VERSION))
        self.conductor = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.conductor):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.compute = object.__new__(manager.ComputeManager)
        self.compute.host = 'compute1'
        self.compute.driver = object.__new__(driver.LibvirtDriver)
        self.peer = SerializedComputeWire(self.compute)
        self.patch(rpcapi.ComputeAPI, 'router', property(lambda api: self.peer))
        self.transport = wire.Transport(object.__new__(rpcapi.ComputeAPI))
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)

    def qualify(self):
        return self.transport.require_ordinary_nvme_contract(
            self.context, 'compute1', self.cell.uuid, 1)

    def test_actual_target_conductor_and_current_service_both_feature_modes(self):
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            self.assertEqual(dict(version=1, host='compute1', cell_uuid=self.cell.uuid), self.qualify())
        self.assertIn(('object_class_action_versions', 'require_ordinary_nvme_contract'), self.conductor.calls)
        self.assertEqual(2, len(self.peer.deliveries))
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).reader.using(self.context):
                self.assertEqual(0, self.context.session.query(models.InstanceDeviceMutation).count())

    def test_stale_service_wrong_cell_and_malformed_reply_refuse(self):
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).filter_by(host='compute1').update(dict(version=81))
        self.assertRaises(exception.DeviceMutationUnsupported, self.qualify)
        for value in (True, 1, dict(version=True, host='compute1', cell_uuid=self.cell.uuid),
                      dict(version=1, host='foreign', cell_uuid=self.cell.uuid),
                      dict(version=1, host='compute1', cell_uuid=uuids.foreign_cell)):
            with mock.patch.object(self.compute, 'require_device_mutation_contract', return_value=value):
                self.assertRaises(exception.DeviceMutationUnsupported, self.qualify)

    def test_old_endpoint_rpc_and_missing_conductor_method_refuse(self):
        with mock.patch.object(self.compute, 'require_device_mutation_contract',
                               side_effect=exception.DeviceMutationUnsupported()):
            self.assertRaises(exception.DeviceMutationUnsupported, self.qualify)
        with mock.patch.object(self.peer, 'can_send_version', return_value=False):
            self.assertRaises(exception.DeviceMutationUnsupported, self.qualify)
        from nova.objects import base
        class OldObject(base.NovaObject):
            VERSION = '1.20'
            @classmethod
            def obj_name(cls): return 'InstanceDeviceMutation'
        self.conductor.server_registry = dict(base.NovaObjectRegistry.obj_classes())
        self.conductor.server_registry['InstanceDeviceMutation'] = [OldObject]
        self.assertRaises(AttributeError, self.qualify)

    def test_public_capability_elevates_without_losing_current_cell(self):
        self.context.is_admin = False
        self.context.project_id = 'project'
        self.assertEqual(self.cell.uuid, self.qualify()['cell_uuid'])
        self.assertFalse(self.context.is_admin)
        self.context.cell_uuid = uuids.foreign_cell
        self.assertRaises(exception.DeviceMutationUnsupported, self.qualify)

    def test_other_families_stay_feature_gated_and_no_driver_substitution(self):
        self.flags(device_mutation_enabled=False, group='compute')
        self.assertRaises(exception.DeviceMutationUnsupported, wire.qualify,
            self.compute, self.context, 'volume_secret', 1)
        self.compute.driver = mock.Mock()
        self.assertRaises(exception.DeviceMutationUnsupported, self.qualify)

    def test_actual_cell_engine_mismatch_refuses_without_opening_another_database(self):
        # Mapping evidence contradicts the already selected cell engine.
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            wrong = self.context.__class__.from_dict(self.context.to_dict())
            wrong.cell_uuid = self.cell.uuid
            wrong.db_connection = db.create_context_manager(self.cell_mappings['cell0'].database_connection)
            from nova.db.main import ordinary_nvme_readiness
            self.assertRaises(exception.DeviceMutationUnsupported,
                ordinary_nvme_readiness.require, wrong, 'compute1', 1)

    def live_fixture(self):
        from nova.tests.unit.compute.test_ordinary_nvme_uncertainty import MigrationFlowTest
        from oslo_serialization import jsonutils
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            db.service_create(self.context, dict(host='compute2', binary='nova-compute',
                topic='compute', version=objects.service.SERVICE_VERSION))
            nodes = [db.compute_node_create(self.context, dict(host=host, uuid=getattr(uuids, host + '_node'),
                hypervisor_hostname=node, hypervisor_type='QEMU', hypervisor_version=8002000,
                vcpus=4, memory_mb=4096, local_gb=100, vcpus_used=0,
                memory_mb_used=0, local_gb_used=0, cpu_info='{}'))
                for host, node in (('compute1', 'node1'), ('compute2', 'node2'))]
            with mock.patch('nova.objects.base.NovaObject.indirection_api', None):
                objects.HostMapping(self.context, host='compute2', cell_mapping=self.cell).create()
                instance = objects.Instance(self.context, uuid=uuids.instance, project_id='project',
                    user_id='user', host='compute1', node='node1', compute_id=nodes[0]['id'],
                    vm_state='active', task_state='migrating')
                instance.create()
                migration = objects.Migration(self.context, uuid=uuids.migration,
                    instance_uuid=instance.uuid, project_id='project', source_compute='compute1',
                    dest_compute='compute2', source_node='node1', dest_node='node2',
                    dest_compute_id=nodes[1]['id'],
                    migration_type='live-migration', status='preparing', cross_cell_move=False)
                migration.create()
                bdm = objects.BlockDeviceMapping(self.context, uuid=uuids.bdm,
                    instance_uuid=instance.uuid, source_type='volume', destination_type='volume',
                    volume_id=uuids.volume, attachment_id=uuids.attachment,
                    connection_info=jsonutils.dumps(dict(driver_volume_type='nvmeof', data={})))
                bdm.create()
        source = MigrationFlowTest.compute(self); source.host = 'compute1'
        target = object.__new__(manager.ComputeManager); target.host = 'compute2'
        target.network_api = mock.Mock(); target.volume_api = mock.Mock()
        target._validate_instance_group_policy = mock.Mock()
        target._notify_about_instance_usage = mock.Mock()
        for compute in (source, target):
            compute.driver = object.__new__(driver.LibvirtDriver)
            compute.driver.get_volume_connector = mock.Mock()
            compute.driver.pre_live_migration = mock.Mock()
            compute.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)
        peers = {compute.host: SerializedComputeWire(compute) for compute in (source, target)}
        class Pair:
            def client(self, context): return self
            def can_send_version(self, version): return version in ('6.7', '6.0')
            def prepare(self, **kwargs):
                if kwargs['version'] == '6.0':
                    return peers[kwargs['server']]
                return peers[kwargs['server']].prepare(**kwargs)
        self.peer = Pair()
        self.peers = peers
        source._get_neutron_events_for_live_migration = mock.Mock(side_effect=AssertionError('events reached'))
        source._cleanup_pre_live_migration = mock.Mock()
        target.network_api.get_instance_nw_info.side_effect = AssertionError('network reached')
        return source, target, instance, migration, bdm

    def test_actual_live_source_old_target_refuses_before_events_or_disk(self):
        source, target, instance, migration, bdm = self.live_fixture()
        target.require_device_mutation_contract = mock.Mock(side_effect=exception.DeviceMutationUnsupported())
        data = objects.LibvirtLiveMigrateData(block_migration=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            source._do_pre_live_migration_from_source, self.context, 'compute2',
            instance, False, migration, data, [bdm])
        source._get_neutron_events_for_live_migration.assert_not_called()
        source._cleanup_pre_live_migration.assert_not_called()
        target.driver.get_volume_connector.assert_not_called()
        self.assertFalse(data.obj_attr_is_set('migration'))

    def test_actual_live_target_missing_migration_refuses_before_attachments(self):
        source, target, instance, migration, bdm = self.live_fixture()
        data = objects.LibvirtLiveMigrateData(old_vol_attachment_ids={uuids.volume: uuids.attachment})
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            target.pre_live_migration, self.context, instance, None, data)
        self.assertEqual({uuids.volume: uuids.attachment}, data.old_vol_attachment_ids)
        target.network_api.get_instance_nw_info.assert_not_called()
        target.driver.get_volume_connector.assert_not_called()
        target.volume_api.attachment_create.assert_not_called()

    def test_actual_live_pair_serializes_correlated_migration_before_target_work(self):
        import contextlib
        source, target, instance, migration, bdm = self.live_fixture()
        source._get_neutron_events_for_live_migration.side_effect = None
        source._get_neutron_events_for_live_migration.return_value = []
        source.virtapi = mock.Mock()
        source.virtapi.wait_for_instance_event.side_effect = lambda *a, **kw: contextlib.nullcontext()
        target.network_api.get_instance_nw_info.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        original = target.pre_live_migration
        received = []
        def receive(context, instance, disk, migrate_data):
            received.append(migrate_data.migration)
            return original(context, instance, disk, migrate_data)
        target.pre_live_migration = receive
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            data = objects.LibvirtLiveMigrateData(block_migration=False)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, migration, data, [bdm])
            self.assertEqual(migration.id, data.migration.id)
        self.assertEqual([migration.uuid, migration.uuid], [value.uuid for value in received])
        self.assertIsNot(received[0], migration)
        self.assertEqual(2, target.network_api.get_instance_nw_info.call_count)
        source._cleanup_pre_live_migration.assert_not_called()
        target.driver.get_volume_connector.assert_not_called()
        target.volume_api.attachment_create.assert_not_called()
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, bdm.volume_id, instance.uuid)
        self.assertEqual(uuids.attachment, current.attachment_id)

    def test_live_correlations_and_request_project_refuse_before_events(self):
        source, target, instance, migration, bdm = self.live_fixture()
        for field, value in (('uuid', uuids.foreign_migration), ('source_compute', 'foreign'),
                             ('dest_compute', 'foreign'), ('status', 'running'),
                             ('project_id', 'foreign'), ('cross_cell_move', True)):
            changed = migration.obj_clone(); setattr(changed, field, value)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, changed, objects.LibvirtLiveMigrateData(), [bdm])
        wrong = self.context.__class__.from_dict(self.context.to_dict())
        wrong.is_admin = False; wrong.project_id = 'foreign'
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            source._do_pre_live_migration_from_source, wrong, 'compute2', instance,
            False, migration, objects.LibvirtLiveMigrateData(), [bdm])
        source._get_neutron_events_for_live_migration.assert_not_called()
        source._cleanup_pre_live_migration.assert_not_called()

    def test_live_peer_cell_and_current_instance_drift_refuse(self):
        from types import SimpleNamespace
        source, target, instance, migration, bdm = self.live_fixture()
        original = objects.HostMapping.get_by_host
        def mapping(context, host):
            if host == 'compute2':
                return SimpleNamespace(cell_mapping=SimpleNamespace(uuid=uuids.foreign_cell))
            return original(context, host)
        with mock.patch.object(objects.HostMapping, 'get_by_host', side_effect=mapping):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            db.instance_update(self.context, instance.uuid, dict(host='foreign'))
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            source._do_pre_live_migration_from_source, self.context, 'compute2',
            instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
        source._get_neutron_events_for_live_migration.assert_not_called()

    def test_live_unresolved_volume_ci_requires_readiness_but_known_other_protocol_does_not(self):
        from oslo_serialization import jsonutils
        source, target, instance, migration, bdm = self.live_fixture()
        target.require_device_mutation_contract = mock.Mock(side_effect=exception.DeviceMutationUnsupported())
        for value in (None, '', '{broken', '{}', '{"driver_volume_type":"nvmeof"}'):
            bdm.connection_info = value
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
        source._get_neutron_events_for_live_migration.assert_not_called()
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='rbd', data={}))
        self.assertRaisesRegex(AssertionError, 'events reached',
            source._do_pre_live_migration_from_source, self.context, 'compute2',
            instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])

    def test_live_durable_pending_and_local_lost_ack_precede_capability_failure(self):
        from types import SimpleNamespace
        from nova.compute import device_mutation, ordinary_md_runtime as runtime
        from nova.compute import ordinary_nvme_legacy as legacy
        source, target, instance, migration, bdm = self.live_fixture()
        state = runtime.State()
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', state)
        request = legacy.request('connect', instance.uuid, instance.project_id, self.cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        record = objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context,
            uuids.operation, source.host, self.cell.uuid, uuids.executor, request)
        with mock.patch.object(source, 'require_device_mutation_contract') as unused, \
                mock.patch.object(wire, 'qualify', side_effect=AssertionError('capability reached')) as qualify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
            qualify.assert_not_called()
        grant = record['phases']['legacy_nvme_connect']['grant']
        invocation = SimpleNamespace(grant=grant, intent=legacy.intent(record),
            _owner_thread=runtime.THREAD.get_ident(), _started=False, session=SimpleNamespace(record=record))
        state.register(source.host, record, invocation)
        objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'], source.host,
            self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record),
            grant, dict(version=1, completed=True, action='connect'))
        # Simulated lost owner ACK: current DB is confirmed, local exclusion remains.
        with mock.patch.object(objects.Migration, 'get_by_id_and_instance', side_effect=AssertionError('read reached')) as read:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
            read.assert_not_called()
        source._get_neutron_events_for_live_migration.assert_not_called()
        self.assertTrue(state.pending_instance(source.host, instance.uuid))

    def test_other_instance_durable_pending_does_not_classify_this_live_call(self):
        from nova.compute import ordinary_nvme_legacy as legacy
        source, target, instance, migration, bdm = self.live_fixture()
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            db.instance_create(self.context, dict(uuid=uuids.other_instance, project_id='project',
                user_id='user', host=source.host))
        request = legacy.request('connect', uuids.other_instance, 'project', self.cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.other_volume, data={}), {})
        objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, uuids.operation,
            source.host, self.cell.uuid, uuids.executor, request)
        self.assertRaisesRegex(AssertionError, 'events reached',
            source._do_pre_live_migration_from_source, self.context, 'compute2',
            instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])

    def test_capability_does_not_grant_or_redefine_service_execution_authority(self):
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).filter_by(host='compute1').update(
                    dict(disabled=True, forced_down=True))
        self.assertEqual(dict(version=1, host='compute1', cell_uuid=self.cell.uuid), self.qualify())

    def test_live_readiness_transport_loss_is_fixed_before_effects(self):
        from oslo_serialization import jsonutils
        source, target, instance, migration, bdm = self.live_fixture()
        def unavailable(method, request):
            if jsonutils.loads(request).get('objmethod') == 'require_ordinary_nvme_contract':
                raise RuntimeError('PRIVATE-READINESS-DIAGNOSTIC')
            return request
        self.conductor.before = unavailable
        data = objects.LibvirtLiveMigrateData()
        error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            source._do_pre_live_migration_from_source, self.context, 'compute2',
            instance, False, migration, data, [bdm])
        self.assertNotIn('PRIVATE-READINESS', str(error))
        source._get_neutron_events_for_live_migration.assert_not_called()
        source._cleanup_pre_live_migration.assert_not_called()
        self.assertFalse(data.obj_attr_is_set('migration'))

    def test_authorized_nonadmin_live_checks_project_before_elevated_reads(self):
        source, target, instance, migration, bdm = self.live_fixture()
        self.context.is_admin = False; self.context.project_id = 'project'
        self.assertRaisesRegex(AssertionError, 'events reached',
            source._do_pre_live_migration_from_source, self.context, 'compute2',
            instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
        self.assertFalse(self.context.is_admin)

    def test_live_restart_keeps_durable_pending_after_current_bdm_changes(self):
        from oslo_serialization import jsonutils
        from nova.compute import ordinary_md_runtime as runtime
        from nova.compute import ordinary_nvme_legacy as legacy
        source, target, instance, migration, bdm = self.live_fixture()
        request = legacy.request('connect', instance.uuid, instance.project_id, self.cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, uuids.operation,
            source.host, self.cell.uuid, uuids.executor, request)
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='fibre_channel', data={}))
        bdm.save()
        for current in ([bdm], []):
            if not current:
                bdm.destroy()
            with mock.patch.object(wire, 'qualify', side_effect=AssertionError('capability reached')) as qualify:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                    source._do_pre_live_migration_from_source, self.context, 'compute2',
                    instance, False, migration, objects.LibvirtLiveMigrateData(), current)
                qualify.assert_not_called()
        source._get_neutron_events_for_live_migration.assert_not_called()
        source._cleanup_pre_live_migration.assert_not_called()

    def test_live_known_other_clear_does_not_require_peer_capability(self):
        from oslo_serialization import jsonutils
        source, target, instance, migration, bdm = self.live_fixture()
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='fibre_channel', data={}))
        bdm.save()
        with mock.patch.object(wire, 'qualify', side_effect=AssertionError('capability reached')) as qualify:
            self.assertRaisesRegex(AssertionError, 'events reached',
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
            qualify.assert_not_called()

    def test_current_pending_classifier_is_not_service_readiness(self):
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).filter_by(host='compute1').update(
                    dict(version=81, disabled=True, forced_down=True))
        value = objects.InstanceDeviceMutation.ordinary_nvme_pending(
            self.context, 'compute1', uuids.instance, self.cell.uuid)
        self.assertEqual(dict(version=1, host='compute1', instance_uuid=uuids.instance,
                              cell_uuid=self.cell.uuid, pending=False), value)
        self.assertRaises(exception.DeviceMutationUnsupported, self.qualify)

    def test_live_clear_other_protocol_service81_skips_endpoint(self):
        from oslo_serialization import jsonutils
        source, target, instance, migration, bdm = self.live_fixture()
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='fibre_channel', data={}))
        bdm.save()
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).update(
                    dict(version=81, disabled=True, forced_down=True))
        with mock.patch.object(wire, 'qualify', side_effect=AssertionError('capability reached')) as qualify:
            self.assertRaisesRegex(AssertionError, 'events reached',
                source._do_pre_live_migration_from_source, self.context, 'compute2',
                instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
            qualify.assert_not_called()

    def test_prior_same_instance_other_host_in_cell_still_blocks(self):
        from oslo_serialization import jsonutils
        from nova.compute import ordinary_nvme_legacy as legacy
        from nova.compute import ordinary_md_runtime as runtime
        source, target, instance, migration, bdm = self.live_fixture()
        request = legacy.request('disconnect', instance.uuid, instance.project_id, self.cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}),
            dict(force=False, destroy_secrets=True))
        record = objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, uuids.operation,
            target.host, self.cell.uuid, uuids.executor, request)
        self.assertEqual(target.host, record['admitted_host'])
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='fibre_channel', data={}))
        bdm.save()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            source._do_pre_live_migration_from_source, self.context, target.host,
            instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
        source._get_neutron_events_for_live_migration.assert_not_called()

    def test_live_current_classifier_malformed_old_or_unavailable_never_clears(self):
        from oslo_serialization import jsonutils
        source, target, instance, migration, bdm = self.live_fixture()
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='fibre_channel', data={}))
        bdm.save()
        good = dict(version=1, host=source.host, cell_uuid=self.cell.uuid,
                    instance_uuid=instance.uuid, pending=False)
        replies = [None, True, dict(good, pending=0), dict(good, version=True),
                   dict(good, host='foreign'), dict(good, instance_uuid=uuids.other_instance),
                   dict(good, cell_uuid=uuids.foreign_cell), dict(good, extra='unexpected')]
        for reply in replies:
            with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_pending', return_value=reply):
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                    source._do_pre_live_migration_from_source, self.context, target.host,
                    instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
        for error in (AttributeError('old conductor'), RuntimeError('PRIVATE-CLASSIFIER')):
            with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_pending', side_effect=error):
                result = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                    source._do_pre_live_migration_from_source, self.context, target.host,
                    instance, False, migration, objects.LibvirtLiveMigrateData(), [bdm])
                self.assertNotIn('PRIVATE-CLASSIFIER', str(result))
        source._get_neutron_events_for_live_migration.assert_not_called()

    def cold_fixture(self, phase, same_host=False, stale_destination=False):
        source, target, instance, migration, bdm = self.live_fixture()
        migration.migration_type = 'resize'
        migration.old_instance_type_id = 1; migration.new_instance_type_id = 2
        migration.status = {'prep': 'pre-migrating', 'resize': 'pre-migrating',
            'finish': 'post-migrating', 'confirm': 'confirming',
            'revert': 'reverting', 'finish_revert': 'reverting'}[phase]
        if same_host:
            migration.dest_compute = source.host; migration.dest_node = 'node1'
            migration.dest_compute_id = instance.compute_id
        if phase == 'prep':
            migration.dest_compute = 'stale-target' if stale_destination else None
            migration.dest_node = 'stale-node' if stale_destination else None
            migration.dest_compute_id = None
        migration.save()
        instance.task_state = {'prep': 'resize_prep', 'resize': 'resize_prep',
            'finish': 'resize_migrated', 'confirm': None,
            'revert': 'resize_reverting', 'finish_revert': 'resize_reverting'}[phase]
        if phase not in ('prep', 'resize'):
            instance.host = migration.dest_compute; instance.node = migration.dest_node
            instance.compute_id = migration.dest_compute_id
        instance.save()
        selected = (source if phase in ('resize', 'confirm', 'finish_revert') or same_host else target)
        return source, target, selected, instance, migration, bdm

    def test_cold_prep_old_source_refuses_before_notifications_or_claim(self):
        source, target, selected, instance, migration, bdm = self.cold_fixture('prep')
        source.require_device_mutation_contract = mock.Mock(side_effect=exception.DeviceMutationUnsupported())
        target._send_prep_resize_notifications = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        target._prep_resize = mock.Mock()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, target.prep_resize,
            self.context, {}, instance, objects.Flavor(id=2), None, {}, 'node2', True, migration, [])
        target._send_prep_resize_notifications.assert_not_called()
        target._prep_resize.assert_not_called()
        source.require_device_mutation_contract.assert_called_once()

    def test_cold_source_old_destination_refuses_before_power_or_status(self):
        source, target, selected, instance, migration, bdm = self.cold_fixture('resize')
        target.require_device_mutation_contract = mock.Mock(side_effect=exception.DeviceMutationUnsupported())
        source._resize_instance = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        source._revert_allocation = mock.Mock()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, source.resize_instance,
            self.context, instance, {}, migration, objects.Flavor(id=2), True, None)
        source._resize_instance.assert_not_called()
        source._revert_allocation.assert_not_called()
        target.require_device_mutation_contract.assert_called_once()

    def test_cold_finish_old_source_refuses_before_attachment_swap(self):
        source, target, selected, instance, migration, bdm = self.cold_fixture('finish')
        source.require_device_mutation_contract = mock.Mock(side_effect=exception.DeviceMutationUnsupported())
        target._finish_resize_helper = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        target._delete_allocation_after_move = mock.Mock()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, target.finish_resize,
            self.context, None, {}, instance, migration, None)
        target._finish_resize_helper.assert_not_called()
        target._delete_allocation_after_move.assert_not_called()
        source.require_device_mutation_contract.assert_called_once()

    def cold_prep_positive(self, same_host=False, stale=False):
        source, target, selected, instance, migration, bdm = self.cold_fixture(
            'prep', same_host=same_host, stale_destination=stale)
        selected._send_prep_resize_notifications = mock.Mock(
            side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        selected._prep_resize = mock.Mock()
        from nova.compute import ordinary_nvme_readiness as readiness
        # Direct public correlation witness exposes failures before the safe
        # fixed-error caller boundary, without weakening that boundary.
        readiness._cold_current(self.context, instance, migration, selected.host,
            'prep', 'node1' if same_host else 'node2')
        before = migration.obj_to_primitive()
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, selected.prep_resize,
                self.context, {}, instance, objects.Flavor(id=2), None, {},
                'node1' if same_host else 'node2', True, migration, [])
        self.assertEqual(2, selected._send_prep_resize_notifications.call_count)
        self.assertEqual(before, migration.obj_to_primitive())
        selected._prep_resize.assert_not_called()

    def test_cold_prep_accepts_unassigned_destination_without_mutating_row(self):
        self.cold_prep_positive()

    def test_cold_prep_accepts_selected_target_over_stale_reschedule_destination(self):
        self.cold_prep_positive(stale=True)

    def test_cold_prep_preserves_same_host_resize_to_different_flavor(self):
        self.cold_prep_positive(same_host=True)

    def test_cold_source_and_finish_current_phase_reach_next_boundary(self):
        from nova.compute import ordinary_nvme_readiness as readiness
        source, target, selected, instance, migration, bdm = self.cold_fixture('resize')
        original = migration.obj_to_primitive()
        self.assertEqual(migration.uuid, readiness.cold(source, self.context, instance,
            migration, phase='resize').uuid)
        self.assertEqual(original, migration.obj_to_primitive())
        migration.status = 'post-migrating'; migration.save()
        instance.host = migration.dest_compute; instance.node = migration.dest_node
        instance.compute_id = migration.dest_compute_id
        instance.task_state = 'resize_migrated'; instance.save()
        target._finish_resize_helper = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, target.finish_resize,
            self.context, None, {}, instance, migration, None)
        target._finish_resize_helper.assert_called_once()

    def cold_completion_refusal(self, phase, available=False, task=None):
        import contextlib
        from eventlet import timeout
        from nova.compute import utils as compute_utils
        source, target, selected, instance, migration, bdm = self.cold_fixture(phase)
        if task is not None:
            instance.task_state = task; instance.save()
        selected.notifier = mock.Mock()
        peer = target if selected is source else source
        peer.require_device_mutation_contract = (mock.Mock(wraps=peer.require_device_mutation_contract)
            if available else mock.Mock(side_effect=exception.DeviceMutationUnsupported()))
        marker = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        with contextlib.ExitStack() as stack:
            stack.enter_context(timeout.Timeout(5))
            if phase == 'confirm':
                selected._confirm_resize = marker
                selected._delete_allocation_after_move = mock.Mock()
                selected._delete_scheduler_instance_info = mock.Mock()
                selected._delete_stashed_flavor_info = mock.Mock()
                original = objects.Instance.get_by_uuid
                def read(context, uuid, **kwargs):
                    return instance if kwargs.get('expected_attrs') else original(context, uuid, **kwargs)
                stack.enter_context(mock.patch.object(objects.Instance, 'get_by_uuid', side_effect=read))
                call = lambda: selected.confirm_resize(self.context, instance, migration)
            elif phase == 'revert':
                stack.enter_context(mock.patch.object(compute_utils, 'notify_usage_exists', marker))
                call = lambda: selected.revert_resize(self.context, instance, migration, None)
            else:
                selected._finish_revert_resize = marker
                selected._delete_stashed_flavor_info = mock.Mock()
                call = lambda: selected.finish_revert_resize(self.context, instance, migration, None)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call)
        marker.assert_called_once() if available else marker.assert_not_called()
        peer.require_device_mutation_contract.assert_called_once()

    def test_cold_confirm_old_destination_refuses_before_network_teardown(self):
        self.cold_completion_refusal('confirm')

    def test_cold_revert_old_source_refuses_before_network_or_destroy(self):
        self.cold_completion_refusal('revert')

    def test_cold_finish_revert_old_destination_refuses_before_attachment_swap(self):
        self.cold_completion_refusal('finish_revert')

    def cold_prep_failure(self, incomplete):
        source, target, selected, instance, migration, bdm = self.cold_fixture('prep')
        failure = exception.OrdinaryNVMeConsumerIncomplete() if incomplete else test.TestingException()
        target._send_prep_resize_notifications = mock.Mock(
            side_effect=[None, RuntimeError('PRIVATE-NOTIFICATION')] if incomplete else None)
        target._get_scheduler_hints = mock.Mock(return_value={})
        target._prep_resize = mock.Mock(side_effect=failure)
        target._revert_allocation = mock.Mock()
        target._reschedule_resize_or_reraise = mock.Mock(side_effect=failure)
        target._set_instance_obj_error_state = mock.Mock()
        with mock.patch.object(migration, 'save') as save:
            result = self.assertRaises(type(failure), target.prep_resize,
                self.context, {}, instance, objects.Flavor(id=2), None, {}, 'node2', True, migration, [])
            if incomplete:
                self.assertNotIn('PRIVATE-NOTIFICATION', str(result))
                target._revert_allocation.assert_not_called()
                target._reschedule_resize_or_reraise.assert_not_called()
                target._set_instance_obj_error_state.assert_not_called()
                save.assert_not_called()
            else:
                target._revert_allocation.assert_called_once()
                target._reschedule_resize_or_reraise.assert_called_once()
        target._prep_resize.assert_called_once()

    def test_cold_prep_incomplete_preserves_resources_through_final_notification_failure(self):
        self.cold_prep_failure(True)

    def test_cold_prep_ordinary_error_keeps_reschedule_and_allocation_rollback(self):
        self.cold_prep_failure(False)

    def test_cold_prep_node_replacement_during_endpoint_read_refuses(self):
        from nova.compute import ordinary_nvme_readiness as readiness
        source, target, selected, instance, migration, bdm = self.cold_fixture('prep')
        original = source.require_device_mutation_contract
        def replace(context, family, version):
            result = original(context, family, version)
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.query(models.ComputeNode).filter_by(host='compute2').update(
                        dict(uuid=uuids.replaced_node))
            return result
        source.require_device_mutation_contract = replace
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, readiness.cold,
            target, self.context, instance, migration, phase='prep', node='node2')

    def test_cold_confirm_current_pair_reaches_inner_cleanup_boundary(self):
        self.cold_completion_refusal('confirm', available=True)

    def test_cold_revert_current_pair_reaches_next_boundary(self):
        self.cold_completion_refusal('revert', available=True)

    def test_cold_finish_revert_current_pair_reaches_next_boundary(self):
        self.cold_completion_refusal('finish_revert', available=True)

    def test_cold_actual_prep_rpc_preserves_unassigned_migration_and_selected_node(self):
        source, target, selected, instance, migration, bdm = self.cold_fixture('prep')
        target._send_prep_resize_notifications = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        received = []
        original = target.prep_resize
        def receive(context, **kwargs):
            received.append((kwargs['migration'], kwargs['node']))
            return original(context, **kwargs)
        target.prep_resize = receive
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            source.compute_rpcapi.prep_resize(self.context, instance, {}, objects.Flavor(id=2),
                target.host, migration, None, {}, 'node2', True, [])
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self.peers[target.host].deliver, self.peers[target.host].queue.pop(0))
        self.assertEqual(2, target._send_prep_resize_notifications.call_count)
        self.assertIsNot(migration, received[0][0])
        self.assertEqual([(migration.uuid, None, 'node2')] * 2,
            [(value.uuid, value.dest_compute, node) for value, node in received])

    def test_cold_bad_phase_node_or_correlation_refuses_before_peer(self):
        from nova.compute import ordinary_nvme_readiness as readiness
        source, target, selected, instance, migration, bdm = self.cold_fixture('prep')
        with mock.patch.object(wire, 'qualify', side_effect=AssertionError('peer reached')) as qualify:
            for phase, node in (('arbitrary', 'node2'), ('prep', 'node1'), ('resize', 'node2')):
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, readiness.cold,
                    target, self.context, instance, migration, phase=phase, node=node)
            for field, value in (('uuid', uuids.foreign_migration), ('project_id', 'foreign'),
                                 ('source_compute', 'foreign'), ('status', 'running'),
                                 ('cross_cell_move', True), ('new_instance_type_id', 3)):
                changed = migration.obj_clone(); setattr(changed, field, value)
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, readiness.cold,
                    target, self.context, instance, changed, phase='prep', node='node2')
            qualify.assert_not_called()

    def test_cold_durable_other_host_pending_precedes_changed_current_protocol(self):
        from oslo_serialization import jsonutils
        from nova.compute import ordinary_nvme_legacy as legacy, ordinary_md_runtime as runtime
        source, target, selected, instance, migration, bdm = self.cold_fixture('prep')
        request = legacy.request('connect', instance.uuid, instance.project_id, self.cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, uuids.operation,
            source.host, self.cell.uuid, uuids.executor, request)
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='fibre_channel', data={}))
        bdm.save()
        target._send_prep_resize_notifications = mock.Mock(side_effect=AssertionError('notification reached'))
        with mock.patch.object(wire, 'qualify', side_effect=AssertionError('capability reached')) as qualify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, target.prep_resize,
                self.context, {}, instance, objects.Flavor(id=2), None, {}, 'node2', True, migration, [])
            qualify.assert_not_called()
        target._send_prep_resize_notifications.assert_not_called()

    def test_cold_peer_wrong_cell_and_malformed_reply_refuse(self):
        from types import SimpleNamespace
        from nova.compute import ordinary_nvme_readiness as readiness
        source, target, selected, instance, migration, bdm = self.cold_fixture('prep')
        original = objects.HostMapping.get_by_host
        def mapping(context, host):
            return (SimpleNamespace(cell_mapping=SimpleNamespace(uuid=uuids.foreign_cell))
                    if host == source.host else original(context, host))
        with mock.patch.object(objects.HostMapping, 'get_by_host', side_effect=mapping):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, readiness.cold,
                target, self.context, instance, migration, phase='prep', node='node2')
        for result in (True, dict(version=1, host=source.host, cell_uuid=uuids.foreign_cell),
                       dict(version=True, host=source.host, cell_uuid=self.cell.uuid)):
            with mock.patch.object(source, 'require_device_mutation_contract', return_value=result):
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, readiness.cold,
                    target, self.context, instance, migration, phase='prep', node='node2')

    def test_cold_confirm_during_delete_preserves_existing_cleanup_route(self):
        self.cold_completion_refusal('confirm', available=True, task='deleting')

    def test_cold_confirm_during_soft_delete_preserves_existing_cleanup_route(self):
        self.cold_completion_refusal('confirm', available=True, task='soft-deleting')

    def test_actual_api_delete_confirm_serializes_current_deleting_tasks(self):
        import contextlib
        from eventlet import timeout
        from nova.compute import api as compute_api
        source, target, selected, instance, migration, bdm = self.cold_fixture('confirm')
        api = object.__new__(compute_api.API)
        api.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)
        api._record_action_start = mock.Mock()
        source._confirm_resize = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        source._delete_allocation_after_move = mock.Mock()
        source._delete_scheduler_instance_info = mock.Mock()
        source._delete_stashed_flavor_info = mock.Mock()
        original_read = objects.Instance.get_by_uuid
        def read(context, uuid, **kwargs):
            return instance.obj_clone() if kwargs.get('expected_attrs') else original_read(context, uuid, **kwargs)
        original_receive = source.confirm_resize
        received = []
        def receive(context, instance, migration):
            received.append(instance)
            return original_receive(context, instance, migration)
        source.confirm_resize = receive
        with timeout.Timeout(5), mock.patch.object(objects.Instance, 'get_by_uuid', side_effect=read):
            for task in ('deleting', 'soft-deleting'):
                instance.task_state = task; instance.save()
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                    api._confirm_resize_on_deleting, self.context, instance)
        self.assertEqual(2, source._confirm_resize.call_count)
        self.assertEqual(['deleting', 'soft-deleting'], [value.task_state for value in received])
        self.assertIsNot(instance, received[0])
        source._delete_allocation_after_move.assert_not_called()
        source._delete_stashed_flavor_info.assert_not_called()

    def test_cold_confirm_unrelated_task_is_not_delete_normalization(self):
        from nova.compute import ordinary_nvme_readiness as readiness
        source, target, selected, instance, migration, bdm = self.cold_fixture('confirm')
        instance.task_state = 'rebuilding'; instance.save()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, readiness.cold,
            source, self.context, instance, migration, phase='confirm')

    def local_fixture(self):
        source, target, instance, migration, bdm = self.live_fixture()
        self.flags(device_mutation_enabled=False, group='compute')
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).filter_by(host=source.host).update(dict(version=81))
        return source, instance, bdm

    def test_local_initial_build_old_service_refuses_before_create_or_claim(self):
        compute, instance, bdm = self.local_fixture()
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._build_and_run_instance,
            self.context, instance, {}, [], None, None, [], [bdm], 'node1', {}, {})
        compute._notify_about_instance_usage.assert_not_called()

    def test_local_extend_old_service_refuses_before_volume_read_or_bdm_save(self):
        compute, instance, bdm = self.local_fixture()
        compute.volume_api.get.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute.extend_volume,
            self.context, instance, bdm.volume_id)
        compute.volume_api.get.assert_not_called()
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, bdm.volume_id, instance.uuid)
        self.assertEqual(bdm.volume_size, current.volume_size)

    def test_local_unshelve_old_service_refuses_before_state_or_block_prep(self):
        compute, instance, bdm = self.local_fixture()
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._unshelve_instance,
            self.context, instance, {}, {}, 'node1', None, [])
        compute._notify_about_instance_usage.assert_not_called()

    def test_local_shutdown_old_service_refuses_before_network_or_destroy(self):
        compute, instance, bdm = self.local_fixture()
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
            self.context, instance, [bdm])
        compute._notify_about_instance_usage.assert_not_called()

    def test_local_delete_old_service_refuses_before_event_clear(self):
        compute, instance, bdm = self.local_fixture()
        compute.instance_events = mock.Mock()
        compute.instance_events.clear_events_for_instance.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._delete_instance,
            self.context, instance, [bdm])
        compute.instance_events.clear_events_for_instance.assert_not_called()

    def test_local_attach_old_service_refuses_before_notification_and_attach(self):
        import fixtures
        from nova.compute import utils as compute_utils
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')
        compute, instance, bdm = self.local_fixture()
        bdm.device_name = '/dev/vdb'; bdm.save()
        with mock.patch.object(compute_utils, 'notify_about_volume_attach_detach',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as notify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                compute.attach_volume, self.context, instance, bdm)
        notify.assert_not_called()
        compute.volume_api.attachment_delete.assert_not_called()

    def test_local_detach_old_service_refuses_before_notification_and_stats(self):
        import fixtures
        from nova.compute import utils as compute_utils
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')
        compute, instance, bdm = self.local_fixture()
        with mock.patch.object(compute_utils, 'notify_about_volume_attach_detach',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as notify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute.detach_volume,
                self.context, bdm.volume_id, instance, bdm.attachment_id)
        notify.assert_not_called()
        compute.volume_api.attachment_delete.assert_not_called()

    def test_local_swap_unknown_new_connection_requires_capability_even_old_fc(self):
        from nova.compute import utils as compute_utils
        compute, instance, bdm = self.local_fixture()
        bdm.connection_info = '{"driver_volume_type":"fibre_channel","data":{}}'; bdm.save()
        with mock.patch.object(compute_utils, 'notify_about_volume_swap',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as notify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._do_swap_volume,
                self.context, bdm.volume_id, uuids.new_volume, instance, uuids.new_attachment)
        notify.assert_not_called()
        compute.driver.get_volume_connector.assert_not_called()

    def test_local_rebuild_old_service_refuses_before_image_and_claim(self):
        compute, instance, bdm = self.local_fixture()
        compute.image_api = mock.Mock()
        with mock.patch.object(objects.ImageMeta, 'from_image_ref',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute.rebuild_instance,
                self.context, instance, uuids.old_image, uuids.image, [], None, {}, [bdm],
                False, False, False, None, 'node1', {}, None, [])
        image.assert_not_called()

    def test_local_build_positive_both_flags_preserves_receiver_and_original_context(self):
        compute, target, instance, migration, bdm = self.live_fixture()
        self.context.is_admin = False; self.context.project_id = instance.project_id
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._build_and_run_instance,
                self.context, instance, {}, [], None, None, [], [bdm], 'node1', {}, {})
        self.assertEqual(2, compute._notify_about_instance_usage.call_count)
        self.assertFalse(self.context.is_admin)
        self.assertIn(('object_class_action_versions', 'require_ordinary_nvme_contract'), self.conductor.calls)

    def test_local_shutdown_foreign_project_before_elevation_and_moved_host_positive(self):
        compute, target, instance, migration, bdm = self.live_fixture()
        instance.host = target.host; instance.node = 'node2'
        instance.compute_id = migration.dest_compute_id; instance.save()
        self.context.is_admin = False; self.context.project_id = 'foreign-project'
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
            self.context, instance, [bdm])
        compute._notify_about_instance_usage.assert_not_called()
        self.context.project_id = instance.project_id
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
            self.context, instance, [bdm])
        compute._notify_about_instance_usage.assert_called_once()
        self.assertFalse(self.context.is_admin)

    def test_local_known_other_and_absent_bdm_clear_skip_floor_but_not_classifier(self):
        compute, instance, bdm = self.local_fixture()
        bdm.connection_info = '{"driver_volume_type":"fibre_channel","data":{}}'; bdm.save()
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        for bdms in ([bdm], []):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
                self.context, instance, bdms)
        self.assertEqual(2, compute._notify_about_instance_usage.call_count)
        methods = [method for action, method in self.conductor.calls]
        self.assertIn('ordinary_nvme_pending', methods)
        self.assertNotIn('require_ordinary_nvme_contract', methods)

    def test_local_read_unavailable_and_wrong_cell_cannot_become_clear(self):
        compute, target, instance, migration, bdm = self.live_fixture()
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        for error in (AttributeError('old method'), RuntimeError('PRIVATE-AUTHORITY')):
            with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_pending', side_effect=error):
                result = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
                    self.context, instance, [])
                self.assertNotIn('PRIVATE-AUTHORITY', str(result))
        with mock.patch.object(objects.InstanceDeviceMutation, 'require_ordinary_nvme_contract',
                               return_value=dict(version=1, host=compute.host, cell_uuid=uuids.foreign_cell)):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
                self.context, instance, [bdm])
        compute._notify_about_instance_usage.assert_not_called()

    def test_local_other_driver_keeps_existing_entry_without_libvirt_observation(self):
        compute, instance, bdm = self.local_fixture()
        compute.driver = mock.Mock()
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_pending',
                               side_effect=AssertionError('Libvirt-only probe')) as probe:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
                self.context, instance, [bdm])
        probe.assert_not_called(); compute._notify_about_instance_usage.assert_called_once()

    def test_local_pending_survives_changed_protocol_fresh_process_and_confirm_loss(self):
        from nova.compute import ordinary_md_runtime as runtime, ordinary_nvme_legacy as legacy
        from nova.compute import device_mutation
        compute, target, instance, migration, bdm = self.live_fixture()
        request = legacy.request('connect', instance.uuid, instance.project_id, self.cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        record = objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, uuids.operation,
            compute.host, self.cell.uuid, uuids.executor, request)
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        bdm.connection_info = '{"driver_volume_type":"fibre_channel","data":{}}'; bdm.save()
        compute._notify_about_instance_usage.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
                self.context, instance, [bdm])
        grant = record['phases']['legacy_nvme_connect']['grant']
        from types import SimpleNamespace
        from nova.compute import lun_startup
        invocation = lun_startup.Invocation(SimpleNamespace(record=record), grant, legacy.intent(record))
        runtime.STATE.register(compute.host, record, invocation)
        objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'], compute.host,
            self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record),
            grant, dict(version=1, completed=True, action='connect'))
        # Committed success with lost local acknowledgement still excludes.
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_pending',
                               side_effect=AssertionError('local quarantine must precede RPC')) as query:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, compute._shutdown_instance,
                self.context, instance, [])
        query.assert_not_called(); compute._notify_about_instance_usage.assert_not_called()

    def instance_probe(self, *, version=1, instance_uuid=uuids.instance, project_id='project', cell_uuid=None):
        class ProbeWire(SerializedComputeWire):
            def can_send_version(self, version):
                return version == '6.14'
            def prepare(self, **kwargs):
                if kwargs != dict(server=self.compute.host, version='6.14'):
                    raise AssertionError(kwargs)
                return self
        self.peer = ProbeWire(self.compute)
        api = object.__new__(rpcapi.ComputeAPI)
        self.assertTrue(callable(getattr(api, 'query_ordinary_nvme_instance', None)))
        return api.query_ordinary_nvme_instance(self.context, self.compute.host,
            version, instance_uuid, project_id, cell_uuid or self.cell.uuid)

    def test_instance_probe_absent_instance_service81_both_profiles_and_flags(self):
        from nova.virt import fake
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).update(dict(version=81))
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            for actual, expected in ((driver.LibvirtDriver, 'libvirt'), (fake.FakeDriver, 'other')):
                self.compute.driver = object.__new__(actual)
                result = self.instance_probe()
                self.assertEqual(dict(version=1, host='compute1', cell_uuid=self.cell.uuid,
                    instance_uuid=uuids.instance, project_id='project', profile=expected, pending=False), result)
        self.assertNotIn(('object_class_action_versions', 'require_ordinary_nvme_contract'), self.conductor.calls)
        self.assertIn(('object_class_action_versions', 'ordinary_nvme_pending'), self.conductor.calls)

    def test_instance_probe_rejects_foreign_project_wrong_route_cell_and_bool_version(self):
        self.context.is_admin = False; self.context.project_id = 'project'
        self.assertFalse(self.instance_probe()['pending'])
        for args in (dict(project_id='foreign'), dict(cell_uuid=uuids.foreign_cell), dict(version=True)):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, self.instance_probe, **args)
        self.assertFalse(self.context.is_admin)

    def test_instance_probe_preserves_absent_instance_pending_and_local_lost_ack_for_other_driver(self):
        from types import SimpleNamespace
        from nova.compute import device_mutation, lun_startup, ordinary_md_runtime as runtime
        from nova.compute import ordinary_nvme_legacy as legacy
        from nova.virt import fake
        self.compute.driver = object.__new__(fake.FakeDriver)
        request = legacy.request('connect', uuids.instance, 'project', self.cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        record = objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, uuids.operation,
            'compute1', self.cell.uuid, uuids.executor, request)
        self.assertEqual('absent', record['action_receipts']['legacy_nvme']['instance_state'])
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.assertTrue(self.instance_probe()['pending'])
        self.assertFalse(self.instance_probe(instance_uuid=uuids.other_instance)['pending'])
        grant = record['phases']['legacy_nvme_connect']['grant']
        invocation = lun_startup.Invocation(SimpleNamespace(record=record), grant, legacy.intent(record))
        runtime.STATE.register('compute1', record, invocation)
        objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'], 'compute1',
            self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record),
            grant, dict(version=1, completed=True, action='connect'))
        result = self.instance_probe()
        self.assertEqual('other', result['profile']); self.assertTrue(result['pending'])
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.assertFalse(self.instance_probe()['pending'])

    def test_instance_probe_old_transport_malformed_reply_and_unreadable_authority_refuse(self):
        api = object.__new__(rpcapi.ComputeAPI)
        # Original fixture peer only supports 6.7; do not send new method.
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, api.query_ordinary_nvme_instance,
            self.context, 'compute1', 1, uuids.instance, 'project', self.cell.uuid)
        self.assertEqual([], self.peer.deliveries)
        good = dict(version=1, host='compute1', cell_uuid=self.cell.uuid,
                    instance_uuid=uuids.instance, project_id='project', profile='libvirt', pending=False)
        for value in (None, True, dict(good, version=True), dict(good, pending=0),
                      dict(good, host='wrong'), dict(good, cell_uuid=uuids.foreign_cell),
                      dict(good, instance_uuid=uuids.other_instance), dict(good, project_id='foreign'),
                      dict(good, profile='qemu'), dict(good, extra='PRIVATE-REPLY')):
            with mock.patch.object(self.compute, 'query_ordinary_nvme_instance', return_value=value):
                error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, self.instance_probe)
                self.assertNotIn('PRIVATE-REPLY', str(error))
        for error in (AttributeError('old conductor'), RuntimeError('PRIVATE-AUTHORITY')):
            with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_pending', side_effect=error):
                value = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, self.instance_probe)
                self.assertNotIn('PRIVATE-AUTHORITY', str(value))
