# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Protected inputs through actual cell writers; no terminal publisher fake."""
import copy

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import objects
from nova import test
from nova import context
from nova.tests.unit.compute import test_lun_startup
from nova.db.main import api as db
from nova.db.main import models
from nova.tests.unit.compute import test_lun_local_power as power
from nova.tests.unit.db.main import test_lun_hotplug as hotplug


def anchor():
    return dict(version=1, policy=None, publication=dict(
        token_id=uuids.publication, owner_generation=1,
        topology_revision=1, boot_sha256='a' * 64))


class BootCaptureTest(test_lun_startup._StartupFixture):
    admit = power.LocalPowerAdmissionTest.admit

    def setUp(self):
        super().setUp()
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()

    def test_complete_inventory_separate_from_storage(self):
        db.block_device_mapping_create(self.context, dict(
            uuid=uuids.local, instance_uuid=uuids.instance,
            source_type='image', destination_type='local',
                image_id=uuids.image,
            device_name='/dev/vda', device_type='disk', disk_bus='virtio',
            boot_index=0, no_device=False), legacy=False)
        db.block_device_mapping_create(self.context, dict(
            uuid=uuids.disabled, instance_uuid=uuids.instance,
            source_type='blank', destination_type='local', no_device=True,
            device_type='cdrom', device_name='/dev/sr0', boot_index=-1),
            legacy=False)
        db.virtual_interface_create(self.context, dict(
            uuid=uuids.port, instance_uuid=uuids.instance,
            address='52:54:00:00:00:01', network_id=12))
        record = self.admit('stop', clean_shutdown=True)
        snapshot = record['action_receipts']['local_power']
        self.assertEqual(2, snapshot['version'])
        self.assertEqual([], snapshot['bindings'])
        inventory = snapshot['boot_inputs']
        self.assertEqual(1, inventory['version'])
        self.assertEqual({uuids.local, uuids.disabled},
                         {b['uuid'] for b in inventory['bdms']})
        local = next(b for b in inventory['bdms'] if b['uuid'] == uuids.local)
        self.assertEqual(uuids.image, local['image_id'])
        self.assertEqual('virtio', local['disk_bus'])
        self.assertEqual([dict(uuid=uuids.port,
            address='52:54:00:00:00:01', network_id=12)], inventory['nics'])
        self.assertIn('kernel_id', inventory['instance'])
        self.assertIn('root_device_name', inventory['instance'])
        self.assertIsNone(inventory['anchor'])


class AnchorWriterTest(test.TestCase):
    def setUp(self):
        super().setUp()
        from nova.db.main import lun_hotplug
        self.repo = lun_hotplug
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(self.context, dict(uuid=uuids.instance,
            project_id='project', user_id='user', host='compute1',
            vm_state='active', task_state=None))
    admit = hotplug.LunHotplugTest.admit
    claim = hotplug.LunHotplugTest.claim

    def test_generic_update_cannot_forge_anchor(self):
        row = self.claim()
        topology = self.repo.get_topology(self.context, uuids.instance)
        topology['boot_policy_anchor'] = anchor()
        self.assertRaises(exception.LunHotplugConflict, self.repo.update,
            self.context, row['id'], row['revision'], {},
            topology=topology, owner=self.owner)

    def test_generic_update_preserves_and_requires_initialized_anchor(self):
        row = self.claim()
        # Future terminal publication fixture only: this does not test d/e.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=uuids.instance).update({
                    'boot_policy_anchor': jsonutils.dumps(anchor())})
        topology = self.repo.get_topology(self.context, uuids.instance)
        self.assertEqual(anchor(), topology['boot_policy_anchor'])
        omitted = copy.deepcopy(topology)
        omitted.pop('boot_policy_anchor')
        self.assertRaises(exception.LunHotplugConflict, self.repo.update,
            self.context, row['id'], row['revision'], {},
            topology=omitted, owner=self.owner)
        self.repo.update(self.context, row['id'], row['revision'], {},
                         topology=topology, owner=self.owner)
        self.assertEqual(anchor(), self.repo.get_topology(
            self.context, uuids.instance)['boot_policy_anchor'])
        obj = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance)
        self.assertEqual(anchor(), obj.boot_policy_anchor)
        self.assertRaises(exception.ObjectActionError, obj.obj_to_primitive,
                          target_version='1.1')


