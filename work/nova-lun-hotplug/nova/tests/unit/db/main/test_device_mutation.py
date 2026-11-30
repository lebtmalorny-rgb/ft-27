# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import copy
import importlib
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import context
from nova.db.main import api as db
from nova.db.main import lun_hotplug
from nova.db.main import models
from nova import exception
from nova import objects
from nova import test


REQUEST = dict(version=1, volume_id=uuids.volume, device_type='disk',
               device=None, delete_on_termination=False, tag=None)
API_OWNER = dict(role='api', id='api-invocation', generation=0, host='api1')


class DeviceMutationTest(test.TestCase):
    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(self.context, dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None))

    @property
    def repo(self):
        self.assertTrue(hasattr(models.Instance,
            'device_admission_generation'),
                        'missing durable instance admission barrier')
        return importlib.import_module('nova.db.main.device_mutation')

    def begin(self, **overrides):
        kwargs = dict(instance_uuid=uuids.instance, project_id='project',
                      kind='volume_attach', request=REQUEST,
                      admitted_host='compute1', initial_owner=API_OWNER)
        token_id = overrides.pop('token_id', uuids.token)
        kwargs.update(overrides)
        return self.repo.begin(self.context, token_id, **kwargs)

    def get(self, token=uuids.token):
        return self.repo.get(self.context, token, instance_uuid=uuids.instance,
                             project_id='project')

    def owner(self, row):
        return dict(role=row['owner_role'], id=row['owner_id'],
                    generation=row['owner_generation'], host=row['owner_host'])

    def action(self, row, method, **kwargs):
        return getattr(self.repo, method)(
            self.context, row['id'], expected_revision=row['revision'],
            owner=self.owner(row), **kwargs)

    def instance(self):
        return db.instance_get_by_uuid(self.context, uuids.instance)

    def lun(self):
        return lun_hotplug.admit(self.context, uuids.instance, 'project',
                                 uuids.volume2, 'attach', {}, uuids.key,
                                 'compute1', 'volume_hotplug')

    def revoke(self, row, key=uuids.action):
        return self.repo.revoke_no_inflight(
            self.context, row['id'], expected_revision=row['revision'],
            expected_owner=self.owner(row), action_key=key)

    def handoff(self, row, role='compute', step='reserve_bdm'):
        row = self.action(row, 'handoff', next_role=role,
                          next_host=(
                              'compute1' if role == 'compute' else 'api1'),
                          next_step=step)
        return self.repo.claim(
            self.context, row['id'], expected_revision=row['revision'],
            handoff_generation=row['handoff']['generation'], step=step,
            receiver=dict(role=role, id='receiver-' + step,
                          host='compute1' if role == 'compute' else 'api1'))

    def reserve(self):
        row, unused = self.begin()
        row = self.handoff(row)
        args = dict(bdm_uuid=uuids.bdm, device_name='/dev/vdb')
        row = self.action(row, 'seal', phase='reserve_bdm', intent=args)
        return self.action(row, 'apply_local', phase='reserve_bdm',
            intent=args)

    def create_dispatched(self):
        row = self.handoff(self.reserve(), role='api',
            step='reserve_attachment')
        args = dict(volume_id=uuids.volume, bdm_uuid=uuids.bdm)
        row = self.action(row, 'seal', phase='attachment_create', intent=args)
        return self.action(row, 'dispatch', phase='attachment_create',
                           intent_hash=row['phases'][
                               'attachment_create']['hash'])

    def test_replay_scoped_and_generation_not_reused(self):
        first, replay = self.begin()
        self.assertFalse(replay)
        self.assertEqual(1, self.instance().device_admission_generation)
        self.assertEqual((first, True), self.begin())
        self.assertEqual(1, self.instance().device_admission_generation)
        for change in (dict(project_id='other'),
                       dict(instance_uuid=uuids.other),
                       dict(request=dict(REQUEST, volume_id=uuids.other))):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.begin, **change)
        self.assertNotIn('device_admission_generation',
            objects.Instance.fields)

    def test_admission_both_orders_and_unmanaged_independence(self):
        first, unused = self.begin()
        self.assertRaises(exception.LunHotplugConflict, self.lun)
        second, unused = self.begin(token_id=uuids.token2,
                                   request=dict(REQUEST,
                                       volume_id=uuids.volume2))
        self.assertEqual(2, self.instance().device_admission_generation)
        self.assertEqual('cancelled', self.revoke(first)['status'])
        self.assertEqual('cancelled', self.revoke(second)['status'])
        self.assertIsNone(self.instance().task_state)
        op, unused = self.lun()
        self.assertRaises(exception.DeviceMutationConflict,
                          self.begin, token_id=uuids.token3)
        self.assertEqual('volume_hotplug', self.instance().task_state)
        self.assertEqual([], self.repo.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'))
        self.assertEqual(op['id'], lun_hotplug.get_topology(
            self.context, uuids.instance)['active_operation_id'])

    def test_managed_exclusive_and_no_pretend_descriptor_success(self):
        op, unused = self.lun()
        lun_hotplug.finish(self.context, op['id'], op['revision'], 'failed')
        row, unused = self.begin()
        self.assertRaises(exception.DeviceMutationConflict, self.begin,
                          token_id=uuids.token2)
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          row, 'finish', outcome='succeeded', completion={})
        self.assertEqual('cancelled', self.revoke(row)['status'])

    def test_reserved_bdm_and_receipt_are_atomic_and_named(self):
        row = self.reserve()
        bdm = db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)[0]
        self.assertEqual(uuids.bdm, bdm.uuid)
        self.assertEqual(uuids.bdm, row['phase_results']['reserve_bdm'][
            'output']['bdm_uuid'])
        self.assertRaises(exception.DeviceMutationConflict,
                          self.repo.apply_local, self.context, row['id'],
                          expected_revision=row['revision'] - 1,
                          owner=self.owner(row), phase='reserve_bdm',
                          intent=dict(bdm_uuid=uuids.bdm,
                                      device_name='/dev/vdb'))
        revoked = self.revoke(row)
        self.assertEqual('revoked', revoked['status'])
        self.assertIsNone(revoked['closed_at'])
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_local_rollback_includes_bdm_receipt_and_revision(self):
        row, unused = self.begin()
        row = self.handoff(row)
        args = dict(bdm_uuid=uuids.bdm, device_name='/dev/vdb')
        row = self.action(row, 'seal', phase='reserve_bdm', intent=args)
        cas = self.repo._cas

        def abort(*args, **kwargs):
            cas(*args, **kwargs)
            raise RuntimeError('after local write and receipt')

        with mock.patch.object(self.repo, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self.action, row, 'apply_local',
                              phase='reserve_bdm', intent=args)
        self.assertEqual(row, self.get())
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))

    def test_dispatch_blocks_revocation_until_exact_confirmation(self):
        row, grant = self.create_dispatched()
        self.assertRaises(exception.DeviceMutationConflict, self.revoke, row)
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          row, 'dispatch', phase='attachment_create',
                          intent_hash=row['phases'][
                               'attachment_create']['hash'])
        # Native return alone has no DB authority; only its receipt changes it.
        result = dict(attachment_id=uuids.attachment, volume_id=uuids.volume,
                      bdm_uuid=uuids.bdm)
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'confirm', grant=dict(grant, id=uuids.wrong),
                          result=result)
        row = self.action(row, 'confirm', grant=grant, result=result)
        self.assertEqual(result, row['phase_results'][
            'attachment_create']['output'])
        self.assertEqual('revoked', self.revoke(row)['status'])

    def test_revoke_before_dispatch_and_queued_receiver(self):
        row, unused = self.begin()
        queued = self.action(row, 'handoff', next_role='compute',
                             next_host='compute1', next_step='reserve_bdm')
        cancelled = self.revoke(queued)
        self.assertEqual('cancelled', cancelled['status'])
        self.assertEqual(cancelled, self.revoke(queued))
        self.assertRaises(exception.DeviceMutationConflict, self.repo.claim,
                          self.context, row['id'],
                          expected_revision=queued['revision'],
                          handoff_generation=queued['handoff']['generation'],
                          step='reserve_bdm', receiver=dict(
                              role='compute', id='late', host='compute1'))
        self.assertRaises(exception.DeviceMutationConflict,
                          self.revoke, cancelled)

    def test_unknown_retains_grant_results_and_exclusion(self):
        row, grant = self.create_dispatched()
        old_results = copy.deepcopy(row['phase_results'])
        row = self.action(row, 'mark_unknown', grant=grant,
                          reason_code='attachment_uncertain')
        self.assertEqual('needs_reconciliation', row['status'])
        self.assertEqual(old_results, row['phase_results'])
        self.assertEqual(grant, row['phases']['attachment_create']['grant'])
        self.assertRaises(exception.DeviceMutationConflict, self.revoke, row)
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'confirm', grant=grant, result={})
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'handoff', next_role='compute', next_host='compute1',
                          next_step='attach')

    def test_scope_and_admin_before_action_replay(self):
        row, unused = self.begin()
        self.revoke(row)
        tenant = context.RequestContext('user', 'other')
        self.assertRaises(exception.DeviceMutationConflict, self.repo.get,
                          tenant, row['id'], instance_uuid=uuids.instance,
                          project_id='project')
        self.assertRaises(exception.AdminRequired,
                          self.repo.revoke_no_inflight, tenant, row['id'],
                          expected_revision=row['revision'],
                          expected_owner=self.owner(row),
                              action_key=uuids.action)

    def test_lifecycle_stop_task_and_backstop(self):
        row, unused = self.begin(kind='lifecycle_stop',
                                 request=dict(version=1, clean_shutdown=True))
        self.assertEqual('powering-off', self.instance().task_state)
        for values in ({'task_state': None}, {'host': 'elsewhere'},
                       {'vm_state': 'stopped'}, {'memory_mb': 4096},
                       {'device_admission_generation': 0}):
            self.assertRaises(exception.DeviceMutationConflict,
                              db.instance_update, self.context,
                              uuids.instance, values)
        self.assertRaises(exception.DeviceMutationConflict,
                          db.instance_destroy, self.context, uuids.instance)
        db.instance_update(self.context, uuids.instance,
                           {'power_state': 1, 'progress': 50})
        self.assertEqual(50, self.instance().progress)
        cancelled = self.revoke(row)
        self.assertEqual('cancelled', cancelled['status'])
        self.assertIsNone(self.instance().task_state)

    def test_sparse_unmanaged_does_not_block_lifecycle_but_loses_send(self):
        row, unused = self.begin()
        row = self.handoff(row)
        db.instance_update(self.context, uuids.instance,
                           {'task_state': 'rebooting'})
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'seal', phase='reserve_bdm',
                          intent=dict(bdm_uuid=uuids.bdm,
                                      device_name='/dev/vdb'))
        self.assertEqual('needs_reconciliation', self.get()['status'])

    def test_active_lun_arbitrary_updates_and_destroy_blocked(self):
        self.lun()
        for values in ({'task_state': None}, {'host': 'other'},
                       {'node': 'other'}, {'vm_state': 'error'}):
            self.assertRaises(exception.DeviceMutationConflict,
                              db.instance_update, self.context,
                              uuids.instance, values)
        self.assertRaises(exception.DeviceMutationConflict,
                          db.instance_destroy, self.context, uuids.instance)
        db.instance_update(self.context, uuids.instance, {'power_state': 1})

    def test_sealed_resource_substitution_and_stale_owner_rejected(self):
        row, unused = self.begin()
        row = self.handoff(row)
        args = dict(bdm_uuid=uuids.bdm, device_name='/dev/vdb')
        row = self.action(row, 'seal', phase='reserve_bdm', intent=args)
        for key, value in (('role', 'admin'), ('id', 'other'),
                           ('generation', 99), ('host', 'other')):
            owner = dict(self.owner(row), **{key: value})
            self.assertRaises(exception.DeviceMutationConflict,
                              self.repo.apply_local, self.context, row['id'],
                              expected_revision=row['revision'], owner=owner,
                              phase='reserve_bdm', intent=args)
        for changed in (dict(args, bdm_uuid=uuids.other),
                        dict(args, device_name='/dev/vdc')):
            self.assertRaises(exception.DeviceMutationConflict, self.action,
                              row, 'apply_local', phase='reserve_bdm',
                              intent=changed)
        self.assertEqual(row, self.get())

    def test_attach_result_finish_replay_and_late_compute_completion(self):
        row, grant = self.create_dispatched()
        result = dict(volume_id=uuids.volume, bdm_uuid=uuids.bdm,
                      attachment_id=uuids.attachment)
        row = self.action(row, 'confirm', grant=grant, result=result)
        row = self.action(row, 'seal', phase='bind_attachment', intent=result)
        row = self.action(row, 'apply_local', phase='bind_attachment',
                          intent=result)
        row = self.handoff(row, step='attach')
        row = self.action(row, 'seal', phase='compute_volume_attach',
                          intent=result)
        row, grant = self.action(
            row, 'dispatch', phase='compute_volume_attach',
            intent_hash=row['phases']['compute_volume_attach']['hash'])
        # The API no longer owns the phase, even when it times out waiting.
        self.assertRaises(exception.DeviceMutationConflict,
                          self.repo.mark_unknown, self.context, row['id'],
                          expected_revision=row['revision'], owner=API_OWNER,
                          grant=grant, reason_code='api_timeout')
        output = dict(result, attached=True)
        row = self.action(row, 'confirm', grant=grant, result=output)
        finished = self.action(row, 'finish', outcome='succeeded',
                               completion=output)
        self.assertEqual(finished, self.action(row, 'finish',
                                               outcome='succeeded',
                                               completion=output))
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          row, 'finish', outcome='succeeded', completion={})
        self.assertIsNotNone(finished['closed_at'])
        self.assertEqual(uuids.attachment,
                         db.block_device_mapping_get_all_by_instance(
                             self.context, uuids.instance)[0].attachment_id)

    def test_stop_receipt_finishes_only_its_task(self):
        row, unused = self.begin(kind='lifecycle_stop',
                                 request=dict(version=1, clean_shutdown=True))
        row = self.handoff(row, step='stop')
        row = self.action(row, 'seal', phase='power_off',
                          intent={'clean_shutdown': True})
        row, grant = self.action(row, 'dispatch', phase='power_off',
                                intent_hash=row['phases']['power_off']['hash'])
        result = {'powered_off': True, 'vm_state': 'stopped'}
        row = self.action(row, 'confirm', grant=grant, result=result)
        row = self.action(row, 'finish', outcome='succeeded',
            completion=result)
        self.assertEqual('succeeded', row['status'])
        self.assertEqual('stopped', self.instance().vm_state)
        self.assertIsNone(self.instance().task_state)

    def test_hardware_system_metadata_change_is_guarded(self):
        self.lun()
        self.assertRaises(exception.DeviceMutationConflict,
                          db.instance_update, self.context, uuids.instance,
                          {'system_metadata': {'image_hw_disk_bus': 'scsi'}})
        db.instance_update(self.context, uuids.instance,
                           {'system_metadata': {'observed': 'value'}})

    def test_admission_rolls_back_counter_and_insert(self):
        repo = self.repo
        with mock.patch.object(repo, '_dict',
            side_effect=RuntimeError('abort')):
            self.assertRaises(RuntimeError, self.begin)
        self.assertEqual(0, self.instance().device_admission_generation)
        self.assertEqual([], repo.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'))

    def test_begin_rejects_missing_or_wrong_project_and_owner(self):
        for values in (dict(instance_uuid=uuids.absent),
                       dict(project_id='wrong'),
                       dict(admitted_host='wrong'),
                       dict(initial_owner=dict(API_OWNER, generation=True))):
            self.assertRaises((exception.DeviceMutationConflict,
                               exception.InstanceNotFound),
                              self.begin, **values)
        self.assertEqual(0, self.instance().device_admission_generation)

    def test_direct_hardware_metadata_writer_cannot_bypass_guard(self):
        db.instance_system_metadata_update(self.context, uuids.instance,
            {'image_hw_disk_bus': 'scsi'}, False)
        self.lun()
        for value, delete in (({'image_os_secure_boot': 'required'}, False),
                              ({'image_hw_disk_bus': 'virtio'}, False),
                              ({}, True)):
            self.assertRaises(exception.DeviceMutationConflict,
                              db.instance_system_metadata_update,
                              self.context, uuids.instance, value, delete)
        db.instance_system_metadata_update(self.context, uuids.instance,
                                           {'observed': 'yes'}, False)
        self.assertEqual('scsi', db.instance_system_metadata_get(
            self.context, uuids.instance)['image_hw_disk_bus'])

    def test_owner_and_revision_types_are_exact(self):
        self.assertRaises(exception.DeviceMutationConflict, self.begin,
                          initial_owner=dict(API_OWNER, generation=False))
        row, unused = self.begin()
        self.assertRaises(exception.DeviceMutationConflict, self.repo.handoff,
                          self.context, row['id'], expected_revision=False,
                          owner=self.owner(row), next_role='compute',
                          next_host='compute1', next_step='reserve_bdm')

    def test_waiting_record_blocks_first_lun_without_native_authority(self):
        row, unused = self.begin()
        # Trusted event producers belong to5a2; this fixture represents their
        # persisted row, never a public waiting-state setter.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(
                models.InstanceDeviceMutation).filter_by(
                id=row['id']).update({'status': 'waiting'})
        self.assertRaises(exception.LunHotplugConflict, self.lun)
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'handoff', next_role='compute', next_host='compute1',
                          next_step='reserve_bdm')

    def test_second_reservation_cannot_reuse_existing_device_name(self):
        self.reserve()
        row, unused = self.begin(token_id=uuids.token2,
                                  request=dict(REQUEST,
                                      volume_id=uuids.volume2))
        row = self.handoff(row)
        args = dict(bdm_uuid=uuids.bdm2, device_name='/dev/vdb')
        row = self.action(row, 'seal', phase='reserve_bdm', intent=args)
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'apply_local', phase='reserve_bdm', intent=args)
        self.assertEqual(1, len(db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)))

    def test_no_native_grant_from_local_phase_or_wrong_hash(self):
        row, unused = self.begin()
        row = self.handoff(row)
        row = self.action(row, 'seal', phase='reserve_bdm',
                          intent=dict(bdm_uuid=uuids.bdm,
                                      device_name='/dev/vdb'))
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'dispatch', phase='reserve_bdm',
                          intent_hash=row['phases']['reserve_bdm']['hash'])

    def test_grant_type_substitution_is_rejected(self):
        row, grant = self.create_dispatched()
        changed = dict(grant,
            owner_generation=float(grant['owner_generation']))
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'confirm', grant=changed,
                          result=dict(volume_id=uuids.volume,
                              bdm_uuid=uuids.bdm,
                                      attachment_id=uuids.attachment))

    def test_old_sealed_local_writer_cannot_run_after_revoke(self):
        row, unused = self.begin()
        row = self.handoff(row)
        args = dict(bdm_uuid=uuids.bdm, device_name='/dev/vdb')
        row = self.action(row, 'seal', phase='reserve_bdm', intent=args)
        terminal = self.revoke(row)
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'apply_local', phase='reserve_bdm', intent=args)
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))
        db.instance_destroy(self.context, uuids.instance)
        self.assertEqual(terminal, self.get())

    def test_missing_required_receipt_blocks_later_phase(self):
        row, unused = self.begin()
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
                          'seal', phase='attachment_create', intent=dict(
                              volume_id=uuids.volume, bdm_uuid=uuids.bdm))
        self.assertEqual({}, self.get()['phases'])

    def test_counter_does_not_change_observed_instance_timestamp(self):
        before = self.instance().updated_at
        self.begin()
        self.assertEqual(before, self.instance().updated_at)

    def test_project_rebinding_is_not_an_observational_update(self):
        self.lun()
        self.assertRaises(exception.DeviceMutationConflict,
                          db.instance_update, self.context, uuids.instance,
                          {'project_id': 'other'})

    def test_lifecycle_aba_cannot_restore_old_unmanaged_authority(self):
        row, unused = self.begin()
        row = self.handoff(row)
        args = dict(bdm_uuid=uuids.bdm, device_name='/dev/vdb')
        row = self.action(row, 'seal', phase='reserve_bdm', intent=args)
        for task in ('rebooting', None):
            db.instance_update(self.context, uuids.instance,
                {'task_state': task})
        current = self.get()
        self.assertEqual('needs_reconciliation', current['status'])
        self.assertEqual('instance_state_changed', current['reason_code'])
        self.assertEqual(row['phases'], current['phases'])
        for snapshot in (row, current):
            self.assertRaises(exception.DeviceMutationConflict, self.action,
                              snapshot, 'apply_local', phase='reserve_bdm',
                              intent=args)
        self.assertEqual('cancelled', self.revoke(current)['status'])

    def test_host_aba_preserves_unresolved_grant_without_new_authority(self):
        row, grant = self.create_dispatched()
        for host in ('other', 'compute1'):
            db.instance_update(self.context, uuids.instance, {'host': host})
        current = self.get()
        self.assertEqual('needs_reconciliation', current['status'])
        self.assertEqual(row['phases'], current['phases'])
        self.assertEqual(row['phase_results'], current['phase_results'])
        self.assertEqual(row['owner_generation'], current['owner_generation'])
        self.assertRaises(exception.DeviceMutationConflict,
            self.revoke, current)
        # Independently admitted ordinary work remains ordinary; the old token
        # cannot gain authority by reading the new instance counter or state.
        self.begin(token_id=uuids.token2,
                   request=dict(REQUEST, volume_id=uuids.volume2))
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          current, 'confirm', grant=grant, result=dict(
                              volume_id=uuids.volume, bdm_uuid=uuids.bdm,
                              attachment_id=uuids.attachment))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_hardware_aba_invalidates_but_observations_do_not(self):
        row, unused = self.begin()
        db.instance_system_metadata_update(self.context, uuids.instance,
                                           {'observation': 'first'}, False)
        self.assertEqual(row, self.get())
        db.instance_system_metadata_update(self.context, uuids.instance,
            {'image_os_secure_boot': 'required'},
                                           False)
        db.instance_system_metadata_update(self.context, uuids.instance,
                                           {'observation': 'second'}, True)
        self.assertEqual('needs_reconciliation', self.get()['status'])

    def test_queued_claim_after_aba_cannot_reacquire_authority(self):
        row, unused = self.begin()
        queued = self.action(row, 'handoff', next_role='compute',
                             next_host='compute1', next_step='reserve_bdm')
        for task in ('rebooting', None):
            db.instance_update(self.context, uuids.instance,
                {'task_state': task})
        current = self.get()
        for snapshot in (queued, current):
            self.assertRaises(exception.DeviceMutationConflict,
                self.repo.claim,
                              self.context, row['id'],
                              expected_revision=snapshot['revision'],
                              handoff_generation=queued[
                                  'handoff']['generation'],
                              step='reserve_bdm', receiver=dict(
                                  role='compute', id='late', host='compute1'))
        self.assertEqual('cancelled', self.revoke(current)['status'])
