# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Actual cell journal/BDMs/adapter with stateful external peers."""
import copy
import importlib
import tempfile
from types import SimpleNamespace
from unittest import mock

from lxml import etree
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import manager
from nova import context
from nova.db.main import api as db
from nova.db.main import lun_hotplug as repository
from nova.db.main import models
from nova import exception
from nova import objects
from nova import test
from nova.tests import fixtures
from nova.tests.unit.virt.libvirt import test_lun_hotplug as native_test
from nova.virt.libvirt import guest
from nova.virt.libvirt import lun_hotplug as native
from nova.virt.libvirt import lun_topology
from nova.virt.libvirt.volume import fibrechannel
from nova.volume import cinder

UUID = native_test.UUID
VOLUME = native_test.VOLUME
REQUEST = dict(version=1, device_type='lun', disk_bus='scsi',
               delete_on_termination=False, device=None, tag=None)


@db.pick_context_manager_writer
def _corrupt_instance(context, instance_uuid, values):
    # External-drift fixture. Generic DB updates now prevent these ownership
    # changes; the executor must still reject externally corrupted state.
    context.session.query(models.Instance).filter_by(
        uuid=instance_uuid).update(values, synchronize_session=False)


class Domain:
    def __init__(self, events):
        self.xml = {0: native_test.XML, 2: native_test.XML}
        self.events = events
        self.running = True

    def UUIDString(self):
        return UUID

    def info(self):
        return (1 if self.running else 3, 0, 0, 0, 0)

    def isPersistent(self):
        return 1

    def XMLDesc(self, flags=0):
        return self.xml[flags]

    def attachDeviceFlags(self, xml, flags):
        node = etree.fromstring(xml.encode())
        scope = 'live' if flags == 1 else 'config'
        self.events.append(node.tag + '_' + scope)
        key = 0 if flags == 1 else 2
        root = etree.fromstring(self.xml[key].encode())
        root.find('devices').append(node)
        self.xml[key] = etree.tostring(root, encoding='unicode')

    def detachDeviceFlags(self, xml, flags):
        node = etree.fromstring(xml.encode())
        scope = 'live' if flags == 1 else 'config'
        self.events.append('detach_' + node.tag + '_' + scope)
        key = 0 if flags == 1 else 2
        root = etree.fromstring(self.xml[key].encode())
        for current in root.find('devices'):
            if (current.find('alias') is not None and
                    current.find('alias').get('name') ==
                    node.find('alias').get('name')):
                root.find('devices').remove(current)
        self.xml[key] = etree.tostring(root, encoding='unicode')


class Cinder:
    def __init__(self, events):
        self.events = events
        self.records = {}
        self.volume = dict(id=VOLUME, project_id='project',
                           volume_type_id=uuids.type, encrypted=False,
                           multiattach=False, attachments=[],
                           status='available')
        self.connection = dict(driver_volume_type='fibre_channel',
                               target_wwn=[native_test.WWPN], target_lun=7)

    def get_lun_volume(self, context, volume_id):
        return copy.deepcopy(dict(self.volume, id=volume_id))

    def translated(self, record):
        return cinder._translate_attachment_ref(copy.deepcopy(record))

    def attachment_get_all(self, context, volume_id=None):
        return [self.translated(r) for r in self.records.values()
                if r['volume_id'] == volume_id]

    def attachment_get(self, context, attachment_id):
        if attachment_id not in self.records:
            raise exception.VolumeAttachmentNotFound(
                attachment_id=attachment_id)
        return self.translated(self.records[attachment_id])

    def attachment_create_once(self, context, volume_id, instance_id,
                               connector=None, mountpoint=None):
        self.events.append('attachment_create')
        ident = uuids.attachment
        self.records[ident] = dict(id=ident, volume_id=volume_id,
                                   instance=instance_id, status='reserved',
                                   attach_mode='rw', connection_info={})
        return self.translated(self.records[ident])

    def attachment_update_once(self, context, attachment_id, connector,
                               mountpoint=None):
        self.events.append('attachment_update')
        record = self.records[attachment_id]
        record.update(status='attaching',
                      connection_info=copy.deepcopy(self.connection))
        return self.translated(record)

    def attachment_complete_once(self, context, attachment_id):
        self.events.append('attachment_complete')
        self.records[attachment_id]['status'] = 'attached'
        self.volume['status'] = 'in-use'
        self.volume['attachments'] = [{'attachment_id': attachment_id}]

    def attachment_delete_once(self, context, attachment_id):
        self.events.append('attachment_delete')
        del self.records[attachment_id]
        self.volume['status'] = 'available'
        self.volume['attachments'] = []


class LunExecutorFixture:
    def setUp(self):
        super().setUp()
        self.useFixture(fixtures.LibvirtFixture())
        lock_dir = tempfile.TemporaryDirectory()
        self.addCleanup(lock_dir.cleanup)
        self.flags(lock_path=lock_dir.name, group='oslo_concurrency')
        self.flags(enable_lun_hotplug=True, device_mutation_enabled=True,
                   lun_hotplug_allowed_volume_type_ids=[uuids.type],
                   group='compute')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute',
            version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(
            uuid=UUID, project_id='project', user_id='user', host='compute1',
            vm_state='active', task_state=None, root_device_name='/dev/sda',
            root_gb=1, ephemeral_gb=0, config_drive='',
            system_metadata={'image_hw_machine_type': 'pc'}))
        flavor = objects.Flavor(name='small', flavorid='small', memory_mb=512,
            vcpus=1, root_gb=1, ephemeral_gb=0, swap=0, extra_specs={})
        db.instance_extra_update_by_uuid(self.context, UUID, {'flavor':
            jsonutils.dumps({'cur': flavor.obj_to_primitive(),
                             'old': None, 'new': None})})
        db.virtual_interface_create(self.context, dict(uuid=uuids.port,
            instance_uuid=UUID, address='52:54:00:00:00:01', network_id=1))
        self.instance = objects.Instance.get_by_uuid(
            self.context, UUID, expected_attrs=['system_metadata'])
        from nova.tests.unit.compute import test_lun_firmware_inputs
        test_lun_firmware_inputs.bind_test_cell(self, UUID)
        self.events = []
        self.domain = Domain(self.events)
        self.volume_api = Cinder(self.events)
        self.connected = False
        self.manager = object.__new__(manager.ComputeManager)
        self.manager.host = 'compute1'
        # The domain peer is not an installed driver class; full qualification
        # is covered separately while NativeAdapter still checks connectors.
        self.manager.require_device_mutation_contract = (
            lambda context, family, version: version)
        self.manager.volume_api = self.volume_api
        self.driver = mock.Mock()
        self.manager.driver = self.driver
        self.driver.capabilities = {'supports_lun_hotplug': True}
        self.driver._host.get_guest.return_value = guest.Guest(self.domain)
        self.driver.get_lun_hotplug_adapter.side_effect = (
            lambda instance: native.NativeAdapter(self.driver, instance))
        self.driver.get_volume_connector.return_value = {'host': 'compute1'}
        self.driver.get_device_name_for_instance.side_effect = (
            lambda instance, bdms, bdm: bdm.device_name or '/dev/sdb')
        backend = object.__new__(fibrechannel.LibvirtFibreChannelVolumeDriver)
        backend.host = mock.Mock()
        backend.host.find_secret.return_value = None
        self.driver._get_volume_config.side_effect = (
            lambda instance, ci, di, image_meta=None:
                backend.get_config(ci, di))
        self.driver._get_volume_driver.return_value = SimpleNamespace(
            connect_volume=self.connect, disconnect_volume=self.disconnect)
        if getattr(self, '_owned_factory_peer', True):
            self.stub_out(
                'nova.virt.libvirt.scsi_transport.volume_driver',
                lambda host, scope, ci: self.driver._get_volume_driver(ci),
            )
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_device',
                      self.inspect)
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.'
                      'observe_connection', self.inventory)

        backing = mock.patch.object(native.identity, 'inspect_backing',
                                    side_effect=self.inspect_backing)
        backing.start()
        self.addCleanup(backing.stop)

    def inspect_backing(self, path, kind):
        if path == '/var/lib/nova/root.raw' and kind == 'file':
            return {'wwids': ['3' + '1' * 32]}
        if path == '/dev/mapper/test-lun' and kind == 'block':
            return {'wwids': [native_test.WWID]}
        raise exception.LunHotplugUnsupported()

    def connect(self, ci, instance):
        self.events.append('connect')
        self.connected = True
        ci['data']['device_path'] = '/dev/mapper/test-lun'

    def disconnect(self, ci, instance, force=False):
        self.assertFalse(force)
        self.events.append('disconnect')
        self.connected = False

    def inspect(self, path, expected, saved_wwid=None):
        if (not self.connected or path != '/dev/mapper/test-lun' or
                expected != {'protocol': 'fibre_channel', 'paths': [
                    {'target': native_test.WWPN, 'lun': 7}]} or
                saved_wwid not in (None, native_test.WWID)):
            raise exception.LunHotplugConflict()
        return dict(protocol='fibre_channel', wwid=native_test.WWID,
                    paths=[dict(target=native_test.WWPN, lun=7)],
                    multipath=True)

    def inventory(self, expected, saved_wwid):
        return {'state': 'CONNECTED' if self.connected else 'ABSENT'}


