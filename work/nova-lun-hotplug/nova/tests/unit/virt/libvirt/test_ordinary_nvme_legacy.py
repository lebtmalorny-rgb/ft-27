# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Public legacy-call exclusion only; no native authority or private CI proof."""
import copy
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test
from nova import context, objects
from nova.compute import device_mutation_contract as common


class LegacyContractTest(test.NoDBTestCase):
    def record(self, action='connect'):
        from nova.compute import ordinary_nvme_legacy as legacy
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume, data=dict(
            target_nqn='nqn.test:volume', vol_uuid=uuids.namespace,
            device_path='/dev/nvme4n2', auth_password='PRIVATE-CI-CANARY'))
        arguments = {'connect': {}, 'disconnect': dict(force=False, destroy_secrets=True),
                     'extend': dict(requested_bytes=4096)}[action]
        request = legacy.request(action, uuids.instance, 'project', uuids.cell, ci, arguments)
        record = dict(id=uuids.operation, instance_uuid=uuids.instance, project_id='project',
            kind=legacy.KIND, flow_version=1, request=request, request_hash=common.digest(request),
            admitted_host='compute1', admission_generation=0, revision=1, owner_generation=1,
            owner_role='compute', owner_id=uuids.executor, owner_host='compute1', status='running',
            closed_at=None, phases={}, phase_results={}, action_receipts=dict(legacy_nvme=dict(
                version=1, kind='legacy_call', instance_state='absent', current_host=None,
                bdm_uuid=None, attachment_id=None, mode='call_only')))
        phase = 'legacy_nvme_' + action
        intent = legacy.intent(record)
        grant = dict(id=uuids.grant, token_id=record['id'], phase=phase,
                     seal_hash=common.digest(intent), revision=1, owner_generation=1)
        record['phases'][phase] = dict(state='DISPATCHED', intent=intent,
                                      hash=common.digest(intent), grant=grant)
        return record

    def test_call_only_has_distinct_slot_no_fake_bdm_or_private_ci_and_pending_survives_status(self):
        from nova.compute import ordinary_nvme_legacy as legacy
        from nova.compute import ordinary_md_reservations as reservations
        record = self.record()
        value, = reservations.pending(record)
        reservations.validate(value)
        self.assertEqual(3, value['version'])
        self.assertEqual('consumer', value['slot'])
        self.assertNotIn('bdm_uuid', value)
        self.assertIn(['all_host', '*'], value['keys'])
        self.assertIn(['md_parent', '/dev/md'], value['keys'])
        self.assertNotIn('PRIVATE-CI-CANARY', common.canonical(record))
        self.assertNotIn('connection_info', common.canonical(record))
        record['closed_at'], record['status'] = 'forged', 'succeeded'
        self.assertEqual([value], reservations.pending(record))
        record['phases']['legacy_nvme_connect']['state'] = 'UNKNOWN'
        self.assertEqual([value], reservations.pending(record))
        self.assertEqual(legacy.KIND, value['kind'])

    def test_only_exact_own_confirmed_fixed_result_releases(self):
        from nova.compute import ordinary_nvme_legacy as legacy
        from nova.compute import ordinary_md_reservations as reservations
        for action in ('connect', 'disconnect', 'extend'):
            record = self.record(action)
            phase = 'legacy_nvme_' + action
            state = record['phases'][phase]
            state['state'] = 'CONFIRMED'
            output = dict(version=1, completed=True, action=action)
            record['phase_results'][phase] = dict(output=output, output_hash=common.digest(output),
                seal_hash=state['hash'], grant=copy.deepcopy(state['grant']),
                dispatch_revision=1, owner_generation=1)
            self.assertEqual([], reservations.pending(record))
            record['phase_results'][phase]['grant']['id'] = uuids.foreign
            self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)

    def test_nonlive_generation_and_moved_source_correlation_never_upgrade(self):
        from nova.compute import ordinary_md_reservations as reservations
        record = self.record()
        record['admission_generation'] = 7
        self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)
        record['admission_generation'] = 0
        correlation = record['action_receipts']['legacy_nvme']
        correlation.update(instance_state='current', current_host='destination',
                           mode='current_public_match', bdm_uuid=uuids.bdm)
        self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)

    def test_terminal_boolean_integers_and_noncompute_owner_never_release(self):
        from nova.compute import ordinary_md_reservations as reservations
        for field, value in (('version', True), ('completed', 1)):
            record = self.record()
            state = record['phases']['legacy_nvme_connect']; state['state'] = 'CONFIRMED'
            output = dict(version=1, completed=True, action='connect'); output[field] = value
            record['phase_results']['legacy_nvme_connect'] = dict(output=output, output_hash=common.digest(output),
                seal_hash=state['hash'], grant=copy.deepcopy(state['grant']), dispatch_revision=1, owner_generation=1)
            self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)
        record = self.record(); record['owner_role'] = 'api'
        self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)


