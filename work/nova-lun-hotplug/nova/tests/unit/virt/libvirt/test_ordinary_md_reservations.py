# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""MD publication exclusions, distinct from grants/native authority."""
import copy

from nova.compute import device_mutation_contract as common
from nova import test
from nova.tests.unit.virt.libvirt.test_ordinary_md_restore import AliasFlowTest


class ReservationTest(test.NoDBTestCase):
    fixture = AliasFlowTest.fixture
    observe = AliasFlowTest.observe
    proof = AliasFlowTest.proof
    classified_proof = AliasFlowTest.classified_proof
    prefix = AliasFlowTest.prefix
    confirm = AliasFlowTest.confirm
    setup_restore = AliasFlowTest.setup_restore
    plan = AliasFlowTest.plan

    def setUp(self):
        super().setUp()
        self.setup_restore()
        self.record.update(flow_version=2, status='running', closed_at=None)

    def publish(self, restore=True):
        value = self.plan(restore)
        self.record['action_receipts']['start'] = dict(volumes=[dict(md_plan=value)])
        return value

    def test_deferred_classification_adds_keys_without_releasing_initial_or_parent(self):
        from nova.compute import ordinary_md_reservations as reservations
        from nova.compute import ordinary_md_restore as flow
        value = self.publish()
        value['setup']['classified'] = None
        before = reservations.pending(self.record)[0]
        self.assertTrue(before['parent_pending'])
        self.assertNotIn(['array_uuid', self.classified['array_uuid']], before['keys'])
        phase, intent = flow.steps(self.record, value)[0]
        flow.step_result(self.record, phase, intent, self.classified)
        self.confirm(phase, intent, self.classified)
        after = reservations.pending(self.record)[0]
        self.assertTrue(set(map(tuple, before['keys'])).issubset(set(map(tuple, after['keys']))))
        self.assertIn(['array_uuid', self.classified['array_uuid']], after['keys'])
        self.assertTrue(after['parent_pending'])

    def test_parent_release_requires_confirmed_directory_and_unresolved_survives_closed_status(self):
        from nova.compute import ordinary_md_reservations as reservations
        from nova.compute import ordinary_md_restore as flow
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        value = self.publish(False)
        phase, intent = flow.steps(self.record, value)[0]
        output = dict(outcome='created', observation=observation(True))
        self.confirm(phase, intent, output)
        settled = reservations.pending(self.record)[0]
        self.assertFalse(settled['parent_pending'])
        self.assertEqual(output['observation']['directory'], settled['parent'])
        self.record['phases'][phase]['state'] = 'UNKNOWN'
        self.record.update(status='succeeded', closed_at='old')
        self.assertTrue(reservations.pending(self.record)[0]['parent_pending'])
        self.assertEqual(self.record['phases'][phase]['grant'],
                         reservations.pending(self.record)[0]['grants'][0])

    def test_two_aliases_conflict_on_missing_parent_but_share_exact_initialized_parent(self):
        from nova.compute import ordinary_md_reservations as reservations
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        self.publish(False)
        first = reservations.pending(self.record)[0]
        second = copy.deepcopy(first)
        second['keys'] = [['name', 'md_other']]
        self.assertTrue(reservations.overlap(first, second))
        for item in (first, second):
            item['parent_pending'] = False
            item['parent'] = observation(True)['directory']
        self.assertFalse(reservations.overlap(first, second))
        second['parent']['ino'] += 1
        self.assertTrue(reservations.overlap(first, second))