class LunExecutorTest(LunExecutorFixture, test.TestCase):
    def attached_detach(self, request=None):
        attached = self.admit()
        self.assertEqual('succeeded', self.execute(attached)['status'])
        # A later attach also captures this managed disk as a preserved
        # descriptor. Exercise that real topology form without another LUN.
        topology = repository.get_topology(self.context, UUID)
        _, devices, _, _ = lun_topology._snapshot(self.domain.xml[0])
        with db.get_context_manager(self.context).writer.using(self.context):
            from nova.db.main import models
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=UUID).update({
                    'preserved_devices': jsonutils.dumps(
                        list(devices.values()))})
        self.events.clear()
        op, replay = repository.admit(
            self.context, UUID, 'project', VOLUME, 'detach',
            {'version': 1} if request is None else request, uuids.detach_key,
            'compute1', 'volume_hotplug')
        return op, topology

    def test_detach_success_with_feature_disabled_retains_controller(self):
        op, original = self.attached_detach()
        self.flags(enable_lun_hotplug=False,
                   lun_hotplug_allowed_volume_type_ids=[], group='compute')
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertEqual(['detach_disk_live', 'detach_disk_config',
                          'disconnect', 'attachment_delete'], self.events)
        topology = repository.get_topology(self.context, UUID)
        self.assertEqual({}, topology['allocations'])
        self.assertEqual(original['controllers'], topology['controllers'])
        self.assertFalse(any(d['alias'] == 'ua-' + VOLUME
                             for d in topology['preserved_devices']))
        self.assertIsNone(topology['active_operation_id'])
        self.assertFalse(self.connected)
        self.assertEqual({}, self.volume_api.records)
        self.assertEqual(0, len(objects.BlockDeviceMappingList.
                               get_by_instance_uuid(self.context, UUID)))
        for xml in self.domain.xml.values():
            self.assertNotIn('ua-' + VOLUME, xml)
            self.assertIn(original['controllers'][0]['alias'], xml)
        before = copy.deepcopy(self.events)
        self.execute(op)
        self.assertEqual(before, self.events)

    def test_reject_detach(self):
        self.assertRaises(exception.LunHotplugConflict, self.admit,
                          request={'version': 1}, kind='detach')
        self.assertEqual([], self.events)
        self.assertEqual(0, len(
            objects.BlockDeviceMappingList.get_by_instance_uuid(
                self.context, UUID)))
        self.assertIsNone(db.instance_get_by_uuid(self.context, UUID).task_state)
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.context, UUID)

    def test_detach_other_volume_preserves_managed_lun(self):
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        before = repository.get_topology(self.context, UUID)
        bdms = self.bdm().obj_to_primitive()
        records = copy.deepcopy(self.volume_api.records)
        xml = dict(self.domain.xml)
        self.events.clear()
        with db.get_context_manager(self.context).reader.using(self.context):
            count = self.context.session.query(
                models.VolumeHotplugOperation).filter_by(
                    instance_uuid=UUID).count()
        self.assertRaises(exception.LunHotplugConflict, repository.admit,
            self.context, UUID, 'project', uuids.other_volume, 'detach',
            {'version': 1}, uuids.detach_key, 'compute1', 'volume_hotplug')
        self.assertEqual(before, repository.get_topology(self.context, UUID))
        self.assertEqual(bdms, self.bdm().obj_to_primitive())
        self.assertEqual(records, self.volume_api.records)
        self.assertEqual(xml, self.domain.xml)
        self.assertEqual([], self.events)
        self.assertIsNone(db.instance_get_by_uuid(self.context, UUID).task_state)
        with db.get_context_manager(self.context).reader.using(self.context):
            self.assertEqual(count, self.context.session.query(
                models.VolumeHotplugOperation).filter_by(
                    instance_uuid=UUID).count())

    def test_malformed_managed_detach_preserves_attached_state(self):
        op, unused = self.attached_detach(request=copy.deepcopy(REQUEST))
        before = repository.get_topology(self.context, UUID)
        bdm = self.bdm().obj_to_primitive()
        records = copy.deepcopy(self.volume_api.records)
        xml = dict(self.domain.xml)
        result = self.execute(op)
        self.assertEqual('failed', result['status'])
        after = repository.get_topology(self.context, UUID)
        for field in ('controllers', 'allocations', 'machine',
                      'preserved_devices', 'boot_policy_anchor'):
            self.assertEqual(before[field], after[field])
        self.assertIsNone(after['active_operation_id'])
        self.assertEqual(bdm, self.bdm().obj_to_primitive())
        self.assertEqual(records, self.volume_api.records)
        self.assertEqual(xml, self.domain.xml)
        self.assertEqual([], self.events)
        self.assertTrue(self.connected)

    def test_completed_detach_replays_after_allocation_removed(self):
        op, unused = self.attached_detach()
        completed = self.execute(op)
        self.assertEqual('succeeded', completed['status'])
        self.assertEqual({}, repository.get_topology(
            self.context, UUID)['allocations'])
        saved = repository.get_operation(self.context, op['id'])
        self.events.clear()
        actual, replay = repository.admit(
            self.context, UUID, 'project', VOLUME, 'detach', {'version': 1},
            uuids.detach_key, 'compute1', 'volume_hotplug')
        self.assertTrue(replay)
        self.assertEqual(saved, actual)
        self.assertEqual(completed, self.execute(actual))
        self.assertEqual([], self.events)
        self.assertIsNone(db.instance_get_by_uuid(self.context, UUID).task_state)

    def admit(self, request=None, kind='attach'):
        op, replay = repository.admit(
            self.context, UUID, 'project', VOLUME, kind,
            REQUEST if request is None else request, uuids.key,
            'compute1', 'volume_hotplug')
        return op

    def executor(self):
        self.assertIsNotNone(
            importlib.util.find_spec('nova.compute.lun_hotplug'))
        module = importlib.import_module('nova.compute.lun_hotplug')
        return module.Executor(self.manager)

    def execute(self, op):
        return self.executor().execute(self.context, op['id'], self.instance)

    def operation(self, op):
        return repository.get_operation(self.context, op['id'])

    def bdm(self):
        return objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, VOLUME, UUID)

    def test_success_uses_actual_adapter_bdm_and_translated_attachments(self):
        op = self.admit()
        result = self.execute(op)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(['attachment_create', 'controller_live',
                          'controller_config', 'attachment_update', 'connect',
                          'disk_live', 'disk_config', 'attachment_complete'],
                         self.events)
        bdm = self.bdm()
        self.assertEqual('lun', bdm.device_type)
        self.assertFalse(bdm.delete_on_termination)
        self.assertEqual(uuids.attachment, bdm.attachment_id)
        ci = jsonutils.loads(bdm.connection_info)
        self.assertEqual(VOLUME, ci['serial'])
        self.assertEqual('/dev/mapper/test-lun', ci['data']['device_path'])
        topology = repository.get_topology(self.context, UUID)
        self.assertEqual(native_test.WWID,
                         topology['allocations'][VOLUME]['wwid'])
        self.assertIsNone(topology['active_operation_id'])
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, UUID).task_state)
        original = copy.deepcopy(self.events)
        self.flags(enable_lun_hotplug=False, group='compute')
        self.assertEqual(result, self.execute(op))
        self.assertEqual(original, self.events)

    def assert_retained(self, op):
        current = self.operation(op)
        self.assertEqual('needs_reconciliation', current['status'])
        self.assertEqual(op['id'], repository.get_topology(
            self.context, UUID)['active_operation_id'])
        self.assertEqual('volume_hotplug', objects.Instance.get_by_uuid(
            self.context, UUID).task_state)
        before = (copy.deepcopy(self.events), copy.deepcopy(self.domain.xml),
                  copy.deepcopy(self.volume_api.records), self.connected)
        self.flags(enable_lun_hotplug=False, group='compute')
        self.execute(op)
        self.assertEqual(before, (self.events, self.domain.xml,
                                  self.volume_api.records, self.connected))
        for method in ('power_off', 'power_on', 'reboot', 'pause', 'unpause',
                       'detach_volume', 'attach_volume'):
            getattr(self.driver, method).assert_not_called()
        self.assertNotIn('invariant_verified', current['observations'])

    def test_final_invariant_reads_volume_status_independently(self):
        complete = self.volume_api.attachment_complete_once

        def partial(*args, **kwargs):
            complete(*args, **kwargs)
            self.volume_api.volume['status'] = 'available'
        self.volume_api.attachment_complete_once = partial
        op = self.admit()
        self.execute(op)
        self.assert_retained(op)
        self.assertTrue(self.connected)
        self.assertEqual('attached', self.volume_api.records[
            uuids.attachment]['status'])

    def test_mutated_protected_ci_is_not_reauthorized_before_qemu(self):
        module = importlib.import_module('nova.compute.lun_hotplug')
        original = module._Execution.device_phase

        def altered(execution, phase, config, identity=None):
            if phase == 'disk_live':
                bdm = self.bdm()
                ci = jsonutils.loads(bdm.connection_info)
                ci['data']['auth_password'] = 'changed-after-seal'
                bdm.connection_info = jsonutils.dumps(ci)
                bdm.save()
                # Rebuild matching mutable arguments: original durable hash
                # must remain authoritative, not a new self-consistent pair.
                allocation = execution.topology()['allocations'][VOLUME]
                config, identity = execution.adapter.disk_config(
                    ci, allocation, 'sdb', self.instance.image_meta)
            return original(execution, phase, config, identity)
        op = self.admit()
        with mock.patch.object(module._Execution, 'device_phase', altered):
            self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('disk_live', self.events)

    def test_real_manager_handler_executes_attach(self):
        op = self.admit()
        self.assertTrue(hasattr(self.manager, 'execute_lun_hotplug'))
        result = self.manager.execute_lun_hotplug(
            self.context, op['id'], self.instance)
        self.assertEqual('succeeded', result['status'])
        self.assertIn('disk_config', self.events)

    def test_requested_name_preserved_and_tag_rejected(self):
        op = self.admit(dict(REQUEST, device='/dev/sdz'))
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertEqual('/dev/sdz', self.bdm().device_name)

    def test_controller_reused_without_another_controller_effect(self):
        attached = self.admit()
        self.assertEqual('succeeded', self.execute(attached)['status'])
        detached, unused = repository.admit(self.context, UUID, 'project',
            VOLUME, 'detach', {'version': 1}, uuids.detach_key, 'compute1',
            'volume_hotplug')
        self.assertEqual('succeeded', self.execute(detached)['status'])
        self.events.clear()
        op, unused = repository.admit(self.context, UUID, 'project', VOLUME,
            'attach', REQUEST, uuids.second_key, 'compute1', 'volume_hotplug')
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertFalse(any(e.startswith('controller_') for e in self.events))
        self.assertEqual(1, len(repository.get_topology(
            self.context, UUID)['controllers']))

    def test_keyboard_interrupt_records_unknown_without_replay(self):
        original = repository.confirm

        def crash(context, op_id, revision, phase, owner, **kwargs):
            if phase == 'connect':
                raise KeyboardInterrupt()
            return original(context, op_id, revision, phase, owner, **kwargs)
        op = self.admit()
        with mock.patch.object(repository, 'confirm', crash):
            self.assertRaises(KeyboardInterrupt, self.execute, op)
        current = self.operation(op)
        self.assertEqual('UNKNOWN', current['phases']['connect'])
        before = copy.deepcopy(self.events)
        self.execute(op)
        self.assertEqual(current, self.operation(op))
        self.assertEqual(before, self.events)
        self.assertTrue(self.connected)
        self.assertIsNotNone(self.bdm())
        self.assertEqual(1, len(self.volume_api.records))

    def test_cinder_authorization_preserves_unobserved_path(self):
        self.volume_api.connection['target_wwn'].append('5006016843e00def')
        original = self.inspect

        def inspect(path, expected, saved_wwid=None):
            observed = copy.deepcopy(expected)
            observed['paths'] = observed['paths'][:1]
            return original(path, observed, saved_wwid)
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_device',
                      inspect)
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        identity = self.operation(op)['native_intents']['disk_live'][
            'payload']['arguments']['intent']['identity']
        self.assertEqual(1, len(identity['paths']))
        self.assertEqual(2, len(identity['authorized_paths']))

    def test_stop_after_long_call_cannot_advance_or_clear_guard(self):
        original = self.connect

        def stop(ci, instance):
            original(ci, instance)
            self.domain.running = False
        self.driver._get_volume_driver.return_value.connect_volume = stop
        op = self.admit()
        self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('disk_live', self.events)
        self.assertTrue(self.connected)

    def test_executor_identity_is_stable_per_process_and_not_reused_pid(self):
        module = importlib.import_module('nova.compute.lun_hotplug')
        with mock.patch.object(module.os, 'getpid', return_value=101) as pid:
            first = self.executor().executor_id
            self.assertEqual(first, self.executor().executor_id)
            pid.return_value = 102
            second = self.executor().executor_id
            self.assertNotEqual(first, second)
            pid.return_value = 101
            self.assertNotEqual(first, self.executor().executor_id)

    def test_volume_reservation_rechecked_before_create_send(self):
        original = repository.dispatch

        def reserved(context, op_id, revision, phase, owner):
            result = original(context, op_id, revision, phase, owner)
            if phase == 'attachment_create':
                self.volume_api.records[uuids.other] = dict(
                    id=uuids.other, volume_id=VOLUME, instance=uuids.other_vm,
                    status='reserved', connection_info={})
            return result
        op = self.admit()
        with mock.patch.object(repository, 'dispatch', reserved):
            self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('attachment_create', self.events)
        self.assertEqual(1, len(self.volume_api.records))

    def test_attachment_ownership_rechecked_before_complete_send(self):
        original = repository.confirm

        def changed(context, op_id, revision, phase, owner, **kwargs):
            result = original(context, op_id, revision, phase, owner, **kwargs)
            if phase == 'disk_config':
                self.volume_api.records[uuids.attachment][
                    'instance'] = uuids.other
            return result
        op = self.admit()
        with mock.patch.object(repository, 'confirm', changed):
            self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('attachment_complete', self.events)
        self.assertTrue(self.connected)

    def test_attachment_ownership_rechecked_before_cinder_update(self):
        original = repository.confirm

        def changed(context, op_id, revision, phase, owner, **kwargs):
            result = original(context, op_id, revision, phase, owner, **kwargs)
            if phase == 'controller_config':
                self.volume_api.records[uuids.attachment][
                    'instance'] = uuids.other
            return result
        op = self.admit()
        with mock.patch.object(repository, 'confirm', changed):
            self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('attachment_update', self.events)

    def test_disk_collision_before_send_never_issues_native_attach(self):
        original = repository.dispatch

        def changed(context, op_id, revision, phase, owner):
            result = original(context, op_id, revision, phase, owner)
            if phase == 'disk_live':
                args = result['native_intents'][phase]['payload']['arguments']
                self.domain.attachDeviceFlags(args['xml'], 1)
                self.events.clear()
            return result
        op = self.admit()
        with mock.patch.object(repository, 'dispatch', changed):
            self.execute(op)
        self.assert_retained(op)
        self.assertEqual([], self.events)
        root = etree.fromstring(self.domain.xml[0].encode())
        self.assertEqual(1, len(root.xpath(
            "./devices/disk[alias/@name='ua-%s']" % VOLUME)))

    def test_future_phase_cannot_skip_confirmed_dependencies(self):
        module = importlib.import_module('nova.compute.lun_hotplug')
        original = module._Execution.run_phase

        def skip(execution, phase, arguments, send, observe):
            if phase == 'controller_live':
                phase = 'disk_live'
            return original(execution, phase, arguments, send, observe)
        op = self.admit()
        with mock.patch.object(module._Execution, 'run_phase', skip):
            self.execute(op)
        self.assert_retained(op)
        self.assertEqual(['attachment_create'], self.events)

    def test_finish_failure_invalidates_the_saved_proof_bit(self):
        original = repository.finish

        def fail(context, op_id, revision, status, **kwargs):
            if status == 'succeeded':
                raise RuntimeError('database unavailable')
            return original(context, op_id, revision, status, **kwargs)
        op = self.admit()
        with mock.patch.object(repository, 'finish', fail):
            self.execute(op)
        self.assert_retained(op)
        self.assertTrue(self.connected)
        self.assertEqual('attached', self.volume_api.records[
            uuids.attachment]['status'])

    def test_lost_create_and_failed_lookup_still_record_uncertainty(self):
        original = self.volume_api.attachment_create_once

        def lost(*args, **kwargs):
            original(*args, **kwargs)
            self.volume_api.attachment_get_all = mock.Mock(
                side_effect=RuntimeError('read unavailable'))
            raise RuntimeError('response lost')
        self.volume_api.attachment_create_once = lost
        op = self.admit()
        self.execute(op)
        self.assert_retained(op)
        self.assertEqual(1, len(self.volume_api.records))

    def test_project_drift_after_effect_cannot_advance_journal(self):
        snapshot = {}
        original = self.connect

        def moved(ci, instance):
            original(ci, instance)
            snapshot.update(repository.get_operation(self.context, op['id']))
            _corrupt_instance(self.context, UUID, {'project_id': 'other'})
        self.driver._get_volume_driver.return_value.connect_volume = moved
        op = self.admit()
        self.execute(op)
        self.assertEqual(snapshot, self.operation(op))
        self.assertEqual('DISPATCHED', self.operation(op)['phases']['connect'])
        self.assertTrue(self.connected)
        self.assertNotIn('disk_live', self.events)

    def test_reserved_address_cannot_be_replanned_from_mutable_topology(self):
        from nova.db.main import models
        original = repository.confirm

        def changed(context, op_id, revision, phase, owner, **kwargs):
            result = original(context, op_id, revision, phase, owner, **kwargs)
            if phase == 'bdm_connected':
                topology = repository.get_topology(context, UUID)
                topology['allocations'][VOLUME]['unit'] += 1
                with db.get_context_manager(context).writer.using(context):
                    context.session.query(
                        models.InstanceLunTopology).filter_by(
                            instance_uuid=UUID).update({'allocations':
                            jsonutils.dumps(topology['allocations'])})
            return result
        op = self.admit()
        with mock.patch.object(repository, 'confirm', changed):
            self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('disk_live', self.events)

    def test_cinder_mapping_drift_never_widens_original_authorization(self):
        original = self.connect

        def changed(ci, instance):
            original(ci, instance)
            self.volume_api.records[uuids.attachment]['connection_info'][
                'target_wwn'].append('5006016843e00def')
        self.driver._get_volume_driver.return_value.connect_volume = changed
        op = self.admit()
        self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('disk_live', self.events)

    def test_attachment_normalizer_rejects_conflicting_provenance(self):
        module = importlib.import_module('nova.compute.lun_hotplug')
        record = dict(id=uuids.attachment, volume_id=VOLUME, instance=UUID,
                      status='attached', connection_info=dict(
                          volume_id=uuids.other, instance=UUID,
                          status='attached'))
        self.assertRaises(exception.LunHotplugConflict,
                          module.attachment_record, record)

    def test_external_uuid_lock_excludes_a_separate_process(self):
        import os
        import subprocess
        import sys
        from oslo_concurrency import lockutils
        import nova.conf
        lock_path = lockutils._get_lock_path(
            UUID, 'nova-', nova.conf.CONF.oslo_concurrency.lock_path)
        code = ("import fcntl,sys; f=open(sys.argv[1], 'a'); "
                "fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)")
        original = self.connect
        probes = []

        def locked(ci, instance):
            semaphore = lockutils.internal_lock(UUID)
            acquired = semaphore.acquire(blocking=False)
            if acquired:
                semaphore.release()
            self.assertFalse(acquired, 'legacy UUID lock must also be held')
            probes.append(subprocess.run(
                [sys.executable, '-c', code, lock_path], capture_output=True))
            original(ci, instance)
        self.driver._get_volume_driver.return_value.connect_volume = locked
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertTrue(os.path.exists(lock_path))
        self.assertEqual(1, len(probes))
        self.assertNotEqual(0, probes[0].returncode)
        after = subprocess.run([sys.executable, '-c', code, lock_path],
                               capture_output=True)
        self.assertEqual(0, after.returncode, after.stderr)

    def test_uuid_host_project_mismatch_rejects_before_claim(self):
        op = self.admit()
        for field, value in (('uuid', uuids.other), ('host', 'other'),
                             ('project_id', 'other')):
            supplied = self.instance.obj_clone()
            setattr(supplied, field, value)
            self.assertRaises((exception.LunHotplugConflict,
                               exception.InstanceNotFound),
                              self.executor().execute, self.context,
                              op['id'], supplied)
            self.assertEqual(op, self.operation(op))
        self.assertEqual([], self.events)

    def test_unsupported_protocol_and_backend_identity_retain_resources(self):
        self.volume_api.connection['driver_volume_type'] = 'rbd'
        op = self.admit()
        self.execute(op)
        self.assert_retained(op)
        self.assertFalse(self.connected)
        self.assertNotIn('disk_live', self.events)

    def test_backend_volume_identity_must_match_before_serial_is_added(self):
        self.volume_api.connection['volume_id'] = uuids.other
        op = self.admit()
        self.execute(op)
        self.assert_retained(op)
        self.assertFalse(self.connected)

    def test_adapter_readiness_unknown_contract_rejects_before_effects(self):
        with mock.patch.object(native.NativeAdapter, 'readiness',
                               return_value={'version': 2}):
            op = self.admit()
            self.assertEqual('failed', self.execute(op)['status'])
        self.assertEqual([], self.events)

    def test_review_first_identity_sealed_with_connected_bdm(self):
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        intents = self.operation(op)['native_intents']
        arguments = intents['bdm_connected']['payload']['arguments']
        self.assertIn('identity', arguments)
        self.assertEqual(native_test.WWID, arguments['identity']['wwid'])
        self.assertEqual(arguments['identity'], intents['disk_live'][
            'payload']['arguments']['intent']['identity'])

    def test_review_first_wwid_cannot_be_rediscovered_after_connect(self):
        actual_wwid = [native_test.WWID]
        original = repository.confirm

        def inspect(path, expected, saved_wwid=None):
            result = self.inspect(path, expected, None)
            if saved_wwid not in (None, actual_wwid[0]):
                raise exception.LunHotplugConflict()
            return dict(result, wwid=actual_wwid[0])

        def confirmed(context, op_id, revision, phase, owner, **kwargs):
            result = original(context, op_id, revision, phase, owner, **kwargs)
            if phase == 'connect':
                actual_wwid[0] = '3' + 'a' * 32
            return result
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_device',
                      inspect)
        op = self.admit()
        with mock.patch.object(repository, 'confirm', confirmed):
            self.execute(op)
        self.assert_retained(op)
        self.assertNotIn('disk_live', self.events)

    def test_review_wwid_required_before_connected_bdm_confirmation(self):
        from nova.db.main import models
        original = repository.write_bdm

        def removed(context, op_id, revision, phase, owner):
            result = original(context, op_id, revision, phase, owner)
            if phase == 'bdm_connected':
                topology = repository.get_topology(context, UUID)
                topology['allocations'][VOLUME].pop('wwid', None)
                with db.get_context_manager(context).writer.using(context):
                    context.session.query(
                        models.InstanceLunTopology).filter_by(
                            instance_uuid=UUID).update({'allocations':
                                jsonutils.dumps(topology['allocations'])})
            return result
        op = self.admit()
        with mock.patch.object(repository, 'write_bdm', removed):
            self.execute(op)
        self.assert_retained(op)
        self.assertEqual('UNKNOWN', self.operation(op)['phases'][
            'bdm_connected'])
        self.assertNotIn('disk_live', self.events)

    def test_review_actual_mutation_has_no_database_transaction(self):
        from oslo_db import exception as db_exception
        testcase = self

        class CheckedEvents(list):
            def append(self, event):
                testcase.assertRaises(
                    db_exception.NoEngineContextEstablished,
                    lambda: testcase.context.session)
                super().append(event)

        self.events = CheckedEvents()
        self.domain.events = self.volume_api.events = self.events
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertEqual(8, len(self.events))

    def test_review_connected_bdm_failure_rolls_back_wwid_with_ci(self):
        original = db.block_device_mapping_update
        entered = []

        def failed(context, bdm_id, values, **kwargs):
            ci = jsonutils.loads(values.get('connection_info') or '{}')
            if ci.get('data', {}).get('device_path'):
                # This read joins the local BDM writer transaction: WWID is
                # staged, but both it and the CI must roll back on failure.
                allocation = repository.get_topology(context, UUID)[
                    'allocations'][VOLUME]
                self.assertEqual(native_test.WWID, allocation['wwid'])
                entered.append(True)
                raise RuntimeError('local BDM write failed')
            return original(context, bdm_id, values, **kwargs)
        op = self.admit()
        with mock.patch.object(db, 'block_device_mapping_update', failed):
            self.execute(op)
        self.assertEqual([True], entered)
        self.assert_retained(op)
        self.assertNotIn('wwid', repository.get_topology(self.context, UUID)[
            'allocations'][VOLUME])
        self.assertNotIn('device_path', jsonutils.loads(
            self.bdm().connection_info)['data'])
        self.assertTrue(self.connected)
        self.assertNotIn('disk_live', self.events)


