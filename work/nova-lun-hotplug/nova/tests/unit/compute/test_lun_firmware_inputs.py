# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import copy

from nova import exception
from nova import objects
from nova.tests.unit.compute import test_lun_guest


class FirmwareInputsTest(test_lun_guest.GuestInputTest):
    NUMBER_OF_CELLS = 2

    def setUp(self):
        super().setUp()
        self.cell = bind_test_cell(self,
            test_lun_guest.test_lun_startup.uuids.instance)
        from nova.tests.unit.virt.libvirt import test_lun_firmware_observer
        from nova.db.main import api as db
        from nova.db.main import models
        import json
        inputs, unused = test_lun_firmware_observer.ObserverTest.fixture(self)
        instance_uuid = test_lun_guest.test_lun_startup.uuids.instance
        machine = inputs['topology']['machine']
        machine['uuid'] = instance_uuid
        machine['boot']['origin'].update(instance_uuid=instance_uuid,
            node=None)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(
                instance_uuid=instance_uuid, schema_version=2,
                machine=json.dumps(machine)))

    def lookup(self, session, owner=None):
        method = getattr(objects.InstanceDeviceMutation,
                         'startup_firmware_inputs', None)
        self.assertIsNotNone(method, 'protected firmware lookup missing')
        return method(self.context, session.record['id'],
                      owner or session.owner)

    def test_protected_lookup_is_read_only_and_phase_revision_is_fresh(self):
        session = self.session()
        session.action('guest_inputs')
        before = copy.deepcopy(session.record)
        inputs = self.lookup(session)
        self.assertEqual(before['instance_uuid'], inputs['instance_uuid'])
        self.assertEqual(before['revision'], inputs['operation_revision'])
        self.assertEqual(before['request']['topology'], inputs['topology'])
        self.assertEqual(session.owner, inputs['owner'])
        self.assertEqual('compute1', inputs['host'])
        session.action('check')
        self.assertEqual(before, session.record)

    def test_wrong_owner_and_non_startup_lookup_refuse(self):
        session = self.session()
        session.action('guest_inputs')
        self.assertIsNotNone(getattr(objects.InstanceDeviceMutation,
                                    'startup_firmware_inputs', None))
        self.assertRaises(exception.DeviceMutationConflict, self.lookup,
            session, dict(session.owner, generation=999))

    def test_lookup_requires_captured_guest_inputs(self):
        session = self.session()
        self.assertIsNotNone(getattr(objects.InstanceDeviceMutation,
                                    'startup_firmware_inputs', None))
        self.assertRaises(exception.DeviceMutationConflict, self.lookup,
                          session)

    def test_client_cell_context_cannot_supply_missing_admission_binding(self):
        from nova.db.main import api as db
        from nova.db.main import models
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).delete()
        self.context.cell_uuid = None
        session = self.session()
        session.action('guest_inputs')
        self.context.cell_uuid = '33333333-3333-4333-8333-333333333333'
        self.assertRaises(exception.DeviceMutationConflict, self.lookup,
                          session)

    def test_same_uuid_mapping_change_refuses_before_cached_engine(self):
        session = self.session()
        session.action('guest_inputs')
        self.lookup(session)
        self.cell.database_connection = 'sqlite:////never-opened-c3.sqlite'
        self.cell.save()
        self.assertRaises(exception.DeviceMutationConflict, self.lookup,
                          session)

    def test_actual_sql_disabled_conductor_lookup(self):
        session = self.session()
        session.action('guest_inputs')
        from nova.conductor import rpcapi
        from nova.tests.unit.compute import test_lun_hotplug_conductor
        from unittest import mock
        wire = test_lun_hotplug_conductor.ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
            indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        result = self.lookup(session)
        self.assertEqual(self.cell.uuid, result['cell_uuid'])
        self.assertEqual(session.owner, result['owner'])

    def test_wrong_actual_serving_engine_refuses(self):
        from nova import context
        from nova.db.main import firmware
        wrong = context.RequestContext.from_dict(self.context.to_dict())
        from nova.db.main import api as db
        wrong.db_connection = db.create_context_manager(
            self.cell_mappings['cell0'].database_connection)
        self.assertIsNot(db.get_engine(context=self.context),
                         db.get_engine(context=wrong))
        self.assertRaises(exception.DeviceMutationConflict, firmware.serving,
            wrong, test_lun_guest.test_lun_startup.uuids.instance,
            'compute1', self.cell.uuid)

    def test_admission_rechecks_classification_under_writer(self):
        from unittest import mock
        from nova.db.main import firmware
        from nova.db.main import api as db
        from nova.db.main import models
        actual = firmware.admission_basis

        def changed(context, instance_uuid):
            basis = actual(context, instance_uuid)
            with db.get_context_manager(context).writer.using(context):
                context.session.query(models.InstanceLunTopology).filter_by(
                    instance_uuid=instance_uuid).delete()
            return basis
        with mock.patch.object(firmware, 'admission_basis',
            side_effect=changed):
            self.assertRaises(exception.DeviceMutationConflict, self.session)

    def test_stale_mapping_refuses_phase_without_record_change(self):
        from nova.db.main import firmware
        session = self.session()
        session.action('guest_inputs')
        before = copy.deepcopy(session.record)
        self.cell.database_connection = 'sqlite:////never-opened-c3.sqlite'
        self.cell.save()
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'check')
        self.assertEqual(before, firmware.record(self.context, before['id']))

    def test_bios_with_cell_context_does_not_newly_capture_cell(self):
        from nova.db.main import api as db
        from nova.db.main import models
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).delete()
        session = self.session()
        self.assertNotIn('source_cell_uuid', session.record['request'])
        self.context.cell_uuid = None
        session.action('check')


def bind_test_cell(testcase, instance_uuid):
    # Real API mappings and actual SQLite manager identity, not fake URLs on
    # engines. Same pattern as accepted target serving-cell tests.
    from nova import context
    from nova.db.main import api as db
    manager = db.get_context_manager(testcase.context)
    engine = db.get_engine(context=testcase.context)
    cell = testcase.cell_mappings[getattr(testcase,
                                         'initial_cell_name', 'cell1')]
    cell.database_connection = str(engine.url)
    db.create_context_manager.__self__._ctxt_mgrs[
        cell.database_connection] = manager
    cell.save()
    context.CELL_CACHE.pop(cell.uuid, None)
    context.set_target_cell(testcase.context, cell)
    objects.InstanceMapping(testcase.context, instance_uuid=instance_uuid,
        project_id='project', cell_mapping=cell).create()
    objects.HostMapping(testcase.context, host='compute1',
        cell_mapping=cell).create()
    return cell