class LegacyQuarantineTest(test.NoDBTestCase):
    record = LegacyContractTest.record

    def test_fixed_consumer_quarantine_requires_exact_confirmed_original_owner_ack(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime
        from nova.compute import ordinary_nvme_legacy as legacy
        record = self.record()
        grant = record['phases']['legacy_nvme_connect']['grant']
        scope = lun_startup.Invocation(SimpleNamespace(record=record), grant, legacy.intent(record))
        state = runtime.State()
        state.register('compute1', record, scope)
        values = legacy.pending(record)
        output = scope.run(lambda: dict(version=1, completed=True, action='connect'))
        phase = record['phases']['legacy_nvme_connect']; phase['state'] = 'CONFIRMED'
        record['phase_results']['legacy_nvme_connect'] = dict(output=output, output_hash=common.digest(output),
            seal_hash=phase['hash'], grant=copy.deepcopy(grant), dispatch_revision=1, owner_generation=1)
        self.assertRaises(exception.DeviceMutationConflict, state.require_available, 'compute1', values)
        original = scope._owner_thread; scope._owner_thread = -1
        self.assertRaises(exception.DeviceMutationConflict, state.acknowledge, 'compute1', record, scope, output)
        scope._owner_thread = original
        state.acknowledge('compute1', record, scope, output)
        state.require_available('compute1', values)


class LegacySecretProjectionTest(test.NoDBTestCase):
    record = LegacyContractTest.record

    def test_known_connect_disconnect_extend_share_pending_secret_exclusion(self):
        from nova.compute import volume_secret_contract as secrets
        for action in ('connect', 'disconnect', 'extend'):
            record = self.record(action)
            expected = ({uuids.volume}, False)
            self.assertEqual(expected, secrets.exclusion(record))
            record['status'], record['closed_at'] = 'succeeded', 'forged'
            record['phases']['legacy_nvme_' + action]['state'] = 'UNKNOWN'
            self.assertEqual(expected, secrets.exclusion(record))

    def test_unknown_volume_hostwide_and_only_exact_confirmation_releases(self):
        from nova.compute import ordinary_nvme_legacy as legacy
        from nova.compute import volume_secret_contract as secrets
        record = self.record()
        request = record['request']; request['consumer']['volume_id'] = None
        request['footprint']['keys'] = [['all_host', '*'], ['md_parent', '/dev/md']]
        record['request_hash'] = common.digest(request)
        phase = record['phases']['legacy_nvme_connect']
        phase['intent'] = legacy.intent(record)
        phase['hash'] = common.digest(phase['intent'])
        phase['grant']['seal_hash'] = phase['hash']
        self.assertEqual((set(), True), secrets.exclusion(record))
        phase['state'] = 'CONFIRMED'
        output = dict(version=1, completed=True, action='connect')
        record['phase_results']['legacy_nvme_connect'] = dict(output=output, output_hash=common.digest(output),
            seal_hash=phase['hash'], grant=copy.deepcopy(phase['grant']), dispatch_revision=1, owner_generation=1)
        self.assertEqual((set(), False), secrets.exclusion(record))
        record['phase_results']['legacy_nvme_connect']['grant']['id'] = uuids.foreign
        self.assertRaises(exception.DeviceMutationConflict, secrets.exclusion, record)


class LegacyRefusalTest(test.NoDBTestCase):
    def test_failed_boundary_reader_scopes_instance_and_unreadable_only(self):
        import fixtures
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime, ordinary_md_reservations
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        projection = ordinary_md_reservations.pending(LegacyContractTest.record(self))
        response = dict(version=1, host='compute1', cell_uuid=uuids.cell, reservations=projection)
        compute = SimpleNamespace(host='compute1')
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        with mock.patch.object(objects.InstanceDeviceMutation, 'startup_admit',
                side_effect=exception.DeviceMutationConflict()), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_md_reservations', return_value=response) as read:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, lun_startup.boundary,
                compute, context.get_admin_context(), instance, 'delete')
            instance.uuid = uuids.other_instance
            self.assertIs(True, lun_startup.boundary(compute, context.get_admin_context(), instance, 'delete'))
            response['reservations'] = []
            self.assertIs(True, lun_startup.boundary(compute, context.get_admin_context(), instance, 'delete'))
            read.side_effect = RuntimeError('PRIVATE-AUTHORITY-CANARY')
            error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, lun_startup.boundary,
                compute, context.get_admin_context(), instance, 'delete')
            self.assertNotIn('PRIVATE-AUTHORITY-CANARY', str(error))
        with mock.patch.object(objects.InstanceDeviceMutation, 'startup_admit', return_value=None), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_md_reservations') as read:
            self.assertFalse(lun_startup.boundary(compute, context.get_admin_context(), instance, 'delete'))
            read.assert_not_called()

    def test_untracked_on_checks_pending_before_generic_flag_refusal(self):
        from nova.compute import storage_mutation
        self.flags(device_mutation_enabled=True, group='compute')
        with mock.patch.object(objects.InstanceDeviceMutation, 'require_legacy_unprotected',
                side_effect=exception.OrdinaryNVMeConsumerIncomplete()) as read, \
                mock.patch.object(objects.InstanceLunTopology, 'get_by_instance_uuid') as topology:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, storage_mutation.reject_untracked,
                              context.get_admin_context(), uuids.instance)
        read.assert_called_once(); topology.assert_not_called()

    def test_untracked_lost_or_malformed_authority_never_looks_like_clear(self):
        from nova.compute import storage_mutation
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            for value in (None, False, 1, {}, 'true', RuntimeError('PRIVATE-RPC-CANARY')):
                with mock.patch.object(objects.InstanceDeviceMutation, 'require_legacy_unprotected',
                        side_effect=value if isinstance(value, Exception) else None,
                        return_value=value), \
                        mock.patch.object(objects.InstanceLunTopology, 'get_by_instance_uuid') as topology:
                    error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                        storage_mutation.reject_untracked, context.get_admin_context(), uuids.instance)
                    self.assertNotIn('PRIVATE-RPC-CANARY', str(error))
                topology.assert_not_called()

    def test_readable_unrelated_or_clear_retains_old_flag_topology_behavior(self):
        from nova.compute import storage_mutation
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            with mock.patch.object(objects.InstanceDeviceMutation, 'require_legacy_unprotected',
                    side_effect=exception.DeviceMutationConflict()):
                error = self.assertRaises(exception.DeviceMutationConflict, storage_mutation.reject_untracked,
                    context.get_admin_context(), uuids.instance)
                self.assertIs(type(error), exception.DeviceMutationConflict)
            with mock.patch.object(objects.InstanceDeviceMutation, 'require_legacy_unprotected', return_value=True), \
                    mock.patch.object(objects.InstanceLunTopology, 'get_by_instance_uuid',
                        side_effect=exception.LunHotplugNotFound(resource_id=uuids.instance)) as topology:
                if enabled:
                    error = self.assertRaises(exception.DeviceMutationConflict, storage_mutation.reject_untracked,
                        context.get_admin_context(), uuids.instance)
                    self.assertIs(type(error), exception.DeviceMutationConflict)
                    topology.assert_not_called()
                else:
                    storage_mutation.reject_untracked(context.get_admin_context(), uuids.instance)
                    topology.assert_called_once()