def interruption_test(phase, stage):
    def test_interrupt(self):
        module = importlib.import_module('nova.compute.lun_hotplug')
        original_dispatch = repository.dispatch
        original_confirm = repository.confirm
        original_run = module._Execution.run_phase
        observed_at_send = []

        def dispatch(context, op_id, revision, current, owner):
            if current == phase and stage == 'before_dispatch':
                raise RuntimeError('injected private error')
            result = original_dispatch(
                context, op_id, revision, current, owner)
            if current == phase and stage == 'after_dispatch':
                raise RuntimeError('injected private error')
            return result

        def confirm(context, op_id, revision, current, owner, **kwargs):
            if current == phase and stage == 'before_confirmation':
                raise RuntimeError('injected private error')
            return original_confirm(context, op_id, revision, current,
                                    owner, **kwargs)

        def run(execution, current, arguments, send, observe):
            def effect(saved):
                # A fresh independent context sees committed dispatch before
                # every local/remote native mutation. No writer spans I/O.
                from oslo_db import exception as db_exception
                self.assertRaises(db_exception.NoEngineContextEstablished,
                                  lambda: self.context.session)
                snapshot = repository.get_operation(
                    context.get_admin_context(), execution.op['id'])
                self.assertEqual('DISPATCHED', snapshot['phases'][current])
                observed_at_send.append(current)
                result = send(saved)
                if current == phase and stage == 'lost_response':
                    raise RuntimeError('injected private error')
                return result
            return original_run(execution, current, arguments, effect, observe)

        op = self.admit()
        with mock.patch.object(repository, 'dispatch', dispatch), \
                mock.patch.object(repository, 'confirm', confirm), \
                mock.patch.object(module._Execution, 'run_phase', run):
            self.execute(op)
        current = self.operation(op)
        if phase == 'bdm_create' and stage == 'before_dispatch':
            self.assertEqual('failed', current['status'])
            topology = repository.get_topology(self.context, UUID)
            self.assertEqual({}, topology['allocations'])
            self.assertEqual([], topology['controllers'])
            self.assertIsNone(topology['active_operation_id'])
        else:
            self.assert_retained(op)
        position = module.ATTACH_FLOW.index(phase)
        sent = stage in ('lost_response', 'before_confirmation')
        expected = list(module.ATTACH_FLOW[:position + int(sent)])
        self.assertEqual(expected, observed_at_send)
        bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, UUID)
        self.assertEqual(int(position > 0 or sent), len(bdms))
        attachment_expected = position > 1 or (position == 1 and sent)
        self.assertEqual(int(attachment_expected),
                         len(self.volume_api.records))
        if attachment_expected and phase == 'attachment_create':
            self.assertEqual(uuids.attachment, current['attachment_id'])
        connect_index = module.ATTACH_FLOW.index('connect')
        self.assertEqual(position > connect_index or (
            position == connect_index and sent), self.connected)
        for scope in ('live', 'config'):
            index = module.ATTACH_FLOW.index('disk_' + scope)
            xml = self.domain.xml[0 if scope == 'live' else 2]
            self.assertEqual(
                position > index or (position == index and sent),
                             ('ua-' + VOLUME) in xml)
        self.assertNotIn('private error', jsonutils.dumps(current))
    return test_interrupt


