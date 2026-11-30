# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import importlib
from unittest import mock

from oslo_db import exception as db_exception
import oslo_messaging as messaging
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova.conductor import rpcapi as conductor_rpcapi
from nova.db.main import api as db
from nova import exception
from nova import objects
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
from nova.tests.unit.db.main import test_device_mutation as local


class DeviceMutationConductorTest(local.DeviceMutationTest):
    """Same assertions through real ConductorAPI/Manager + serialized OVOs."""

    @property
    def repo(self):
        self.assertTrue(hasattr(objects, 'InstanceDeviceMutation'),
                        'missing versioned device mutation OVO')
        return importlib.import_module(
            'nova.compute.device_mutation_repository')

    def setUp(self):
        super().setUp()

        class CheckedWire(ConductorWire):
            def call(self, *args, **kwargs):
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                    return super().call(*args, **kwargs)
        self.wire = CheckedWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            self.indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      self.indirection)

    def test_lost_dispatch_response_never_grants_caller_send(self):
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        sends = []

        def lose(context_data, method, request, response):
            data = jsonutils.loads(request)
            if data.get('objmethod') == 'dispatch':
                self.wire.after = None
                self.assertRaises(exception.DeviceMutationConflict,
                                  self.wire.deliver, context_data, method,
                                  request)
                raise messaging.MessagingTimeout('reply lost')

        self.wire.after = lose
        try:
            row, grant = self.create_dispatched()
            sends.append(grant)
        except messaging.MessagingTimeout:
            pass
        self.assertEqual([], sends)
        row = self.get()
        self.assertEqual('DISPATCHED', row['phases']['attachment_create'][
            'state'])
        self.assertRaises(exception.DeviceMutationConflict, self.revoke, row)
        self.assertFalse(self.wire.active)
        self.assertRaises(db_exception.NoEngineContextEstablished,
                          lambda: self.context.session)

    def test_lost_local_reply_reads_named_result_without_second_write(self):
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)

        def lose(context_data, method, request, response):
            data = jsonutils.loads(request)
            if data.get('objmethod') == 'apply_local':
                self.wire.after = None
                self.assertRaises(exception.DeviceMutationConflict,
                                  self.wire.deliver, context_data, method,
                                  request)
                raise messaging.MessagingTimeout('local reply lost')

        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.reserve)
        row = self.get()
        self.assertEqual(uuids.bdm, row['phase_results']['reserve_bdm'][
            'output']['bdm_uuid'])
        bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)
        self.assertEqual([uuids.bdm], [b.uuid for b in bdms])

    # These tests intentionally inject a DB transaction failure; they live only
    # in the DB test class, not in a compute facade without DB access.
    test_local_rollback_includes_bdm_receipt_and_revision = None
    test_admission_rolls_back_counter_and_insert = None

    def test_native_peer_runs_outside_transaction_and_finish_reply_loss(self):
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        row, unused = self.begin(kind='lifecycle_stop',
                                 request=dict(version=1, clean_shutdown=True))
        row = self.handoff(row, step='stop')
        row = self.action(row, 'seal', phase='power_off',
                          intent={'clean_shutdown': True})
        row, grant = self.action(row, 'dispatch', phase='power_off',
                                intent_hash=row['phases']['power_off']['hash'])
        sends = []

        def native_peer():
            self.assertTrue(db.DISABLE_DB_ACCESS)
            self.assertFalse(self.wire.active)
            for ctxt in [self.context] + self.wire.contexts[-1:]:
                self.assertRaises(db_exception.NoEngineContextEstablished,
                                  lambda: ctxt.session)
            sends.append(grant['id'])
            return {'powered_off': True, 'vm_state': 'stopped'}

        result = native_peer()
        self.assertRaises(exception.DeviceMutationConflict, self.revoke, row)
        row = self.action(row, 'confirm', grant=grant, result=result)

        def lose(context_data, method, request, response):
            data = jsonutils.loads(request)
            if data.get('objmethod') == 'finish':
                self.wire.after = None
                # Terminal exact replay is read-only and returns its receipt.
                replay = self.wire.deliver(context_data, method, request)
                self.assertEqual(jsonutils.loads(response),
                                 jsonutils.loads(replay))
                raise messaging.MessagingTimeout('finish reply lost')

        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.action,
            row, 'finish',
                          outcome='succeeded', completion=result)
        current = self.get()
        self.assertEqual('succeeded', current['status'])
        self.assertEqual(result,
            current['phase_results']['completion']['value'])
        self.assertEqual([grant['id']], sends)

    def test_forged_local_object_fields_are_not_repository_authority(self):
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        forged = []

        def change(method, request):
            data = jsonutils.loads(request)
            if method == 'object_action':
                self.assertEqual({'id'}, set(data['objinst'][
                    'nova_object.data']))
                data['objinst']['nova_object.data'].update(
                    request={'version': 99},
                    phase_results={'forged': {'output': 'wrong'}},
                    owner_generation=999)
                forged.append(data['objmethod'])
            return jsonutils.dumps(data)

        self.wire.before = change
        row = self.reserve()
        self.assertIn('apply_local', forged)
        self.assertNotIn('forged', row['phase_results'])
        self.assertEqual(local.REQUEST, row['request'])

    def test_lost_claim_reply_and_late_receiver_gain_no_authority(self):
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)

        def lose(context_data, method, request, response):
            data = jsonutils.loads(request)
            if data.get('objmethod') == 'claim':
                self.wire.after = None
                self.assertRaises(exception.DeviceMutationConflict,
                                  self.wire.deliver, context_data, method,
                                  request)
                raise messaging.MessagingTimeout('claim reply lost')

        row, unused = self.begin()
        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.handoff, row)
        row = self.get()
        self.assertEqual('receiver-reserve_bdm', row['owner_id'])
        self.assertEqual({}, row['phases'])
        self.assertRaises(exception.DeviceMutationConflict, self.repo.claim,
                          self.context, row['id'],
                          expected_revision=row['revision'],
                          handoff_generation=row['owner_generation'],
                          step='reserve_bdm', receiver=dict(
                              role='compute', id='other', host='compute1'))
