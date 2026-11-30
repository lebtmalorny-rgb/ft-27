# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Current scalar resource exclusion; SQLite is not RR/Galera proof."""
from unittest import mock

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import objects
from nova.db.main import api as db
from nova.db.main import local_power
from nova.db.main import models
from nova.tests.unit.compute.test_ordinary_local_power import OrdinaryInstanceFixture


class OrdinaryPmemTest(OrdinaryInstanceFixture):
    def setUp(self):
        super().setUp()
        db.compute_node_create(self.context, dict(host='compute1', uuid=uuids.node,
            hypervisor_hostname='node1', vcpus=8, memory_mb=8192, local_gb=100,
            vcpus_used=0, memory_mb_used=0, local_gb_used=0,
            hypervisor_type='QEMU', hypervisor_version=8002000, cpu_info='{}'))
        metadata = objects.LibvirtVPMEMDevice(label='large', name='namespace0.0',
            size=1073741824, devpath='/dev/dax0.0', align=2097152)
        self.resources = objects.ResourceList(objects=[objects.Resource(
            provider_uuid=uuids.node, resource_class='CUSTOM_PMEM_NAMESPACE_LARGE',
            identifier='namespace0.0', metadata=metadata)])
        self.raw = jsonutils.dumps(self.resources.obj_to_primitive())
        db.instance_extra_update_by_uuid(self.context, uuids.instance,
                                        dict(resources=self.raw))

    def check(self, raw=None):
        from nova.db.main import ordinary_pmem
        with db.get_context_manager(self.context).writer.using(self.context):
            local_power.publication_barrier(self.context, 'compute1')
            instance = self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance).with_for_update().one()
            return ordinary_pmem.check(self.context, instance,
                                       self.raw if raw is None else raw)

    def foreign(self, field):
        self.foreign_uuid = getattr(uuids, 'other_' + field)
        db.instance_create(self.context, dict(uuid=self.foreign_uuid,
            project_id='other-project', user_id='other-user', host='compute2',
            node='node2', vm_state='stopped', power_state=4))
        if field == 'resources':
            values = dict(resources=self.raw)
        else:
            migration = objects.MigrationContext(instance_uuid=self.foreign_uuid,
                migration_id=1, **{field: self.resources})
            values = dict(migration_context=jsonutils.dumps(migration.obj_to_primitive()))
        db.instance_extra_update_by_uuid(self.context, self.foreign_uuid, values)

    def test_current_same_owner_assignment_and_node_are_returned_without_peers(self):
        result = self.check()
        self.assertEqual(dict(uuid=uuids.node, host='compute1', node='node1'), result['node'])
        self.assertEqual(self.raw, result['resources'])
        self.assertNotIn('other-project', repr(result))

    def test_foreign_current_or_migration_claim_blocks_same_namespace(self):
        for field in ('resources', 'old_resources', 'new_resources'):
            self.foreign(field)
            self.assertRaises(exception.DeviceMutationConflict, self.check)
            db.instance_destroy(self.context, self.foreign_uuid)

    def test_own_current_scalar_drift_does_not_use_stale_orm_resources(self):
        with db.get_context_manager(self.context).writer.using(self.context):
            stale = self.context.session.query(models.InstanceExtra).filter_by(
                instance_uuid=uuids.instance).one()
            self.assertEqual(self.raw, stale.resources)
            self.context.session.execute(models.InstanceExtra.__table__.update().where(
                models.InstanceExtra.instance_uuid == uuids.instance).values(resources='{}'))
            self.assertRaises(exception.DeviceMutationConflict, self.check)

    def test_non_pmem_does_not_query_resources_or_nodes(self):
        from nova.db.main import ordinary_pmem
        with mock.patch.object(ordinary_pmem, '_candidates') as candidates:
            self.assertIsNone(ordinary_pmem.check(None, None, None))
        candidates.assert_not_called()

    def test_candidate_cap_and_malformed_foreign_resources_refuse(self):
        from nova.db.main import ordinary_pmem
        with mock.patch.object(ordinary_pmem, 'LIMIT', 0):
            self.assertRaises(exception.DeviceMutationConflict, self.check)
        self.foreign('resources')
        db.instance_extra_update_by_uuid(self.context, self.foreign_uuid,
                                        dict(resources='{"unexpected":true}'))
        self.assertRaises(exception.DeviceMutationConflict, self.check)