for _phase in ('bdm_create', 'attachment_create', 'bdm_link',
               'controller_live',
               'controller_config', 'attachment_update', 'bdm_prepare',
               'connect', 'bdm_connected', 'disk_live', 'disk_config',
               'attachment_complete'):
    for _stage in ('before_dispatch', 'after_dispatch', 'lost_response',
                   'before_confirmation'):
        setattr(LunExecutorTest, 'test_interrupt_%s_%s' % (_phase, _stage),
                interruption_test(_phase, _stage))


def rejection_test(change):
    def rejected(self):
        request = copy.deepcopy(REQUEST)
        if change == 'disabled':
            self.flags(enable_lun_hotplug=False, group='compute')
        elif change == 'driver':
            self.driver.capabilities = {}
        elif change == 'allowlist':
            self.flags(lun_hotplug_allowed_volume_type_ids=[], group='compute')
        elif change == 'tag':
            request['tag'] = 'database'
        elif change == 'version':
            request['version'] = True
        elif change == 'path':
            request['connection_info'] = {'data': {'device_path': '/dev/sda'}}
        elif change == 'volume_project':
            self.volume_api.volume['project_id'] = 'other'
        elif change == 'reserved':
            self.volume_api.records[uuids.reserved] = dict(
                id=uuids.reserved, volume_id=VOLUME, instance=UUID,
                status='reserved', connection_info={})
        elif change in ('encrypted', 'multiattach'):
            self.volume_api.volume[change] = True
        elif change == 'status':
            self.volume_api.volume['status'] = 'in-use'
        elif change == 'domain':
            self.domain.running = False
        op = self.admit(request)
        result = self.execute(op)
        self.assertEqual('failed', result['status'])
        self.assertEqual([], self.events)
        self.assertEqual(0, len(
            objects.BlockDeviceMappingList.get_by_instance_uuid(
                self.context, UUID)))
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.context, UUID)
    return rejected


