# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Actual bounded journal current reads; SQLite is not RR/race qualification."""
import copy
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import context
from nova import exception
from nova import objects
from nova import test
from nova.compute import device_mutation_contract as common
from nova.db.main import api as db
from nova.db.main import models
from nova.tests.unit.virt.libvirt.test_ordinary_md_restore import AliasFlowTest


class MDReservationDBTest(test.TestCase):
    NUMBER_OF_CELLS = 2
    fixture = AliasFlowTest.fixture
    observe = AliasFlowTest.observe
    proof = AliasFlowTest.proof
    classified_proof = AliasFlowTest.classified_proof
    prefix = AliasFlowTest.prefix
    setup_restore = AliasFlowTest.setup_restore
    plan = AliasFlowTest.plan

    def setUp(self):
        super().setUp()
        self.setup_restore()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1', binary='nova-compute',
            topic='compute', version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        self.record.update(flow_version=2, status='running', closed_at=None)
        self.record['action_receipts']['start'] = dict(volumes=[dict(md_plan=self.plan())])

    def add(self, record):
        self.context.session.add(models.InstanceDeviceMutation(
            id=record['id'], instance_uuid=record.get('instance_uuid', uuids.instance), project_id='project',
            kind=record['kind'], flow_version=2, admitted_host='compute1', request='{}',
            request_hash=common.digest({}), admission_generation=0, revision=record['revision'],
            owner_generation=1, owner_role='compute', owner_id=uuids.owner, owner_host='compute1',
            status=record['status'], closed_at=record['closed_at'],
            phases=common.canonical(record['phases']), phase_results=common.canonical(record['phase_results']),
            action_receipts=common.canonical(record['action_receipts'])))
        self.context.session.flush()

    def test_current_reader_crosses_empty_history_and_rejects_other_operation(self):
        from nova.db.main import local_power
        from nova.db.main import ordinary_md_reservations as reservations
        from nova.db.main import device_mutation as journal
        with db.get_context_manager(self.context).writer.using(self.context):
            local_power.publication_barrier(self.context, 'compute1')
            old = copy.deepcopy(self.record)
            old.update(id='00000000-0000-4000-8000-000000000001')
            old['action_receipts']['start']['volumes'] = []
            self.add(old); self.add(self.record)
            current = journal._dict(journal._row(self.context, self.record['id']))
            with mock.patch.object(reservations, 'PAGE_SIZE', 1):
                saved = reservations.current(self.context, 'compute1')
            self.assertEqual([self.record['id']], [item['operation_id'] for item in saved])
            reservations.check(self.context, current)
            other = copy.deepcopy(current)
            other['id'] = uuids.other_operation
            value = other['action_receipts']['start']['volumes'][0]['md_plan']
            value['operation_id'] = other['id']
            self.assertRaises(exception.DeviceMutationConflict, reservations.check, self.context, other)
            self.flags(device_mutation_enabled=False, group='compute')
            self.assertRaises(exception.DeviceMutationConflict, reservations.check, self.context, other)

    def test_result_derived_uuid_conflict_is_checked_against_current_peer(self):
        from nova.db.main import local_power
        from nova.db.main import ordinary_md_reservations as reservations
        from nova.db.main import device_mutation as journal
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        with db.get_context_manager(self.context).writer.using(self.context):
            local_power.publication_barrier(self.context, 'compute1')
            value = self.record['action_receipts']['start']['volumes'][0]['md_plan']
            value['alias']['before'] = observation(True)
            self.add(self.record)
            current = journal._dict(journal._row(self.context, self.record['id']))
            # Same public array UUID stays conflicting even when peer keys are
            # narrowed to UUID alone by an explicit test projection boundary.
            candidate = copy.deepcopy(current); candidate['id'] = uuids.other_operation
            candidate['action_receipts']['start']['volumes'][0]['md_plan']['operation_id'] = candidate['id']
            original = reservations.contract.pending
            def projection(record):
                values = original(record)
                for item in values:
                    item['keys'] = [key for key in item['keys'] if key[0] == 'array_uuid']
                return values
            with mock.patch.object(reservations.contract, 'pending', side_effect=projection):
                self.assertRaises(exception.DeviceMutationConflict, reservations.check, self.context, candidate)

    def test_fixed_conductor_reader_binds_actual_cell_and_keeps_off_exclusions(self):
        from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        cell = bind_test_cell(self, uuids.instance)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.add(self.record)
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        self.flags(device_mutation_enabled=False, group='compute')
        value = objects.InstanceDeviceMutation.ordinary_md_reservations(self.context, 'compute1', None)
        self.assertEqual(cell.uuid, value['cell_uuid'])
        self.assertEqual(self.record['id'], value['reservations'][0]['operation_id'])
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_md_reservations,
            self.context, 'compute1', uuids.foreign_cell)
        self.assertTrue(wire.calls)

    def startup_nvme(self):
        from nova.compute import device_mutation
        from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
        cell = bind_test_cell(self, uuids.instance)
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume,
                  data=dict(nqn='nqn.example', ns_id=7, device_path='/dev/md/old'))
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm,
            instance_uuid=uuids.instance, volume_id=uuids.volume,
            attachment_id=uuids.attachment, device_name='/dev/vdb', device_type='disk',
            source_type='volume', destination_type='volume', boot_index=-1,
            connection_info=common.canonical(ci)), legacy=False)
        record = objects.InstanceDeviceMutation.startup_admit(self.context, uuids.startup,
            uuids.instance, 'project', 'compute1', uuids.executor, 'resume', True)
        return record, device_mutation.owner(record), cell

    def test_legacy_resume_selected_set_published_through_real_conductor_before_dispatch(self):
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        record, owner, cell = self.startup_nvme()
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        saved = objects.InstanceDeviceMutation.startup_prepare_md_consumers(self.context,
            record['id'], record['revision'], owner)
        self.assertEqual(record['request']['bindings'], saved['action_receipts']['md_consumers']['bindings'])
        self.assertEqual(cell.uuid, saved['action_receipts']['md_cell'])
        values = objects.InstanceDeviceMutation.ordinary_md_reservations(self.context, 'compute1', cell.uuid)
        self.assertEqual(2, values['reservations'][0]['version'])
        self.assertEqual([], values['reservations'][0]['grants'])
        saved, grant = objects.InstanceDeviceMutation.startup_dispatch(self.context,
            saved['id'], saved['revision'], owner, 'resume', {})
        values = objects.InstanceDeviceMutation.ordinary_md_reservations(self.context, 'compute1', cell.uuid)
        self.assertEqual([grant], values['reservations'][0]['grants'])
        saved = objects.InstanceDeviceMutation.startup_confirm(self.context,
            saved['id'], saved['revision'], owner, grant, dict(completed=True))
        saved = objects.InstanceDeviceMutation.startup_finish(self.context,
            saved['id'], saved['revision'], owner, None)
        self.assertEqual(cell.uuid, saved['action_receipts']['md_cell'])
        self.assertEqual(record['request']['bindings'], saved['action_receipts']['md_consumers']['bindings'])
        values = objects.InstanceDeviceMutation.ordinary_md_reservations(self.context, 'compute1', cell.uuid)
        self.assertEqual([], values['reservations'])

    def test_legacy_resume_old_not_sent_cannot_dispatch_without_selected_publication(self):
        record, owner, cell = self.startup_nvme()
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_dispatch, self.context,
            record['id'], record['revision'], owner, 'resume', {})

    def test_resume_publication_conflicts_with_other_md_plan_before_receipt_cas(self):
        record, owner, cell = self.startup_nvme()
        db.instance_create(self.context, dict(uuid=uuids.peer_instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        peer = copy.deepcopy(self.record); peer['instance_uuid'] = uuids.peer_instance
        with db.get_context_manager(self.context).writer.using(self.context):
            self.add(peer)
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_prepare_md_consumers, self.context,
            record['id'], record['revision'], owner)
        unchanged = objects.InstanceDeviceMutation.startup_check(self.context,
            record['id'], record['revision'], owner)
        self.assertNotIn('md_consumers', unchanged['action_receipts'])

    def test_resume_writer_rejects_stale_owner_and_preserves_unknown_after_fresh_read(self):
        record, owner, cell = self.startup_nvme()
        saved = objects.InstanceDeviceMutation.startup_prepare_md_consumers(self.context,
            record['id'], record['revision'], owner)
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.startup_prepare_md_consumers, self.context,
            record['id'], record['revision'], owner)
        saved, grant = objects.InstanceDeviceMutation.startup_dispatch(self.context,
            saved['id'], saved['revision'], owner, 'resume', {})
        saved = objects.InstanceDeviceMutation.startup_unknown(self.context,
            saved['id'], saved['revision'], owner, grant)
        fresh = objects.InstanceDeviceMutation.ordinary_md_reservations(self.context, 'compute1', cell.uuid)
        self.assertEqual([grant], fresh['reservations'][0]['grants'])
        self.flags(device_mutation_enabled=False, group='compute')
        self.assertEqual(fresh, objects.InstanceDeviceMutation.ordinary_md_reservations(self.context, 'compute1', cell.uuid))