class OrdinaryPmemWriterTest(OrdinaryPmemTest):
    def session(self):
        from nova.tests.unit.compute.test_ordinary_local_power import OrdinaryInputTest
        return OrdinaryInputTest.session(self)

    def test_actual_guest_inputs_capture_current_pmem_ownership(self):
        session = self.session()
        value = session.record['action_receipts']['ordinary_inputs']['pmem_ownership']
        self.assertEqual(uuids.node, value['node']['uuid'])
        self.assertEqual(self.raw, value['resources'])
        self.foreign('new_resources')
        self.assertRaises(exception.DeviceMutationConflict, session.action, 'check')

    def test_actual_writer_anchors_precede_plain_journal_read_and_increment_once(self):
        from sqlalchemy import event
        session = self.session()
        statements = []
        engine = db.get_engine(context=self.context)
        def sql(conn, cursor, statement, parameters, ctx, many):
            statements.append(statement.lower())
        event.listen(engine, 'before_cursor_execute', sql)
        self.addCleanup(event.remove, engine, 'before_cursor_execute', sql)
        before = db.instance_get_by_uuid(self.context, uuids.instance).device_admission_generation
        statements.clear()
        session.action('check')
        # Ignore the separate preflight reader; inspect the finite writer from
        # its Service UPDATE, which must exist even for check/confirmation.
        starts = [i for i, statement in enumerate(statements)
                  if statement.startswith('update services')]
        self.assertEqual(1, len(starts))
        tail = statements[starts[0]:]
        self.assertIn('from instances', tail[1])
        self.assertIn('from instance_device_mutations', tail[2])
        updates = [statement for statement in tail if statement.startswith('update instances')]
        self.assertEqual(1, len(updates))
        self.assertEqual(before + 1,
            db.instance_get_by_uuid(self.context, uuids.instance).device_admission_generation)

    def test_existing_verified_transaction_context_is_refused(self):
        from nova.db.main import firmware
        session = self.session()
        serving = firmware.serving
        def preused(*args, **kwargs):
            verified, engine = serving(*args, **kwargs)
            with db.get_context_manager(verified).reader.using(verified):
                verified.session.query(models.InstanceExtra).all()
            return verified, engine
        with mock.patch.object(firmware, 'serving', preused):
            self.assertRaises(exception.DeviceMutationConflict, session.action, 'check')

    def test_initial_null_resources_change_before_fresh_writer_is_captured(self):
        from nova.db.main import firmware
        db.instance_extra_update_by_uuid(self.context, uuids.instance, dict(resources=None))
        serving = firmware.serving
        changed = []
        def published(*args, **kwargs):
            verified, engine = serving(*args, **kwargs)
            if not changed:
                db.instance_extra_update_by_uuid(self.context, uuids.instance,
                                                dict(resources=self.raw))
                changed.append(True)
            return verified, engine
        with mock.patch.object(firmware, 'serving', published):
            session = self.session()
        self.assertEqual(self.raw, session.record['action_receipts'][
            'ordinary_inputs']['pmem_ownership']['resources'])

    def test_non_pmem_actual_capture_never_scans_cell_extra_rows(self):
        from nova.db.main import ordinary_pmem
        db.instance_extra_update_by_uuid(self.context, uuids.instance, dict(resources=None))
        with mock.patch.object(ordinary_pmem, '_candidates') as candidates:
            session = self.session()
            session.action('check')
        candidates.assert_not_called()
        self.assertIsNone(session.record['action_receipts']['ordinary_inputs']['pmem_ownership'])