for _change in ('disabled', 'driver', 'allowlist', 'tag', 'version', 'path',
                'volume_project', 'reserved', 'encrypted', 'multiattach',
                'status', 'domain'):
    setattr(LunExecutorTest, 'test_reject_' + _change, rejection_test(_change))


def review_read_window_test(boundary, mutation):
    """Move state during a real pre-send read, never after the final gate."""
    def test_window(self):
        phase = {'create': 'attachment_create', 'update': 'attachment_update',
                 'connect': 'connect', 'controller': 'controller_live',
                 'device': 'disk_live', 'complete': 'attachment_complete',
                 'native_connection': 'connect',
                 'gate_running': 'disk_live'}[boundary]
        event = {'controller_live': 'controller_live',
                 'disk_live': 'disk_live'}.get(phase, phase)
        fired = []
        in_native = []
        op = self.admit()

        def drift():
            current = self.operation(op)
            if (current['phase'] == phase and
                    current['phases'][phase] == 'DISPATCHED' and not fired):
                fired.append(True)
                if mutation == 'host':
                    _corrupt_instance(
                        self.context, UUID, {'host': 'compute2'})
                elif mutation == 'revision':
                    repository.unknown(
                        self.context, current['id'], current['revision'],
                        phase,
                        dict(host=current['host'],
                             executor_id=current['executor_id'],
                             generation=current['generation']))
                else:
                    self.domain.running = False

        if boundary == 'create':
            original = self.volume_api.get_lun_volume

            def read(*args, **kwargs):
                result = original(*args, **kwargs)
                drift()
                return result
            self.volume_api.get_lun_volume = read
        elif boundary in ('update', 'connect', 'controller'):
            original = self.volume_api.attachment_get

            def read(*args, **kwargs):
                result = original(*args, **kwargs)
                drift()
                return result
            self.volume_api.attachment_get = read
        elif boundary == 'native_connection':
            backend = self.driver._get_volume_driver.return_value

            def read(*args, **kwargs):
                drift()
                return backend
            self.driver._get_volume_driver.side_effect = read
        elif boundary == 'complete':
            original = native.NativeAdapter.observe_device

            def read(adapter, intent):
                result = original(adapter, intent)
                if intent['scope'] == 'config':
                    drift()
                return result
            self.stub_out('nova.virt.libvirt.lun_hotplug.NativeAdapter.'
                          'observe_device', read)
        else:
            execute = native.NativeAdapter.execute_device

            def executing(adapter, *args, **kwargs):
                in_native.append(True)
                try:
                    return execute(adapter, *args, **kwargs)
                finally:
                    in_native.pop()
            self.stub_out('nova.virt.libvirt.lun_hotplug.NativeAdapter.'
                          'execute_device', executing)
            if boundary == 'device':
                original = self.inspect

                def read(*args, **kwargs):
                    result = original(*args, **kwargs)
                    if in_native:
                        drift()
                    return result
                self.stub_out('nova.virt.libvirt.lun_hotplug.identity.'
                              'inspect_device', read)
            else:
                original = native.NativeAdapter.check_running

                def read(adapter):
                    if in_native and mutation == 'domain':
                        drift()
                    result = original(adapter)
                    if in_native and mutation in ('host', 'revision'):
                        drift()
                    return result
                self.stub_out('nova.virt.libvirt.lun_hotplug.NativeAdapter.'
                              'check_running', read)

        self.execute(op)
        self.assertEqual([True], fired)
        self.assertNotIn(event, self.events)
        current = self.operation(op)
        self.assertEqual('DISPATCHED' if mutation == 'host' else 'UNKNOWN',
                         current['phases'][phase])
        self.assertNotIn(current['status'], repository.TERMINAL)
        self.assertEqual(op['id'], repository.get_topology(
            self.context, UUID)['active_operation_id'])
        self.assertEqual('volume_hotplug', objects.Instance.get_by_uuid(
            self.context, UUID).task_state)
        self.assertEqual(int(boundary != 'create'),
                         len(self.volume_api.records))
        self.assertEqual(boundary in ('device', 'complete', 'gate_running'),
                         self.connected)
        self.assertIsNotNone(self.bdm())
        before = copy.deepcopy((self.events, self.domain.xml,
                                self.volume_api.records, self.connected))
        # Restoration is test setup, not executor recovery. A new executor
        # still must not resend the claimed effect when observations improve.
        _corrupt_instance(self.context, UUID, {'host': 'compute1'})
        self.domain.running = True
        self.execute(op)
        self.assertEqual(before, (self.events, self.domain.xml,
                                  self.volume_api.records, self.connected))
    return test_window


for _boundary in ('create', 'update', 'connect', 'controller', 'device',
                  'complete', 'native_connection', 'gate_running'):
    for _mutation in ('host', 'domain'):
        setattr(LunExecutorTest, 'test_review_read_window_%s_%s' % (
            _boundary, _mutation),
                review_read_window_test(_boundary, _mutation))


LunExecutorTest.test_review_dispatch_revision_during_final_native_read = (
    review_read_window_test('gate_running', 'revision'))


def review_wwid_test(phase, change):
    def test_wwid(self):
        from nova.db.main import models
        original = repository.confirm
        fired = []

        def confirm(context, op_id, revision, current, owner, **kwargs):
            result = original(
                context, op_id, revision, current, owner, **kwargs)
            if current == phase:
                topology = repository.get_topology(context, UUID)
                allocation = topology['allocations'][VOLUME]
                if change == 'missing':
                    allocation.pop('wwid', None)
                elif change == 'changed':
                    allocation['wwid'] = '3' + 'a' * 32
                else:
                    allocation['wwid'] = native_test.WWID.upper()
                with db.get_context_manager(context).writer.using(context):
                    context.session.query(
                        models.InstanceLunTopology).filter_by(
                            instance_uuid=UUID).update({'allocations':
                                jsonutils.dumps(topology['allocations'])})
                fired.append(True)
            return result
        op = self.admit()
        with mock.patch.object(repository, 'confirm', confirm):
            self.execute(op)
        self.assertEqual([True], fired)
        self.assert_retained(op)
        if phase == 'bdm_connected':
            self.assertNotIn('disk_live', self.events)
        else:
            self.assertIn('disk_config', self.events)
        self.assertTrue(self.connected)
        self.assertIsNotNone(self.bdm())
    return test_wwid


for _phase in ('bdm_connected', 'attachment_complete'):
    for _change in ('missing', 'changed', 'unnormalized'):
        setattr(LunExecutorTest, 'test_review_saved_wwid_%s_%s' % (
            _phase, _change), review_wwid_test(_phase, _change))


def detach_interruption_test(phase, stage):
    def test_interrupt(self):
        module = importlib.import_module('nova.compute.lun_hotplug')
        op, original = self.attached_detach()
        original_dispatch = repository.dispatch
        original_confirm = repository.confirm
        original_run = module._Execution.run_phase
        sent = []

        def dispatch(context, op_id, revision, current, owner):
            if current == phase and stage == 'before_dispatch':
                raise RuntimeError('private detach failure')
            result = original_dispatch(
                context, op_id, revision, current, owner)
            if current == phase and stage == 'after_dispatch':
                raise RuntimeError('private detach failure')
            return result

        def confirm(context, op_id, revision, current, owner, **kwargs):
            if current == phase and stage == 'before_confirmation':
                raise RuntimeError('private detach failure')
            return original_confirm(context, op_id, revision, current,
                                    owner, **kwargs)

        def run(execution, current, arguments, send, observe):
            def effect(saved):
                from oslo_db import exception as db_exception
                self.assertRaises(db_exception.NoEngineContextEstablished,
                                  lambda: self.context.session)
                snapshot = repository.get_operation(
                    context.get_admin_context(), execution.op['id'])
                self.assertEqual('DISPATCHED', snapshot['phases'][current])
                sent.append(current)
                result = send(saved)
                if current == phase and stage == 'lost_response':
                    raise RuntimeError('private detach failure')
                return result
            return original_run(execution, current, arguments, effect, observe)

        with mock.patch.object(repository, 'dispatch', dispatch), \
                mock.patch.object(repository, 'confirm', confirm), \
                mock.patch.object(module._Execution, 'run_phase', run):
            self.execute(op)
        current = self.operation(op)
        if phase == 'disk_live' and stage == 'before_dispatch':
            self.assertEqual('failed', current['status'])
        else:
            self.assert_retained(op)
            # Address cannot be reused even after the allocation row is gone.
            self.assertRaises(exception.LunHotplugConflict, repository.admit,
                              self.context, UUID, 'project', uuids.other,
                              'attach', REQUEST, uuids.other_key, 'compute1',
                              'volume_hotplug')
        position = module.DETACH_FLOW.index(phase)
        effected = position + int(stage in (
            'lost_response', 'before_confirmation'))
        self.assertEqual(list(module.DETACH_FLOW[:effected]), sent)
        self.assertEqual(effected <= 2, self.connected)
        self.assertEqual(int(effected <= 3), len(self.volume_api.records))
        self.assertEqual(int(effected <= 4), len(
            objects.BlockDeviceMappingList.get_by_instance_uuid(
                self.context, UUID)))
        topology = repository.get_topology(self.context, UUID)
        self.assertEqual(effected <= 5, VOLUME in topology['allocations'])
        self.assertEqual(original['controllers'], topology['controllers'])
        for index, key in enumerate((0, 2)):
            self.assertEqual(effected <= index,
                             'ua-' + VOLUME in self.domain.xml[key])
            self.assertIn(original['controllers'][0]['alias'],
                          self.domain.xml[key])
        self.assertNotIn('private detach failure', jsonutils.dumps(current))
    return test_interrupt


