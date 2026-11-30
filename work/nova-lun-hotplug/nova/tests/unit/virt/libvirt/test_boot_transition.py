# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Pure consumer contracts for the later one-assembly builder."""
import copy
from lxml import etree
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test
from nova.compute import boot_policy
from nova.compute import device_mutation_contract as common
from nova.virt.libvirt import lun_boot


class BootTransitionTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.current = lun_boot.capture(etree.fromstring(
            '<domain><os><type>hvm</type><boot dev="hd"/></os>'
            '<devices/></domain>'), [])
        self.default = copy.deepcopy(self.current)
        self.default['os']['boot'] = ['network', 'hd']
        self.inventory = dict(version=1, instance=dict(
            uuid=uuids.instance, image_ref=uuids.image,
                root_device_name='/dev/vda'),
            system_metadata={}, bdms=[], nics=[], anchor=None)
        self.topology = dict(instance_uuid=uuids.instance, revision=7,
            schema_version=2, controllers=[], allocations={},
            preserved_devices=[], machine={'boot': self.current},
            boot_policy_anchor=None)
        self.snapshot = dict(version=2, source=dict(generation=8),
            boot_inputs=self.inventory, topology=self.topology,
            policy=None, policy_rows=[], bindings=[])
        self.frontend = [dict(device=dict(device_type='disk',
            device_id='root'),
            identity='disk:vda', device_type='disk', binding=dict(
                image_ref=uuids.image, root_device_name='/dev/vda'))]

    def transition(self):
        self.assertTrue(hasattr(lun_boot, 'prepare_boot_overlay'))
        return lun_boot.prepare_boot_overlay(
            self.snapshot, self.current, self.default, self.frontend)

    def set_policy(self, order, fresh=True):
        from nova.compute import lun_hotplug
        context = dict(version=1, topology=dict(
            lun_hotplug.semantic_topology(self.topology), revision=7))
        from types import SimpleNamespace
        from nova.compute import pvs_contract
        bindings = pvs_contract.boot_binding(
            SimpleNamespace(**self.inventory['instance']),
            [SimpleNamespace(**b) for b in self.inventory['bdms']],
            [SimpleNamespace(**n) for n in self.inventory['nics']], order)
        self.snapshot['policy'] = dict(token_id=uuids.policy, generation=6,
            request_hash='a' * 64, order=order,
                binding=copy.deepcopy(bindings),
            current_binding=bindings,
            boot_context=context if fresh else None)
        self.snapshot['policy_rows'] = [dict(uuid=uuids.policy_device,
            boot_index=index, **d) for index, d in enumerate(order)]

    def consumed(self):
        value = dict(version=1,
            policy={k: self.snapshot['policy'][k] for k in (
            'token_id', 'generation', 'request_hash')}, publication=dict(
                token_id=uuids.publication, owner_generation=1,
                topology_revision=1, boot_sha256=common.digest(self.current)))
        self.snapshot['policy']['current_binding'] = None
        self.inventory['anchor'] = value
        self.topology['boot_policy_anchor'] = value

    def test_absent_preserves_current_not_generated_default_and_is_pure(self):
        before = copy.deepcopy((self.snapshot, self.current, self.default,
                                self.frontend))
        result = self.transition()
        self.assertEqual('preserve', result.mode)
        self.assertEqual(self.current, result.current)
        self.assertEqual(self.current, result.desired)
        self.assertEqual(before, (self.snapshot, self.current, self.default,
                                  self.frontend))
        self.assertIsNone(result.policy_reference)
        self.assertEqual(7, result.topology_binding['revision'])
        self.assertEqual(self.frontend, result.device_bindings)

    def test_fresh_clear_uses_generated_os_defaults(self):
        self.set_policy([])
        result = self.transition()
        self.assertEqual('clear', result.mode)
        self.assertEqual(['network', 'hd'], result.desired['os']['boot'])
        self.assertEqual([], result.desired['devices'])
        self.assertEqual('a' * 64, result.policy_reference['request_hash'])

    def test_consumed_clear_retains_current_after_defaults_drift(self):
        self.set_policy([])
        self.consumed()
        result = self.transition()
        self.assertEqual('consumed', result.mode)
        self.assertEqual(self.current, result.desired)

    def test_new_identical_clear_is_a_new_transition(self):
        self.set_policy([])
        self.consumed()
        self.snapshot['policy']['token_id'] = uuids.new_policy
        self.snapshot['policy']['generation'] = 9
        self.snapshot['policy']['current_binding'] = []
        self.assertEqual('clear', self.transition().mode)

    def test_legacy_historical_clear_refuses(self):
        self.set_policy([], fresh=False)
        self.assertRaises(exception.DeviceMutationConflict, self.transition)

    def test_replacement_clears_os_and_obsolete_device_orders(self):
        self.set_policy([dict(device_type='disk', device_id='root')])
        result = self.transition()
        self.assertEqual('replace', result.mode)
        self.assertEqual([], result.desired['os']['boot'])
        self.assertEqual([dict(identity='disk:vda', order=1)],
                         result.desired['devices'])

    def add_bdm(self, kind='lun', source='volume'):
        binding = dict.fromkeys(boot_policy.BDM_FIELDS)
        binding.update(uuid=uuids.bdm, volume_id=uuids.volume if (
            source == 'volume') else None, attachment_id=uuids.attachment,
            device_name='/dev/sdb', device_type=kind, disk_bus='scsi',
            source_type=source, destination_type='volume' if (
                source == 'volume') else 'local', no_device=False,
            boot_index=3, image_id=uuids.local_image)
        self.inventory['bdms'].append(binding)
        self.frontend.append(dict(device=dict(device_type=(
            'cdrom' if kind == 'cdrom' else 'disk'), device_id=uuids.bdm),
            identity='disk:sdb', device_type=kind,
                binding=copy.deepcopy(binding)))

    def test_all_device_types_and_exact_associations(self):
        for kind, source in (('lun', 'volume'), ('disk', 'volume'),
                              ('disk', 'image'), ('cdrom', 'image')):
            with self.subTest(kind=kind, source=source):
                self.inventory['bdms'] = []
                self.frontend = self.frontend[:1]
                self.add_bdm(kind, source)
                self.set_policy([copy.deepcopy(self.frontend[-1]['device'])])
                result = self.transition()
                self.assertEqual([dict(identity='disk:sdb', order=1)],
                                 result.desired['devices'])
                self.assertEqual(lun_boot._association(
                    self.inventory['bdms'][0]),
                    result.desired['bindings']['disk:sdb'])

    def test_nic_identity_and_priority(self):
        nic = dict(uuid=uuids.port, address='52:54:00:00:00:01', network_id=1)
        self.inventory['nics'] = [nic]
        self.frontend.append(dict(device=dict(device_type='network',
            device_id=uuids.port), device_type='interface',
            identity='interface:52:54:00:00:00:01',
                binding=copy.deepcopy(nic)))
        self.set_policy([self.frontend[-1]['device'],
            self.frontend[0]['device']])
        result = self.transition()
        self.assertEqual({d['identity']: d['order'] for d in
            result.desired['devices']}, {'disk:vda': 2,
            'interface:52:54:00:00:00:01': 1})
        for key, value in (('uuid', uuids.other), ('network_id', 2),
                           ('address', '52:54:00:00:00:02')):
            old = self.frontend[-1]['binding'][key]
            self.frontend[-1]['binding'][key] = value
            self.assertRaises(exception.DeviceMutationConflict,
                self.transition)
            self.frontend[-1]['binding'][key] = old

    def test_missing_duplicate_type_and_identity_drift_refuse(self):
        self.add_bdm()
        self.set_policy([self.frontend[-1]['device']])
        original = copy.deepcopy(self.frontend)
        variants = [original[:1], original + [original[-1]]]
        for key, value in (('device_type', 'disk'), ('image_id', uuids.other),
                           ('source_type', 'blank'), ('device_name',
                               '/dev/sdc'),
                           ('uuid', uuids.other), ('no_device', True)):
            variant = copy.deepcopy(original)
            variant[-1]['binding'][key] = value
            variants.append(variant)
        variant = copy.deepcopy(original)
        variant[-1]['device_type'] = 'cdrom'
        variants.append(variant)
        for variant in variants:
            self.frontend = variant
            self.assertRaises(exception.DeviceMutationConflict,
                self.transition)

    def test_schema1_requires_observed_current_not_bios_inference(self):
        self.topology['schema_version'] = 1
        self.topology['machine'] = {}
        self.assertEqual(self.current, self.transition().desired)
        self.current = None
        self.assertRaises(exception.DeviceMutationConflict, self.transition)

    def test_replace_preserves_firmware_origin_and_does_not_apply_defaults(
            self):
        self.current['os']['loader'] = dict(path='/firmware/loader',
            attributes={'type': 'pflash', 'readonly': 'yes'})
        self.current['os']['nvram'] = dict(path='/nvram/instance',
            attributes={'template': '/firmware/template', 'format': 'raw'})
        self.current['origin'] = dict(instance_uuid=uuids.instance,
                                     host='compute1', node='node1')
        self.set_policy([dict(device_type='disk', device_id='root')])
        result = self.transition()
        self.assertEqual(self.current['origin'], result.desired['origin'])
        for key in ('loader', 'nvram', 'features', 'firmware'):
            self.assertEqual(self.current['os'][key],
                             result.desired['os'][key])

    def test_clear_removes_obsolete_explicit_device_orders(self):
        self.current['os']['boot'] = []
        self.current['devices'] = [dict(identity='disk:vda', order=8)]
        self.set_policy([])
        result = self.transition()
        self.assertEqual([], result.desired['devices'])
        self.assertEqual(['network', 'hd'], result.desired['os']['boot'])
        self.assertEqual([dict(identity='disk:vda', order=8)],
                         result.current['devices'])

    def test_historical_attachment_replacement_keeps_stable_policy(self):
        self.add_bdm()
        self.set_policy([self.frontend[-1]['device']])
        self.snapshot['policy']['binding'][0]['identity'][
            'attachment_id'] = uuids.historical_attachment
        self.assertEqual('replace', self.transition().mode)


class SchemaPromotionTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.virt.libvirt import lun_topology
        self.xml = fixture.XML
        machine, devices, pci, usb = lun_topology._snapshot(self.xml)
        self.source = dict(instance_uuid=fixture.UUID, schema_version=1,
            revision=7, machine=dict(machine, pci_controllers=pci,
                                    usb_controllers=usb),
            controllers=[], allocations={}, preserved_devices=list(
                devices.values()), boot_policy_anchor=None)
        self.boot = lun_boot.capture(etree.fromstring(self.xml), [])
        self.binding = dict(token_id=uuids.power, owner_generation=2,
            topology_revision=7, instance_uuid=fixture.UUID, live_id=10)
        self.live = dict(view='live', read_id=uuids.live_read,
                         binding=copy.deepcopy(self.binding), xml=self.xml)
        self.config = dict(view='config', read_id=uuids.config_read,
                           binding=copy.deepcopy(self.binding), xml=self.xml)

    def promote(self):
        self.assertTrue(hasattr(lun_boot, '_promote_schema1'))
        return lun_boot._promote_schema1(self.source, self.boot, [], self.xml,
                                        self.live, self.config, self.binding)

    def test_exact_promotion_is_pure_and_preserves_every_existing_field(self):
        before = copy.deepcopy(self.source)
        result = self.promote()
        self.assertEqual(before, self.source)
        expected = copy.deepcopy(before)
        expected['schema_version'] = 2
        expected['machine']['boot'] = self.boot
        self.assertEqual(expected, result)

    def test_inactive_read_cannot_stand_in_for_live(self):
        self.live = copy.deepcopy(self.config)
        self.assertRaises(exception.DeviceMutationConflict, self.promote)

    def test_wrong_owner_run_revision_or_duplicate_read_refuses(self):
        original = copy.deepcopy(self.live)
        for key, value in (('live_id', 11), ('owner_generation', 3),
                           ('topology_revision', 8), ('token_id',
                               uuids.other)):
            self.live = copy.deepcopy(original)
            self.live['binding'][key] = value
            self.assertRaises(exception.DeviceMutationConflict, self.promote)
        self.live = copy.deepcopy(original)
        self.live['read_id'] = self.config['read_id']
        self.assertRaises(exception.DeviceMutationConflict, self.promote)

    def test_changed_addresses_or_boot_refuse(self):
        original = copy.deepcopy(self.live)
        for xml in (self.xml.replace('slot="0x03"', 'slot="0x04"'),
                    self.xml.replace('</os>', '<boot dev="network"/></os>')):
            self.live = dict(original, xml=xml)
            self.assertRaises(exception.DeviceMutationConflict, self.promote)

    def test_schema1_uefi_is_observed_and_preserved(self):
        self.xml = self.xml.replace('</os>', '<loader readonly="yes" '
            'type="pflash">/firmware/loader</loader><nvram '
            'template="/firmware/template" format="raw">/nvram/guest</nvram>'
            '</os>')
        self.boot = lun_boot.capture(etree.fromstring(self.xml), [])
        self.live['xml'] = self.xml
        self.config['xml'] = self.xml
        result = self.promote()
        self.assertEqual(self.boot, result['machine']['boot'])


class BootRemovalTest(test.NoDBTestCase):
    def test_allocation_binding_removes_boot_without_preserved_descriptor(
            self):
        from nova.virt.libvirt import lun_topology
        binding = dict(uuid=uuids.bdm, volume_id=uuids.volume,
                       device_name='/dev/sdb')
        boot = lun_boot.capture(etree.fromstring(
            '<domain><os><type>hvm</type></os><devices><disk>'
            '<target dev="sdb"/><boot order="1"/></disk></devices></domain>'),
            [binding])
        source = dict(schema_version=2, machine={'boot': boot},
            controllers=[], preserved_devices=[], allocations={uuids.volume:
                dict(bdm_uuid=uuids.bdm, volume_id=uuids.volume)},
            boot_policy_anchor={'retained': 'comparison-only'})
        result = lun_topology.release_allocation(source, uuids.volume)
        self.assertEqual([], result['machine']['boot']['devices'])
        self.assertEqual({}, result['machine']['boot']['bindings'])
        self.assertEqual(source['boot_policy_anchor'],
                         result['boot_policy_anchor'])
        self.assertEqual([dict(identity='disk:sdb', order=1)],
                         source['machine']['boot']['devices'])
