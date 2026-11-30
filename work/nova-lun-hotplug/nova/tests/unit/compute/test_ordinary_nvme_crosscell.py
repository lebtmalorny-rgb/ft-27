# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Two real cell DBs, fixed receiving conductors, serialized fake compute RPC."""
from unittest import mock

import fixtures
from oslo_db.sqlalchemy import enginefacade
import oslo_messaging
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import context, exception, objects, rpc, test
from nova.compute import manager, rpcapi
from nova.conductor import rpcapi as conductor_rpcapi
from nova.db.main import api as db
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
from nova.tests.unit.compute.test_device_mutation_wire import SerializedComputeWire
from nova.virt.libvirt import driver


class CellComputeWire(SerializedComputeWire):
    def __init__(self, compute, cell, conductor):
        super().__init__(compute)
        self.cell, self.conductor = cell, conductor
        self.drop_cell_hint = False

    def can_send_version(self, version):
        return version in ('6.14', '6.7', '6.0')

    def prepare(self, **kwargs):
        if kwargs.get('server') != self.compute.host or not self.can_send_version(kwargs.get('version')):
            raise AssertionError('wrong fake transport target')
        return self

    def deliver(self, packet):
        raw, method, args = packet
        received = context.RequestContext.from_dict(jsonutils.loads(raw))
        context.set_target_cell(received, self.cell)
        if self.drop_cell_hint:
            received.cell_uuid = None
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True), mock.patch.object(
                objects.base.NovaObject, 'indirection_api', self.conductor):
            values = self.serializer.deserialize_entity(received, jsonutils.loads(args))
            self.deliveries.append((method, values))
            result = getattr(self.compute, method)(received, **values)
            encoded = jsonutils.dumps(self.serializer.serialize_entity(received, result))
            return self.serializer.deserialize_entity(received, jsonutils.loads(encoded))