class QuarantineTest(test.NoDBTestCase):
    fixture = ReservationTest.fixture
    observe = ReservationTest.observe
    proof = ReservationTest.proof
    classified_proof = ReservationTest.classified_proof
    prefix = ReservationTest.prefix
    confirm = ReservationTest.confirm
    setup_restore = ReservationTest.setup_restore
    plan = ReservationTest.plan
    publish = ReservationTest.publish

    def setUp(self):
        super().setUp()
        self.setup_restore()
        self.record.update(flow_version=2, status='running', closed_at=None)

    def dispatched(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup
        from nova.compute import ordinary_md_restore as flow
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        plan = self.publish(False)
        phase, intent = flow.steps(self.record, plan)[0]
        output = dict(outcome='created', observation=observation(True))
        self.confirm(phase, intent, output)
        grant = copy.deepcopy(self.record['phases'][phase]['grant'])
        self.record['phases'][phase]['state'] = 'DISPATCHED'
        self.record['phase_results'].clear()
        invocation = lun_startup.Invocation(SimpleNamespace(record=self.record), grant, intent)
        return invocation, output

    def test_committed_lost_confirmation_keeps_parent_quarantine_until_exact_owner_ack(self):
        from nova.compute import ordinary_md_reservations as reservations
        from nova.compute import ordinary_md_runtime as runtime
        from nova import exception
        invocation, output = self.dispatched()
        state = runtime.State()
        state.register('compute1', self.record, invocation)
        invocation.run(lambda: output)
        self.confirm(invocation.grant['phase'], invocation.intent, output)
        current = reservations.pending(self.record)
        self.assertFalse(current[0]['parent_pending'])
        self.assertRaises(exception.DeviceMutationConflict, state.require_available, 'compute1', current)
        state.acknowledge('compute1', self.record, invocation, output)
        state.require_available('compute1', current)

    def test_wrong_thread_fork_and_uncertain_invocation_never_retire_quarantine(self):
        from unittest import mock
        from nova.compute import ordinary_md_reservations as reservations
        from nova.compute import ordinary_md_runtime as runtime
        from nova import exception
        invocation, output = self.dispatched()
        state = runtime.State()
        state.register('compute1', self.record, invocation)
        invocation.run(lambda: output)
        self.confirm(invocation.grant['phase'], invocation.intent, output)
        with mock.patch.object(runtime.THREAD, 'get_ident', return_value=invocation._owner_thread + 1):
            self.assertRaises(exception.DeviceMutationConflict, state.acknowledge,
                              'compute1', self.record, invocation, output)
        with mock.patch.object(runtime.os, 'getpid', return_value=runtime.os.getpid() + 1):
            state.after_fork()
            self.assertRaises(exception.DeviceMutationConflict, state.acknowledge,
                              'compute1', self.record, invocation, output)
        invocation.mark_incomplete()
        self.assertRaises(exception.DeviceMutationConflict, state.acknowledge,
                          'compute1', self.record, invocation, output)
        self.assertRaises(exception.DeviceMutationConflict, state.require_available,
                          'compute1', reservations.pending(self.record))

    def test_two_bdm_first_dispatched_directory_remains_projectable_and_registerable(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.compute import ordinary_md_runtime as runtime
        from nova.compute import ordinary_md_reservations as reservations
        from nova.compute import ordinary_md_restore as flow
        invocation, output = self.dispatched()
        first = self.record['action_receipts']['start']['volumes'][0]['md_plan']
        second = copy.deepcopy(first)
        second['bdm_uuid'] = uuids.other_bdm
        second['binding']['uuid'] = uuids.other_bdm
        self.record['action_receipts']['local_power']['bindings'].append(second['binding'])
        self.record['action_receipts']['start']['volumes'].append(dict(md_plan=second))
        values = reservations.pending(self.record)
        self.assertEqual(2, len(values))
        self.assertIsNone(flow.steps(self.record, second)[0][1]['ready'])
        state = runtime.State()
        state.register('compute1', self.record, invocation)
        self.assertEqual(1, len(state.pending))


class ReaderTest(test.NoDBTestCase):
    fixture = ReservationTest.fixture
    observe = ReservationTest.observe
    proof = ReservationTest.proof
    classified_proof = ReservationTest.classified_proof
    prefix = ReservationTest.prefix
    setup_restore = ReservationTest.setup_restore
    plan = ReservationTest.plan
    publish = ReservationTest.publish

    def setUp(self):
        super().setUp()
        self.setup_restore()
        self.record.update(flow_version=2, status='running', closed_at=None)
        self.publish(False)

    def test_fixed_reader_rejects_foreign_host_cell_or_untyped_projection(self):
        from unittest import mock
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova import objects, exception
        from nova.compute import ordinary_md_reservations as reservations
        from nova.compute import ordinary_md_runtime as runtime
        value = dict(version=1, host='compute1', cell_uuid=uuids.cell,
                     reservations=reservations.pending(self.record))
        from nova import context
        self.context = context.get_admin_context()
        reader = runtime.Reader(self.context, 'compute1')
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_md_reservations',
                               return_value=copy.deepcopy(value)) as read:
            reader.refresh()
            self.assertEqual(uuids.cell, reader.cell_uuid)
            read.assert_called_once_with(self.context, 'compute1', None)
            for field in ('host', 'cell_uuid', 'private', 'key'):
                bad = copy.deepcopy(value)
                if field == 'host': bad[field] = 'foreign'
                elif field == 'cell_uuid': bad[field] = uuids.foreign_cell
                elif field == 'private': bad['reservations'][0]['private'] = 'CANARY'
                else: bad['reservations'][0]['keys'].append(['arbitrary', 'CANARY'])
                read.return_value = bad
                error = self.assertRaises(exception.DeviceMutationConflict, reader.refresh)
                self.assertNotIn('CANARY', str(error))
            self.assertEqual(value['reservations'], reader.values)