for _phase in ('disk_live', 'disk_config', 'disconnect', 'attachment_delete',
               'bdm_destroy', 'allocation_release'):
    for _stage in ('before_dispatch', 'after_dispatch', 'lost_response',
                   'before_confirmation'):
        setattr(LunExecutorTest, 'test_detach_interrupt_%s_%s' % (
            _phase, _stage), detach_interruption_test(_phase, _stage))


def detach_read_window_test(phase, change):
    def test_window(self):
        op, original = self.attached_detach()
        inspect = self.inspect
        get_driver = self.driver._get_volume_driver
        actual_driver = get_driver.return_value
        armed = [True]

        def mutate():
            snapshot = self.operation(op)
            if (armed[0] and snapshot['phase'] == phase and
                    snapshot['phases'].get(phase) == 'DISPATCHED'):
                armed[0] = False
                if change == 'binding':
                    bdm = self.bdm()
                    bdm.attachment_id = uuids.wrong_attachment
                    bdm.save()
                elif change == 'wwid':
                    from nova.db.main import models
                    topology = repository.get_topology(self.context, UUID)
                    topology['allocations'][VOLUME].pop('wwid')
                    with db.get_context_manager(self.context).writer.using(
                            self.context):
                        self.context.session.query(
                            models.InstanceLunTopology).filter_by(
                                instance_uuid=UUID).update({
                                    'allocations': jsonutils.dumps(
                                        topology['allocations'])})
                elif change == 'revision':
                    repository.unknown(self.context, op['id'],
                                       snapshot['revision'], phase, dict(
                                           host=snapshot['host'],
                                           executor_id=snapshot['executor_id'],
                                           generation=snapshot['generation']))
                elif change == 'host':
                    _corrupt_instance(self.context, UUID, {'host': 'other'})
                elif change == 'stopped':
                    self.domain.running = False
                elif change == 'disk_reappears':
                    self.domain.xml[0] = original_live

        original_live = self.domain.xml[0]

        def physical(*args, **kwargs):
            result = inspect(*args, **kwargs)
            # Only mutate within the adapter's final physical validation,
            # after the coordinator has already performed its own reads.
            import inspect as python_inspect
            if any(f.function == 'execute_device'
                   for f in python_inspect.stack()):
                mutate()
            return result

        def lookup(*args, **kwargs):
            mutate()
            return actual_driver

        with mock.patch.object(native.identity, 'inspect_device', physical), \
                mock.patch.object(self.driver, '_get_volume_driver', lookup):
            self.execute(op)
        self.assertFalse(armed[0])
        target = 'detach_' + phase if phase.startswith('disk_') else phase
        self.assertNotIn(target, self.events)
        self.assertTrue(self.connected)
        self.assertIsNotNone(self.bdm())
        self.assertTrue(self.volume_api.records)
        _corrupt_instance(self.context, UUID, {'host': 'compute1'})
        self.domain.running = True
        before = copy.deepcopy(self.events)
        self.execute(op)
        self.assertEqual(before, self.events)
        self.assertEqual(op['id'], repository.get_topology(
            self.context, UUID)['active_operation_id'])
    return test_window


for _phase in ('disk_live', 'disk_config', 'disconnect'):
    for _change in ('binding', 'wwid', 'revision', 'host', 'stopped'):
        setattr(LunExecutorTest, 'test_detach_read_%s_%s' % (_phase, _change),
                detach_read_window_test(_phase, _change))
LunExecutorTest.test_detach_read_disconnect_disk_reappears = (
    detach_read_window_test('disconnect', 'disk_reappears'))


def detach_absence_test(case):
    def test_absence(self):
        op, original = self.attached_detach()
        detach = self.domain.detachDeviceFlags
        delete = self.volume_api.attachment_delete_once
        wait = native.NativeAdapter.wait_live_absent

        def device(xml, flags):
            if case == 'live_timeout' and flags == 1:
                self.events.append('detach_disk_live')
                return
            detach(xml, flags)
            if case == 'partial_live' and flags == 1:
                self.domain.xml[0] = '<domain><uuid>%s</uuid></domain>' % UUID
            if case == 'partial_config' and flags == 2:
                root = etree.fromstring(self.domain.xml[2].encode())
                root.remove(root.find('devices'))
                self.domain.xml[2] = etree.tostring(root, encoding='unicode')
            if case == 'missing_controller' and flags == 2:
                for key in (0, 2):
                    root = etree.fromstring(self.domain.xml[key].encode())
                    for controller in root.findall('devices/controller'):
                        root.find('devices').remove(controller)
                    self.domain.xml[key] = etree.tostring(
                        root, encoding='unicode')

        def inventory(expected, saved):
            if self.connected:
                return {'state': 'CONNECTED'}
            states = {'alternate_path': 'CONNECTED', 'orphan_map': 'CONNECTED',
                      'unknown_inventory': 'UNKNOWN',
                      'mismatched_inventory': 'MISMATCH'}
            return {'state': states.get(case, 'ABSENT')}

        def deleted(context, attachment_id):
            if case == 'delete_no_effect':
                self.events.append('attachment_delete')
                return
            delete(context, attachment_id)
            if case == 'delete_lost_response':
                raise RuntimeError('lost secret response')
            if case == 'missing_cinder_read':
                self.volume_api.attachment_get = mock.Mock(
                    side_effect=RuntimeError('private unavailable'))
            if case == 'remaining_reservation':
                self.volume_api.records[uuids.reservation] = dict(
                    id=uuids.reservation, instance=UUID, volume_id=VOLUME,
                    status='reserved', connection_info={}, attach_mode='rw')
            if case == 'volume_stale':
                self.volume_api.volume['status'] = 'in-use'
            if case == 'binding_before_destroy':
                bdm = self.bdm()
                bdm.attachment_id = uuids.wrong_attachment
                bdm.save()
            if case == 'ci_before_destroy':
                bdm = self.bdm()
                bdm.connection_info = '{}'
                bdm.save()

        def bounded(adapter, intent, **kwargs):
            return wait(adapter, intent, timeout=0)

        with mock.patch.object(self.domain, 'detachDeviceFlags', device), \
                mock.patch.object(native.identity, 'observe_connection',
                                  inventory), \
                mock.patch.object(native.NativeAdapter, 'wait_live_absent',
                                  bounded), \
                mock.patch.object(self.volume_api, 'attachment_delete_once',
                                  deleted):
            self.execute(op)
        self.assert_retained(op)
        self.assertIsNotNone(self.bdm())
        self.assertIn(VOLUME, repository.get_topology(
            self.context, UUID)['allocations'])
        if case in ('live_timeout', 'partial_live'):
            self.assertEqual(['detach_disk_live'], self.events)
            self.assertTrue(self.connected)
        if case in ('partial_config', 'missing_controller'):
            self.assertNotIn('disconnect', self.events)
            self.assertTrue(self.connected)
        if case in ('alternate_path', 'orphan_map', 'unknown_inventory',
                    'mismatched_inventory'):
            self.assertNotIn('attachment_delete', self.events)
            self.assertTrue(self.volume_api.records)
        self.assertNotIn('secret response',
                         jsonutils.dumps(self.operation(op)))
    return test_absence


for _case in ('live_timeout', 'partial_live', 'partial_config',
              'missing_controller', 'alternate_path', 'orphan_map',
              'unknown_inventory', 'mismatched_inventory',
              'delete_lost_response', 'delete_no_effect',
              'missing_cinder_read', 'remaining_reservation', 'volume_stale',
              'binding_before_destroy',
              'ci_before_destroy'):
    setattr(LunExecutorTest, 'test_detach_absence_' + _case,
            detach_absence_test(_case))


def detach_local_atomic_test(phase):
    def test_atomic(self):
        from nova.db.main import models
        op, original = self.attached_detach()
        destroy = db.block_device_mapping_destroy
        cas = repository._cas

        def broken_destroy(context, ident):
            destroy(context, ident)
            self.assertEqual(0, context.session.query(
                models.BlockDeviceMapping).filter_by(
                    instance_uuid=UUID, deleted=0).count())
            raise RuntimeError('local crash')

        def broken_cas(context, row, changes):
            result = cas(context, row, changes)
            if (phase == 'allocation_release' and
                    isinstance(row, models.InstanceLunTopology) and
                    'allocations' in changes):
                self.assertEqual({}, jsonutils.loads(row.allocations))
                raise RuntimeError('local crash')
            return result

        with mock.patch.object(repository, '_cas', broken_cas), \
                mock.patch.object(db, 'block_device_mapping_destroy',
                                  broken_destroy if phase == 'bdm_destroy'
                                  else destroy):
            self.execute(op)
        self.assert_retained(op)
        self.assertEqual(phase, self.operation(op)['phase'])
        self.assertEqual(int(phase == 'bdm_destroy'), len(
            objects.BlockDeviceMappingList.get_by_instance_uuid(
                self.context, UUID)))
        topology = repository.get_topology(self.context, UUID)
        self.assertIn(VOLUME, topology['allocations'])
        self.assertTrue(any(d['alias'] == 'ua-' + VOLUME
                            for d in topology['preserved_devices']))
        self.assertEqual(original['controllers'], topology['controllers'])
    return test_atomic


