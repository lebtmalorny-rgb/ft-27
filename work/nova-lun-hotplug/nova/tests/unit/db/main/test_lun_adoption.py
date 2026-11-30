# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

import importlib

from oslo_utils.fixture import uuidsentinel as uuids

from nova.db.main import api as db
from nova import exception
from nova.tests.unit.db.main import test_device_mutation as mutation_test
from nova.tests.unit.virt.libvirt import test_lun_topology as topology_test
from nova.virt.libvirt import lun_topology


class LunAdoptionTest(mutation_test.DeviceMutationTest):
    def setUp(self):
        super().setUp()
        from nova.tests.unit.compute import test_lun_firmware_inputs
        test_lun_firmware_inputs.bind_test_cell(self, uuids.instance)
        self.request = dict(version=1, inventory_digest='sha256:' + 'a' * 64,
                            expected_revision=None)

    def test_adoption_excludes_ordinary_and_lifecycle_before_topology(self):
        try:
            row, replay = self.begin(kind='lun_adopt', request=self.request)
        except exception.DeviceMutationUnsupported:
            self.fail('exclusive read-only lun_adopt admission is missing')
        self.assertFalse(replay)
        self.assertRaises(exception.LunHotplugNotFound,
                          mutation_test.lun_hotplug.get_topology,
                          self.context, uuids.instance)
        self.assertRaises(exception.DeviceMutationConflict, self.begin,
                          token_id=uuids.other)
        self.assertRaises(exception.LunHotplugConflict, self.lun)
        self.assertRaises(exception.DeviceMutationConflict,
            db.instance_update, self.context, uuids.instance,
            dict(vm_state='stopped'))
        self.assertRaises(exception.DeviceMutationConflict,
            db.instance_destroy, self.context, uuids.instance)
        self.assertEqual((row, True), self.begin(kind='lun_adopt',
                                               request=self.request))

    def test_ordinary_before_adoption_refuses_without_empty_topology(self):
        self.begin()
        self.assertRaises(exception.DeviceMutationConflict, self.begin,
            token_id=uuids.other, kind='lun_adopt', request=self.request)

    def _adoption(self):
        spec = importlib.util.find_spec('nova.db.main.lun_adoption')
        self.assertIsNotNone(spec, 'missing atomic adoption publication')
        return importlib.import_module('nova.db.main.lun_adoption')

    def candidate(self, repository):
        live, inactive, bindings = topology_test.LunAdoptionTopologyTest(
            'test_adopt_complete_existing_controller_without_allocating'
        ).fixture()
        live = live.replace(topology_test.UUID, uuids.instance)
        inactive = inactive.replace(topology_test.UUID, uuids.instance)
        # The pure topology fixture includes a CDROM; bind it as an ordinary
        # protected volume for the complete source-capture contract.
        for scope in ('live', 'inactive'):
            value = live if scope == 'live' else inactive
            value = value.replace('<disk device="cdrom">',
                '<disk device="cdrom"><serial>%s</serial>' % uuids.cdrom)
            if scope == 'live':
                live = value
            else:
                inactive = value
        db.block_device_mapping_create(self.context, dict(uuid=uuids.cdrom_bdm,
            instance_uuid=uuids.instance, source_type='volume',
            destination_type='volume', volume_id=uuids.cdrom,
            device_name='/dev/sdd', device_type='cdrom', disk_bus='scsi',
            boot_index=-1, connection_info='{}'), legacy=False)
        for binding in bindings:
            db.block_device_mapping_create(self.context, dict(
                **binding, instance_uuid=uuids.instance,
                attachment_id=getattr(uuids, 'attachment_' +
                                                     binding['uuid']),
                device_type='lun', disk_bus='scsi', source_type='volume',
                destination_type='volume', delete_on_termination=False,
                boot_index=-1, connection_info='{}'), legacy=False)
        from nova import objects
        from oslo_serialization import jsonutils
        db.instance_update(self.context, uuids.instance, dict(root_gb=1,
            ephemeral_gb=0, config_drive='', root_device_name='/dev/sda'))
        flavor = objects.Flavor(vcpus=1, memory_mb=512, root_gb=1,
            ephemeral_gb=0, swap=0, extra_specs={})
        db.instance_extra_update_by_uuid(self.context, uuids.instance, dict(
            flavor=jsonutils.dumps(dict(cur=flavor.obj_to_primitive(),
                                        old=None, new=None))))
        db.virtual_interface_create(self.context, dict(uuid=uuids.vif,
            instance_uuid=uuids.instance, address='52:54:00:00:00:01',
            network_id=1))
        self.source_xmls = dict(live=live, config=inactive)
        snapshot = repository.snapshot(self.context, uuids.instance, 'project')
        topology = lun_topology.adopt(live, inactive,
            dict(topology_test.empty(), instance_uuid=uuids.instance),
                bindings, source_context=dict(instance_uuid=uuids.instance,
                    instances_path='/instances', rbd_pool='vms'))
        topology['machine']['boot']['origin'] = {
            k: snapshot[k] for k in ('host', 'node', 'instance_uuid')}
        for index, allocation in enumerate(topology['allocations'].values()):
            allocation['wwid'] = '3' + str(index + 1) * 32
        return dict(version=1, snapshot=snapshot, topology=topology,
                    evidence={'test': 'protected-inventory'})

    def publish(self, repository, row, candidate):
        from nova import objects
        from nova.virt.libvirt import lun_firmware
        owner = self.owner(row)
        row = repository.prepare(self.context, row['id'], row['revision'],
            owner, candidate, self.source_xmls, dict(
                instance_uuid=uuids.instance, instances_path='/instances',
                rbd_pool='vms'))
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        evidence = lun_firmware.observe(row['action_receipts'][
            'adoption_source']['topology'], instance, owner, row['id'],
            purpose='lun_adoption')
        return repository.commit(self.context, row['id'], row['revision'],
            owner, candidate, self.source_xmls, evidence)

    def test_bios_adoption_mapping_drift_refuses_commit(self):
        from nova import objects
        from nova.compute import lun_adoption_contract as adoption
        from nova.virt.libvirt import lun_firmware
        repository = self._adoption()
        candidate = self.candidate(repository)
        self.request['inventory_digest'] = adoption.digest(candidate)
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        row = repository.claim(self.context, row['id'], row['revision'],
                               'compute1', 'worker')
        owner = self.owner(row)
        row = repository.prepare(self.context, row['id'], row['revision'],
            owner, candidate, self.source_xmls, dict(
                instance_uuid=uuids.instance, instances_path='/instances',
                rbd_pool='vms'))
        receipt = row['action_receipts']['adoption_source']
        self.assertEqual(self.context.cell_uuid, receipt['cell_uuid'])
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        evidence = lun_firmware.observe(receipt['topology'], instance, owner,
            row['id'], purpose='lun_adoption')
        cell = objects.InstanceMapping.get_by_instance_uuid(self.context,
            uuids.instance).cell_mapping
        cell.database_connection = 'sqlite:////never-opened-c4-adopt.sqlite'
        cell.save()
        self.assertRaises(exception.DeviceMutationConflict,
            repository.commit, self.context, row['id'], row['revision'],
            owner, candidate, self.source_xmls, evidence)
        self.assertRaises(exception.LunHotplugNotFound,
            mutation_test.lun_hotplug.get_topology, self.context,
            uuids.instance)

    def test_unsealed_preview_cannot_publish_without_source_capability(self):
        repository = self._adoption()
        candidate = self.candidate(repository)
        from nova.compute import lun_adoption_contract as adoption
        self.request['inventory_digest'] = adoption.digest(candidate)
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        claimed = repository.claim(self.context, row['id'], row['revision'],
                                   'compute1', 'worker')
        self.assertRaises(exception.DeviceMutationConflict,
            repository.commit, self.context, claimed['id'],
            claimed['revision'], self.owner(claimed), candidate)
        self.assertRaises(exception.LunHotplugNotFound,
            mutation_test.lun_hotplug.get_topology, self.context,
            uuids.instance)

    def test_disposal_revokes_late_read_only_publication(self):
        repository = self._adoption()
        candidate = self.candidate(repository)
        from nova.compute import lun_adoption_contract as adoption
        self.request['inventory_digest'] = adoption.digest(candidate)
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        row = repository.claim(self.context, row['id'], row['revision'],
                               'compute1', 'worker')
        result = repository.dispose(self.context, row['id'], row['revision'],
                                    self.owner(row), uuids.dispose)
        self.assertEqual('cancelled', result['status'])
        self.assertRaises(exception.DeviceMutationConflict,
            repository.commit, self.context, row['id'], row['revision'],
            self.owner(row), candidate)
        self.assertRaises(exception.LunHotplugNotFound,
            mutation_test.lun_hotplug.get_topology, self.context,
            uuids.instance)
        self.begin(token_id=uuids.other)

    def test_disposal_replay_is_exact_and_cannot_change_owner(self):
        repository = self._adoption()
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        owner = self.owner(row)
        first = repository.dispose(self.context, row['id'], row['revision'],
                                   owner, uuids.dispose)
        self.assertEqual(first, repository.dispose(self.context, row['id'],
            row['revision'], owner, uuids.dispose))
        self.assertRaises(exception.DeviceMutationConflict,
            repository.dispose, self.context, row['id'], row['revision'],
            dict(owner, id='another'), uuids.dispose)

    def test_absence_is_not_revision_zero(self):
        self.assertRaises(exception.DeviceMutationConflict, self.begin,
            kind='lun_adopt', request=dict(self.request, expected_revision=0))
        self.assertRaises(exception.DeviceMutationNotFound, self.get)

    def test_host_aba_does_not_publish_previous_preview(self):
        repository = self._adoption()
        candidate = self.candidate(repository)
        from nova.compute import lun_adoption_contract as adoption
        self.request['inventory_digest'] = adoption.digest(candidate)
        db.instance_update(self.context, uuids.instance, {'host': 'compute2'})
        db.instance_update(self.context, uuids.instance, {'host': 'compute1'})
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        row = repository.claim(self.context, row['id'], row['revision'],
                               'compute1', 'worker')
        self.assertRaises(exception.DeviceMutationConflict,
            repository.commit, self.context, row['id'], row['revision'],
            self.owner(row), candidate)
        self.assertRaises(exception.LunHotplugNotFound,
            mutation_test.lun_hotplug.get_topology, self.context,
                uuids.instance)
        self.assertEqual('open', self.get()['status'])

    def test_wrong_host_or_executor_cannot_claim_or_publish(self):
        repository = self._adoption()
        candidate = self.candidate(repository)
        from nova.compute import lun_adoption_contract as adoption
        self.request['inventory_digest'] = adoption.digest(candidate)
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        self.assertRaises(exception.DeviceMutationConflict,
            repository.claim, self.context, row['id'], row['revision'],
            'compute2', 'worker')
        row = repository.claim(self.context, row['id'], row['revision'],
                               'compute1', 'worker')
        self.assertRaises(exception.DeviceMutationConflict,
            repository.commit, self.context, row['id'], row['revision'],
            dict(self.owner(row), id='another'), candidate)
        self.assertEqual('succeeded',
            self.publish(repository, row, candidate)['status'])

    def test_schema2_publication_requires_complete_boot_descriptor(self):
        from nova.db.main import lun_hotplug as topology_db
        repository = self._adoption()
        candidate = self.candidate(repository)
        candidate['topology']['machine'].pop('boot', None)
        self.assertRaises(exception.LunHotplugConflict,
                          topology_db._validate_topology,
                          candidate['topology'])

    def _anchored_candidate(self):
        from nova.db.main import models
        from oslo_serialization import jsonutils
        from nova.tests.unit.compute.test_lun_boot_inputs import anchor
        repository = self._adoption()
        candidate = self.candidate(repository)
        value = candidate['topology']
        value['boot_policy_anchor'] = anchor()
        # Future terminal state fixture, not an invocation of a publisher.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(
                instance_uuid=uuids.instance, schema_version=2, revision=1,
                **{k: jsonutils.dumps(value[k]) for k in (
                    'controllers', 'allocations', 'machine',
                    'preserved_devices', 'boot_policy_anchor')}))
        candidate['snapshot'] = repository.snapshot(
            self.context, uuids.instance, 'project')
        self.request['expected_revision'] = 1
        return repository, candidate

    def test_adoption_cannot_omit_initialized_anchor(self):
        repository, candidate = self._anchored_candidate()
        candidate['topology'].pop('boot_policy_anchor')
        self._reject_anchored_candidate(repository, candidate)

    def test_adoption_cannot_change_boot_under_initialized_anchor(self):
        repository, candidate = self._anchored_candidate()
        candidate['topology']['machine']['boot']['os']['boot'] = ['network']
        self._reject_anchored_candidate(repository, candidate)

    def _reject_anchored_candidate(self, repository, candidate):
        from nova.compute import lun_adoption_contract as adoption
        self.request['inventory_digest'] = adoption.digest(candidate)
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        row = repository.claim(self.context, row['id'], row['revision'],
                               'compute1', 'worker')
        self.assertRaises((exception.DeviceMutationConflict,
                           exception.LunHotplugConflict),
            self.publish, repository, row, candidate)

    def test_adoption_preserves_anchor_with_existing_boot_continuity(self):
        repository, candidate = self._anchored_candidate()
        from nova.compute import lun_adoption_contract as adoption
        self.request['inventory_digest'] = adoption.digest(candidate)
        row, unused = self.begin(kind='lun_adopt', request=self.request)
        row = repository.claim(self.context, row['id'], row['revision'],
                               'compute1', 'worker')
        self.publish(repository, row, candidate)
        topology = mutation_test.lun_hotplug.get_topology(
            self.context, uuids.instance)
        self.assertEqual(candidate['topology']['boot_policy_anchor'],
                         topology['boot_policy_anchor'])
