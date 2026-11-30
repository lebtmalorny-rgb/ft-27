# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Pure protected NVMe consumer matching, never connector discovery."""
import copy

from oslo_utils.fixture import uuidsentinel as uuids

from nova import test


class ConsumerKeysTest(test.NoDBTestCase):
    def binding(self, data):
        return dict(uuid=uuids.bdm, volume_id=uuids.volume,
            connection_info=dict(driver_volume_type='nvmeof', serial=uuids.volume, data=data))

    def test_modern_legacy_and_replicated_keep_volume_and_namespace_distinct(self):
        from nova.compute import ordinary_nvme_consumer as consumer
        nqn = 'nqn.2014-08.org.nvmexpress:example'
        modern = self.binding(dict(target_nqn=nqn, vol_uuid=uuids.namespace,
                                    device_path='/dev/md/array'))
        keys = consumer.keys(modern)
        self.assertIn(('volume', uuids.volume), keys)
        self.assertNotIn(('volume', uuids.namespace), keys)
        self.assertIn(('nqn', nqn), keys)
        self.assertIn(('alias', '/dev/md/array'), keys)
        legacy = self.binding(dict(nqn=nqn, volume_nguid='a' * 32, ns_id=7))
        legacy_keys = consumer.keys(legacy)
        self.assertTrue(any(kind == 'namespace' and 'nguid' in value for kind, value in legacy_keys))
        self.assertFalse(any(kind == 'namespace' and 'nsid' in value for kind, value in legacy_keys))
        replicated = self.binding(dict(vol_uuid=uuids.volume, alias='array', replica_count=1,
            volume_replicas=[dict(target_nqn=nqn, vol_uuid=uuids.namespace)]))
        self.assertEqual(keys, consumer.keys(replicated))

    def test_unknown_selector_is_conservative_and_md_paths_apply_without_replica_list(self):
        from nova.compute import ordinary_nvme_consumer as consumer
        nqn = 'nqn.2014-08.org.nvmexpress:example'
        value = self.binding(dict(nqn=nqn, device_path='/dev/md7'))
        keys = consumer.keys(value)
        self.assertIn(('nqn', nqn), keys)
        self.assertIn(('name', 'md7'), keys)
        self.assertFalse(any(kind == 'namespace' for kind, unused in keys))
        self.assertIn(('all_host', '*'), consumer.keys(self.binding({})))
        self.assertIn(('all_host', '*'), consumer.keys(self.binding(dict(target_nqn=5))))
        self.assertIn(('all_host', '*'), consumer.keys(self.binding(dict(nqn=nqn, device_path='/dev/md/../foreign'))))
        override = consumer.keys(value, dict(path='/dev/md/other'))
        self.assertIn(('alias', '/dev/md/other'), override)
        self.assertIn(('name', 'md7'), override)

    def test_unresolved_supplied_path_never_exempts_an_unknown_md_target(self):
        from nova.compute import ordinary_nvme_consumer as consumer
        for path in ('/dev/disk/by-id/foreign', '/tmp/foreign', '', '/dev/nvme0n1p1'):
            value = self.binding(dict(target_nqn='nqn.example', device_path=path))
            self.assertIn(('all_host', '*'), consumer.keys(value))
        value = self.binding(dict(target_nqn='nqn.example', device_path='/dev/nvme4n2'))
        self.assertNotIn(('all_host', '*'), consumer.keys(value))

    def test_controller_rescan_overlaps_other_namespace_same_nqn_without_discovery(self):
        from nova.compute import ordinary_nvme_consumer as consumer
        from nova.compute import ordinary_md_reservations as reservations
        from os_brick.initiator.connectors import nvmeof
        self.stub_out('os_brick.initiator.connectors.nvmeof.NVMeOFConnProps',
                      lambda *a, **kw: self.fail('pure guard cannot discover controllers'))
        nqn = 'nqn.2014-08.org.nvmexpress:example'
        one = consumer.keys(self.binding(dict(target_nqn=nqn, vol_uuid=uuids.namespace)))
        two = consumer.keys(self.binding(dict(target_nqn=nqn, vol_uuid=uuids.second_namespace)))
        two.remove(('volume', uuids.volume)); two.add(('volume', uuids.second_volume))
        self.assertTrue(reservations.key_overlap(one, two))
        self.assertTrue(reservations.key_overlap({('all_host', '*')}, two))
        foreign = {('nqn', nqn + ':other'), ('volume', uuids.foreign_volume)}
        self.assertFalse(reservations.key_overlap(one, foreign))


