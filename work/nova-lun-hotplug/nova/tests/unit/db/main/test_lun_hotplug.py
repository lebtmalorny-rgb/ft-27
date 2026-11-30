# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

import concurrent.futures
import copy
import hashlib
import importlib
import threading

import fixtures

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import context
from nova.db.main import api as db
from nova.db.main import models
from nova import exception
from nova import test
from nova.tests import fixtures as nova_fixtures


@db.pick_context_manager_writer
def _corrupt_instance(context, instance_uuid, values):
    # External-corruption fixture: supported instance writes now reject these
    # changes while a LUN owns the guest. Keep testing the second DB defense.
    context.session.query(models.Instance).filter_by(
        uuid=instance_uuid).update(values, synchronize_session=False)


class LunHotplugTest(test.TestCase):
    """Real cell SQLite transactions; no repository or DB doubles."""

    def setUp(self):
        super().setUp()
        self.repo = importlib.import_module('nova.db.main.lun_hotplug')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )

    def test_detach_without_topology_leaves_no_admission_state(self):
        self.assertRaises(exception.LunHotplugConflict, self.admit,
                          kind='detach', request={'version': 1})
        self.assertIsNone(db.instance_get_by_uuid(
            self.context, uuids.instance).task_state)
        self.assertRaises(exception.LunHotplugNotFound,
                          self.repo.get_topology, self.context, uuids.instance)
        with db.get_context_manager(self.context).reader.using(self.context):
            self.assertEqual(0, self.context.session.query(
                models.VolumeHotplugOperation).filter_by(
                    instance_uuid=uuids.instance).count())

    def test_detach_without_allocation_preserves_existing_topology(self):
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(
                instance_uuid=uuids.instance, schema_version=1, revision=7,
                controllers='[]', allocations='{}', preserved_devices='[]'))
        before = self.repo.get_topology(self.context, uuids.instance)
        self.assertRaises(exception.LunHotplugConflict, self.admit,
                          kind='detach', request={'version': 1})
        self.assertEqual(before, self.repo.get_topology(
            self.context, uuids.instance))
        self.assertIsNone(db.instance_get_by_uuid(
            self.context, uuids.instance).task_state)
        with db.get_context_manager(self.context).reader.using(self.context):
            self.assertEqual(0, self.context.session.query(
                models.VolumeHotplugOperation).filter_by(
                    instance_uuid=uuids.instance).count())

    def admit(self, **overrides):
        values = dict(
            instance_uuid=uuids.instance,
            project_id='project',
            volume_id=uuids.volume,
            kind='attach',
            request={'device_type': 'lun'},
            idempotency_key=uuids.key,
            host='compute1',
            task_state='volume_hotplug',
        )
        values.update(overrides)
        return self.repo.admit(self.context, **values)

    def claim(self):
        op, replay = self.admit()
        self.assertFalse(replay)
        op = self.repo.claim(
            self.context, op['id'], op['revision'], 'compute1', 'executor1'
        )
        self.owner = dict(
            host='compute1', executor_id='executor1', generation=1
        )
        return op

    def phase(self, seal=True):
        op = self.claim()
        op = self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {'phases': {'attach_live': 'NOT_SENT'}},
            owner=self.owner,
        )
        if seal:
            op = self.repo.seal_native_intent(
                self.context, op['id'], op['revision'], 'attach_live',
                {'domain_uuid': uuids.instance, 'nested': [1, True, None]},
                self.owner)
        return op

    def test_local_bdm_rpc_duplicate_consumes_revision(self):
        op = self.claim()
        db.block_device_mapping_create(self.context, dict(
            uuid=uuids.bdm, instance_uuid=uuids.instance,
            volume_id=uuids.volume), legacy=False)
        op = self.repo.update(self.context, op['id'], op['revision'], {
            'bdm_uuid': uuids.bdm, 'attachment_id': uuids.attachment,
            'phases': {'bdm_link': 'NOT_SENT'}}, owner=self.owner)
        op = self.repo.seal_native_intent(
            self.context, op['id'], op['revision'], 'bdm_link', {
                'version': 1, 'kind': 'attach', 'phase': 'bdm_link',
                'arguments': {'values': {'attachment_id': uuids.attachment}}},
            self.owner)
        op = self.repo.dispatch(self.context, op['id'], op['revision'],
                                'bdm_link', self.owner)
        result = self.repo.write_bdm(self.context, op['id'], op['revision'],
                                     'bdm_link', self.owner)
        self.assertRaises(exception.LunHotplugConflict, self.repo.write_bdm,
                          self.context, op['id'], op['revision'],
                          'bdm_link', self.owner)
        self.assertEqual(op['revision'] + 1, result['revision'])
        self.assertEqual('DISPATCHED', result['phases']['bdm_link'])

    def test_unsealed_phase_cannot_dispatch(self):
        op = self.phase(seal=False)
        self.assertRaises(
            exception.LunHotplugConflict, self.repo.dispatch,
            self.context, op['id'], op['revision'], 'attach_live', self.owner)

    def test_native_intent_is_canonical_immutable_and_separate(self):
        op = self.phase(seal=False)
        payload = {'z': [True, None, {'unit': 0}], 'alias': 'ua-lun'}
        sealed = self.repo.seal_native_intent(
            self.context, op['id'], op['revision'], 'attach_live', payload,
            self.owner)
        canonical = jsonutils.dumps(payload, sort_keys=True,
                                    separators=(',', ':'))
        expected = {'payload': payload,
                    'sha256': hashlib.sha256(canonical.encode()).hexdigest()}
        self.assertEqual({'attach_live': expected}, sealed['native_intents'])
        self.assertEqual(op['request'], sealed['request'])
        repeated = self.repo.seal_native_intent(
            self.context, op['id'], sealed['revision'], 'attach_live',
            {'alias': 'ua-lun', 'z': [True, None, {'unit': 0}]}, self.owner)
        self.assertEqual(sealed, repeated)
        self.assertRaises(
            exception.LunHotplugConflict, self.repo.seal_native_intent,
            self.context, op['id'], sealed['revision'], 'attach_live',
            dict(payload, alias='different'), self.owner)
        for replacement in ({}, {'attach_live': expected}):
            self.assertRaises(
                exception.LunHotplugConflict, self.repo.update,
                self.context, op['id'], sealed['revision'],
                {'native_intents': replacement}, owner=self.owner)
        for transition in (self.repo.dispatch, self.repo.unknown,
                           self.repo.confirm):
            sealed = transition(self.context, op['id'], sealed['revision'],
                                'attach_live', self.owner)
            self.assertEqual({'attach_live': expected},
                             sealed['native_intents'])
            self.assertRaises(
                exception.LunHotplugConflict, self.repo.seal_native_intent,
                self.context, op['id'], sealed['revision'], 'attach_live',
                payload, self.owner)
        self.assertEqual(sealed, self.repo.get_operation(
            context.get_admin_context(), op['id']))

    def test_seal_enforces_registration_revision_owner_and_instance(self):
        op = self.phase(seal=False)
        for phase, revision, owner in (
            ('missing', op['revision'], self.owner),
            ('attach_live', op['revision'] - 1, self.owner),
            ('attach_live', op['revision'], dict(self.owner, generation=2)),
        ):
            self.assertRaises(
                exception.LunHotplugConflict, self.repo.seal_native_intent,
                self.context, op['id'], revision, phase, {}, owner)
        for changes in ({'host': 'other'}, {'task_state': 'migrating'},
                        {'vm_state': 'stopped'}):
            _corrupt_instance(self.context, uuids.instance, changes)
            self.assertRaises(
                exception.LunHotplugConflict, self.repo.seal_native_intent,
                self.context, op['id'], op['revision'], 'attach_live', {},
                self.owner)
            _corrupt_instance(
                self.context, uuids.instance,
                dict(host='compute1', task_state='volume_hotplug',
                     vm_state='active'))
        for payload in (None, [], {'invalid': float('nan')},
                        {'invalid': object()}):
            self.assertRaises(
                exception.LunHotplugUnsupported, self.repo.seal_native_intent,
                self.context, op['id'], op['revision'], 'attach_live', payload,
                self.owner)

    def test_seal_refreshes_topology_guard_under_lock(self):
        op = self.phase(seal=False)
        with db.get_context_manager(self.context).writer.using(self.context):
            cached = self.context.session.query(
                models.InstanceLunTopology).filter_by(
                    instance_uuid=uuids.instance).one()
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=uuids.instance).update(
                    {'active_operation_id': uuids.other_operation},
                    synchronize_session=False)
            self.assertEqual(op['id'], cached.active_operation_id)
            self.assertRaises(
                exception.LunHotplugConflict, self.repo.seal_native_intent,
                self.context, op['id'], op['revision'], 'attach_live', {},
                self.owner)
        reread = self.repo.get_operation(self.context, op['id'])
        self.assertEqual({}, reread['native_intents'])
        self.assertEqual(op['revision'], reread['revision'])

    def test_replay_precedes_current_instance_admission_checks(self):
        original, replay = self.admit(request={'b': 2, 'a': 1})
        self.assertFalse(replay)
        _corrupt_instance(self.context, uuids.instance, {'host': 'other'})
        actual, replay = self.admit(request={'a': 1, 'b': 2})
        self.assertTrue(replay)
        self.assertEqual(original, actual)
        self.assertEqual(
            'volume_hotplug',
            db.instance_get_by_uuid(self.context, uuids.instance).task_state,
        )

    def test_key_cannot_change_payload_volume_or_kind(self):
        self.admit()
        for changes in (
            {'request': {'device_type': 'disk'}},
            {'volume_id': uuids.other_volume},
            {'kind': 'detach'},
        ):
            self.assertRaises(
                exception.LunHotplugConflict, self.admit, **changes
            )

    def test_only_one_active_operation(self):
        original, unused = self.admit()
        self.assertRaises(
            exception.LunHotplugConflict,
            self.admit,
            idempotency_key=uuids.key2,
        )
        topology = self.repo.get_topology(self.context, uuids.instance)
        self.assertEqual(original['id'], topology['active_operation_id'])
        self.assertEqual([], topology['controllers'])
        self.assertEqual({}, topology['allocations'])

    def test_admit_rejects_host_task_state_vm_state_and_project(self):
        for values in (
            {'host': 'other'},
            {'task_state': 'migrating'},
            {'vm_state': 'stopped'},
            {'project_id': 'other'},
        ):
            db.instance_update(self.context, uuids.instance, values)
            self.assertRaises(exception.LunHotplugConflict, self.admit)
            db.instance_update(
                self.context,
                uuids.instance,
                {
                    'host': 'compute1',
                    'task_state': None,
                    'vm_state': 'active',
                    'project_id': 'project',
                },
            )

    def test_empty_guard_task_state_and_unsupported_kind_rejected(self):
        self.assertRaises(
            exception.LunHotplugUnsupported, self.admit, task_state=None
        )
        self.assertRaises(
            exception.LunHotplugUnsupported, self.admit, kind='delete'
        )

    def test_fresh_context_rereads_committed_intent(self):
        op, unused = self.admit()
        reread = self.repo.get_operation(context.get_admin_context(), op['id'])
        self.assertEqual(op, reread)
        self.assertEqual({'device_type': 'lun'}, reread['request'])
        self.assertEqual(64, len(reread['request_hash']))

    def test_claim_is_once_and_revision_is_compare_and_swap(self):
        op, unused = self.admit()
        claimed = self.repo.claim(
            self.context, op['id'], op['revision'], 'compute1', 'executor1'
        )
        self.assertEqual(1, claimed['generation'])
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.claim,
            self.context,
            op['id'],
            op['revision'],
            'compute1',
            'executor2',
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.claim,
            self.context,
            op['id'],
            claimed['revision'],
            'compute1',
            'executor2',
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {'observations': {}},
        )

    def test_immutable_intent_and_resource_ids(self):
        op = self.claim()
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {'request': {}},
            owner=self.owner,
        )
        op = self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {'bdm_uuid': uuids.bdm, 'attachment_id': uuids.attachment},
            owner=self.owner,
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {'bdm_uuid': uuids.bdm2},
            owner=self.owner,
        )

    def test_dispatch_cannot_replay_even_after_unknown(self):
        op = self.phase()
        op = self.repo.dispatch(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        self.assertEqual('DISPATCHED', op['phases']['attach_live'])
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.dispatch,
            self.context,
            op['id'],
            op['revision'],
            'attach_live',
            self.owner,
        )
        op = self.repo.unknown(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        self.assertEqual('needs_reconciliation', op['status'])
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {'phases': {'attach_live': 'NOT_SENT'}},
            owner=self.owner,
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.finish,
            self.context,
            op['id'],
            op['revision'],
            'failed',
            owner=self.owner,
        )

    def test_confirm_requires_dispatch_and_matching_owner(self):
        op = self.phase()
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.confirm,
            self.context,
            op['id'],
            op['revision'],
            'attach_live',
            self.owner,
        )
        wrong = dict(self.owner, executor_id='old')
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.dispatch,
            self.context,
            op['id'],
            op['revision'],
            'attach_live',
            wrong,
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {'observations': {}},
            owner=wrong,
        )

    def test_dispatch_rechecks_host_and_task_state(self):
        op = self.phase()
        for values in ({'host': 'other'}, {'task_state': 'migrating'}):
            _corrupt_instance(self.context, uuids.instance, values)
            self.assertRaises(
                exception.LunHotplugConflict,
                self.repo.dispatch,
                self.context,
                op['id'],
                op['revision'],
                'attach_live',
                self.owner,
            )
            _corrupt_instance(
                self.context,
                uuids.instance,
                {'host': 'compute1', 'task_state': 'volume_hotplug'},
            )

    def test_confirmed_finish_and_terminal_replay(self):
        op = self.phase()
        op = self.repo.dispatch(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        op = self.repo.unknown(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        op = self.repo.confirm(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.finish,
            self.context,
            op['id'],
            op['revision'],
            'succeeded',
            owner=self.owner,
        )
        op = self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {'observations': {'invariant_verified': True}},
            owner=self.owner,
        )
        finished = self.repo.finish(
            self.context,
            op['id'],
            op['revision'],
            'succeeded',
            owner=self.owner,
        )
        self.assertIsNone(
            db.instance_get_by_uuid(self.context, uuids.instance).task_state
        )
        self.assertIsNone(
            self.repo.get_topology(self.context, uuids.instance)[
                'active_operation_id'
            ]
        )
        replay, is_replay = self.admit()
        self.assertTrue(is_replay)
        self.assertEqual(finished, replay)

    def test_pre_effect_failure_and_history_survive_instance_deletion(self):
        op, unused = self.admit()
        op = self.repo.finish(self.context, op['id'], op['revision'], 'failed')
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance
            ).delete(synchronize_session=False)
        self.assertEqual(
            op, self.repo.get_operation(context.get_admin_context(), op['id'])
        )
        replay, is_replay = self.admit()
        self.assertTrue(is_replay)
        self.assertEqual(op, replay)

    def test_finish_does_not_clear_replaced_guard(self):
        op, unused = self.admit()
        _corrupt_instance(
            self.context, uuids.instance, {'task_state': 'migrating'}
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.finish,
            self.context,
            op['id'],
            op['revision'],
            'failed',
        )
        self.assertEqual(
            'migrating',
            db.instance_get_by_uuid(self.context, uuids.instance).task_state,
        )

    def test_unique_controller_indices_aliases_pci_and_scsi_addresses(self):
        op = self.claim()
        topology = self.repo.get_topology(self.context, uuids.instance)
        controller = dict(
            id=uuids.controller,
            index=0,
            alias='scsi0',
            pci_address=dict(domain=0, bus=0, slot=5, function=0),
            model='virtio-scsi',
            managed=True,
        )
        topology['controllers'] = [controller]
        topology['allocations'] = {
            uuids.volume: dict(
                bdm_uuid=uuids.bdm,
                volume_id=uuids.volume,
                alias='lun0',
                controller=0,
                bus=0,
                target=0,
                unit=1,
            )
        }
        for duplicate in (
            dict(
                controller,
                id=uuids.controller2,
                alias='scsi1',
                pci_address=dict(domain=0, bus=0, slot=6, function=0),
            ),
            dict(
                controller,
                id=uuids.controller2,
                index=1,
                pci_address=dict(domain=0, bus=0, slot=6, function=0),
            ),
            dict(controller, id=uuids.controller2, index=1, alias='scsi1'),
        ):
            bad = copy.deepcopy(topology)
            bad['controllers'].append(duplicate)
            self.assertRaises(
                exception.LunHotplugConflict,
                self.repo.update,
                self.context,
                op['id'],
                op['revision'],
                {},
                topology=bad,
                owner=self.owner,
            )
        bad = copy.deepcopy(topology)
        bad['allocations'][uuids.volume2] = dict(
            bad['allocations'][uuids.volume],
            volume_id=uuids.volume2,
            bdm_uuid=uuids.bdm2,
            alias='lun1',
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {},
            topology=bad,
            owner=self.owner,
        )
        result = self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {},
            topology=topology,
            owner=self.owner,
        )
        self.assertGreater(result['revision'], op['revision'])
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            result['revision'],
            {},
            topology=topology,
            owner=self.owner,
        )

    def test_not_found_is_distinct(self):
        self.assertRaises(
            exception.LunHotplugNotFound,
            self.repo.get_operation,
            self.context,
            uuids.missing,
        )

    def test_topology_supplemental_fields_survive_update(self):
        op = self.claim()
        topology = self.repo.get_topology(self.context, uuids.instance)
        topology['machine'] = {'type': 'pc-q35-8.2'}
        topology['preserved_devices'] = [{'alias': 'disk-root', 'unit': 0}]
        self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {},
            topology=topology,
            owner=self.owner,
        )
        reread = self.repo.get_topology(
            context.get_admin_context(), uuids.instance
        )
        self.assertEqual({'type': 'pc-q35-8.2'}, reread['machine'])
        self.assertEqual(
            [{'alias': 'disk-root', 'unit': 0}], reread['preserved_devices']
        )

    def test_unclaimed_update_cannot_record_external_progress(self):
        op, unused = self.admit()
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {'observations': {}},
        )

    def test_unknown_phase_blocks_other_dispatch_and_stale_confirmation(self):
        op = self.phase()
        op = self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {
                'phases': {
                    'attach_live': 'NOT_SENT',
                    'attach_config': 'NOT_SENT',
                }
            },
            owner=self.owner,
        )
        op = self.repo.dispatch(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        previous = op['revision']
        op = self.repo.unknown(
            self.context, op['id'], previous, 'attach_live', self.owner
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.dispatch,
            self.context,
            op['id'],
            op['revision'],
            'attach_config',
            self.owner,
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.confirm,
            self.context,
            op['id'],
            previous,
            'attach_live',
            self.owner,
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.confirm,
            self.context,
            op['id'],
            op['revision'],
            'attach_live',
            dict(self.owner, generation=2),
        )

    def test_partial_confirmed_effect_cannot_finish_failed_without_proof(self):
        op = self.phase()
        op = self.repo.dispatch(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        op = self.repo.confirm(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.finish,
            self.context,
            op['id'],
            op['revision'],
            'failed',
            owner=self.owner,
        )
        op = self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {
                'observations': {
                    'invariant_verified': True,
                    'terminal_state': 'detached',
                }
            },
            owner=self.owner,
        )
        finished = self.repo.finish(
            self.context, op['id'], op['revision'], 'failed', owner=self.owner
        )
        self.assertEqual('failed', finished['status'])

    def test_dispatch_invalidates_old_terminal_invariant_observation(self):
        op = self.phase()
        op = self.repo.update(
            self.context,
            op['id'],
            op['revision'],
            {'observations': {'invariant_verified': True}},
            owner=self.owner,
        )
        op = self.repo.dispatch(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        op = self.repo.confirm(
            self.context, op['id'], op['revision'], 'attach_live', self.owner
        )
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.finish,
            self.context,
            op['id'],
            op['revision'],
            'succeeded',
            owner=self.owner,
        )

    def test_duplicate_stable_controller_id_is_rejected(self):
        op = self.claim()
        topology = self.repo.get_topology(self.context, uuids.instance)
        first = dict(
            id=uuids.controller,
            index=0,
            alias='scsi0',
            pci_address=dict(domain=0, bus=0, slot=5, function=0),
            model='virtio-scsi',
            managed=True,
        )
        second = dict(
            first,
            index=1,
            alias='scsi1',
            pci_address=dict(domain=0, bus=0, slot=6, function=0),
        )
        topology['controllers'] = [first, second]
        self.assertRaises(
            exception.LunHotplugConflict,
            self.repo.update,
            self.context,
            op['id'],
            op['revision'],
            {},
            topology=topology,
            owner=self.owner,
        )

    def _assert_dispatch_refreshes_instance_guard(self, changes):
        op = self.phase()
        with db.get_context_manager(self.context).writer.using(self.context):
            cached = self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance).one()
            self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance).update(changes, synchronize_session=False)
            self.assertEqual('compute1', cached.host)
            self.assertEqual('volume_hotplug', cached.task_state)
            self.assertRaises(
                exception.LunHotplugConflict, self.repo.dispatch,
                self.context, op['id'], op['revision'], 'attach_live',
                self.owner)
        reread = self.repo.get_operation(self.context, op['id'])
        self.assertEqual('NOT_SENT', reread['phases']['attach_live'])
        self.assertEqual(op['revision'], reread['revision'])

    def test_dispatch_refreshes_retained_instance_host_under_lock(self):
        self._assert_dispatch_refreshes_instance_guard({'host': 'compute2'})

    def test_dispatch_refreshes_retained_instance_task_state_under_lock(self):
        self._assert_dispatch_refreshes_instance_guard(
            {'task_state': 'migrating'})

    def test_dispatch_refreshes_retained_topology_guard_under_lock(self):
        op = self.phase()
        with db.get_context_manager(self.context).writer.using(self.context):
            query = self.context.session.query(
                models.InstanceLunTopology).filter_by(
                    instance_uuid=uuids.instance)
            cached = query.one()
            query.update({'active_operation_id': uuids.other_operation},
                         synchronize_session=False)
            self.assertEqual(op['id'], cached.active_operation_id)
            self.assertRaises(
                exception.LunHotplugConflict, self.repo.dispatch,
                self.context, op['id'], op['revision'], 'attach_live',
                self.owner)
        reread = self.repo.get_operation(self.context, op['id'])
        self.assertEqual('NOT_SENT', reread['phases']['attach_live'])
        self.assertEqual(op['revision'], reread['revision'])

    def test_nested_admission_and_claim_refresh_retained_instance(self):
        with db.get_context_manager(self.context).writer.using(self.context):
            cached = self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance).one()
            op, replay = self.admit()
            self.assertFalse(replay)
            self.assertIsNone(cached.task_state)
            claimed = self.repo.claim(
                self.context, op['id'], op['revision'],
                'compute1', 'executor1')
            self.assertEqual('running', claimed['status'])
            self.assertEqual('executor1', claimed['executor_id'])
            self.assertEqual('volume_hotplug', cached.task_state)
        reread = self.repo.get_operation(self.context, op['id'])
        self.assertEqual(claimed, reread)


