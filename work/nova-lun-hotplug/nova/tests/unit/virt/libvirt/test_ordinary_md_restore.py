# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Immutable MD restoration children; no database or native operation."""
import copy

from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import device_mutation_contract as common
from nova import exception
from nova import test
from nova.tests.unit.privsep.test_ordinary_md_profile import candidate_fixture
from nova.tests.unit.virt.libvirt.test_ordinary_md import ArrayTest
from nova.tests.unit.virt.libvirt.test_ordinary_md import ContractTest
from nova.tests.unit.virt.libvirt.test_ordinary_md import RestorePrefixTest


class RestoreContractTest(test.NoDBTestCase):
    fixture = ArrayTest.fixture
    observe = ArrayTest.observe
    proof = ContractTest.proof
    classified_proof = ContractTest.classified_proof
    prefix = RestorePrefixTest.prefix

    def setUp(self):
        super().setUp()
        self.setup_restore()

    def setup_restore(self):
        self.ci, self.classified = self.classified_proof()
        self.name = 'md_owned'
        self.empty = dict(version=1, name=self.name, block=dict(major=9, minor=7),
            sysfs_inode=dict(dev=7, ino=100), metadata_version='none', state='clear',
            component_kib=0, members=[])
        binding = dict(uuid=uuids.bdm, volume_id=uuids.volume, connection_info=self.ci,
                       device_type='disk')
        self.record = dict(id=uuids.operation, kind='lifecycle_reboot_hard',
            admitted_host='compute1', instance_uuid=uuids.instance, revision=50,
            owner_generation=1, phases={}, phase_results={},
            action_receipts=dict(local_power=dict(bindings=[binding])))
        targets = [{key: item[key] for key in ('nqn', 'host_nqn', 'namespace', 'portals')}
                   for item in self.classified['namespaces']]
        self.request = dict(version=1, operation_id=uuids.operation, host='compute1',
            bdm_uuid=uuids.bdm, binding=binding, name=self.name, targets=targets,
            classified=self.classified, profile=candidate_fixture(), readonly=False)

    def confirm(self, phase, intent, output):
        envelope = dict(arguments=copy.deepcopy(intent))
        seal = common.digest(envelope)
        grant = dict(id=uuids.grant, token_id=self.record['id'], phase=phase,
            seal_hash=seal, revision=2, owner_generation=1)
        self.record['phases'][phase] = dict(state='CONFIRMED', intent=envelope,
                                           hash=seal, grant=grant)
        self.record['phase_results'][phase] = dict(output=copy.deepcopy(output),
            seal_hash=seal, output_hash=common.digest(output), grant=grant,
            dispatch_revision=2, owner_generation=1)

    def test_children_use_only_own_confirmed_prefix_and_do_not_rewrite_request(self):
        from nova.compute import ordinary_md_restore as flow
        before = copy.deepcopy(self.request)
        phases = flow.phases(self.record, self.request)
        self.assertEqual(['ordinary_md_allocate', 'ordinary_md_metadata',
                          'ordinary_md_member', 'ordinary_md_member', 'ordinary_md_start'],
                         [phase.split(':')[0] for phase, unused in phases])
        self.assertIsNone(phases[1][1]['previous'])
        output = dict(written=9, prefix=self.empty)
        flow.result(self.record, phases[0][0], phases[0][1], output)
        self.confirm(*phases[0], output)
        phases = flow.phases(self.record, self.request)
        self.assertEqual(self.empty, phases[1][1]['previous'])
        output = dict(written=4, prefix=self.prefix(0))
        flow.result(self.record, phases[1][0], phases[1][1], output)
        self.confirm(*phases[1], output)
        phases = flow.phases(self.record, self.request)
        self.assertEqual(self.prefix(0), phases[2][1]['previous'])
        self.assertEqual(before, self.request)
        self.record['phase_results'][phases[0][0]]['grant']['token_id'] = uuids.foreign
        self.assertRaises(exception.DeviceMutationConflict, flow.phases, self.record, self.request)

    def test_deferred_result_cannot_replace_a_prebound_present_namespace(self):
        from nova.compute import ordinary_md_restore as flow
        self.request['classified'] = None
        initial = copy.deepcopy(self.classified['namespaces'][0])
        initial['controllers'][0]['controller'] = 'nvme73'
        initial['controllers'][0]['namespace'] = '/sys/class/nvme-fabrics/ctl/nvme73/nvme73n2'
        self.request['initial_namespaces'] = [initial, None]
        phase, intent = flow.phases(self.record, self.request)[0]
        self.assertRaises(exception.DeviceMutationConflict,
            flow.result, self.record, phase, intent, self.classified)

    def test_deferred_classification_is_a_fixed_child_and_unready_write_refuses(self):
        from nova.compute import ordinary_md_restore as flow
        self.request['classified'] = None
        phases = flow.phases(self.record, self.request)
        self.assertTrue(phases[0][0].startswith('ordinary_md_classify:'))
        self.assertIsNone(phases[1][1]['classified'])
        self.assertRaises(exception.DeviceMutationConflict, flow.result,
            self.record, phases[1][0], phases[1][1], dict(written=9, prefix=self.empty))
        flow.result(self.record, phases[0][0], phases[0][1], self.classified)
        self.confirm(*phases[0], self.classified)
        phases = flow.phases(self.record, self.request)
        self.assertEqual(self.classified, phases[1][1]['classified'])
        self.assertIsNone(self.request['classified'])

    def test_foreign_binding_owner_host_or_private_profile_cannot_enter_plan(self):
        from nova.compute import ordinary_md_restore as flow
        for field in ('operation_id', 'host', 'bdm_uuid', 'profile'):
            value = copy.deepcopy(self.request)
            if field == 'host': value[field] = 'foreign'
            elif field == 'profile': value[field]['secret'] = 'CANARY'
            else: value[field] = uuids.foreign
            error = self.assertRaises(exception.DeviceMutationConflict, flow.validate, self.record, value)
            self.assertNotIn('CANARY', str(error))

    def test_alias_dot_components_refuse_before_any_path_projection(self):
        from nova.compute import ordinary_md
        for alias in ('.', '..'):
            ci = copy.deepcopy(self.ci); ci['data']['alias'] = alias
            self.assertRaises(exception.DeviceMutationConflict, ordinary_md.targets, ci)


