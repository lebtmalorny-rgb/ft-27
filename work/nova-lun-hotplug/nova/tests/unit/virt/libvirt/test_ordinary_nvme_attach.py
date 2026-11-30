# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite incoming attachment exclusion; no native operations."""
import copy
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception, test
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as resources
from nova.compute import volume_secret_contract as secrets


class AttachContractTest(test.NoDBTestCase):
    def record(self):
        request = dict(version=1, action='attach', source_cell_uuid=uuids.cell,
            consumer=dict(instance_uuid=uuids.instance, project_id='project',
                bdm_uuid=uuids.bdm, volume_id=uuids.volume, attachment_id=uuids.attachment),
            footprint=dict(version=1, keys=sorted([['all_host', '*'], ['md_parent', '/dev/md'], ['volume', uuids.volume]])),
            arguments=dict(mountpoint='/dev/vdb', disk_bus='virtio', device_type='disk', tag=None, origin='attach'))
        correlation = dict(version=1, kind='incoming_bdm', bdm_uuid=uuids.bdm,
            volume_id=uuids.volume, attachment_id=uuids.attachment)
        record = dict(id=uuids.operation, kind='ordinary_nvme_attach', flow_version=1,
            instance_uuid=uuids.instance, project_id='project', request=request,
            request_hash=common.digest(request), admitted_host='compute1', admission_generation=1,
            revision=1, owner_generation=1, owner_role='compute', owner_id=uuids.executor,
            owner_host='compute1', status='running', closed_at=None, phase_results={},
            action_receipts=dict(ordinary_nvme_attach=correlation))
        intent = dict(version=1, action='attach', request=copy.deepcopy(request), correlation=copy.deepcopy(correlation))
        grant = dict(id=uuids.grant, token_id=record['id'], phase='legacy_nvme_attach',
            seal_hash=common.digest(intent), revision=1, owner_generation=1)
        record['phases'] = dict(legacy_nvme_attach=dict(state='DISPATCHED', intent=intent,
            hash=common.digest(intent), grant=grant))
        return record

    def confirm(self, record, output):
        state = record['phases']['legacy_nvme_attach']; state['state'] = 'CONFIRMED'
        record['phase_results']['legacy_nvme_attach'] = dict(output=output,
            output_hash=common.digest(output), seal_hash=state['hash'],
            grant=copy.deepcopy(state['grant']), dispatch_revision=1, owner_generation=1)

    def test_incoming_discovery_and_closed_unknown_exclude_host_and_volume(self):
        record = self.record()
        self.assertEqual(({uuids.volume}, False), secrets.exclusion(record))
        value, = resources.pending(record)
        resources.validate(value)
        self.assertEqual(5, value['version'])
        self.assertEqual('attach', value['slot'])
        self.assertTrue(resources.overlap(value, value))
        record['status'], record['closed_at'] = 'failed', 'closed'
        record['phases']['legacy_nvme_attach']['state'] = 'UNKNOWN'
        self.assertEqual([value], resources.pending(record))
        self.assertEqual(({uuids.volume}, False), secrets.exclusion(record))

    def test_forged_not_nvme_receipt_cannot_release_potential_exclusion(self):
        record = self.record()
        self.confirm(record, dict(version=1, completed=True, disposition='not_nvme', protocol='nvmeof'))
        self.assertRaises(exception.DeviceMutationConflict, resources.pending, record)
        self.assertRaises(exception.DeviceMutationConflict, secrets.exclusion, record)

    def test_current_reader_accepts_bound_v5_and_rejects_duplicate_slot(self):
        from nova import context, objects
        from nova.compute import ordinary_md_runtime as runtime
        record = self.record()
        value, = resources.pending(record)
        reply = dict(version=1, host='compute1', cell_uuid=uuids.cell, reservations=[value])
        reader = runtime.Reader(context.get_admin_context(), 'compute1')
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_md_reservations', return_value=reply):
            reader.refresh()
            self.assertEqual([value], reader.values)
            reply['reservations'].append(copy.deepcopy(value))
            self.assertRaises(exception.DeviceMutationConflict, reader.refresh)

    def test_same_grant_forged_invocation_cannot_acknowledge_incoming_owner(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup, ordinary_md_runtime as runtime
        record = self.record(); phase = record['phases']['legacy_nvme_attach']
        scope = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        state = runtime.State(); state.register('compute1', record, scope)
        output = dict(version=1, completed=True, disposition='not_nvme', protocol='iscsi')
        scope.run(lambda: output)
        self.confirm(record, output)
        self.assertRaises(exception.DeviceMutationConflict, state.require_host_available, 'compute1')
        forged = lun_startup.Invocation(SimpleNamespace(record=record), phase['grant'], phase['intent'])
        forged.run(lambda: output)
        self.assertRaises(exception.DeviceMutationConflict, state.acknowledge, 'compute1', record, forged, output)
        self.assertTrue(state.pending_instance('compute1', uuids.instance))
        state.acknowledge('compute1', record, scope, output)
        state.require_host_available('compute1')

    def test_staged_bdm_does_not_release_until_exact_attached_confirmation(self):
        from nova.compute import ordinary_nvme_attach as contract
        record = self.record()
        phase = record['phases'][contract.PHASE]
        attached = dict(version=1, completed=True, disposition='attached', protocol='nvmeof')
        self.assertRaises(exception.DeviceMutationConflict, contract.validate_output, record, attached)
        record['revision'] = 2
        record['action_receipts'][contract.STAGED] = dict(version=1, grant=copy.deepcopy(phase['grant']),
            bdm_uuid=uuids.bdm, volume_id=uuids.volume, attachment_id=uuids.attachment,
            mountpoint='/dev/vdb', volume_size=1, revision=2)
        self.assertTrue(resources.pending(record))
        self.assertEqual(({uuids.volume}, False), secrets.exclusion(record))
        self.assertRaises(exception.DeviceMutationConflict, contract.validate_output, record,
            dict(version=1, completed=True, disposition='not_nvme', protocol='iscsi'))
        for field, value in (('bdm_uuid', uuids.other), ('attachment_id', uuids.other),
                ('mountpoint', '/dev/vdc'), ('revision', 1), ('volume_size', -1)):
            bad = copy.deepcopy(record); bad['action_receipts'][contract.STAGED][field] = value
            self.assertRaises(exception.DeviceMutationConflict, resources.pending, bad)
        self.confirm(record, attached)
        self.assertEqual([], resources.pending(record))
        self.assertEqual((set(), False), secrets.exclusion(record))


class IncomingGuestProofTest(test.NoDBTestCase):
    def fixture(self):
        from lxml import etree
        before = '<domain type="kvm"><uuid>%s</uuid><name>instance</name><devices><interface type="bridge"><source bridge="br0"/><alias name="ua-net"/></interface></devices></domain>' % uuids.instance
        conf = '<disk type="block" device="disk"><driver name="qemu" type="raw"/><source dev="/dev/nvme4n2"/><target dev="vdb" bus="virtio"/><serial>provider-original</serial></disk>'
        after = {}
        for scope in ('config', 'live'):
            root, disk = etree.fromstring(before), etree.fromstring(conf)
            etree.SubElement(disk, 'address', type='pci', domain='0x0000', bus='0x00', slot='0x04', function='0x0')
            etree.SubElement(disk, 'alias', name='virtio-disk1')
            if scope == 'live': disk.find('source').set('index', '17')
            root.find('devices').append(disk)
            after[scope] = etree.tostring(root).decode()
        return dict(config=before, live=before), conf, after

    def test_owned_addition_keeps_actual_live_index_and_full_other_frontend(self):
        from nova.virt.libvirt import ordinary_nvme_attach
        before, conf, after = self.fixture()
        proof = ordinary_nvme_attach.AttachmentProof(uuids.instance, '/dev/vdb', before, conf)
        result = proof.verify(after)
        self.assertEqual({'config', 'live'}, set(result))
        self.assertNotEqual(result['config'], result['live'])
        changed = dict(after, live=after['live'].replace('bridge="br0"', 'bridge="foreign"'))
        self.assertRaises(exception.DeviceMutationConflict, proof.verify, changed)

    def test_source_serial_index_and_selected_uniqueness_cannot_be_substituted(self):
        from nova.virt.libvirt import ordinary_nvme_attach
        before, conf, after = self.fixture()
        proof = ordinary_nvme_attach.AttachmentProof(uuids.instance, '/dev/vdb', before, conf)
        for old, new in (('/dev/nvme4n2', '/dev/nvme8n1'), ('provider-original', 'foreign'),
                         ('index="17"', 'index="0"'), ('</devices>', after['live'].split('<disk', 1)[1].split('</disk>', 1)[0].join(('<disk', '</disk></devices>')))):
            changed = dict(after, live=after['live'].replace(old, new))
            self.assertRaises(exception.DeviceMutationConflict, proof.verify, changed)


class IncomingPrivateBoundaryTest(test.NoDBTestCase):
    def test_foreign_private_save_owner_is_fixed_incomplete_before_normal_save(self):
        from nova.virt import block_device
        bdm = dict.__new__(block_device.DriverVolumeBlockDevice)
        bdm._ordinary_nvme_attach = object()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, bdm.save)
