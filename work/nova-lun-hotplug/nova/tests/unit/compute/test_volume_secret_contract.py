# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Exact pending secret producers, independent of advisory row status."""
from oslo_utils.fixture import uuidsentinel as uuids

from nova import test


class VolumeSecretContractTest(test.NoDBTestCase):
    def record(self, kind, phase, state='UNKNOWN'):
        return dict(id=uuids.operation, kind=kind,
            flow_version=2 if kind in ('volume_attach', 'lifecycle_start') else 1,
            status='needs_reconciliation', closed_at=None,
            request=dict(volume_id=uuids.volume, new_volume_id=uuids.new_volume),
            phases={phase: dict(state=state, intent=dict(arguments=dict(
                volume_id=uuids.volume, bdm_uuid=uuids.bdm)))},
            phase_results={}, action_receipts={})

    def test_actual_generic_attach_and_legacy_unknown_remain_pending(self):
        from nova.compute import volume_secret_contract as secrets
        for kind, phase in (('volume_attach', 'compute_volume_attach'),
                            ('volume_attach_legacy', 'compute_volume_attach_legacy')):
            record = self.record(kind, phase)
            record.update(status='cancelled', closed_at='advisory closed')
            self.assertEqual({uuids.volume}, secrets.pending(record))

    def test_generic_swap_reserves_both_exact_request_volumes(self):
        from nova.compute import volume_secret_contract as secrets
        record = self.record('volume_swap', 'compute_volume_swap')
        record['phases']['compute_volume_swap']['intent']['arguments'] = dict(
            prepared=dict(old_volume_id=uuids.volume, new_volume_id=uuids.new_volume))
        self.assertEqual({uuids.volume, uuids.new_volume}, secrets.pending(record))

    def test_unrelated_kind_or_unreached_generic_phase_is_not_producer(self):
        from nova.compute import volume_secret_contract as secrets
        record = self.record('volume_attach', 'attachment_create')
        self.assertEqual(set(), secrets.pending(record))
        record = self.record('volume_snapshot_create', 'compute_volume_attach')
        self.assertEqual(set(), secrets.pending(record))

    def test_ordinary_published_new_secret_waits_for_confirmed_value(self):
        from nova.compute import volume_secret_contract as secrets
        record = self.record('lifecycle_start', 'ordinary_secret_define:' + uuids.bdm)
        record['action_receipts'] = dict(start=dict(volumes=[dict(
            bdm_uuid=uuids.bdm, binding=dict(volume_id=uuids.volume),
            crypto=dict(mode='native_new', volume_id=uuids.volume,
                        secret_uuid=uuids.secret))]))
        self.assertEqual({uuids.volume}, secrets.pending(record))
        record['phases'] = {}
        self.assertEqual({uuids.volume}, secrets.pending(record))

    def test_historical_flow1_native_unknown_is_exclusion_not_new_authority(self):
        from nova.compute import volume_secret_contract as secrets
        record = self.record('volume_attach', 'compute_volume_attach')
        record['flow_version'] = 1
        self.assertEqual({uuids.volume}, secrets.pending(record))
        record['phases']['compute_volume_attach']['state'] = 'NOT_SENT'
        self.assertEqual(set(), secrets.pending(record))

    def initialized_record(self, define=True):
        from nova.compute import device_mutation_contract as common
        record = self.record('lifecycle_start', 'unused')
        crypto = dict(mode='native_new', volume_id=uuids.volume,
            secret_uuid=uuids.secret, usage_id=uuids.volume,
            secret_xml='<secret-public-identity/>')
        record['action_receipts'] = dict(start=dict(volumes=[dict(
            bdm_uuid=uuids.bdm, binding=dict(volume_id=uuids.volume), crypto=crypto)]))
        record['phases'] = {}
        for index, action, output in (
                (1, 'define', dict(secret_uuid=uuids.secret, usage_id=uuids.volume,
                    xml=crypto['secret_xml'], outcome='defined')),
                (2, 'value', dict(secret_uuid=uuids.secret,
                                  outcome='native_initialized'))):
            if action == 'define' and not define:
                continue
            phase = 'ordinary_secret_' + action + ':' + uuids.bdm
            intent = dict(action='local_start', phase=phase, arguments=crypto)
            digest = common.digest(intent)
            grant = dict(token_id=record['id'], phase=phase, seal_hash=digest,
                         revision=index, owner_generation=1, id=uuids.grant)
            record['phases'][phase] = dict(state='CONFIRMED', intent=intent,
                                           hash=digest, grant=grant)
            record['phase_results'][phase] = dict(seal_hash=digest,
                output=output, output_hash=common.digest(output), grant=grant,
                owner_generation=1, dispatch_revision=index)
        return record

    def test_value_confirmation_without_own_matching_define_is_not_ready(self):
        from nova import exception
        from nova.compute import volume_secret_contract as secrets
        self.assertRaises(exception.DeviceMutationConflict, secrets.pending,
                          self.initialized_record(define=False))

    def test_matching_define_and_value_release_only_completed_producer(self):
        from nova.compute import volume_secret_contract as secrets
        self.assertEqual(set(), secrets.pending(self.initialized_record()))

    def test_rehashed_foreign_define_does_not_initialize_this_secret(self):
        from nova import exception
        from nova.compute import device_mutation_contract as common
        from nova.compute import volume_secret_contract as secrets
        record = self.initialized_record()
        phase = 'ordinary_secret_define:' + uuids.bdm
        result = record['phase_results'][phase]
        result['output']['usage_id'] = uuids.other_volume
        result['output_hash'] = common.digest(result['output'])
        self.assertRaises(exception.DeviceMutationConflict, secrets.pending, record)

    def cancelled_record(self):
        record = self.initialized_record()
        record.update(status='cancelled', closed_at='2026-11-16T00:00:00')
        record['phases'] = {}
        record['phase_results'] = dict(completion=dict(outcome='cancelled',
                                                       action_key=uuids.cancel))
        record['action_receipts'][uuids.cancel] = dict(hash='action hash',
            result=dict(id=record['id'], status='cancelled',
                closed_at=record['closed_at'], phases={},
                phase_results=record['phase_results']))
        return record

    def test_proved_no_effect_cancel_releases_unstarted_reservation(self):
        from nova.compute import volume_secret_contract as secrets
        self.assertEqual(set(), secrets.pending(self.cancelled_record()))

    def test_cancelled_status_never_erases_unknown_native_effect(self):
        from nova.compute import volume_secret_contract as secrets
        record = self.cancelled_record()
        phase = 'ordinary_secret_define:' + uuids.bdm
        record['phases'][phase] = dict(state='UNKNOWN',
            intent=dict(arguments=record['action_receipts']['start']['volumes'][0]['crypto']))
        self.assertEqual({uuids.volume}, secrets.pending(record))

    def test_cancelled_status_without_no_effect_receipt_is_not_release(self):
        from nova import exception
        from nova.compute import volume_secret_contract as secrets
        record = self.cancelled_record()
        del record['action_receipts'][uuids.cancel]
        self.assertRaises(exception.DeviceMutationConflict, secrets.pending, record)