class ResumeProjectionTest(test.NoDBTestCase):
    binding = ConsumerKeysTest.binding

    def record(self):
        return dict(id=uuids.operation, instance_uuid=uuids.instance,
            admitted_host='compute1', owner_generation=1, revision=5,
            kind='startup_resume', flow_version=1, status='running', closed_at=None,
            request=dict(action='resume', topology=None, binding=dict(host='compute1', node='node1'),
                bindings=[self.binding(dict(nqn='nqn.example', ns_id=1))]),
            action_receipts={}, phases={}, phase_results={})

    def dispatched(self, record, state='DISPATCHED'):
        from nova.compute import device_mutation_contract as common
        envelope = dict(action='resume', phase='resume', arguments={}, binding=record['request']['binding'])
        grant = dict(id=uuids.grant, token_id=record['id'], phase='resume',
            seal_hash=common.digest(envelope), revision=4, owner_generation=1)
        record['phases']['resume'] = dict(state=state, intent=envelope, hash=grant['seal_hash'], grant=grant)
        return grant

    def test_old_unresolved_resume_excludes_without_upgrading_not_sent(self):
        from nova.compute import ordinary_md_reservations as reservations
        record = self.record()
        self.assertEqual([], reservations.pending(record))
        grant = self.dispatched(record)
        value = reservations.pending(record)[0]
        self.assertEqual((2, 'legacy_resume'), (value['version'], value['kind']))
        self.assertNotIn('parent', value)
        self.assertNotIn('context', value)
        self.assertEqual([grant], value['grants'])
        self.assertIn(['md_parent', '/dev/md'], value['keys'])
        record['phases']['resume']['state'] = 'UNKNOWN'
        record.update(status='succeeded', closed_at='old')
        self.assertEqual([value], reservations.pending(record))
        reservations.validate(value)
        peer = dict(version=1, keys=[['name', 'md_unrelated']], parent_pending=False,
                    parent=dict(ino=123), context={})
        self.assertTrue(reservations.overlap(value, peer))
        self.assertTrue(reservations.overlap(peer, value))

    def test_prepared_resume_releases_only_exact_confirmed_boundary(self):
        from nova.compute import device_mutation_contract as common
        from nova.compute import ordinary_md_reservations as reservations
        from nova import exception
        record = self.record()
        record['action_receipts'].update(md_consumers=dict(version=1, bindings=copy.deepcopy(record['request']['bindings'])), md_cell=uuids.cell)
        self.assertEqual([], reservations.pending(record)[0]['grants'])
        grant = self.dispatched(record, 'CONFIRMED')
        output = dict(completed=True)
        record['phase_results']['resume'] = dict(output=output, output_hash=common.digest(output),
            seal_hash=grant['seal_hash'], grant=grant, dispatch_revision=4, owner_generation=1)
        self.assertEqual([], reservations.pending(record))
        record['phase_results']['resume']['grant'] = dict(grant, token_id=uuids.foreign)
        self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)

    def test_nullable_ci_is_unknown_pending_but_completed_history_does_not_break_reader(self):
        from nova.compute import device_mutation_contract as common
        from nova.compute import ordinary_md_reservations as reservations
        record = self.record()
        record['request']['bindings'][0]['connection_info'] = None
        self.assertEqual([], reservations.pending(record))
        grant = self.dispatched(record, 'UNKNOWN')
        value = reservations.pending(record)[0]
        self.assertIn(['all_host', '*'], value['keys'])
        reservations.validate(value)
        record['phases']['resume']['state'] = 'CONFIRMED'
        output = dict(completed=True)
        record['phase_results']['resume'] = dict(output=output, output_hash=common.digest(output),
            seal_hash=grant['seal_hash'], grant=grant, dispatch_revision=4, owner_generation=1)
        self.assertEqual([], reservations.pending(record))
        record['request']['bindings'][0]['connection_info'] = dict(driver_volume_type='rbd', data={})
        record['phases']['resume']['state'] = 'UNKNOWN'
        self.assertEqual([], reservations.pending(record))

    def test_prepared_selected_set_and_cell_cannot_be_forged(self):
        from nova.compute import ordinary_md_reservations as reservations
        from nova import exception
        record = self.record()
        record['request']['source_cell_uuid'] = uuids.cell
        record['action_receipts'].update(md_consumers=dict(version=1, bindings=[]), md_cell=uuids.cell)
        self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)
        record['action_receipts']['md_consumers']['bindings'] = copy.deepcopy(record['request']['bindings'])
        record['action_receipts']['md_cell'] = uuids.foreign
        self.assertRaises(exception.DeviceMutationConflict, reservations.pending, record)


class ResumeQuarantineTest(test.NoDBTestCase):
    binding = ConsumerKeysTest.binding
    record = ResumeProjectionTest.record
    dispatched = ResumeProjectionTest.dispatched

    def test_two_bdm_legacy_boundary_lost_confirm_keeps_all_resources_until_owner_ack(self):
        from types import SimpleNamespace
        from nova.compute import device_mutation_contract as common
        from nova.compute import lun_startup
        from nova.compute import ordinary_md_reservations as reservations
        from nova.compute import ordinary_md_runtime as runtime
        from nova import exception
        record = self.record()
        other = copy.deepcopy(record['request']['bindings'][0])
        other.update(uuid=uuids.second_bdm, volume_id=uuids.second_volume)
        record['request']['bindings'].append(other)
        grant = self.dispatched(record)
        scope = lun_startup.Invocation(SimpleNamespace(record=record), grant, {})
        state = runtime.State()
        state.register('compute1', record, scope)
        output = scope.run(lambda: dict(completed=True))
        record['phases']['resume']['state'] = 'CONFIRMED'
        record['phase_results']['resume'] = dict(output=output, output_hash=common.digest(output),
            seal_hash=grant['seal_hash'], grant=grant, dispatch_revision=4, owner_generation=1)
        self.assertEqual([], reservations.pending(record))
        probe = dict(version=1, keys=[['name', 'md_other']], parent_pending=False, parent={}, context={})
        self.assertRaises(exception.DeviceMutationConflict, state.require_available, 'compute1', [probe])
        state.acknowledge('compute1', record, scope, output)
        state.require_available('compute1', [probe])