class ConcurrentLunHotplugTest(test.NoDBTestCase):
    USES_DB_SELF = True

    def setUp(self):
        super().setUp()
        self.useFixture(nova_fixtures.Database())
        self.repo = importlib.import_module('nova.db.main.lun_hotplug')

    def test_concurrent_cell_writers_cannot_both_win_same_revision(self):
        directory = self.useFixture(fixtures.TempDir()).path
        connection = 'sqlite:///' + directory + '/cell.sqlite'
        self.useFixture(nova_fixtures.Database(connection=connection))
        manager = db.create_context_manager(connection=connection)
        ctxt = context.get_admin_context()
        ctxt.db_connection = manager
        db.service_create(ctxt, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        self.addCleanup(manager.writer.get_engine().dispose)
        db.instance_create(
            ctxt,
            dict(
                uuid=uuids.instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )
        op, unused = self.repo.admit(
            ctxt,
            uuids.instance,
            'project',
            uuids.volume,
            'attach',
            {},
            uuids.key,
            'compute1',
            'volume_hotplug',
        )
        op = self.repo.claim(
            ctxt, op['id'], op['revision'], 'compute1', 'executor1'
        )
        owner = dict(host='compute1', executor_id='executor1', generation=1)
        start = threading.Barrier(2)

        def writer(value):
            worker = context.get_admin_context()
            worker.db_connection = manager
            start.wait(timeout=10)
            try:
                return self.repo.update(
                    worker,
                    op['id'],
                    op['revision'],
                    {'observations': {'worker': value}},
                    owner=owner,
                )
            except exception.LunHotplugConflict:
                return 'conflict'

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(writer, (1, 2)))
        self.assertEqual(1, results.count('conflict'))
        self.assertEqual(
            1, sum(isinstance(result, dict) for result in results)
        )
        reread = self.repo.get_operation(ctxt, op['id'])
        self.assertEqual(op['revision'] + 1, reread['revision'])

    def test_concurrent_identical_admissions_return_one_original_intent(self):
        directory = self.useFixture(fixtures.TempDir()).path
        connection = 'sqlite:///' + directory + '/admit.sqlite'
        self.useFixture(nova_fixtures.Database(connection=connection))
        manager = db.create_context_manager(connection=connection)
        self.addCleanup(manager.writer.get_engine().dispose)
        ctxt = context.get_admin_context()
        ctxt.db_connection = manager
        db.service_create(ctxt, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(
            ctxt,
            dict(
                uuid=uuids.instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )
        start = threading.Barrier(2)

        def writer(unused):
            worker = context.get_admin_context()
            worker.db_connection = manager
            start.wait(timeout=10)
            return self.repo.admit(
                worker,
                uuids.instance,
                'project',
                uuids.volume,
                'attach',
                {},
                uuids.key,
                'compute1',
                'volume_hotplug',
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(writer, (1, 2)))
        self.assertEqual(results[0][0], results[1][0])
        self.assertEqual(
            [False, True], sorted(result[1] for result in results)
        )