class AliasFlowTest(test.NoDBTestCase):
    fixture = ArrayTest.fixture
    observe = ArrayTest.observe
    proof = ContractTest.proof
    classified_proof = ContractTest.classified_proof
    prefix = RestorePrefixTest.prefix
    confirm = RestoreContractTest.confirm
    setup_restore = RestoreContractTest.setup_restore

    def setUp(self):
        super().setUp()
        self.setup_restore()

    def plan(self, restore=False):
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        ci, evidence = self.proof()
        evidence['path'] = evidence['array']['path'] = '/dev/md_owned'
        alias = dict(version=1, name='md_owned', alias=self.ci['data']['alias'],
                     before=observation(False))
        setup = copy.deepcopy(self.request) if restore else None
        if setup is not None:
            setup['alias'] = alias
            setup['profile']['context']['namespace'] = copy.deepcopy(alias['before']['context']['namespace'])
        return dict(version=1, operation_id=self.record['id'], host='compute1',
            bdm_uuid=self.request['bdm_uuid'], binding=self.request['binding'],
            alias=alias, setup=setup, evidence=None if restore else evidence)

    def test_retained_array_has_fixed_directory_and_alias_slots_with_exact_own_results(self):
        from nova.compute import ordinary_md_restore as flow
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        plan = self.plan()
        before = copy.deepcopy(plan)
        steps = flow.steps(self.record, plan)
        self.assertEqual(['ordinary_md_directory', 'ordinary_md_alias'],
                         [phase.split(':')[0] for phase, unused in steps])
        self.assertEqual(plan['alias']['before'], steps[0][1]['ready'])
        self.assertIsNone(steps[1][1]['ready'])
        output = dict(outcome='created', observation=observation(True))
        flow.step_result(self.record, *steps[0], output)
        self.confirm(*steps[0], output)
        steps = flow.steps(self.record, plan)
        self.assertEqual(output['observation'], steps[1][1]['ready'])
        flow.step_result(self.record, *steps[1],
                        dict(outcome='created', observation=observation(True, True)))
        self.assertEqual(before, plan)
        self.record['phases'][steps[0][0]]['state'] = 'UNKNOWN'
        self.assertIsNone(flow.steps(self.record, plan)[1][1]['ready'])

    def test_restore_alias_readiness_requires_exact_own_start_and_sealed_observation(self):
        from nova.compute import ordinary_md_restore as flow
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        plan = self.plan(True)
        initial = flow.steps(self.record, plan)
        self.assertIsNone(initial[-2][1]['ready'])
        for index in range(4):
            phase, intent = flow.steps(self.record, plan)[index]
            prefix = self.empty if index == 0 else self.prefix(index - 1)
            written = (9, 4, 5, 5)[index]
            output = dict(written=written, prefix=prefix)
            flow.step_result(self.record, phase, intent, output)
            self.confirm(phase, intent, output)
        phase, intent = flow.steps(self.record, plan)[4]
        array = self.proof()[1]['array']
        array.update(path='/dev/md_owned', block=self.empty['block'], sysfs_inode=self.empty['sysfs_inode'])
        output = dict(written=7, array=array, alias_observation=observation(True, True))
        flow.step_result(self.record, phase, intent, output)
        self.confirm(phase, intent, output)
        steps = flow.steps(self.record, plan)
        self.assertEqual(output['alias_observation'], steps[-2][1]['ready'])
        self.assertEqual(array, steps[-2][1]['evidence']['array'])
        self.assertEqual(len(initial), len(steps))
        self.record['phase_results'][phase]['grant']['token_id'] = uuids.foreign
        self.assertRaises(exception.DeviceMutationConflict, flow.steps, self.record, plan)

    def test_second_bdm_uses_only_preceding_own_confirmed_shared_directory(self):
        from nova.compute import ordinary_md_restore as flow
        from nova.tests.unit.virt.libvirt.test_ordinary_md_alias import observation
        first, second = self.plan(), self.plan()
        second['bdm_uuid'] = uuids.second_bdm
        second['binding'] = copy.deepcopy(second['binding'])
        second['binding']['uuid'] = second['bdm_uuid']
        self.record['action_receipts']['local_power']['bindings'].append(second['binding'])
        self.record['action_receipts']['start'] = dict(volumes=[dict(md_plan=first), dict(md_plan=second)])
        original = copy.deepcopy(second)
        phase, intent = flow.steps(self.record, first)[0]
        output = dict(outcome='created', observation=observation(True))
        self.confirm(phase, intent, output)
        steps = flow.steps(self.record, second)
        self.assertEqual(output['observation']['directory'], steps[0][1]['ready']['directory'])
        self.assertIsNone(steps[0][1]['ready']['link'])
        self.assertEqual(original, second)
        self.record['phases'][phase]['state'] = 'UNKNOWN'
        self.assertIsNone(flow.steps(self.record, second)[0][1]['ready'])

    def test_restore_profile_and_alias_must_have_one_current_boot_namespace(self):
        from nova.compute import ordinary_md_restore as flow
        for field in ('boot_id', 'namespace'):
            value = self.plan(True)
            if field == 'boot_id': value['setup']['profile']['context'][field] = uuids.foreign_boot
            else: value['setup']['profile']['context'][field]['ino'] += 1
            self.assertRaises(exception.DeviceMutationConflict, flow.plan, self.record, value)
