# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import copy
from unittest import mock

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import device_mutation_contract as contract
from nova.db.main import api as db
from nova.db.main import lun_hotplug
from nova.db.main import models
from nova import context
from nova import exception
from nova import objects
from nova import test
from nova.tests.unit.db.main import test_device_mutation as old

REQUEST = dict(old.REQUEST, version=2, disk_bus=None, device_type=None,
               multiattach=False, boot_index=None, guest_format=None)
BASELINE = dict(version=1, instance_uuid=uuids.instance,
                topology_revision=None, topology_hash=None, scopes=['config'],
                snapshot=dict(machine=dict(uuid=uuids.instance,
                    domain_type='kvm', arch='x86_64', type='pc-i440fx-8.2'),
                    devices={}, pci_controllers=[], usb_controllers=[]))


class DeviceMutationV2Test(test.TestCase):
    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute',
            version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None,
            root_device_name='/dev/vda'))

    repo = old.DeviceMutationTest.repo
    get = old.DeviceMutationTest.get
    owner = old.DeviceMutationTest.owner
    action = old.DeviceMutationTest.action
    handoff = old.DeviceMutationTest.handoff
    revoke = old.DeviceMutationTest.revoke
    lun = old.DeviceMutationTest.lun

    def begin(self, **kwargs):
        kwargs.setdefault('request', REQUEST)
        return old.DeviceMutationTest.begin(self, **kwargs)

    def reserve(self):
        row, unused = self.begin()
        row = self.handoff(row)
        args = dict(bdm_uuid=uuids.bdm, device_name='/dev/vdb')
        row = self.action(row, 'seal', phase='reserve_bdm', intent=args)
        return self.action(row, 'apply_local', phase='reserve_bdm',
                           intent=args)

    def dispatched(self):
        row = self.handoff(self.reserve(), 'api', 'reserve_attachment')
        args = dict(volume_id=uuids.volume, bdm_uuid=uuids.bdm)
        row = self.action(row, 'seal', phase='attachment_create', intent=args)
        row, grant = self.action(row, 'dispatch', phase='attachment_create',
            intent_hash=row['phases']['attachment_create']['hash'])
        ids = dict(args, attachment_id=uuids.attachment)
        row = self.action(row, 'confirm', grant=grant, result=ids)
        row = self.action(row, 'seal', phase='bind_attachment', intent=ids)
        row = self.action(row, 'apply_local', phase='bind_attachment',
                          intent=ids)
        row = self.handoff(row, 'compute', 'attach')
        intent = dict(ids, bdm_before=dict(connection_info=None,
                                           volume_size=None),
                      baseline=copy.deepcopy(BASELINE))
        # Fixture explicitly uses a stopped guest with config-only scope.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance).update({'vm_state': 'stopped'})
        row = self.action(row, 'seal', phase='compute_volume_attach',
                          intent=intent)
        return self.action(row, 'dispatch', phase='compute_volume_attach',
            intent_hash=row['phases']['compute_volume_attach']['hash'])

    def write(self, row, original_grant, **changes):
        args = dict(grant=original_grant, bdm_uuid=uuids.bdm,
                    volume_id=uuids.volume,
                    attachment_id=uuids.attachment,
                    connection_info={'serial': uuids.volume, 'data': {}},
                    volume_size=4)
        args.update(changes)
        return self.action(row, 'write_volume_attach_state', **args)

    def bdm(self):
        return db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)[0]

    def test_flow2_reservation_retains_nullable_legacy_defaults(self):
        row = self.reserve()
        self.assertEqual(2, row['flow_version'])
        bdm = self.bdm()
        self.assertIsNone(bdm.boot_index)
        self.assertIsNone(bdm.disk_bus)
        self.assertIsNone(bdm.device_type)
        self.assertIsNone(bdm.guest_format)
        self.assertFalse(bdm.delete_on_termination)

    def test_local_receipt_preserves_grant_and_exact_replay(self):
        row, grant = self.dispatched()
        saved = self.write(row, grant)
        phase = saved['phases']['compute_volume_attach']
        self.assertEqual('DISPATCHED', phase['state'])
        self.assertEqual(grant, phase['grant'])
        receipt = phase['local_receipts']['bdm_connected']
        self.assertEqual(row['revision'], receipt['before_revision'])
        self.assertEqual(row['revision'] + 1, receipt['committed_revision'])
        self.assertEqual(saved, self.write(row, grant))
        self.assertEqual(saved, self.write(saved, grant))
        self.assertEqual(4, self.bdm().volume_size)
        self.assertEqual(uuids.volume,
                         jsonutils.loads(self.bdm().connection_info)['serial'])
        for changes in (dict(volume_size=5), dict(bdm_uuid=uuids.other),
                        dict(attachment_id=uuids.other),
                        dict(connection_info={'wrong': True}),
                        dict(grant=dict(grant, id=uuids.other))):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.write, saved, grant, **changes)
        self.assertEqual(saved, self.get())
        self.assertRaises(exception.DeviceMutationConflict, self.revoke, saved)
        self.assertRaises(exception.LunHotplugConflict, self.lun)
        unknown = self.action(saved, 'mark_unknown', grant=grant,
                              reason_code='helper_uncertain')
        self.assertEqual('UNKNOWN', unknown['phases'][
            'compute_volume_attach']['state'])
        self.assertRaises(exception.DeviceMutationConflict, self.write,
                          unknown, grant)

    def test_local_write_and_receipt_rollback_together(self):
        row, grant = self.dispatched()
        cas = self.repo._cas

        def abort(*args, **kwargs):
            cas(*args, **kwargs)
            raise RuntimeError('injected transaction abort')

        with mock.patch.object(self.repo, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self.write, row, grant)
        self.assertEqual(row, self.get())
        self.assertIsNone(self.bdm().connection_info)
        self.assertIsNone(self.bdm().volume_size)

    def test_receipt_chain_corruption_and_unrelated_revision_reject(self):
        row, grant = self.dispatched()
        saved = self.write(row, grant)
        for change in ('before_revision', 'input_hash', 'extra', 'revision'):
            broken = copy.deepcopy(saved)
            receipt = broken['phases']['compute_volume_attach'][
                'local_receipts']['bdm_connected']
            if change == 'extra':
                broken['phases']['compute_volume_attach'][
                    'local_receipts']['other'] = copy.deepcopy(receipt)
            elif change == 'revision':
                broken['revision'] += 1
            else:
                receipt[change] = 'wrong'
            # Deliberate external-corruption fixture, not a supported writer.
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                self.context.session.query(models.InstanceDeviceMutation
                    ).filter_by(id=uuids.token).update(dict(
                        phases=jsonutils.dumps(broken['phases']),
                        revision=broken['revision']))
            self.assertRaises(exception.DeviceMutationConflict, self.action,
                              broken, 'mark_unknown', grant=grant,
                              reason_code='uncertain')
        self.assertEqual(grant['revision'], row['revision'])

    def test_bdm_preimage_and_aba_reject_local_write(self):
        row, grant = self.dispatched()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.BlockDeviceMapping).filter_by(
                uuid=uuids.bdm).update({'attachment_id': uuids.other})
        self.assertRaises(exception.DeviceMutationConflict, self.write,
                          row, grant)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.BlockDeviceMapping).filter_by(
                uuid=uuids.bdm).update({'attachment_id': uuids.attachment})
        db.instance_update(self.context, uuids.instance, {'host': 'other'})
        db.instance_update(self.context, uuids.instance, {'host': 'compute1'})
        self.assertRaises(exception.DeviceMutationConflict, self.write,
                          self.get(), grant)

    def test_flow2_missing_reservation_semantics_reject_before_admission(self):
        for name in ('disk_bus', 'multiattach', 'boot_index', 'guest_format'):
            request = dict(REQUEST)
            del request[name]
            self.assertRaises(exception.DeviceMutationConflict, self.begin,
                              request=request)
        self.assertEqual([], self.repo.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'))

    def completed(self, managed=False, usb_port=None, usb_disk=False):
        from nova.virt.libvirt import device_mutation as descriptors
        from nova.tests.unit.virt.libvirt import (
            test_device_mutation as fixture)
        from nova.tests.unit.virt.libvirt import (
            test_lun_topology as xmlfixture)
        xml = xmlfixture.XML.replace(xmlfixture.UUID, uuids.instance)
        if usb_port is not None:
            endpoint = ('<input type="tablet" bus="usb">'
                        '<address type="usb" bus="0" port="%s"/></input>' %
                        usb_port)
            xml = xml.replace('</devices>', endpoint + '</devices>')
        disk = fixture.DISK
        if usb_disk:
            disk = disk.replace('bus="virtio"', 'bus="usb"').replace(
                'type="pci" domain="0" bus="0" slot="7" function="0"',
                'type="usb" bus="0" port="2.3"')
        topology = None
        if managed:
            snap = descriptors.snapshot(xml)
            topology = dict(instance_uuid=uuids.instance, revision=7,
                machine=dict(snap['machine'],
                    pci_controllers=snap['pci_controllers'],
                    usb_controllers=snap['usb_controllers']),
                preserved_devices=list(snap['devices'].values()),
                controllers=[], allocations={})
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                self.context.session.add(models.InstanceLunTopology(
                    instance_uuid=uuids.instance, schema_version=1, revision=7,
                    controllers='[]', allocations='{}',
                    machine=jsonutils.dumps(topology['machine']),
                    preserved_devices=jsonutils.dumps(
                        topology['preserved_devices'])))
        baseline = descriptors.capture(uuids.instance, {'config': xml},
                                       running=False, topology=topology)
        with mock.patch.dict(BASELINE, baseline, clear=True):
            row, grant = self.dispatched()
        row = self.write(row, grant)
        binding = dict(fixture.BINDING, volume_id=uuids.volume,
                       bdm_uuid=uuids.bdm, attachment_id=uuids.attachment,
                       disk_bus=None, device_type=None,
                       connection_info_hash=contract.digest(
                           {'serial': uuids.volume, 'data': {}}))
        verification = descriptors.disk_attach(baseline,
            {'config': xml.replace('</devices>', disk + '</devices>')},
            binding, fixture.SOURCE)
        result = dict(volume_id=uuids.volume, bdm_uuid=uuids.bdm,
                      attachment_id=uuids.attachment, attached=True,
                      verification=verification)
        return row, grant, result, topology

    def test_confirm_and_managed_finish_update_only_delta_once(self):
        row, grant, result, topology = self.completed(managed=True)
        row = self.action(row, 'confirm', grant=grant, result=result)
        saved = row['phase_results']['compute_volume_attach']
        self.assertEqual(grant['revision'], saved['dispatch_revision'])
        self.assertEqual(row['phases']['compute_volume_attach'][
            'local_receipts']['bdm_connected']['hash'],
            saved['local_receipt_hash'])
        final = self.action(row, 'finish', outcome='succeeded',
                            completion=result)
        self.assertEqual(final, self.action(row, 'finish', outcome='succeeded',
                                           completion=result))
        actual = lun_hotplug.get_topology(self.context, uuids.instance)
        self.assertEqual(8, actual['revision'])
        for key in ('machine', 'controllers', 'allocations'):
            self.assertEqual(topology[key], actual[key])
        self.assertEqual(topology['preserved_devices'],
                         actual['preserved_devices'][:-1])
        self.assertEqual('disk:vdb',
                         actual['preserved_devices'][-1]['identity'])
        self.assertIsNone(actual['active_operation_id'])
        self.assertEqual('succeeded', final['status'])

    def test_unmanaged_finish_does_not_create_topology(self):
        row, grant, result, unused = self.completed()
        row = self.action(row, 'confirm', grant=grant, result=result)
        self.action(row, 'finish', outcome='succeeded',
                          completion=result)
        with db.get_context_manager(self.context).reader.using(self.context):
            self.assertEqual(0, self.context.session.query(
                models.InstanceLunTopology).count())

    def test_finish_topology_receipt_closure_rollback_and_stale_bdm(self):
        row, grant, result, topology = self.completed(managed=True)
        row = self.action(row, 'confirm', grant=grant, result=result)
        cas = self.repo._cas

        def abort(*args, **kwargs):
            cas(*args, **kwargs)
            raise RuntimeError('after finish writes')
        with mock.patch.object(self.repo, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self.action, row, 'finish',
                              outcome='succeeded', completion=result)
        self.assertEqual(row, self.get())
        self.assertEqual(7, lun_hotplug.get_topology(
            self.context, uuids.instance)['revision'])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.BlockDeviceMapping).filter_by(
                uuid=uuids.bdm).update({'connection_info': '{}'})
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          row, 'finish', outcome='succeeded',
                          completion=result)
        self.assertEqual(7, lun_hotplug.get_topology(
            self.context, uuids.instance)['revision'])

    def test_partial_or_wrong_verification_cannot_confirm(self):
        row, grant, result, unused = self.completed()
        for change in ('scope', 'binding', 'hash', 'attached'):
            wrong = copy.deepcopy(result)
            if change == 'scope':
                wrong['verification']['scopes'] = ['live']
            elif change == 'binding':
                wrong['verification']['binding']['volume_id'] = uuids.other
            elif change == 'hash':
                wrong['verification']['result_hash'] = 'a' * 64
            else:
                wrong['attached'] = False
            self.assertRaises(exception.DeviceMutationConflict, self.action,
                              row, 'confirm', grant=grant, result=wrong)
        self.assertEqual('DISPATCHED', self.get()['phases'][
            'compute_volume_attach']['state'])

    def test_stale_reservation_candidate_loses_without_renaming(self):
        row, unused = self.begin()
        first = self.handoff(row)
        row, unused = self.begin(token_id=uuids.token2,
            request=dict(REQUEST, volume_id=uuids.volume2))
        second = self.handoff(row)
        args1 = dict(bdm_uuid=uuids.bdm, device_name='/dev/vdb')
        args2 = dict(bdm_uuid=uuids.bdm2, device_name='/dev/vdb')
        first = self.action(first, 'seal', phase='reserve_bdm', intent=args1)
        second = self.action(second, 'seal', phase='reserve_bdm', intent=args2)
        self.action(first, 'apply_local', phase='reserve_bdm', intent=args1)
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          second, 'apply_local', phase='reserve_bdm',
                          intent=args2)
        self.assertEqual(second, self.get(uuids.token2))
        self.assertEqual('/dev/vdb', self.bdm().device_name)
        self.assertEqual(1, len(db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)))

    def test_return_host_cannot_be_replaced_by_current_owner(self):
        row = self.reserve()
        self.assertEqual('api1', row['handoff']['return_host'])
        self.assertRaises(exception.DeviceMutationConflict, self.action, row,
            'handoff', next_role='api', next_host='other',
            next_step='reserve_attachment')
        self.assertEqual(row, self.get())

    def test_stale_topology_after_receipt_cannot_confirm(self):
        row, grant, result, topology = self.completed(managed=True)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=uuids.instance).update({'revision': 8})
        self.assertRaises(exception.DeviceMutationConflict, self.action,
                          row, 'confirm', grant=grant, result=result)
        self.assertEqual(row, self.get())

    def test_rehashed_invalid_descriptor_cannot_complete(self):
        row, grant, result, unused = self.completed()
        baseline = row['phases']['compute_volume_attach']['intent'][
            'arguments']['baseline']
        existing = next(d for d in baseline['snapshot']['devices'].values()
                        if d['identity'].startswith('interface:'))
        for address in ({}, existing['address']):
            wrong = copy.deepcopy(result)
            wrong['verification']['delta']['address'] = address
            after = copy.deepcopy(baseline['snapshot'])
            after['devices']['disk:vdb'] = wrong['verification']['delta']
            wrong['verification']['result_hash'] = contract.digest(after)
            self.assertRaises(exception.DeviceMutationConflict, self.action,
                              row, 'confirm', grant=grant, result=wrong)
        self.assertEqual(row, self.get())

    def test_managed_finish_preserves_usb_endpoint(self):
        row, grant, result, topology = self.completed(
            managed=True, usb_port='1')
        row = self.action(row, 'confirm', grant=grant, result=result)
        self.action(row, 'finish', outcome='succeeded', completion=result)
        actual = lun_hotplug.get_topology(self.context, uuids.instance)
        self.assertEqual(topology['preserved_devices'],
                         actual['preserved_devices'][:-1])
        tablet = next(d for d in actual['preserved_devices']
                      if d['identity'] == 'input:tablet:usb')
        self.assertEqual('1', tablet['address']['port'])
        self.assertEqual(8, actual['revision'])

    def test_managed_usb_disk_nested_port_finish_roundtrip(self):
        from nova.virt.libvirt import device_mutation as descriptors
        from nova.virt.libvirt import lun_topology as frontend
        row, grant, result, topology = self.completed(
            managed=True, usb_port='1.2', usb_disk=True)
        row = self.action(row, 'confirm', grant=grant, result=result)
        self.action(row, 'finish', outcome='succeeded', completion=result)
        actual = lun_hotplug.get_topology(self.context, uuids.instance)
        restored = descriptors.saved_snapshot(actual)
        tablet = restored['devices']['input:tablet:usb']
        disk = restored['devices']['disk:vdb']
        self.assertEqual('1.2', tablet['address']['port'])
        self.assertEqual('2.3', disk['address']['port'])
        self.assertTrue(frontend._same_device(disk,
                                             result['verification']['delta']))
        self.assertEqual(topology['preserved_devices'],
                         actual['preserved_devices'][:-1])
        self.assertEqual(8, actual['revision'])