for _phase in ('bdm_destroy', 'allocation_release'):
    setattr(LunExecutorTest, 'test_detach_atomic_' + _phase,
            detach_local_atomic_test(_phase))


def test_detach_finish_conflict_retains_released_address_guard(self):
    op, original = self.attached_detach()
    with mock.patch.object(repository, 'finish',
                           side_effect=exception.LunHotplugConflict):
        self.execute(op)
    self.assert_retained(op)
    self.assertEqual({}, repository.get_topology(
        self.context, UUID)['allocations'])
    self.assertRaises(exception.LunHotplugConflict, repository.admit,
                      self.context, UUID, 'project', uuids.other, 'attach',
                      REQUEST, uuids.other_key, 'compute1', 'volume_hotplug')


LunExecutorTest.test_detach_finish_conflict = (
    test_detach_finish_conflict_retains_released_address_guard)


def detach_preflight_test(change):
    def test_reject(self):
        op, original = self.attached_detach()
        if change == 'missing_wwid':
            from nova.db.main import models
            topology = repository.get_topology(self.context, UUID)
            topology['allocations'][VOLUME].pop('wwid')
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                self.context.session.query(models.InstanceLunTopology).\
                    filter_by(instance_uuid=UUID).update({
                        'allocations': jsonutils.dumps(
                            topology['allocations'])})
        elif change == 'wrong_binding':
            bdm = self.bdm()
            bdm.attachment_id = uuids.wrong_attachment
            bdm.save()
        elif change == 'partial_xml':
            self.domain.xml[2] = '<domain/>'
        elif change == 'wrong_source':
            self.domain.xml[2] = self.domain.xml[2].replace(
                '/dev/mapper/test-lun', '/dev/mapper/other')
        self.execute(op)
        self.assertEqual('failed', self.operation(op)['status'])
        self.assertEqual([], self.events)
        self.assertTrue(self.connected)
        self.assertIsNotNone(self.bdm())
    return test_reject


for _case in ('missing_wwid', 'wrong_binding', 'partial_xml', 'wrong_source'):
    setattr(LunExecutorTest, 'test_detach_preflight_' + _case,
            detach_preflight_test(_case))


def test_detach_release_requires_actual_persisted_absence(self):
    op, original = self.attached_detach()
    write = repository.write_detach

    def no_release(context, op_id, revision, phase, owner):
        if phase != 'allocation_release':
            return write(context, op_id, revision, phase, owner)

    with mock.patch.object(repository, 'write_detach', no_release):
        self.execute(op)
    self.assert_retained(op)
    self.assertEqual('UNKNOWN', self.operation(op)['phases'][
        'allocation_release'])
    self.assertIn(VOLUME, repository.get_topology(
        self.context, UUID)['allocations'])


LunExecutorTest.test_detach_release_requires_actual_persisted_absence = (
    test_detach_release_requires_actual_persisted_absence)


def detach_last_read_binding_test(phase):
    def test_binding(self):
        op, original = self.attached_detach()
        check = native.NativeAdapter.check_running
        changed = [False]

        def read(adapter):
            check(adapter)
            snapshot = self.operation(op)
            import inspect as python_inspect
            frames = python_inspect.stack()
            at_send = (any(f.function == 'detach_send_guard' for f in frames)
                       if phase != 'attachment_delete' else
                       any(f.function == 'delete' for f in frames))
            if (not changed[0] and at_send and
                    snapshot['phase'] == phase and
                    snapshot['phases'].get(phase) == 'DISPATCHED'):
                changed[0] = True
                bdm = self.bdm()
                bdm.attachment_id = uuids.wrong_attachment
                bdm.save()

        with mock.patch.object(native.NativeAdapter, 'check_running', read):
            self.execute(op)
        self.assertTrue(changed[0])
        target = 'detach_' + phase if phase.startswith('disk_') else phase
        self.assertNotIn(target, self.events)
        self.assert_retained(op)
    return test_binding


for _phase in ('disk_live', 'disk_config', 'disconnect', 'attachment_delete'):
    setattr(LunExecutorTest, 'test_detach_final_read_binding_' + _phase,
            detach_last_read_binding_test(_phase))


def detach_topology_test(change, at_entry=False):
    def test_topology(self):
        op, original = self.attached_detach()
        disk = etree.fromstring(self.domain.xml[0].encode()).findall(
            "devices/disk[@device='lun']")[0]
        driver = self.driver._get_volume_driver.return_value
        applied = [False]

        def drift():
            applied[0] = True
            for key in (0, 2):
                root = etree.fromstring(self.domain.xml[key].encode())
                if change == 'extra':
                    duplicate = copy.deepcopy(disk)
                    duplicate.find('target').set('dev', 'sdc')
                    duplicate.find('alias').set(
                        'name', 'ua-' + uuids.duplicate)
                    duplicate.find('address').set('unit', '9')
                    root.find('devices').append(duplicate)
                else:
                    existing = root.find("devices/disk[@device='disk']")
                    source = existing.find('source')
                    if source is None:
                        source = etree.SubElement(existing, 'source')
                    source.set('dev', '/dev/mapper/test-lun')
                    existing.set('type', 'block')
                self.domain.xml[key] = etree.tostring(root, encoding='unicode')

        def lookup(*args, **kwargs):
            if not applied[0]:
                drift()
            return driver

        if at_entry:
            drift()
        with mock.patch.object(self.driver, '_get_volume_driver', lookup):
            self.execute(op)
        self.assertTrue(applied[0])
        self.assertNotIn('disconnect', self.events)
        self.assertNotIn('attachment_delete', self.events)
        self.assertTrue(self.connected)
        self.assertIsNotNone(self.bdm())
        self.assertTrue(self.volume_api.records)
        if at_entry:
            self.assertEqual([], self.events)
            self.assertEqual('failed', self.operation(op)['status'])
        else:
            self.assert_retained(op)
    return test_topology


LunExecutorTest.test_detach_extra_device_at_entry = detach_topology_test(
    'extra', at_entry=True)
LunExecutorTest.test_detach_extra_device_during_disconnect_read = (
    detach_topology_test('extra'))
LunExecutorTest.test_detach_other_source_changed_during_disconnect_read = (
    detach_topology_test('source'))


def test_detach_accepts_normal_unaddressed_guest_services(self):
    services = """<devices>
      <emulator>/usr/bin/qemu-system-x86_64</emulator>
      <graphics type='vnc' port='-1' autoport='yes' listen='127.0.0.1'/>
      <serial type='pty'><log file='/var/lib/nova/console.log' append='on'/>
        <target port='0'/></serial>
      <serial type='tcp'>
        <source host='127.0.0.1' service='10001' mode='bind'/>
        <log file='/var/lib/nova/serial-console.log' append='on'/>
        <target port='1'/></serial>
      <console type='pty'><target type='serial' port='0'/></console>
      <channel type='unix'><source mode='bind' path='/run/qemu/guest-agent'/>
        <target type='virtio' name='org.qemu.guest_agent.0'/></channel>
      <input type='mouse' bus='ps2'/><input type='keyboard' bus='ps2'/>
      <video><model type='none'/></video><memballoon model='none'/>
      <audio id='1' type='none'/>
    </devices>"""
    for key in (0, 2):
        root = etree.fromstring(self.domain.xml[key].encode())
        for node in etree.fromstring(services.encode()):
            root.find('devices').append(node)
        if key == 0:
            root.find('devices/graphics').set('port', '5901')
            for name in ('serial', 'console'):
                node = root.find('devices/' + name)
                etree.SubElement(node, 'source', path='/dev/pts/1')
                etree.SubElement(node, 'alias', name=name + '0')
            root.find('devices/console').set('tty', '/dev/pts/1')
        self.domain.xml[key] = etree.tostring(root, encoding='unicode')
    op, original = self.attached_detach()
    self.assertEqual('succeeded', self.execute(op)['status'])
    self.assertEqual(['detach_disk_live', 'detach_disk_config',
                      'disconnect', 'attachment_delete'], self.events)
    for xml in self.domain.xml.values():
        self.assertIn('org.qemu.guest_agent.0', xml)
        self.assertIn(original['controllers'][0]['alias'], xml)


LunExecutorTest.test_detach_accepts_normal_unaddressed_guest_services = (
    test_detach_accepts_normal_unaddressed_guest_services)


def attach_layout_test(change):
    def test_layout(self):
        for key in (0, 2):
            root = etree.fromstring(self.domain.xml[key].encode())
            if change == 'hardware':
                etree.SubElement(root.find('devices'), 'hostdev', type='pci')
            elif key == 2:
                etree.SubElement(root.find('devices/disk'), 'source',
                                 file='/different-backend')
            self.domain.xml[key] = etree.tostring(root, encoding='unicode')
        op = self.admit()
        self.assertEqual('failed', self.execute(op)['status'])
        self.assertEqual([], self.events)
        self.assertFalse(self.connected)
        self.assertEqual({}, self.volume_api.records)
        self.assertEqual(0, len(objects.BlockDeviceMappingList.
                               get_by_instance_uuid(self.context, UUID)))
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.context, UUID)
    return test_layout


LunExecutorTest.test_attach_rejects_undetachable_unaddressed_hardware = (
    attach_layout_test('hardware'))
LunExecutorTest.test_attach_rejects_undetachable_backend_disagreement = (
    attach_layout_test('backend'))


