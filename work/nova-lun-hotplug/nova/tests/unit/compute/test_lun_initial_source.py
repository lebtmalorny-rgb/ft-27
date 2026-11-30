# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Actual first-attach publication, with only external peers simulated."""
from unittest import mock

from nova import objects
from nova.db.main import startup
from nova.tests.unit.compute import test_lun_hotplug as flow


class InitialSourceTest(flow.LunExecutorFixture, flow.test.TestCase):
    admit = flow.LunExecutorTest.admit
    executor = flow.LunExecutorTest.executor
    execute = flow.LunExecutorTest.execute

    def _unqualified_restore_flavor(self, key):
        from oslo_serialization import jsonutils
        extra = flow.db.instance_extra_get_by_instance_uuid(
            self.context, flow.UUID, columns=['flavor'])
        flavor = jsonutils.loads(extra['flavor'])
        flavor['cur']['nova_object.data']['extra_specs'][key] = '1'
        flow.db.instance_extra_update_by_uuid(self.context, flow.UUID,
            dict(flavor=jsonutils.dumps(flavor)))
        self.assertEqual('failed', self.execute(self.admit())['status'])
        self.assertEqual([], self.events)

    def test_first_attach_unqualified_vgpu_restore_refuses(self):
        self._unqualified_restore_flavor('resources:VGPU')

    def test_first_attach_unqualified_pmem_restore_refuses(self):
        self._unqualified_restore_flavor('hw:pmem')

    def test_first_attach_publishes_current_boot_schema_in_real_db_ovo(self):
        op = self.admit()

        def unexpected_failure():
            raise
        with mock.patch('nova.compute.lun_hotplug._Execution.fail',
                        side_effect=unexpected_failure):
            self.assertEqual('succeeded', self.execute(op)['status'])
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, flow.UUID)
        self.assertEqual(2, topology.schema_version)
        self.assertEqual(dict(host='compute1', node=None,
            instance_uuid=flow.UUID), topology.machine['boot']['origin'])
        self.assertIsNone(topology.boot_policy_anchor)
        self.assertTrue(self.domain.running)

    def test_failed_first_attach_does_not_strand_ordinary_startup(self):
        self.flags(enable_lun_hotplug=False, group='compute')
        op = self.admit()
        self.assertEqual('failed', self.execute(op)['status'])
        self.assertEqual([], self.events)
        with flow.db.get_context_manager(self.context).reader.using(
                self.context):
            self.assertIsNone(startup._topology(self.context, flow.UUID))
        self.assertEqual('failed', self.execute(op)['status'])

    def test_no_controller_slot_refusal_preserves_ordinary_startup(self):
        from oslo_utils import uuidutils
        devices = []
        for slot in range(3, 32):
            if slot in (3, 5):
                continue
            mac = '52:54:00:00:01:%02x' % slot
            flow.db.virtual_interface_create(self.context, dict(
                uuid=uuidutils.generate_uuid(), instance_uuid=flow.UUID,
                address=mac, network_id=slot))
            devices.append('<interface type="bridge"><mac address="%s"/>'
                '<address type="pci" domain="0" bus="0" slot="%s" '
                'function="0"/></interface>' % (mac, slot))
        for scope, xml in self.domain.xml.items():
            self.domain.xml[scope] = xml.replace('</devices>',
                ''.join(devices) + '</devices>')
        self.assertEqual('failed', self.execute(self.admit())['status'])
        self.assertEqual([], self.events)
        self.flags(device_mutation_enabled=False, group='compute')
        from nova.compute import lun_startup
        ordinary = lun_startup.Session(self.context, self.instance,
                                      'compute1', 'startup')
        self.assertIsNone(ordinary.record)

    def test_generic_writer_cannot_initialize_boot_schema(self):
        from nova import exception
        op = self.admit()
        owner = dict(host='compute1', executor_id='worker', generation=1)
        op = flow.repository.claim(self.context, op['id'],
                                   op['revision'],
                                   'compute1', 'worker')
        operation = objects.VolumeHotplugOperation.get_by_id(
            self.context, op['id'])
        operation.initial_source_inputs(operation.revision, owner)
        adapter = flow.native.NativeAdapter(self.driver, self.instance)
        xmls, source_context = adapter.initial_source()
        operation.initial_source_candidate(operation.revision, owner, xmls,
                                             source_context)
        candidate = operation.observations['initial_source']['candidate']
        self.assertRaises(exception.LunHotplugConflict,
            flow.repository.update, self.context, op['id'], operation.revision,
            {}, topology=candidate, owner=owner)

    def test_reserved_marker_cannot_be_forged_or_erased(self):
        from nova import exception
        op = self.admit()
        owner = dict(host='compute1', executor_id='worker', generation=1)
        op = flow.repository.claim(self.context, op['id'],
                                   op['revision'],
                                   'compute1', 'worker')
        marker = op['observations']['initial_placeholder']
        updated = flow.repository.update(self.context, op['id'],
            op['revision'], {'observations': {}}, owner=owner)
        self.assertEqual(marker,
                         updated['observations']['initial_placeholder'])
        self.assertRaises(exception.LunHotplugConflict,
            flow.repository.update, self.context, op['id'],
            updated['revision'],
            {'observations': {'initial_placeholder': None}}, owner=owner)

    def candidate(self):
        op = self.admit()
        owner = dict(host='compute1', executor_id='worker', generation=1)
        operation = objects.VolumeHotplugOperation.get_by_id(
            self.context, op['id'])
        operation.claim(operation.revision, 'compute1', 'worker')
        operation.initial_source_inputs(operation.revision, owner)
        adapter = flow.native.NativeAdapter(self.driver, self.instance)
        xmls, source_context = adapter.initial_source()
        return operation, owner, xmls, source_context

    def test_live_config_boot_disagreement_has_no_effects(self):
        self.domain.xml[2] = self.domain.xml[2].replace('</os>',
            '<boot dev="network"/></os>')
        self.assertEqual('failed', self.execute(self.admit())['status'])
        self.assertEqual([], self.events)
        with flow.db.get_context_manager(self.context).reader.using(
                self.context):
            self.assertIsNone(startup._topology(self.context, flow.UUID))

    def test_stale_revision_owner_and_input_drift_cannot_seal(self):
        from nova import exception
        operation, owner, xmls, source_context = self.candidate()
        for revision, principal in ((operation.revision - 1, owner),
                (operation.revision, dict(owner, generation=9))):
            self.assertRaises(exception.LunHotplugConflict,
                operation.initial_source_candidate, revision, principal, xmls,
                source_context)
        flow._corrupt_instance(self.context, flow.UUID,
                               {'image_ref': flow.uuids.changed_image})
        self.assertRaises(exception.LunHotplugConflict,
            operation.initial_source_candidate, operation.revision, owner,
            xmls, source_context)
        self.assertEqual([], self.events)

    def test_missing_provider_refuses_before_schema_or_attach_effects(self):
        for scope, xml in self.domain.xml.items():
            self.domain.xml[scope] = xml.replace('</os>',
                '<loader readonly="yes" type="pflash">'
                '/usr/share/OVMF/CODE.fd</loader></os>')
        self.assertEqual('failed', self.execute(self.admit())['status'])
        self.assertEqual([], self.events)
        with flow.db.get_context_manager(self.context).reader.using(
                self.context):
            self.assertIsNone(startup._topology(self.context, flow.UUID))

    def test_candidate_receipt_cannot_be_changed_or_removed(self):
        from nova import exception
        operation, owner, xmls, source_context = self.candidate()
        operation.initial_source_candidate(operation.revision, owner, xmls,
                                             source_context)
        sealed = operation.observations['initial_source']
        operation.update(operation.revision, {'observations': {}}, owner=owner)
        self.assertEqual(sealed, operation.observations['initial_source'])
        self.assertRaises(exception.LunHotplugConflict, operation.update,
            operation.revision, {'observations': {'initial_source': None}},
            owner=owner)

    def test_old_service_direct_executor_refuses_before_source_or_effect(self):
        service = objects.Service.get_by_host_and_binary(self.context,
            'compute1', 'nova-compute')
        flow.db.service_update(self.context, service.id, {'version': 79})
        self.assertEqual('failed', self.execute(self.admit())['status'])
        self.assertEqual([], self.events)

    def test_admission_generation_drift_cannot_seal_source(self):
        from nova import exception
        operation, owner, xmls, source_context = self.candidate()
        flow._corrupt_instance(self.context, flow.UUID,
                               {'device_admission_generation': 999})
        self.assertRaises(exception.LunHotplugConflict,
            operation.initial_source_candidate, operation.revision, owner,
            xmls, source_context)

    def test_generic_cannot_mint_null_reserved_source_receipt(self):
        from nova import exception
        op = self.admit()
        op = flow.repository.claim(self.context, op['id'],
                                   op['revision'],
                                   'compute1', 'worker')
        self.assertRaises(exception.LunHotplugConflict,
            flow.repository.update, self.context, op['id'], op['revision'],
            {'observations': {'initial_source': None}}, owner=dict(
                host='compute1', executor_id='worker', generation=1))

    def test_old_wire_object_cannot_capture_initial_source(self):
        from nova import exception
        op = self.admit()
        operation = objects.VolumeHotplugOperation.get_by_id(
            self.context, op['id'])
        operation.claim(operation.revision, 'compute1', 'worker')
        operation.VERSION = '1.1'
        self.assertRaises(exception.ObjectActionError,
            operation.initial_source_inputs, operation.revision, dict(
                host='compute1', executor_id='worker', generation=1))

    def test_initial_capture_keeps_ordinary_volume_cdrom_and_boot_order(self):
        from lxml import etree
        flow.db.instance_update(self.context, flow.UUID,
                                {'image_ref': flow.uuids.root_image})
        self.instance = objects.Instance.get_by_uuid(self.context, flow.UUID,
            expected_attrs=['system_metadata'])
        flow.db.block_device_mapping_create(self.context, dict(
            uuid=flow.uuids.root_bdm, instance_uuid=flow.UUID,
            source_type='image', destination_type='local',
            image_id=flow.uuids.root_image, device_name='/dev/sda',
            device_type='disk', disk_bus='scsi', boot_index=0), legacy=False)
        for name, kind, volume, bdm, unit in (
                ('sdc', 'disk', flow.uuids.ordinary_volume,
                 flow.uuids.ordinary_bdm, 2),
                ('sdd', 'cdrom', flow.uuids.cdrom_volume,
                 flow.uuids.cdrom_bdm, 3)):
            flow.db.block_device_mapping_create(self.context, dict(uuid=bdm,
                instance_uuid=flow.UUID, source_type='volume',
                destination_type='volume', volume_id=volume,
                device_name='/dev/' + name, device_type=kind, disk_bus='scsi',
                boot_index=unit), legacy=False)
            for scope, xml in self.domain.xml.items():
                root = etree.fromstring(xml.encode())
                disk = etree.SubElement(root.find('devices'), 'disk',
                                        type='block', device=kind)
                etree.SubElement(disk, 'driver', name='qemu', type='raw')
                etree.SubElement(disk, 'source', dev='/dev/ordinary-' + name)
                etree.SubElement(disk, 'serial').text = volume
                etree.SubElement(disk, 'target', dev=name, bus='scsi')
                etree.SubElement(disk, 'address', type='drive', controller='0',
                                 bus='0', target='0', unit=str(unit))
                etree.SubElement(disk, 'boot', order=str(unit))
                self.domain.xml[scope] = etree.tostring(root).decode()
        original_inspect = self.inspect_backing
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_backing',
            lambda path, kind: {'wwids': ['3' + '2' * 32]} if path.startswith(
                '/dev/ordinary-') else original_inspect(path, kind))
        originals = {scope: [etree.tostring(d) for d in etree.fromstring(
            xml.encode()).findall('./devices/disk')] for scope, xml in
            self.domain.xml.items()}

        def unexpected_failure():
            raise
        with mock.patch('nova.compute.lun_hotplug._Execution.fail',
                        side_effect=unexpected_failure):
            self.assertEqual('succeeded', self.execute(self.admit())['status'])
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, flow.UUID)
        boot = topology.machine['boot']
        self.assertEqual([dict(identity='disk:sdc', order=2),
                          dict(identity='disk:sdd', order=3)], boot['devices'])
        self.assertEqual(flow.uuids.ordinary_bdm,
                         boot['bindings']['disk:sdc']['uuid'])
        self.assertEqual(flow.uuids.cdrom_bdm,
                         boot['bindings']['disk:sdd']['uuid'])
        for scope, xml in self.domain.xml.items():
            self.assertEqual(originals[scope], [etree.tostring(d) for d in
                etree.fromstring(xml.encode()).findall('./devices/disk')
                if d.get('device') != 'lun'])

    def test_host_node_and_bdm_drift_refuse_before_candidate(self):
        from nova import exception
        operation, owner, xmls, source_context = self.candidate()
        for field, changed in (('host', 'different'), ('node', 'different')):
            before = getattr(self.instance, field)
            flow._corrupt_instance(self.context, flow.UUID, {field: changed})
            self.assertRaises(exception.LunHotplugConflict,
                operation.initial_source_candidate, operation.revision, owner,
                xmls, source_context)
            flow._corrupt_instance(self.context, flow.UUID, {field: before})
        flow.db.block_device_mapping_create(self.context, dict(
            uuid=flow.uuids.extra_bdm, instance_uuid=flow.UUID,
            source_type='volume', destination_type='volume',
            volume_id=flow.uuids.extra_volume, device_name='/dev/sdz',
            device_type='disk', disk_bus='scsi', boot_index=-1), legacy=False)
        self.assertRaises(exception.LunHotplugConflict,
            operation.initial_source_candidate, operation.revision, owner,
            xmls, source_context)
        self.assertEqual([], self.events)

    def test_established_schema1_refusal_never_retires_history(self):
        from oslo_serialization import jsonutils
        op = self.admit()
        # Explicit negative historical fixture: no schema2 publication proof.
        with flow.db.get_context_manager(self.context).writer.using(
                self.context):
            self.context.session.query(
                flow.models.InstanceLunTopology).filter_by(
                instance_uuid=flow.UUID).update(dict(machine=jsonutils.dumps(
                    {'historical': True})))
        self.assertEqual('failed', self.execute(op)['status'])
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, flow.UUID)
        self.assertEqual(1, topology.schema_version)
        self.assertEqual({'historical': True}, topology.machine)
        self.assertEqual([], self.events)

    def test_existing_schema2_source_is_not_reinitialized(self):
        from nova import exception
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        before = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, flow.UUID)
        operation, unused = objects.VolumeHotplugOperation.admit(self.context,
            flow.UUID, 'project', flow.uuids.second_volume, 'attach',
            flow.REQUEST, flow.uuids.second_operation, 'compute1',
            'volume_hotplug')
        owner = dict(host='compute1', executor_id='worker', generation=1)
        operation.claim(operation.revision, 'compute1', 'worker')
        operation.initial_source_inputs(operation.revision, owner)
        xmls, source_context = flow.native.NativeAdapter(
            self.driver, self.instance).initial_source()
        operation.initial_source_candidate(operation.revision, owner, xmls,
                                            source_context)
        candidate = operation.observations['initial_source']['candidate']
        self.assertEqual(before.machine['boot'], candidate['machine']['boot'])
        self.assertEqual(before.boot_policy_anchor,
                         candidate['boot_policy_anchor'])
        import copy
        changed = copy.deepcopy(candidate)
        changed['machine']['boot']['origin']['host'] = 'other'
        self.assertRaises(exception.LunHotplugConflict, operation.update,
            operation.revision, {}, topology=changed, owner=owner)

    def test_bios_mapping_drift_refuses_before_publication(self):
        from nova import exception
        from nova.virt.libvirt import lun_firmware
        operation, owner, xmls, source_context = self.candidate()
        operation.initial_source_candidate(operation.revision, owner, xmls,
                                            source_context)
        receipt = operation.observations['initial_source']
        topology = receipt['candidate']
        firmware_owner = dict(role='compute', id='worker', host='compute1',
                              generation=1)
        evidence = lun_firmware.observe(topology, self.instance,
            firmware_owner, operation.id, purpose='initial_lun_attach')
        mapping = objects.InstanceMapping.get_by_instance_uuid(self.context,
                                                               flow.UUID)
        cell = mapping.cell_mapping
        cell.database_connection = 'sqlite:////never-opened-c4.sqlite'
        cell.save()
        self.assertRaises(exception.DeviceMutationConflict,
            operation.initial_source_publish, operation.revision, owner,
            xmls, evidence)
        self.assertEqual([], self.events)
        self.assertEqual(1, objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, flow.UUID).schema_version)

    def test_bios_candidate_requires_real_cell_not_context_marker(self):
        from nova import exception
        operation, owner, xmls, source_context = self.candidate()
        mapping = objects.InstanceMapping.get_by_instance_uuid(self.context,
                                                               flow.UUID)
        mapping.destroy()
        self.context.cell_uuid = flow.uuids.fabricated_cell
        self.assertRaises(exception.DeviceMutationConflict,
            operation.initial_source_candidate, operation.revision, owner,
            xmls, source_context)
        self.assertEqual([], self.events)

    def test_bios_candidate_rechecks_actual_writer_engine(self):
        from nova import exception
        from nova.db.main import lun_initial_source as source_db
        from nova.virt.libvirt import lun_initial_source as source
        operation, owner, xmls, source_context = self.candidate()
        receipt = operation.observations['initial_source']
        candidate = source.capture(receipt['topology'], receipt['inputs'],
                                   xmls, source_context)
        manager = flow.db.create_context_manager(
            self.cell_mappings['cell0'].database_connection)
        wrong_engine = manager.writer.get_engine()
        self.assertIsNot(flow.db.get_engine(context=self.context),
                         wrong_engine)
        self.assertRaises(exception.LunHotplugConflict, source_db._seal,
            self.context, wrong_engine, operation.id, operation.revision,
            owner, xmls, source_context, candidate)
        current = objects.VolumeHotplugOperation.get_by_id(self.context,
                                                          operation.id)
        self.assertEqual(operation.observations, current.observations)
        self.assertEqual([], self.events)