class AnchorCaptureTest(BootCaptureTest):
    def seed_topology(self, value):
        # Future d/e terminal state fixture. No production publisher exists.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(
                instance_uuid=uuids.instance, machine=jsonutils.dumps(dict(
                    uuid=uuids.instance, arch='x86_64', type='kvm',
                    machine='pc-q35-8.2')), boot_policy_anchor=(
                    jsonutils.dumps(value) if value is not None else None)))

    def test_missing_publication_conflicts_before_task(self):
        self.seed_topology(anchor())
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'stop', clean_shutdown=True)
        self.assertIsNone(db.instance_get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_new_policy_seals_observed_uninitialized_topology(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        from nova.compute import device_mutation_repository
        self.seed_topology(None)
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance, [])
        row = self.admit('stop', clean_shutdown=True)
        policy = row['action_receipts']['local_power']['policy']
        record = device_mutation_repository.get(self.context,
            policy['token_id'], instance_uuid=uuids.instance,
            project_id='project')
        self.assertEqual(2, record['request']['version'])
        context = record['phases']['boot_order_replace']['intent'][
            'arguments']['boot_context']
        self.assertEqual(1, context['version'])
        self.assertIsNone(context['topology']['boot_policy_anchor'])
        self.assertEqual(uuids.instance, context['topology']['instance_uuid'])
        self.assertEqual(context, policy['boot_context'])

    def test_anchor_strict_grammar(self):
        from nova.compute import boot_policy
        for value in (dict(anchor(), version=True),
                      dict(anchor(), extra=True),
                      dict(anchor(), publication=dict(anchor()['publication'],
                          owner_generation=False)),
                      dict(anchor(), policy={})):
            self.assertRaises(exception.DeviceMutationConflict,
                              boot_policy.validate_anchor, value)

    def seed_publication(self, policy_ref=None):
        from lxml import etree
        from oslo_utils import timeutils
        from nova.compute import device_mutation_contract as common
        from nova.virt.libvirt import lun_boot
        boot = lun_boot.capture(etree.fromstring(
            '<domain><os><type>hvm</type><boot dev="hd"/></os>'
            '<devices/></domain>'), [])
        value = anchor()
        value['policy'] = policy_ref
        value['publication']['boot_sha256'] = common.digest(boot)
        receipt = dict(version=1, policy=policy_ref, boot=boot,
            **{k: v for k,
                v in value['publication'].items() if k != 'token_id'})
        request = {'version': 2}
        # Future d/e terminal publication row fixture only, not evidence that
        # any actual lifecycle native effect or terminal publisher was run.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceDeviceMutation(
                id=uuids.publication, instance_uuid=uuids.instance,
                project_id='project', kind='lifecycle_start', flow_version=2,
                request=jsonutils.dumps(request), request_hash=common.digest(
                    request), admitted_host='compute1', admission_generation=1,
                revision=10, owner_generation=1, owner_role='compute',
                owner_id='future-writer', owner_host='compute1',
                status='succeeded', phases='{}', phase_results='{}',
                action_receipts=jsonutils.dumps({'boot_publication': receipt}),
                closed_at=timeutils.utcnow()))
        return value

    def test_valid_publication_is_historical_not_current_revision(self):
        value = self.seed_publication()
        self.seed_topology(value)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).update({
                'revision': 9})
        row = self.admit('stop', clean_shutdown=True)
        inputs = row['action_receipts']['local_power']['boot_inputs']
        self.assertEqual(value, inputs['anchor'])
        self.assertEqual(9, row['action_receipts']['local_power']['topology'][
            'revision'])

    def test_corrupt_publication_and_missing_policy_refuse(self):
        value = self.seed_publication()
        self.seed_topology(value)
        for column, bad in (('instance_uuid', uuids.other),
                            ('status', 'open'), ('closed_at', None),
                            ('owner_generation', 2), ('kind',
                                'lifecycle_stop'),
                            ('request_hash', 'b' * 64)):
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                row = self.context.session.query(
                    models.InstanceDeviceMutation).filter_by(
                        id=uuids.publication).one()
                old = getattr(row, column)
                setattr(row, column, bad)
            self.assertRaises(exception.DeviceMutationConflict,
                              self.admit, 'stop', clean_shutdown=True)
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                self.context.session.query(
                    models.InstanceDeviceMutation).filter_by(
                        id=uuids.publication).update({column: old})
        missing = dict(token_id=uuids.missing, generation=1,
                       request_hash='a' * 64)
        value['policy'] = missing
        with db.get_context_manager(self.context).writer.using(self.context):
            row = self.context.session.query(
                models.InstanceDeviceMutation).one()
            receipt = jsonutils.loads(row.action_receipts)
            receipt['boot_publication']['policy'] = missing
            row.action_receipts = jsonutils.dumps(receipt)
            self.context.session.query(models.InstanceLunTopology).update({
                'boot_policy_anchor': jsonutils.dumps(value)})
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'stop', clean_shutdown=True)

    def test_strict_ovo_field_refuses_malformed_anchor(self):
        value = dict(anchor(), publication={})
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceLunTopology, boot_policy_anchor=value)

    def test_contract_floors_and_old_snapshot_refusal(self):
        from nova.compute import local_power_contract
        self.assertEqual(77, local_power_contract.SERVICE_VERSION)
        self.assertEqual('6.12', local_power_contract.RPC_VERSION)
        self.assertEqual('1.14', objects.InstanceDeviceMutation.MIN_VERSION)
        self.assertEqual('1.2', objects.InstanceLunTopology.MIN_VERSION)
        row = self.admit('stop', clean_shutdown=True)
        with db.get_context_manager(self.context).writer.using(self.context):
            saved = self.context.session.query(
                models.InstanceDeviceMutation).filter_by(id=row['id']).one()
            receipts = jsonutils.loads(saved.action_receipts)
            receipts['local_power']['version'] = 1
            saved.action_receipts = jsonutils.dumps(receipts)
        self.assertRaises(exception.DeviceMutationConflict, self.handoff,
                          row, step='lifecycle_stop')

    def test_exact_policy_reference_and_archiver_retention(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        from nova.compute import boot_policy
        from nova.compute import device_mutation_repository
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance, [])
        with db.get_context_manager(self.context).reader.using(self.context):
            policy = self.context.session.query(
                models.InstanceDeviceMutation).filter_by(
                    kind='boot_order_replace').one()
            ref = dict(token_id=policy.id,
                generation=policy.admission_generation,
                       request_hash=policy.request_hash)
        value = self.seed_publication(ref)
        self.seed_topology(value)
        before = device_mutation_repository.get(self.context, ref['token_id'],
            instance_uuid=uuids.instance, project_id='project')
        boot_policy.policy_reference(ref)
        db.archive_deleted_rows(context=self.context, max_rows=100)
        db.purge_shadow_tables(self.context, None)
        self.assertEqual(before, device_mutation_repository.get(self.context,
            ref['token_id'], instance_uuid=uuids.instance,
                project_id='project'))
        row = self.admit('stop', clean_shutdown=True)
        self.assertEqual(value, row['action_receipts']['local_power'][
            'boot_inputs']['anchor'])

    def test_corrupt_referenced_policy_cannot_be_treated_as_pending(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance, [])
        with db.get_context_manager(self.context).reader.using(self.context):
            policy = self.context.session.query(
                models.InstanceDeviceMutation).filter_by(
                    kind='boot_order_replace').one()
            ref = dict(token_id=policy.id,
                generation=policy.admission_generation,
                       request_hash=policy.request_hash)
        self.seed_topology(self.seed_publication(ref))
        for column, bad in (('instance_uuid', uuids.other), ('status', 'open'),
                           ('request_hash', 'c' * 64), ('closed_at', None),
                           ('admission_generation', ref['generation'] + 1)):
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                policy = self.context.session.query(
                    models.InstanceDeviceMutation).filter_by(
                        id=ref['token_id']).one()
                old = getattr(policy, column)
                setattr(policy, column, bad)
            self.assertRaises(exception.DeviceMutationConflict,
                              self.admit, 'stop', clean_shutdown=True)
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                self.context.session.query(
                    models.InstanceDeviceMutation).filter_by(
                        id=ref['token_id']).update({column: old})

    def test_latest_policy_sealed_intent_corruption_refuses(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance, [])
        with db.get_context_manager(self.context).writer.using(self.context):
            row = self.context.session.query(
                models.InstanceDeviceMutation).one()
            phases = jsonutils.loads(row.phases)
            phases['boot_order_replace']['intent']['arguments'][
                'boot_context'] = {'version': 1, 'topology': {'forged': True}}
            row.phases = jsonutils.dumps(phases)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'stop', clean_shutdown=True)

    def test_malformed_retained_json_is_a_conflict(self):
        self.seed_topology(self.seed_publication())
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceDeviceMutation).update({
                'action_receipts': '{'})
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'stop', clean_shutdown=True)

    def test_actual_fresh_policy_capture_consumes_pure_transition_only(self):
        from lxml import etree
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        from nova.virt.libvirt import lun_boot
        db.instance_update(self.context, uuids.instance, dict(
            image_ref=uuids.image, root_device_name='/dev/vda'))
        current = lun_boot.capture(etree.fromstring(
            '<domain><os><type>hvm</type><boot dev="hd"/></os>'
            '<devices/></domain>'), [])
        self.seed_topology(None)
        with db.get_context_manager(self.context).writer.using(self.context):
            topology = self.context.session.query(models.InstanceLunTopology
                                                  ).one()
            machine = jsonutils.loads(topology.machine)
            machine['boot'] = current
            topology.machine = jsonutils.dumps(machine)
            topology.schema_version = 2
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance, [])
        row = self.admit('stop', clean_shutdown=True)
        snapshot = row['action_receipts']['local_power']
        default = copy.deepcopy(current)
        default['os']['boot'] = ['network']
        before = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance).obj_to_primitive()
        state = db.instance_get_by_uuid(self.context, uuids.instance)
        transition = lun_boot.prepare_boot_overlay(snapshot, current, default,
            [dict(device=dict(device_type='disk', device_id='root'),
                  identity='disk:vda', device_type='disk', binding=dict(
                      image_ref=uuids.image, root_device_name='/dev/vda'))])
        self.assertEqual('clear', transition.mode)
        self.assertEqual(['network'], transition.desired['os']['boot'])
        self.assertEqual(before,
            objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance).obj_to_primitive())
        after = db.instance_get_by_uuid(self.context, uuids.instance)
        self.assertEqual((state.vm_state, state.task_state, state.power_state),
                         (after.vm_state, after.task_state, after.power_state))
        self.assertEqual({}, row['phases'])

    def test_ovo_nested_anchor_corruption_cannot_serialize(self):
        obj = objects.InstanceLunTopology(boot_policy_anchor=anchor())
        obj.boot_policy_anchor['policy'] = {}
        self.assertRaises(exception.DeviceMutationConflict,
                          obj.obj_to_primitive)

    def test_latest_policy_malformed_json_is_a_conflict(self):
        from types import SimpleNamespace
        from nova.compute import pvs_mutation
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version))
        pvs_mutation.replace_boot(api, self.context, instance, [])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceDeviceMutation).update({
                'phases': '{'})
        self.assertRaises(exception.DeviceMutationConflict,
                          self.admit, 'stop', clean_shutdown=True)

    def test_fresh_context_is_checked_at_seal_not_only_application(self):
        self.seed_topology(None)
        row, unused = self.begin(kind='boot_order_replace',
                                 request={'version': 2, 'order': []})
        args = objects.InstanceDeviceMutation.pvs_boot_inputs(
            self.context, uuids.instance, 'project', [], version=2)
        args['devices'] = []
        args['boot_context']['topology']['revision'] += 1
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          row, 'seal', phase='boot_order_replace', intent=args)

    def test_capture_binds_exact_retained_row_revisions_without_history_chain(
            self):
        self.seed_topology(self.seed_publication())
        row = self.admit('stop', clean_shutdown=True)
        captured = row['action_receipts']['local_power']['boot_inputs']
        self.assertIn('anchor_records', captured)
        self.assertIsNone(captured['anchor_records']['policy'])
        publication = captured['anchor_records']['publication']
        self.assertEqual(10, publication['revision'])
        self.assertEqual(uuids.publication, publication['id'])
        self.assertNotIn('action_receipts', publication)
        self.assertEqual('succeeded', publication['status'])