LunExecutorTest.test_detach_known_source_overlap_at_entry = (
    detach_topology_test('source', at_entry=True))


def backing_overlap_test(mode, attach=False):
    def test_overlap(self):
        if attach:
            op = self.admit()
        else:
            op, original = self.attached_detach()
        observer = native.identity.inspect_backing
        changed = [False]

        def inspect(path, kind):
            if path == '/var/lib/nova/root.raw':
                current = self.operation(op)
                trigger = (attach and self.connected or
                           not attach and (mode != 'late_unknown' or
                           current['phases'].get('disconnect') ==
                           'DISPATCHED'))
                if trigger:
                    changed[0] = True
                    if 'unknown' in mode:
                        raise exception.LunHotplugUnsupported()
                    return {'wwids': [native_test.WWID]}
            return observer(path, kind)

        with mock.patch.object(native.identity, 'inspect_backing', inspect):
            self.execute(op)
        self.assertTrue(changed[0])
        self.assertNotIn('disconnect', self.events)
        self.assertNotIn('attachment_delete', self.events)
        if attach:
            self.assertNotIn('disk_live', self.events)
            self.assertNotIn('disk_config', self.events)
        if attach or mode == 'late_unknown':
            self.assert_retained(op)
        else:
            self.assertEqual([], self.events)
        self.assertTrue(self.connected)
        self.assertIsNotNone(self.bdm())
        self.assertTrue(self.volume_api.records)
    return test_overlap


for _case in ('overlap', 'unknown', 'late_unknown'):
    setattr(LunExecutorTest, 'test_detach_backing_' + _case,
            backing_overlap_test(_case))
for _case in ('overlap', 'unknown'):
    setattr(LunExecutorTest, 'test_attach_candidate_backing_' + _case,
            backing_overlap_test(_case, attach=True))


def backing_last_guard_test(detach):
    def test_guard(self):
        op = self.attached_detach()[0] if detach else self.admit()
        observer = native.identity.inspect_backing
        changed = [False]

        def inspect(path, kind):
            result = observer(path, kind)
            operation = self.operation(op)
            phase = 'disconnect' if detach else 'disk_live'
            if (not changed[0] and operation['phase'] == phase and
                    operation['phases'].get(phase) == 'DISPATCHED'):
                changed[0] = True
                bdm = self.bdm()
                bdm.attachment_id = uuids.rebound_attachment
                bdm.save()
            return result

        with mock.patch.object(native.identity, 'inspect_backing', inspect):
            self.execute(op)
        self.assertTrue(changed[0])
        self.assertNotIn('disconnect' if detach else 'disk_live', self.events)
        self.assert_retained(op)
    return test_guard


LunExecutorTest.test_attach_guard_after_backing_read = backing_last_guard_test(
    False)
LunExecutorTest.test_detach_guard_after_backing_read = backing_last_guard_test(
    True)


def test_detach_preserves_consumed_anchor_after_boot_removal(self):
    from lxml import etree
    from nova.db.main import models
    from nova.tests.unit.compute.test_lun_boot_inputs import anchor
    from nova.virt.libvirt import lun_boot
    op, unused = self.attached_detach()
    bdm = self.bdm()
    for scope, xml in self.domain.xml.items():
        root = etree.fromstring(xml)
        # lxml's compact find grammar cannot express nested predicates.
        disk = next(d for d in root.findall('./devices/disk')
                    if d.find('alias') is not None and
                    d.find('alias').get('name') == 'ua-' + VOLUME)
        etree.SubElement(disk, 'boot', order='1')
        self.domain.xml[scope] = etree.tostring(root, encoding='unicode')
    topology = repository.get_topology(self.context, UUID)
    boot = lun_boot.capture(etree.fromstring(self.domain.xml[0]),
        [dict(uuid=bdm.uuid, volume_id=bdm.volume_id,
              device_name=bdm.device_name)])
    # Fixture for future terminal publication. Actual detach is exercised
    # below.
    with db.get_context_manager(self.context).writer.using(self.context):
        self.context.session.query(models.InstanceLunTopology).filter_by(
            instance_uuid=UUID).update(dict(schema_version=2,
                machine=jsonutils.dumps(dict(topology['machine'], boot=boot)),
                boot_policy_anchor=jsonutils.dumps(anchor())))
    self.assertEqual('succeeded', self.execute(op)['status'])
    current = repository.get_topology(self.context, UUID)
    self.assertEqual(anchor(), current['boot_policy_anchor'])
    self.assertEqual([], current['machine']['boot']['devices'])
    self.assertEqual({}, current['machine']['boot']['bindings'])
    self.assertEqual(topology['controllers'], current['controllers'])


LunExecutorTest.test_detach_preserves_consumed_anchor_after_boot_removal = (
    test_detach_preserves_consumed_anchor_after_boot_removal)


def test_consumed_policy_detach_then_power_capture_does_not_reapply(self):
    from lxml import etree
    from oslo_utils import timeutils
    from nova.compute import device_mutation_contract as common
    from nova.compute import pvs_mutation
    from nova.db.main import models
    from nova.virt.libvirt import lun_boot
    self.assertEqual('succeeded', self.execute(self.admit())['status'])
    instance = objects.Instance.get_by_uuid(self.context, UUID)
    api = SimpleNamespace(_pvs_mutation_transport=SimpleNamespace(
        require_pvs_contract=lambda context, host, version: version))
    pvs_mutation.replace_boot(api, self.context, instance,
        [dict(device_type='disk', device_id=self.bdm().uuid)])
    topology = repository.get_topology(self.context, UUID)
    bdm = self.bdm()
    for scope, xml in self.domain.xml.items():
        root = etree.fromstring(xml)
        disk = next(d for d in root.findall('./devices/disk')
                    if d.find('alias') is not None and
                    d.find('alias').get('name') == 'ua-' + VOLUME)
        etree.SubElement(disk, 'boot', order='1')
        self.domain.xml[scope] = etree.tostring(root, encoding='unicode')
    boot = lun_boot.capture(etree.fromstring(self.domain.xml[0]),
        [dict(uuid=bdm.uuid, volume_id=bdm.volume_id,
              device_name=bdm.device_name)])
    with db.get_context_manager(self.context).writer.using(self.context):
        policy = self.context.session.query(models.InstanceDeviceMutation
            ).filter_by(kind='boot_order_replace').one()
        reference = dict(token_id=policy.id,
            generation=policy.admission_generation,
                         request_hash=policy.request_hash)
        publication = dict(token_id=uuids.publication, owner_generation=1,
            topology_revision=topology['revision'] + 1,
            boot_sha256=common.digest(boot))
        anchor = dict(version=1, policy=reference, publication=publication)
        receipt = dict(version=1, policy=reference, boot=boot,
            **{k: v for k, v in publication.items() if k != 'token_id'})
        # Future d/e terminal publication fixture only. Actual PVS intent,
        # detach, admission/capture and pure consumer below are exercised.
        self.context.session.add(models.InstanceDeviceMutation(
            id=uuids.publication, instance_uuid=UUID, project_id='project',
            kind='lifecycle_start', flow_version=2,
            request=jsonutils.dumps({'version': 2}),
                request_hash=common.digest(
                {'version': 2}), admitted_host='compute1',
            admission_generation=policy.admission_generation + 1,
            revision=10, owner_generation=1, owner_role='compute',
            owner_id='future-writer', owner_host='compute1',
                status='succeeded',
            phases='{}', phase_results='{}', action_receipts=jsonutils.dumps(
                {'boot_publication': receipt}), closed_at=timeutils.utcnow()))
        self.context.session.query(models.InstanceLunTopology).filter_by(
            instance_uuid=UUID).update(dict(schema_version=2,
                revision=publication['topology_revision'],
                machine=jsonutils.dumps(dict(topology['machine'], boot=boot)),
                boot_policy_anchor=jsonutils.dumps(anchor)))
    op, unused = repository.admit(self.context, UUID, 'project', VOLUME,
        'detach', {'version': 1}, uuids.detach_key, 'compute1',
            'volume_hotplug')
    self.assertEqual('succeeded', self.execute(op)['status'])
    power = objects.InstanceDeviceMutation.local_power_admit(
        self.context, uuids.power, UUID, 'project', 'compute1',
        dict(role='api', id='api-owner', host='api1', generation=0),
        'stop', {'clean_shutdown': True})
    snapshot = power['action_receipts']['local_power']
    self.assertIsNone(snapshot['policy']['current_binding'])
    self.assertEqual([], snapshot['boot_inputs']['bdms'])
    current = snapshot['topology']['machine']['boot']
    default = copy.deepcopy(current)
    default['os']['boot'] = ['network']
    frontend = [dict(device=dict(device_type='network',
        device_id=nic['uuid']), identity='interface:' + nic['address'],
        device_type='interface', binding=nic)
        for nic in snapshot['boot_inputs']['nics']]
    transition = lun_boot.prepare_boot_overlay(snapshot, current, default,
                                                frontend)
    self.assertEqual('consumed', transition.mode)
    self.assertEqual(current, transition.desired)
    self.assertEqual([], transition.desired['devices'])
    self.assertEqual(anchor, snapshot['boot_inputs']['anchor'])
    # A distinct new intent cannot select the deleted identity.
    pending = copy.deepcopy(snapshot)
    pending['policy'].update(token_id=uuids.new_policy,
                             generation=reference['generation'] + 10)
    self.assertRaises(exception.DeviceMutationConflict,
                      lun_boot.prepare_boot_overlay,
                      pending, current, default, [])


setattr(LunExecutorTest,
        'test_consumed_policy_detach_then_power_capture_does_not_reapply',
        test_consumed_policy_detach_then_power_capture_does_not_reapply)