class CrossCellReadinessTest(test.TestCase):
    NUMBER_OF_CELLS = 2

    def setUp(self):
        super().setUp()
        from nova.tests.fixtures.nova import DB_SCHEMA
        # The common RPCFixture intentionally collapses every declared cell URL
        # to CONF fake:/. This route test needs real fake-driver transports for
        # each explicit mapping; no network transport or permissive identity fake.
        def cell_transport(url):
            if type(url) is not str or not url.startswith('fake://'):
                raise AssertionError('non-fake cell transport')
            value = oslo_messaging.get_rpc_transport(db.CONF, url=url,
                allowed_remote_exmods=rpc.get_allowed_exmods())
            self.addCleanup(value.cleanup)
            return value
        self.patch(rpc, 'create_transport', cell_transport)
        self.directory = self.useFixture(fixtures.TempDir()).path
        self.contexts, self.cells, self.computes, self.peers = {}, {}, {}, {}
        for number, host in ((1, 'source'), (2, 'target')):
            cell = self.cell_mappings['cell' + str(number)]
            url = 'sqlite:///' + self.directory + '/' + host + '.sqlite'
            mgr = enginefacade.transaction_context()
            mgr.configure(**db._get_db_conf(db.CONF.database, connection=url))
            engine = mgr.writer.get_engine()
            with engine.connect() as connection:
                connection.connection.executescript(DB_SCHEMA[('main', None)])
            self.addCleanup(engine.dispose)
            db.create_context_manager.__self__._ctxt_mgrs[url] = mgr
            cell.database_connection = url; cell.save()
            context.CELL_CACHE.pop(cell.uuid, None)
            ctx = context.get_admin_context()
            context.set_target_cell(ctx, cell)
            objects.HostMapping(ctx, host=host, cell_mapping=cell).create()
            db.service_create(ctx, dict(host=host, binary='nova-compute', topic='compute', version=82))
            compute = object.__new__(manager.ComputeManager)
            compute.host = host; compute.driver = object.__new__(driver.LibvirtDriver)
            conductor = ConductorWire(self); conductor.server_cell = cell
            with mock.patch('nova.rpc.get_client', return_value=conductor):
                proxy = conductor_rpcapi.ConductorAPI()
            self.peers[host] = CellComputeWire(compute, cell, proxy)
            self.contexts[host], self.cells[host], self.computes[host] = ctx, cell, compute
        peers = self.peers
        class Router:
            def client(self, ctxt):
                matches = [peer for peer in peers.values() if peer.cell.uuid == ctxt.cell_uuid]
                if len(matches) != 1:
                    raise AssertionError('unmapped transport')
                return matches[0]
        self.patch(rpcapi.ComputeAPI, 'router', property(lambda api: Router()))
        self.api = object.__new__(rpcapi.ComputeAPI)
        from nova.tests.unit.compute.test_ordinary_nvme_uncertainty import MigrationFlowTest
        # Real reporting wrappers, finite fake event/fault notification leaves.
        MigrationFlowTest.compute(self)
        for compute in self.computes.values():
            compute.compute_rpcapi = self.api
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', __import__(
            'nova.compute.ordinary_md_runtime', fromlist=['State']).State())

    def probe(self, host, instance_uuid=uuids.instance):
        return self.api.query_ordinary_nvme_instance(self.contexts[host], host, 1,
            instance_uuid, 'project', self.cells[host].uuid)

    def test_actual_two_cell_routes_keep_absent_instance_journal_local(self):
        from nova.db.main import ordinary_nvme_legacy
        from nova.compute import ordinary_nvme_legacy as contract
        source, target = self.contexts['source'], self.contexts['target']
        self.assertIsNot(db.get_engine(context=source), db.get_engine(context=target))
        self.assertNotEqual(db.get_engine(context=source).url, db.get_engine(context=target).url)
        request = contract.request('connect', uuids.instance, 'project', self.cells['source'].uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        ordinary_nvme_legacy.publish(source, uuids.operation, 'source', self.cells['source'].uuid,
            uuids.executor, request)
        self.assertTrue(self.probe('source')['pending'])
        self.assertFalse(self.probe('target')['pending'])
        self.assertEqual(self.cells['target'].uuid, self.probe('target')['cell_uuid'])
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.query_ordinary_nvme_instance, source, 'target', 1, uuids.instance,
            'project', self.cells['target'].uuid)
        self.assertEqual(1, len(self.peers['source'].deliveries))
        self.assertEqual(2, len(self.peers['target'].deliveries))

    def begin_fixture(self):
        from nova.conductor.tasks import cross_cell_migrate
        nodes = {}
        for host, ctx in self.contexts.items():
            node_values = dict(host=host, uuid=getattr(uuids, host + '_node'),
                hypervisor_hostname=host + '-node', hypervisor_type='QEMU', hypervisor_version=8002000,
                vcpus=4, memory_mb=4096, local_gb=100, vcpus_used=0,
                memory_mb_used=0, local_gb_used=0, cpu_info='{}')
            if host == 'target':
                db.compute_node_create(ctx, dict(node_values, host='other', uuid=uuids.other_node,
                                                hypervisor_hostname='other-node'))
            nodes[host] = db.compute_node_create(ctx, node_values)
        source = self.contexts['source']
        objects.InstanceMapping(source, instance_uuid=uuids.instance,
            project_id='project', cell_mapping=self.cells['source']).create()
        instance = objects.Instance(source, uuid=uuids.instance, project_id='project', user_id='user',
            host='source', node='source-node', compute_id=nodes['source']['id'],
            vm_state='active', task_state='resize_prep', system_metadata={})
        instance.create()
        migration = objects.Migration(source, uuid=uuids.migration, instance_uuid=instance.uuid,
            source_compute='source', source_node='source-node',
            migration_type='resize', status='pre-migrating', cross_cell_move=False,
            project_id='project', old_instance_type_id=1, new_instance_type_id=2)
        migration.create()
        bdm = objects.BlockDeviceMapping(source, uuid=uuids.bdm, instance_uuid=instance.uuid,
            source_type='volume', destination_type='volume', volume_id=uuids.volume,
            connection_info=jsonutils.dumps(dict(driver_volume_type='nvmeof', data={})))
        bdm.create()
        selection = objects.Selection(service_host='target', nodename='target-node',
            cell_uuid=self.cells['target'].uuid)
        task = cross_cell_migrate.CrossCellMigrationTask(source, instance, None, None, migration,
            self.api, selection, [])
        task._perform_external_api_checks = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        return task, instance, migration, bdm, nodes

    def test_crosscell_begin_old_target_refuses_before_crosscell_save_or_external_checks(self):
        task, instance, migration, bdm, nodes = self.begin_fixture()
        self.peers['target'].can_send_version = mock.Mock(return_value=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task.execute)
        task._perform_external_api_checks.assert_not_called()
        current = objects.Migration.get_by_uuid(self.contexts['source'], migration.uuid)
        self.assertFalse(current.cross_cell_move)
        self.assertEqual([], self.peers['target'].deliveries)

    def test_crosscell_begin_target_lost_ack_blocks_before_target_copy_even_other_profile(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime, device_mutation
        from nova.compute import ordinary_nvme_legacy as contract
        from nova.db.main import ordinary_nvme_legacy
        from nova.virt import fake
        task, instance, migration, bdm, nodes = self.begin_fixture()
        self.computes['target'].driver = object.__new__(fake.FakeDriver)
        ctx, cell = self.contexts['target'], self.cells['target']
        request = contract.request('connect', instance.uuid, instance.project_id, cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        record = ordinary_nvme_legacy.publish(ctx, uuids.operation, 'target', cell.uuid, uuids.executor, request)
        grant = record['phases']['legacy_nvme_connect']['grant']
        invocation = lun_startup.Invocation(SimpleNamespace(record=record), grant, contract.intent(record))
        runtime.STATE.register('target', record, invocation)
        ordinary_nvme_legacy.confirm(ctx, record['id'], 'target', cell.uuid,
            record['request']['consumer'], record['revision'], device_mutation.owner(record), grant,
            dict(version=1, completed=True, action='connect'))
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task.execute)
        task._perform_external_api_checks.assert_not_called()
        self.assertRaises(exception.InstanceNotFound, objects.Instance.get_by_uuid, ctx, instance.uuid)
        self.assertTrue(runtime.STATE.pending_instance('target', instance.uuid))

    def test_crosscell_begin_positive_uses_both_mapped_profiles_before_existing_body(self):
        task, instance, migration, bdm, nodes = self.begin_fixture()
        self.assertNotEqual(nodes['source']['id'], nodes['target']['id'])
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task.execute)
        task._perform_external_api_checks.assert_called_once()
        current = objects.Migration.get_by_uuid(self.contexts['source'], migration.uuid)
        self.assertTrue(current.cross_cell_move)
        for peer in self.peers.values():
            self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                             [method for method, args in peer.deliveries])
        self.assertRaises(exception.InstanceNotFound, objects.Instance.get_by_uuid,
            self.contexts['target'], instance.uuid)

    def test_crosscell_begin_other_driver_does_not_require_libvirt_floor_or_parser(self):
        from nova.virt import fake
        from nova.db.main import models
        task, instance, migration, bdm, nodes = self.begin_fixture()
        for host, compute in self.computes.items():
            compute.driver = object.__new__(fake.FakeDriver)
            with db.get_context_manager(self.contexts[host]).writer.using(self.contexts[host]):
                self.contexts[host].session.query(models.Service).update(dict(version=81))
        with mock.patch('nova.compute.ordinary_nvme_readiness.potential',
                        side_effect=AssertionError('not a universal driver parser')) as classify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task.execute)
        classify.assert_not_called()
        task._perform_external_api_checks.assert_called_once()
        for peer in self.peers.values():
            self.assertEqual(['query_ordinary_nvme_instance'], [method for method, args in peer.deliveries])

    def copy_fixture(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, bdm, nodes = self.begin_fixture()
        migration.cross_cell_move = True; migration.save()
        target = self.contexts['target']
        # Different row IDs in each cell are intentional.
        objects.Instance(target, uuid=uuids.other_instance, project_id='project',
            user_id='user', host='target', node='target-node', compute_id=nodes['target']['id'],
            vm_state='active').create()
        objects.Migration(target, uuid=uuids.other_migration, instance_uuid=uuids.other_instance,
            source_compute='target', source_node='target-node', status='finished',
            migration_type='resize', cross_cell_move=False).create()
        copied = flows.clone_creatable_object(target, instance,
            delete_fields=['fault', 'pci_devices', 'services', 'tags'])
        copied.hidden = True; copied.create()
        target_migration = flows.clone_creatable_object(target, migration); target_migration.create()
        target_bdm = flows.clone_creatable_object(target, bdm); target_bdm.create()
        return task, instance, migration, copied, target_migration, target_bdm, nodes

    def test_crosscell_target_copy_rechecks_peer_before_any_target_db_write(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, bdm, nodes = self.begin_fixture()
        migration.cross_cell_move = True; migration.save()
        self.peers['target'].can_send_version = mock.Mock(return_value=False)
        with mock.patch.object(flows.TargetDBSetupTask, '_execute',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as copy:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task._setup_target_cell_db)
        copy.assert_not_called()
        self.assertRaises(exception.InstanceNotFound, objects.Instance.get_by_uuid,
            self.contexts['target'], instance.uuid)

    def test_crosscell_prep_dest_rechecks_source_before_ports_and_attachments(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, target_migration, bdm, nodes = self.copy_fixture()
        self.assertNotEqual(migration.id, target_migration.id)
        self.assertNotEqual(instance.id, copied.id)
        self.assertNotEqual(copied.compute_id, nodes['target']['id'])
        self.peers['source'].can_send_version = mock.Mock(return_value=False)
        prep = flows.PrepResizeAtDestTask(self.contexts['target'], copied, None, target_migration,
            None, self.api, task.host_selection, mock.Mock(), mock.Mock())
        prep._create_port_bindings = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, prep.execute)
        prep._create_port_bindings.assert_not_called()
        prep.volume_api.attachment_create.assert_not_called()

    def test_crosscell_prep_dest_positive_keeps_foreign_copied_compute_id(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, target_migration, bdm, nodes = self.copy_fixture()
        self.assertNotEqual(instance.id, copied.id)
        self.assertNotEqual(migration.id, target_migration.id)
        self.assertNotEqual(copied.compute_id, nodes['target']['id'])
        prep = flows.PrepResizeAtDestTask(self.contexts['target'], copied, None, target_migration,
            None, self.api, task.host_selection, mock.Mock(), mock.Mock())
        prep._create_port_bindings = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, prep.execute)
        prep._create_port_bindings.assert_called_once()
        for peer in self.peers.values():
            self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                             [method for method, args in peer.deliveries])
        current = objects.Instance.get_by_uuid(self.contexts['target'], copied.uuid)
        self.assertEqual(instance.compute_id, current.compute_id)
        self.assertEqual('source', current.host)
        self.assertEqual('pre-migrating', target_migration.status)

    def test_crosscell_prep_target_node_drift_after_probe_refuses_before_ports(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        from nova.db.main import models
        task, instance, migration, copied, target_migration, bdm, nodes = self.copy_fixture()
        prep = flows.PrepResizeAtDestTask(self.contexts['target'], copied, None, target_migration,
            None, self.api, task.host_selection, mock.Mock(), mock.Mock())
        prep._create_port_bindings = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        original = self.peers['target'].call
        def drift(ctx, method, **kwargs):
            result = original(ctx, method, **kwargs)
            if method == 'query_ordinary_nvme_instance':
                target = self.contexts['target']
                with db.get_context_manager(target).writer.using(target):
                    target.session.query(models.ComputeNode).filter_by(id=nodes['target']['id']).update(
                        dict(uuid=uuids.replacement_node))
            return result
        with mock.patch.object(self.peers['target'], 'call', side_effect=drift):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, prep.execute)
        prep._create_port_bindings.assert_not_called()
        self.assertTrue(self.peers['target'].deliveries)

    def test_crosscell_prep_receiver_rechecks_old_source_without_transferred_cell_hint(self):
        task, instance, migration, copied, target_migration, bdm, nodes = self.copy_fixture()
        target = self.computes['target']
        target._send_prep_resize_notifications = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.peers['target'].drop_cell_hint = True
        self.peers['source'].can_send_version = mock.Mock(return_value=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_dest, self.contexts['target'], copied,
            None, 'target-node', target_migration, None, None, 'target')
        target._send_prep_resize_notifications.assert_not_called()

    def test_crosscell_prep_other_driver_receiver_does_not_bypass_local_lost_ack(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime, device_mutation
        from nova.compute import ordinary_nvme_legacy as contract
        from nova.db.main import ordinary_nvme_legacy
        from nova.virt import fake
        task, instance, migration, copied, target_migration, bdm, nodes = self.copy_fixture()
        target = self.computes['target']; target.driver = object.__new__(fake.FakeDriver)
        target._send_prep_resize_notifications = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        ctx, cell = self.contexts['target'], self.cells['target']
        request = contract.request('connect', copied.uuid, copied.project_id, cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}), {})
        record = ordinary_nvme_legacy.publish(ctx, uuids.operation, 'target', cell.uuid, uuids.executor, request)
        grant = record['phases']['legacy_nvme_connect']['grant']
        invocation = lun_startup.Invocation(SimpleNamespace(record=record), grant, contract.intent(record))
        runtime.STATE.register('target', record, invocation)
        ordinary_nvme_legacy.confirm(ctx, record['id'], 'target', cell.uuid,
            record['request']['consumer'], record['revision'], device_mutation.owner(record), grant,
            dict(version=1, completed=True, action='connect'))
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_dest, ctx, copied,
            None, 'target-node', target_migration, None, None, 'target')
        target._send_prep_resize_notifications.assert_not_called()

    def replace_database(self, host):
        cell = self.cells[host]
        old = db.get_engine(context=self.contexts[host])
        url = 'sqlite:///' + self.directory + '/' + host + '-replacement.sqlite'
        mgr = enginefacade.transaction_context()
        mgr.configure(**db._get_db_conf(db.CONF.database, connection=url))
        new = mgr.writer.get_engine(); self.addCleanup(new.dispose)
        before, after = old.raw_connection(), new.raw_connection()
        try:
            before.driver_connection.backup(after.driver_connection)
        finally:
            before.close(); after.close()
        db.create_context_manager.__self__._ctxt_mgrs[url] = mgr
        cell.database_connection = url; cell.save()
        context.CELL_CACHE.pop(cell.uuid, None)
        return new

    def replace_target_database(self):
        return self.replace_database('target')

    def test_crosscell_target_copy_refuses_stale_future_context_after_same_uuid_route_change(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        from nova.conductor.tasks import ordinary_nvme_readiness as readiness
        task, instance, migration, bdm, nodes = self.begin_fixture()
        migration.cross_cell_move = True; migration.save()
        original, changed = readiness.begin, []
        def change(*args, **kwargs):
            old = db.get_engine(context=task._target_cell_context)
            new = self.replace_target_database()
            self.assertIsNot(old, new)
            changed.append(True)
            return original(*args, **kwargs)
        with mock.patch.object(readiness, 'begin', side_effect=change), mock.patch.object(
                flows.TargetDBSetupTask, '_execute', side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as copy:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task._setup_target_cell_db)
        self.assertEqual([True], changed)
        copy.assert_not_called()

    def test_crosscell_begin_refuses_cached_transport_after_same_uuid_address_change(self):
        task, instance, migration, bdm, nodes = self.begin_fixture()
        cell = self.cells['target']
        original_transport = self.contexts['target'].mq_connection
        cell.transport_url = 'fake://changed-endpoint/'; cell.save()
        self.assertIs(original_transport, context.CELL_CACHE[cell.uuid][1])
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task.execute)
        task._perform_external_api_checks.assert_not_called()

    def test_crosscell_begin_refuses_cached_transport_query_drift(self):
        task, instance, migration, bdm, nodes = self.begin_fixture()
        cell = self.cells['target']
        cell.transport_url = 'fake://nowhere/?route=changed'; cell.save()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task.execute)
        task._perform_external_api_checks.assert_not_called()

    def test_route_fixture_diagnostic_preserves_declared_url(self):
        from oslo_messaging import transport
        from nova.compute import ordinary_nvme_readiness as readiness
        for host in ('source', 'target'):
            ctx, cell = self.contexts[host], self.cells[host]
            self.assertIs(type(ctx.mq_connection), transport.RPCTransport)
            expected = transport.TransportURL.parse(db.CONF, cell.transport_url)
            # Boolean only: transport identity may carry credentials.
            self.assertTrue(readiness._transport_identity(ctx.mq_connection._driver._url)
                            == readiness._transport_identity(expected))

    def test_crosscell_prep_receiver_positive_without_cell_hint_uses_actual_local_node(self):
        task, instance, migration, copied, target_migration, bdm, nodes = self.copy_fixture()
        target = self.computes['target']
        target._send_prep_resize_notifications = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.peers['target'].drop_cell_hint = True
        self.assertNotEqual(copied.compute_id, nodes['target']['id'])
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_dest, self.contexts['target'], copied,
            None, 'target-node', target_migration, None, None, 'target')
        target._send_prep_resize_notifications.assert_called_once()
        self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                         [method for method, args in self.peers['source'].deliveries])

    def receiver_claim_fixture(self, failure=None, report_failure=False):
        task, instance, migration, copied, selected, bdm, nodes = self.copy_fixture()
        target = self.computes['target']
        target.reportclient = mock.Mock()
        target.reportclient.get_allocs_for_consumer.return_value = {'allocations': {}}
        target.rt = mock.Mock()
        target.rt.resize_claim.side_effect = failure
        calls = []
        def notification(*args):
            calls.append(args[2])
            if report_failure and len(calls) == 2:
                raise RuntimeError('REPORTING-PRIVATE-CANARY')
        target._send_prep_resize_notifications = mock.Mock(side_effect=notification)
        copied.migration_context = None; copied.save()
        self.peers['target'].drop_cell_hint = True
        return target, copied, selected, calls

    def test_crosscell_prep_claim_uncertainty_survives_conversion_and_final_reporting(self):
        target, copied, selected, calls = self.receiver_claim_fixture(
            exception.OrdinaryNVMeConsumerIncomplete(), True)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_dest, self.contexts['target'], copied,
            None, 'target-node', selected, None, None, 'target')
        target.rt.resize_claim.assert_called_once()
        self.assertEqual(2, len(calls))
        self.assertNotIn('REPORTING-PRIVATE-CANARY', self.stdlog.logger.output)

    def test_crosscell_prep_claim_normal_error_still_reports_precheck_failure(self):
        target, copied, selected, calls = self.receiver_claim_fixture(RuntimeError('ordinary failure'))
        # Fake wire does not unpack the server's expected-exception envelope.
        error = self.assertRaises(oslo_messaging.ExpectedException,
            self.api.prep_snapshot_based_resize_at_dest, self.contexts['target'], copied,
            None, 'target-node', selected, None, None, 'target')
        self.assertIsInstance(error.exc_info[1], exception.MigrationPreCheckError)
        target.rt.resize_claim.assert_called_once()
        self.assertEqual(2, len(calls))

    def test_crosscell_prep_receiver_other_profiles_clear_81_skip_parser(self):
        from nova.virt import fake
        from nova.db.main import models
        target, copied, selected, calls = self.receiver_claim_fixture()
        for host, compute in self.computes.items():
            compute.driver = object.__new__(fake.FakeDriver)
            with db.get_context_manager(self.contexts[host]).writer.using(self.contexts[host]):
                self.contexts[host].session.query(models.Service).update(dict(version=81))
        with mock.patch('nova.compute.ordinary_nvme_readiness.potential',
                        side_effect=AssertionError('not a universal parser')) as classify:
            result = self.api.prep_snapshot_based_resize_at_dest(self.contexts['target'], copied,
                None, 'target-node', selected, None, None, 'target')
        self.assertIsNone(result)
        classify.assert_not_called()
        target.rt.resize_claim.assert_called_once()
        self.assertEqual(2, len(calls))

    def test_crosscell_prep_receiver_foreign_project_and_phase_refuse_before_effects(self):
        task, instance, migration, copied, selected, bdm, nodes = self.copy_fixture()
        target = self.computes['target']
        target._send_prep_resize_notifications = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        ctx = context.RequestContext('user', 'foreign', is_admin=False)
        context.set_target_cell(ctx, self.cells['target'])
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_dest, ctx, copied,
            None, 'target-node', selected, None, None, 'target')
        self.assertFalse(self.peers['source'].deliveries)
        selected.status = 'migrating'; selected.save()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_dest, self.contexts['target'], copied,
            None, 'target-node', selected, None, None, 'target')
        target._send_prep_resize_notifications.assert_not_called()
        self.assertFalse(self.peers['source'].deliveries)

    def test_crosscell_prep_receiver_rechecks_node_after_peer_observation(self):
        from nova.db.main import models
        task, instance, migration, copied, selected, bdm, nodes = self.copy_fixture()
        target = self.computes['target']
        target._send_prep_resize_notifications = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        original = self.peers['source'].call
        def drift(ctx, method, **kwargs):
            result = original(ctx, method, **kwargs)
            if method == 'query_ordinary_nvme_instance':
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
                    local = self.contexts['target']
                    with db.get_context_manager(local).writer.using(local):
                        local.session.query(models.ComputeNode).filter_by(id=nodes['target']['id']).update(
                            dict(uuid=uuids.replacement_node))
            return result
        with mock.patch.object(self.peers['source'], 'call', side_effect=drift):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self.api.prep_snapshot_based_resize_at_dest, self.contexts['target'], copied,
                None, 'target-node', selected, None, None, 'target')
        target._send_prep_resize_notifications.assert_not_called()
        self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                         [method for method, args in self.peers['source'].deliveries])

    def claimed_fixture(self):
        values = self.copy_fixture()
        task, instance, migration, copied, selected, bdm, nodes = values
        selected.dest_compute = 'target'; selected.dest_node = 'target-node'
        selected.dest_compute_id = nodes['target']['id']; selected.dest_host = '192.0.2.2'
        selected.save()
        task._target_cell_context = self.contexts['target']
        task._update_migration_from_dest_after_claim(selected)
        from nova.tests.unit import fake_flavor
        instance.flavor = fake_flavor.fake_flavor_obj(self.contexts['source'])
        instance.old_flavor = None; instance.new_flavor = None
        instance.save()
        return values

    def test_crosscell_prep_source_task_checks_target_before_metadata_and_image(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.claimed_fixture()
        self.peers['target'].can_send_version = mock.Mock(return_value=False)
        source = flows.PrepResizeAtSourceTask(self.contexts['source'], instance,
            instance.flavor, migration, mock.Mock(is_bfv=False), self.api, mock.Mock())
        with mock.patch.object(flows.compute_utils, 'create_image',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, source.execute)
        image.assert_not_called()
        self.assertEqual('resize_prep', instance.task_state)
        self.assertNotIn('old_vm_state', instance.system_metadata)
        self.assertEqual('resize_prep', objects.Instance.get_by_uuid(
            self.contexts['source'], instance.uuid).task_state)

    def test_crosscell_prep_source_receiver_checks_target_before_network_and_power(self):
        task, instance, migration, copied, selected, bdm, nodes = self.claimed_fixture()
        instance.task_state = 'resize_migrating'; instance.save()
        source = self.computes['source']
        source.network_api = mock.Mock()
        source.network_api.get_instance_nw_info.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.peers['source'].drop_cell_hint = True
        self.peers['target'].can_send_version = mock.Mock(return_value=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source.network_api.get_instance_nw_info.assert_not_called()
        self.assertEqual('pre-migrating', objects.Migration.get_by_uuid(
            self.contexts['source'], migration.uuid).status)

    def test_crosscell_prep_source_task_positive_uses_claimed_target_before_image(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.claimed_fixture()
        self.assertIsNone(migration.dest_compute_id)
        self.assertEqual(nodes['target']['id'], selected.dest_compute_id)
        source = flows.PrepResizeAtSourceTask(self.contexts['source'], instance,
            instance.flavor, migration, mock.Mock(is_bfv=False), self.api, mock.Mock())
        with mock.patch.object(flows.compute_utils, 'create_image',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, source.execute)
        image.assert_called_once()
        for peer in self.peers.values():
            self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                             [method for method, args in peer.deliveries])

    def test_crosscell_prep_source_receiver_positive_no_cell_hint_before_network(self):
        task, instance, migration, copied, selected, bdm, nodes = self.claimed_fixture()
        instance.task_state = 'resize_migrating'; instance.save()
        source = self.computes['source']
        source.network_api = mock.Mock()
        source.network_api.get_instance_nw_info.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.peers['source'].drop_cell_hint = True
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source.network_api.get_instance_nw_info.assert_called_once()
        self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                         [method for method, args in self.peers['target'].deliveries])

    def source_effect_fixture(self):
        task, instance, migration, copied, selected, bdm, nodes = self.claimed_fixture()
        instance.task_state = 'resize_migrating'; instance.save()
        source = self.computes['source']
        source.network_api = mock.Mock()
        source.network_api.get_instance_nw_info.return_value = []
        source._send_resize_instance_notifications = mock.Mock()
        source._power_off_instance = mock.Mock()
        source._get_power_state = mock.Mock(return_value=4)
        source._get_instance_block_device_info = mock.Mock()
        source.image_api = mock.Mock()
        source.driver.snapshot = mock.Mock()
        self.peers['source'].drop_cell_hint = True
        return source, instance, migration

    def test_crosscell_source_power_uncertainty_preserves_fixed_type_and_current_status(self):
        source, instance, migration = self.source_effect_fixture()
        source._power_off_instance.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.prep_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source._power_off_instance.assert_called_once()
        source._get_power_state.assert_not_called()
        source._get_instance_block_device_info.assert_not_called()
        self.assertEqual('migrating', objects.Migration.get_by_uuid(
            self.contexts['source'], migration.uuid).status)
        self.assertEqual('resize_migrating', objects.Instance.get_by_uuid(
            self.contexts['source'], instance.uuid).task_state)

    def test_crosscell_source_snapshot_uncertainty_does_not_delete_image(self):
        source, instance, migration = self.source_effect_fixture()
        source.driver.snapshot.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        with mock.patch('nova.compute.utils.delete_image') as remove:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self.api.prep_snapshot_based_resize_at_source, self.contexts['source'], instance,
                migration, snapshot_id=uuids.image)
        source.driver.snapshot.assert_called_once()
        remove.assert_not_called()
        source._get_instance_block_device_info.assert_not_called()
        self.assertEqual('migrating', objects.Migration.get_by_uuid(
            self.contexts['source'], migration.uuid).status)

    def test_crosscell_source_power_normal_error_keeps_conversion(self):
        source, instance, migration = self.source_effect_fixture()
        source._power_off_instance.side_effect = RuntimeError('ordinary power failure')
        error = self.assertRaises(oslo_messaging.ExpectedException,
            self.api.prep_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        self.assertIsInstance(error.exc_info[1], exception.InstancePowerOffFailure)
        source._power_off_instance.assert_called_once()
        source._get_power_state.assert_not_called()
        self.assertEqual('error', objects.Migration.get_by_uuid(
            self.contexts['source'], migration.uuid).status)

    def test_crosscell_source_snapshot_normal_error_still_deletes_image(self):
        source, instance, migration = self.source_effect_fixture()
        source.driver.snapshot.side_effect = RuntimeError('ordinary snapshot failure')
        with mock.patch('nova.compute.utils.delete_image') as remove:
            self.assertRaises(RuntimeError,
                self.api.prep_snapshot_based_resize_at_source, self.contexts['source'], instance,
                migration, snapshot_id=uuids.image)
        source.driver.snapshot.assert_called_once()
        remove.assert_called_once()
        self.assertEqual('error', objects.Migration.get_by_uuid(
            self.contexts['source'], migration.uuid).status)

    def source_finished_fixture(self):
        values = self.claimed_fixture()
        task, instance, migration, copied, selected, bdm, nodes = values
        instance.task_state = 'resize_migrated'; instance.save()
        migration.status = 'post-migrating'; migration.save()
        return values

    def test_crosscell_finish_task_checks_source_before_target_task_save(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.source_finished_fixture()
        finish = flows.FinishResizeAtDestTask(self.contexts['target'], copied, selected, instance,
            self.api, self.cells['target'], uuids.image, None)
        self.computes['target'].image_api = mock.Mock()
        self.peers['source'].can_send_version = mock.Mock(return_value=False)
        with mock.patch.object(objects.ImageMeta, 'from_image_ref',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, finish.execute)
        image.assert_not_called()
        self.assertEqual('resize_prep', copied.task_state)
        self.assertEqual('resize_prep', objects.Instance.get_by_uuid(
            self.contexts['target'], copied.uuid).task_state)

    def test_crosscell_finish_receiver_checks_source_before_image_and_task(self):
        task, instance, migration, copied, selected, bdm, nodes = self.source_finished_fixture()
        copied.task_state = 'resize_migrated'; copied.save()
        self.computes['target'].image_api = mock.Mock()
        self.peers['target'].drop_cell_hint = True
        self.peers['source'].can_send_version = mock.Mock(return_value=False)
        with mock.patch.object(objects.ImageMeta, 'from_image_ref',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self.api.finish_snapshot_based_resize_at_dest, self.contexts['target'], copied,
                selected, uuids.image, None)
        image.assert_not_called()
        self.assertEqual('resize_migrated', objects.Instance.get_by_uuid(
            self.contexts['target'], copied.uuid).task_state)

    def test_crosscell_finish_task_and_receiver_positive_reach_image_preserving_source(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.source_finished_fixture()
        finish = flows.FinishResizeAtDestTask(self.contexts['target'], copied, selected, instance,
            self.api, self.cells['target'], uuids.image, None)
        self.computes['target'].image_api = mock.Mock()
        self.peers['target'].drop_cell_hint = True
        with mock.patch.object(objects.ImageMeta, 'from_image_ref',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, finish.execute)
        image.assert_called_once()
        self.assertEqual('resize_migrated', objects.Instance.get_by_uuid(
            self.contexts['target'], copied.uuid).task_state)
        current = objects.Instance.get_by_uuid(self.contexts['source'], instance.uuid)
        self.assertEqual(('source', 'resize_migrated', 'active'),
                         (current.host, current.task_state, current.vm_state))
        self.assertEqual(self.cells['source'].uuid, objects.InstanceMapping.get_by_instance_uuid(
            self.contexts['source'], instance.uuid).cell_mapping.uuid)
        self.assertEqual(2, sum(method == 'query_ordinary_nvme_instance'
                               for method, args in self.peers['source'].deliveries))

    def test_crosscell_finish_rejects_stale_source_phase_and_foreign_target_node(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.source_finished_fixture()
        finish = flows.FinishResizeAtDestTask(self.contexts['target'], copied, selected, instance,
            self.api, self.cells['target'], uuids.image, None)
        self.computes['target'].image_api = mock.Mock()
        migration.status = 'migrating'; migration.save()
        with mock.patch.object(objects.ImageMeta, 'from_image_ref') as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, finish.execute)
        image.assert_not_called()
        self.assertEqual('resize_prep', copied.task_state)
        migration.status = 'post-migrating'; migration.save()
        selected.dest_compute_id = 1; selected.save()  # existing OTHER target node
        copied.task_state = 'resize_migrated'; copied.save()
        with mock.patch.object(objects.ImageMeta, 'from_image_ref') as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self.api.finish_snapshot_based_resize_at_dest, self.contexts['target'], copied,
                selected, uuids.image, None)
        image.assert_not_called()

    def moved_fixture(self, action):
        values = self.source_finished_fixture()
        task, instance, migration, copied, selected, bdm, nodes = values
        copied.host = 'target'; copied.node = 'target-node'; copied.compute_id = nodes['target']['id']
        copied.task_state = None if action == 'confirm' else 'resize_reverting'
        copied.vm_state = 'resized'; copied.hidden = False; copied.save()
        instance.hidden = True; instance.save()
        selected.status = 'confirming' if action == 'confirm' else 'reverting'; selected.save()
        mapping = objects.InstanceMapping.get_by_instance_uuid(self.contexts['target'], instance.uuid)
        mapping.cell_mapping = self.cells['target']; mapping.save()
        self.flags(lock_path=self.directory, group='oslo_concurrency')
        return values

    def test_crosscell_confirm_task_checks_source_before_notification_and_cleanup(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('confirm')
        confirm = flows.ConfirmResizeTask(self.contexts['target'], copied, selected, mock.Mock(), self.api)
        confirm._send_resize_confirm_notification = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.peers['source'].can_send_version = mock.Mock(return_value=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, confirm.execute)
        confirm._send_resize_confirm_notification.assert_not_called()

    def test_crosscell_confirm_receiver_checks_target_before_cleanup_and_allocation(self):
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('confirm')
        source = self.computes['source']; source.network_api = mock.Mock()
        source.network_api.get_instance_nw_info.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        source._delete_allocation_after_move = mock.Mock()
        self.peers['source'].drop_cell_hint = True
        self.peers['target'].can_send_version = mock.Mock(return_value=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.confirm_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source.network_api.get_instance_nw_info.assert_not_called()
        source._delete_allocation_after_move.assert_not_called()

    def test_crosscell_revert_task_checks_source_before_notifications_and_bdm_changes(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('revert')
        revert = flows.RevertResizeTask(self.contexts['target'], copied, selected, mock.Mock(), self.api)
        revert._send_resize_revert_notification = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.peers['source'].can_send_version = mock.Mock(return_value=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, revert.execute)
        revert._send_resize_revert_notification.assert_not_called()

    def test_crosscell_revert_receiver_checks_source_before_usage_and_destroy(self):
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('revert')
        self.computes['target'].notifier = mock.Mock()
        self.peers['target'].drop_cell_hint = True
        self.peers['source'].can_send_version = mock.Mock(return_value=False)
        with mock.patch('nova.compute.utils.notify_usage_exists',
                        side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as notify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self.api.revert_snapshot_based_resize_at_dest, self.contexts['target'], copied, selected)
        notify.assert_not_called()

    def test_crosscell_finish_refuses_stale_supplied_source_writer_context(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.source_finished_fixture()
        finish = flows.FinishResizeAtDestTask(self.contexts['target'], copied, selected, instance,
            self.api, self.cells['target'], uuids.image, None)
        old = db.get_engine(context=instance._context)
        new = self.replace_database('source')
        self.assertIsNot(old, new)
        self.computes['target'].image_api = mock.Mock()
        with mock.patch.object(objects.ImageMeta, 'from_image_ref',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, finish.execute)
        image.assert_not_called()
        self.assertEqual('resize_prep', copied.task_state)

    def test_crosscell_confirm_task_positive_supports_exact_delete_tasks(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('confirm')
        for task_state in (None, 'deleting', 'soft-deleting'):
            copied.task_state = task_state; copied.save()
            confirm = flows.ConfirmResizeTask(self.contexts['target'], copied, selected, mock.Mock(), self.api)
            confirm._send_resize_confirm_notification = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, confirm.execute)
            confirm._send_resize_confirm_notification.assert_called_once()
        copied.task_state = 'rebuilding'; copied.save()
        confirm = flows.ConfirmResizeTask(self.contexts['target'], copied, selected, mock.Mock(), self.api)
        confirm._send_resize_confirm_notification = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, confirm.execute)
        confirm._send_resize_confirm_notification.assert_not_called()

    def test_crosscell_confirm_receiver_positive_reaches_cleanup_without_allocation_on_uncertainty(self):
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('confirm')
        source = self.computes['source']; source.network_api = mock.Mock()
        source.network_api.get_instance_nw_info.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        source._delete_allocation_after_move = mock.Mock()
        self.peers['source'].drop_cell_hint = True
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.confirm_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source.network_api.get_instance_nw_info.assert_called_once()
        source._delete_allocation_after_move.assert_not_called()
        self.assertEqual('post-migrating', objects.Migration.get_by_uuid(
            self.contexts['source'], migration.uuid).status)

    def test_crosscell_revert_task_positive_reaches_notification_on_current_target_mapping(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('revert')
        revert = flows.RevertResizeTask(self.contexts['target'], copied, selected, mock.Mock(), self.api)
        revert._send_resize_revert_notification = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, revert.execute)
        revert._send_resize_revert_notification.assert_called_once()
        for peer in self.peers.values():
            self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                             [method for method, args in peer.deliveries])

    def test_crosscell_revert_receiver_positive_reaches_usage_with_current_target_node(self):
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('revert')
        self.computes['target'].notifier = mock.Mock()
        self.peers['target'].drop_cell_hint = True
        with mock.patch('nova.compute.utils.notify_usage_exists',
                        side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as notify:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self.api.revert_snapshot_based_resize_at_dest, self.contexts['target'], copied, selected)
        notify.assert_called_once()
        self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                         [method for method, args in self.peers['source'].deliveries])

    def test_crosscell_finish_keeps_stale_source_task_from_serialized_prep_handoff(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.source_finished_fixture()
        # Source prep mutates this conductor-owned object before RPC. The
        # receiver updates its deserialized copy and DB; parent does not refresh.
        instance.task_state = 'resize_migrating'
        instance.obj_reset_changes(['task_state'])  # saved before the source RPC
        finish = flows.FinishResizeAtDestTask(self.contexts['target'], copied, selected, instance,
            self.api, self.cells['target'], uuids.image, None)
        self.computes['target'].image_api = mock.Mock()
        with mock.patch.object(objects.ImageMeta, 'from_image_ref',
                               side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as image:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, finish.execute)
        image.assert_called_once()
        self.assertEqual('resize_migrated', objects.Instance.get_by_uuid(
            self.contexts['source'], instance.uuid).task_state)

    def target_removed_fixture(self):
        from nova.conductor.tasks import cross_cell_migrate as flows
        values = self.moved_fixture('revert')
        task, instance, migration, copied, selected, bdm, nodes = values
        revert = flows.RevertResizeTask(self.contexts['target'], copied, selected, mock.Mock(), self.api)
        current = revert._update_migration_in_source_cell(self.contexts['source'])
        instance.task_state = 'resize_reverting'; instance.hidden = False; instance.save()
        mapping = objects.InstanceMapping.get_by_instance_uuid(self.contexts['source'], instance.uuid)
        mapping.cell_mapping = self.cells['source']; mapping.save()
        copied.destroy(hard_delete=True)
        source = self.computes['source']
        source._revert_instance_flavor_host_node = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        source._delete_stashed_flavor_info = mock.Mock()
        self.peers['source'].drop_cell_hint = True
        return source, instance, current

    def test_crosscell_finish_revert_receiver_checks_deleted_target_before_source_mutation(self):
        source, instance, migration = self.target_removed_fixture()
        self.peers['target'].can_send_version = mock.Mock(return_value=False)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.finish_revert_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source._revert_instance_flavor_host_node.assert_not_called()
        source._delete_stashed_flavor_info.assert_not_called()

    def pending_on_target(self, instance, *, confirmed=False):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime, device_mutation
        from nova.compute import ordinary_nvme_legacy as contract
        from nova.db.main import ordinary_nvme_legacy
        ctx, cell = self.contexts['target'], self.cells['target']
        request = contract.request('disconnect', instance.uuid, instance.project_id, cell.uuid,
            dict(driver_volume_type='nvmeof', serial=uuids.volume, data={}),
            dict(force=False, destroy_secrets=True))
        record = ordinary_nvme_legacy.publish(ctx, uuids.operation, 'target', cell.uuid, uuids.executor, request)
        grant = record['phases']['legacy_nvme_disconnect']['grant']
        invocation = lun_startup.Invocation(SimpleNamespace(record=record), grant, contract.intent(record))
        runtime.STATE.register('target', record, invocation)
        if confirmed:
            ordinary_nvme_legacy.confirm(ctx, record['id'], 'target', cell.uuid,
                record['request']['consumer'], record['revision'], device_mutation.owner(record), grant,
                dict(version=1, completed=True, action='disconnect'))

    def test_crosscell_finish_revert_absent_target_retains_its_pending_journal(self):
        source, instance, migration = self.target_removed_fixture()
        self.pending_on_target(instance)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.finish_revert_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source._revert_instance_flavor_host_node.assert_not_called()

    def revert_task_after_target(self, uncertain):
        from nova.conductor.tasks import cross_cell_migrate as flows
        task, instance, migration, copied, selected, bdm, nodes = self.moved_fixture('revert')
        revert = flows.RevertResizeTask(self.contexts['target'], copied, selected, mock.Mock(), self.api)
        revert._send_resize_revert_notification = mock.Mock()
        revert._update_instance_actions_in_source_cell = mock.Mock()  # reporting records only
        target = self.computes['target']; target.notifier = mock.Mock()
        target._revert_snapshot_based_resize_at_dest = mock.Mock()  # native work is not exercised here
        target._delete_scheduler_instance_info = mock.Mock(); target.instance_events = mock.Mock()
        source = self.computes['source']
        source._revert_instance_flavor_host_node = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        source._delete_stashed_flavor_info = mock.Mock()
        original = self.peers['target'].call
        def lost_ack(ctx, method, **kwargs):
            result = original(ctx, method, **kwargs)
            if method == 'revert_snapshot_based_resize_at_dest' and uncertain:
                self.pending_on_target(copied, confirmed=True)
            return result
        with mock.patch.object(self.peers['target'], 'call', side_effect=lost_ack), mock.patch(
                'nova.compute.utils.notify_usage_exists'):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, revert.execute)
        target._revert_snapshot_based_resize_at_dest.assert_called_once()
        self.assertRaises(exception.InstanceNotFound, objects.Instance.get_by_uuid,
            self.contexts['target'], instance.uuid)
        if uncertain:
            source._revert_instance_flavor_host_node.assert_not_called()
            self.assertFalse(any(method == 'finish_revert_snapshot_based_resize_at_source'
                                 for method, args in self.peers['source'].deliveries))
        else:
            source._revert_instance_flavor_host_node.assert_called_once()
            self.assertTrue(any(method == 'finish_revert_snapshot_based_resize_at_source'
                                for method, args in self.peers['source'].deliveries))
        source._delete_stashed_flavor_info.assert_not_called()

    def test_crosscell_revert_task_rechecks_target_lost_ack_after_actual_target_deletion(self):
        self.revert_task_after_target(True)

    def test_crosscell_revert_task_positive_reaches_source_after_actual_target_deletion(self):
        self.revert_task_after_target(False)

    def test_crosscell_finish_revert_receiver_clear_deleted_target_reaches_source(self):
        source, instance, migration = self.target_removed_fixture()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self.api.finish_revert_snapshot_based_resize_at_source, self.contexts['source'], instance, migration)
        source._revert_instance_flavor_host_node.assert_called_once()
        source._delete_stashed_flavor_info.assert_not_called()
        self.assertEqual(['query_ordinary_nvme_instance', 'require_device_mutation_contract'],
                         [method for method, args in self.peers['target'].deliveries])
