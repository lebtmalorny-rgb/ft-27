# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Actual local-power owner inputs, with real cell and conductor writers."""
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import objects
from nova.db.main import api as db
from nova.tests.unit.compute import test_lun_local_power
from nova.tests.unit.compute import test_lun_startup
from nova.compute import lun_local_power


class LocalStartInputsTest(test_lun_startup._StartupFixture):
    admit = test_lun_local_power.LocalPowerAdmissionTest.admit

    def setUp(self):
        super().setUp()
        from nova.tests.unit.compute.test_lun_firmware_inputs import (
            bind_test_cell)
        self.cell = bind_test_cell(self, uuids.instance)

    def session(self, action='start'):
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        if action == 'start':
            db.instance_update(self.context, uuids.instance,
                               dict(vm_state='stopped', power_state=4))
            row = self.admit('start')
        else:
            row = self.admit('reboot', reboot_type='HARD')
        row = self.handoff(row, step=row['kind'])
        return lun_local_power.LocalPowerSession(self.context, row)

    def assert_inputs(self, session):
        self.assertTrue(hasattr(objects.InstanceDeviceMutation,
                                'local_power_guest_inputs'))
        session.action('guest_inputs')
        inputs = session.record['action_receipts']['guest_inputs']
        self.assertEqual(session.record['instance_uuid'],
                         inputs['instance']['uuid'])
        self.assertEqual(session.snapshot['boot_inputs']['bdms'],
                         inputs['bdms'])
        self.assertEqual(session.snapshot['boot_inputs']['system_metadata'],
                         inputs['system_metadata'])
        self.assertEqual({}, session.record['phases'])
        self.assertNotIn('action', session.record['request'])
        self.assertNotIn('topology', session.record['request'])
        self.assertEqual('compute', session.record['owner_role'])
        self.assertIsNotNone(objects.Instance.get_by_uuid(
            self.context, uuids.instance).task_state)
        return inputs

    def test_stopped_start_captures_own_inputs_without_startup_admission(self):
        session = self.session()
        inputs = self.assert_inputs(session)
        self.assertEqual('stopped', inputs['source']['vm_state'])
        self.assertEqual('powering-on', inputs['source']['task_state'])

    def test_explicit_hard_captures_own_inputs_without_startup_admission(self):
        session = self.session('hard')
        inputs = self.assert_inputs(session)
        self.assertEqual('active', inputs['source']['vm_state'])
        self.assertEqual('rebooting_hard', inputs['source']['task_state'])

    def test_input_capture_uses_real_conductor_without_compute_sql(self):
        session = self.session()
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import (
            ConductorWire)
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        self.assert_inputs(session)

    def test_stop_owner_cannot_capture_start_guest_inputs(self):
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        row = self.admit('stop', clean_shutdown=True)
        row = self.handoff(row, step='lifecycle_stop')
        session = lun_local_power.LocalPowerSession(self.context, row)
        self.assertTrue(hasattr(objects.InstanceDeviceMutation,
                                'local_power_guest_inputs'))
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'guest_inputs')
        self.assertNotIn('guest_inputs', session.record['action_receipts'])

    def test_changed_clone_input_refuses_current_owner_check(self):
        session = self.session()
        self.assert_inputs(session)
        from nova.db.main import models
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance).update({'default_swap_device': '/dev/x'})
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'check')

    def test_stale_owner_cannot_capture_inputs(self):
        session = self.session()
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.local_power_guest_inputs,
            self.context, session.record['id'], session.record['revision'],
            dict(session.owner, generation=99))
        self.assertNotIn('guest_inputs', session.record['action_receipts'])

    def test_guest_capture_has_current_cell_binding_and_rechecks_mapping(self):
        cell = self.cell
        session = self.session()
        self.assert_inputs(session)
        self.assertIn('local_power_cell', session.record['action_receipts'])
        self.assertEqual(cell.uuid,
            session.record['action_receipts']['local_power_cell'])
        cell.database_connection = 'sqlite:////never-opened-d.sqlite'
        cell.save()
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'check')

    def test_previous_service_cannot_admit_start_or_write_task(self):
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        # Seed an externally old service; normal OVO save rejects downgrades.
        db.service_update(self.context, service.id, {'version': 80})
        db.instance_update(self.context, uuids.instance,
                           dict(vm_state='stopped', power_state=4))
        self.assertRaises(exception.DeviceMutationConflict, self.admit,
            'start')
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_shared_contract_floors_match_new_wire(self):
        from nova.compute import guest_plan
        from nova.compute import local_power_contract
        from nova.compute import lun_target
        from nova.compute import manager
        self.assertEqual('1.21', objects.InstanceDeviceMutation.VERSION)
        self.assertEqual('1.21', objects.InstanceDeviceMutation.MIN_VERSION)
        self.assertEqual(83, objects.service.SERVICE_VERSION)
        self.assertEqual(82, guest_plan.SERVICE_VERSION)
        self.assertEqual(82, lun_target.SERVICE_VERSION)
        self.assertEqual(82, local_power_contract.SERVICE_VERSION)
        self.assertEqual('6.14', manager.ComputeManager.target.version)

    def test_bad_start_readiness_reply_refuses_before_admission(self):
        producer = mock.Mock()
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        for reply in (None, False, True, 0, 1, 3, 2.0, '2'):
            producer.compute_rpcapi.require_local_start.return_value = reply
            with mock.patch.object(objects.InstanceDeviceMutation,
                    'local_power_admit') as admit:
                self.assertRaises(exception.DeviceMutationUnsupported,
                    lun_local_power.produce_start, producer, self.context,
                    instance)
            admit.assert_not_called()
        producer._record_action_start.assert_not_called()
        producer.compute_rpcapi.start_instance.assert_not_called()

    def test_current_start_readiness_admits_and_hands_off_real_operation(self):
        db.instance_update(self.context, uuids.instance,
                           dict(vm_state='stopped', power_state=4))
        producer = mock.Mock()
        producer.compute_rpcapi.require_local_start.return_value = 2
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        lun_local_power.produce_start(producer, self.context, instance)
        producer.compute_rpcapi.start_instance.assert_called_once()
        call = producer.compute_rpcapi.start_instance.call_args
        self.assertEqual((self.context, instance), call.args)
        row = objects.InstanceDeviceMutation.get(
            self.context, call.kwargs['token_id'],
            instance_uuid=instance.uuid, project_id=instance.project_id)
        self.assertEqual('lifecycle_start', row.kind)
        self.assertEqual('compute1', row.handoff['to_host'])
        self.assertEqual('compute', row.handoff['to_role'])
        self.assertEqual('lifecycle_start', row.handoff['next_step'])
        self.assertEqual(row.handoff['generation'], call.kwargs['generation'])
        self.assertEqual({}, row.phases)
        self.assertEqual('powering-on', objects.Instance.get_by_uuid(
            self.context, instance.uuid).task_state)
        producer._record_action_start.assert_called_once()

    def test_previous_compute_wire_refuses_readiness_and_send(self):
        from nova.compute import rpcapi
        client = mock.Mock()
        client.can_send_version.return_value = False
        router = mock.Mock()
        router.client.return_value = client
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        with mock.patch.object(rpcapi, '_ROUTER', router):
            rpc = object.__new__(rpcapi.ComputeAPI)
            self.assertRaises(exception.DeviceMutationUnsupported,
                rpc.require_local_start, self.context, instance)
            self.assertRaises(exception.DeviceMutationUnsupported,
                rpc.start_instance, self.context, instance,
                token_id=uuids.power, generation=1)
        client.prepare.assert_not_called()
