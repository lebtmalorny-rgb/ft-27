# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Actual stop producer, wire, decorated receiver and native primitive path."""
import copy
from unittest import mock

from lxml import etree
from oslo_utils import timeutils

from nova.compute import api
from nova.compute import rpcapi
from nova.db.main import api as db
from nova import exception
from nova import objects
from nova import test
from nova.tests.unit.compute import test_lun_hotplug as hotplug
from nova.virt.libvirt import driver as libvirt_driver
from nova.virt.libvirt.cpu import api as cpu_api


def qga_source(test_method):
    """Capture a real persistent QGA frontend during initial LUN admission."""
    test_method.qga_source = True
    return test_method


class StopTest(hotplug.LunExecutorFixture, test.TestCase):
    admit = hotplug.LunExecutorTest.admit
    executor = hotplug.LunExecutorTest.executor
    execute = hotplug.LunExecutorTest.execute
    operation = hotplug.LunExecutorTest.operation
    bdm = hotplug.LunExecutorTest.bdm

    def setUp(self):
        super().setUp()
        db.instance_update(self.context, hotplug.UUID,
                           {'launched_at': timeutils.utcnow()})
        if getattr(getattr(self, self._testMethodName), 'qga_source', False):
            for key, xml in self.domain.xml.items():
                root = etree.fromstring(xml.encode())
                channel = etree.SubElement(root.find('devices'), 'channel',
                                           type='unix')
                etree.SubElement(channel, 'source', mode='bind',
                                 path='/var/lib/libvirt/qemu/qga.sock')
                etree.SubElement(channel, 'target', type='virtio',
                                 name='org.qemu.guest_agent.0')
                etree.SubElement(channel, 'address', type='virtio-serial',
                                 controller='0', bus='0', port='1')
                self.domain.xml[key] = etree.tostring(root, encoding='unicode')
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        self.events.clear()
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        self.flags(host='compute1')
        # Only native/transport peers are replaced. All lifecycle methods,
        # helpers and DB/OVO writes run their actual implementation.
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = self.driver._host
        driver.cpu_api = cpu_api.API()
        self.manager.driver = self.driver = driver
        self.manager.notifier = mock.Mock()
        self.manager._notify_about_instance_usage = mock.Mock()
        self.stub_out('nova.compute.utils.notify_about_instance_action',
                      mock.Mock())
        self.domain.raw = 1
        self.domain.live_id = 41
        self.domain.info = lambda: (self.domain.raw, 0, 0, 0, 0)
        self.domain.isActive = lambda: int(self.domain.raw != 5)
        self.domain.ID = lambda: 41  # deliberately cached handle value
        self.domain.autostart = lambda: 0
        original_xml = self.domain.XMLDesc

        def xml(flags=0):
            root = etree.fromstring(original_xml(flags).encode())
            if flags == 0 and self.domain.raw != 5:
                root.set('id', str(self.domain.live_id))
            for name, value in (('on_poweroff', 'destroy'),
                                ('on_reboot', 'restart'),
                                ('on_crash', 'destroy')):
                etree.SubElement(root, name).text = value
            features = root.find('features')
            if features is None:
                features = etree.SubElement(root, 'features')
            etree.SubElement(features, 'acpi')
            return etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc = xml

        def shutdown():
            self.events.append('shutdown')
            self.domain.raw = 5
            return 0
        self.domain.shutdown = shutdown

        def destroy():
            self.events.append('destroy')
            self.domain.raw = 5
            return 0
        self.domain.destroy = destroy
        self.client = mock.Mock()
        self.client.can_send_version.return_value = True
        self.client.prepare.return_value = self.client
        self.deliveries = []

        def deliver(context, method, **kwargs):
            self.deliveries.append((method, copy.copy(kwargs)))
            return getattr(self.manager, method)(context, **kwargs)
        self.client.call.side_effect = self.client.cast.side_effect = deliver
        rpc = object.__new__(rpcapi.ComputeAPI)
        router = mock.Mock()
        router.client.return_value = self.client
        self.stub_out('nova.compute.rpcapi._ROUTER', router)
        self.api = object.__new__(api.API)
        self.api.compute_rpcapi = rpc
        self.instance = objects.Instance.get_by_uuid(
            self.context, hotplug.UUID, expected_attrs=['system_metadata'])
        self.before_bdm = self.bdm().obj_to_primitive()
        self.before_topology = (
            objects.InstanceLunTopology.get_by_instance_uuid(
                self.context, hotplug.UUID).obj_to_primitive())

    def stop(self, clean=True, cast=False):
        return self.api.stop(self.context, self.instance, do_cast=cast,
                             clean_shutdown=clean)

    def assert_stopped(self, sends):
        self.assertEqual(sends, self.events)
        current = objects.Instance.get_by_uuid(self.context, hotplug.UUID)
        self.assertEqual('stopped', current.vm_state)
        self.assertIsNone(current.task_state)
        self.assertEqual(4, current.power_state)
        self.assertEqual(self.before_bdm, self.bdm().obj_to_primitive())
        self.assertEqual(self.before_topology,
            objects.InstanceLunTopology.get_by_instance_uuid(
                self.context, hotplug.UUID).obj_to_primitive())

    def test_actual_clean_stop_once_retains_all_resources(self):
        self.stop()
        self.assert_stopped(['shutdown'])
        self.assertEqual(
            '6.12', self.client.prepare.call_args.kwargs['version'])

    def test_actual_force_stop_once(self):
        self.api.force_stop(self.context, self.instance, do_cast=False,
                            clean_shutdown=False)
        self.assert_stopped(['destroy'])

    def test_actual_already_off_sends_nothing(self):
        self.domain.raw = 5
        self.stop()
        self.assert_stopped([])

    def test_old_rpc_refuses_before_action_or_task_write(self):
        self.client.can_send_version.return_value = False
        self.assertRaises(exception.DeviceMutationUnsupported, self.stop)
        current = objects.Instance.get_by_uuid(self.context, hotplug.UUID)
        self.assertIsNone(current.task_state)
        self.assertEqual([], self.events)

    def record(self):
        from nova.compute import device_mutation_repository as device_mutation
        delivery = next(k for m, k in reversed(self.deliveries)
                        if m == 'stop_instance')
        return device_mutation.get(self.context, delivery['token_id'],
            instance_uuid=hotplug.UUID, project_id='project')

    def assert_unknown(self, phase='stop_domain'):
        record = self.record()
        self.assertIn(record['phases'][phase]['state'],
                      ('DISPATCHED', 'UNKNOWN'))
        current = objects.Instance.get_by_uuid(self.context, hotplug.UUID)
        self.assertEqual('active', current.vm_state)
        self.assertEqual('powering-off', current.task_state)
        self.assertTrue(record['owner_id'])
        return record

    def duplicate(self):
        args = next(k for m, k in reversed(self.deliveries)
                    if m == 'stop_instance')
        return self.manager.stop_instance(self.context, **args)

    def test_cast_and_duplicate_receipt_do_not_replay(self):
        self.stop(cast=True)
        self.client.cast.assert_called_once()
        result = self.duplicate()
        self.assertEqual('succeeded', result['status'])
        self.assert_stopped(['shutdown'])

    def test_attach_flags_off_does_not_disable_existing_stop(self):
        self.flags(enable_lun_hotplug=False, device_mutation_enabled=False,
                   group='compute')
        self.stop()
        self.assert_stopped(['shutdown'])

    def test_shutdown_in_progress_is_unknown_without_hard_fallback(self):
        def request():
            self.events.append('shutdown')
            self.domain.raw = 4
            return 0
        self.domain.shutdown = request
        from types import SimpleNamespace
        with mock.patch('nova.virt.libvirt.local_power.time',
                        SimpleNamespace(monotonic=mock.Mock(
                            side_effect=[0, 1000]))):
            self.assertRaises(exception.DeviceMutationConflict, self.stop)
        first = self.assert_unknown()
        self.domain.raw = 5  # Later off is not a new receipt authority.
        duplicate = self.duplicate()
        for key in set(first) - {'created_at', 'updated_at', 'closed_at'}:
            self.assertEqual(first[key], duplicate[key])
        self.assertEqual(['shutdown'], self.events)

    def test_destroy_exception_retains_original_without_recursion(self):
        def request():
            self.events.append('destroy')
            self.domain.live_id = 42
            raise TimeoutError('destroy reply lost')
        self.domain.destroy = request
        self.assertRaises(TimeoutError, self.stop, False)
        self.assert_unknown()
        self.duplicate()
        self.assertEqual(['destroy'], self.events)

    def test_cached_guest_id_cannot_hide_changed_live_id(self):
        def request():
            self.events.append('shutdown')
            self.domain.live_id = 42
            return 0
        self.domain.shutdown = request
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assert_unknown()
        self.assertEqual(['shutdown'], self.events)

    def test_same_qemu_reset_preserves_original_io_lifetime(self):
        original = self.domain.info
        reads = []

        def request():
            self.events.append('shutdown')
            reads.append(1)
            return 0

        def observe():
            if reads:
                if len(reads) == 1:
                    reads.append(1)  # Reset then off, same live ID.
                else:
                    self.domain.raw = 5
            return original()
        self.domain.shutdown = request
        self.domain.info = observe
        with mock.patch('nova.virt.libvirt.local_power.time.sleep'):
            self.stop()
        self.assert_stopped(['shutdown'])

    def test_connection_replacement_is_unknown(self):
        def request():
            self.events.append('shutdown')
            self.domain.raw = 5
            self.driver._host.get_connection.return_value = object()
            return 0
        self.domain.shutdown = request
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assert_unknown()
        self.assertEqual(['shutdown'], self.events)

    def test_timeout_zero_is_explicit_one_destroy_before_shutdown(self):
        self.flags(shutdown_timeout=0)
        self.stop()
        self.assert_stopped(['destroy'])
        self.assertEqual('shutdown_disabled_by_timeout',
            self.record()['action_receipts']['stop']['decision'])

    def test_fresh_no_acpi_no_agent_is_pre_send_destroy(self):
        original = self.domain.XMLDesc

        def xml(flags=0):
            root = etree.fromstring(original(flags).encode())
            root.find('features').remove(root.find('./features/acpi'))
            return etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc = xml
        self.stop()
        self.assert_stopped(['destroy'])
        self.assertEqual('no_shutdown_method',
            self.record()['action_receipts']['stop']['decision'])

    def test_missing_domain_never_supplies_already_off_proof(self):
        self.driver._host.get_guest.side_effect = exception.InstanceNotFound(
            instance_id=hotplug.UUID)
        self.assertRaises(exception.InstanceNotFound, self.stop)
        self.assertEqual([], self.events)
        self.assertEqual('powering-off', objects.Instance.get_by_uuid(
            self.context, hotplug.UUID).task_state)

    def test_transient_domain_refuses_before_power(self):
        self.domain.isPersistent = lambda: 0
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def test_direct_decorated_manager_cannot_clear_untracked_task(self):
        self.api._record_action_start(self.context, self.instance, 'stop')
        self.assertRaises(exception.DeviceMutationConflict,
            self.manager.stop_instance, self.context, self.instance, True)
        self.assertEqual([], self.events)
        self.assertEqual('active', objects.Instance.get_by_uuid(
            self.context, hotplug.UUID).vm_state)

    def test_direct_driver_cannot_enter_legacy_body(self):
        self.assertRaises(exception.DeviceMutationConflict,
                          self.driver.power_off, self.instance)
        self.assertEqual([], self.events)

    def test_old_service_75_refuses_actual_stop_before_task(self):
        db.service_update(self.context, objects.Service.get_by_compute_host(
            self.context, 'compute1').id, {'version': 75})
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, hotplug.UUID).task_state)
        self.assertEqual([], self.events)

    def test_unjoined_native_worker_cannot_release_or_finish(self):
        from nova.compute import lun_startup
        scopes, workers = [], []
        original = lun_startup.Invocation.run

        def run(scope, helper):
            scopes.append(scope)
            return original(scope, helper)

        def request():
            self.events.append('shutdown')
            worker = scopes[-1].worker()
            worker.__enter__()
            workers.append(worker)
            self.domain.raw = 5
            return 0
        self.domain.shutdown = request
        with mock.patch.object(lun_startup.Invocation, 'run', run):
            self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assert_unknown()
        workers[0].__exit__(None, None, None)
        self.assertRaises(exception.DeviceMutationConflict,
                          scopes[-1].check_native)
        self.duplicate()
        self.assertEqual(['shutdown'], self.events)

    def serials(self):
        original = self.domain.XMLDesc

        def xml(flags=0):
            root = etree.fromstring(original(flags).encode())
            for port in (10001, 10002):
                node = etree.SubElement(root.find('devices'), 'serial',
                                        type='tcp')
                etree.SubElement(node, 'source', mode='bind', host='127.0.0.1',
                                 service=str(port))
            return etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc = xml

    def test_serial_release_uses_original_ports_only_after_power(self):
        from nova.console import serial
        self.serials()
        original = serial.release_port

        def release(host, port):
            self.assertEqual(5, self.domain.raw)
            self.events.append('serial:' + str(port))
            return original(host, port)
        with mock.patch.object(serial, 'release_port', release):
            self.stop()
        self.assert_stopped(['shutdown', 'serial:10001', 'serial:10002'])

    def test_serial_partial_failure_keeps_domain_result_and_blocks_cpu(self):
        self.serials()

        def release(host, port):
            self.events.append('serial:' + str(port))
            if port == 10002:
                raise TimeoutError('allocator callback incomplete')
        with mock.patch('nova.console.serial.release_port', release):
            self.assertRaises(TimeoutError, self.stop)
        result = self.assert_unknown('stop_serial:1')
        self.assertEqual('CONFIRMED', result['phases']['stop_domain']['state'])
        self.assertNotIn('stop_cpu', result['phases'])
        self.duplicate()
        self.assertEqual(['shutdown', 'serial:10001', 'serial:10002'],
                         self.events)

    def test_changed_ordinary_backend_after_send_blocks_completion(self):
        original = self.domain.shutdown

        def request():
            value = original()
            self.domain.xml = {k: x.replace('/var/lib/nova/root.raw',
                '/var/lib/nova/replacement.raw')
                for k, x in self.domain.xml.items()}
            return value
        self.domain.shutdown = request
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assert_unknown()
        self.assertEqual(['shutdown'], self.events)

    def test_malformed_timing_is_not_silently_defaulted(self):
        db.instance_system_metadata_update(self.context, hotplug.UUID,
            {'image_os_shutdown_timeout': 'bad'}, False)
        self.instance = objects.Instance.get_by_uuid(
            self.context, hotplug.UUID, expected_attrs=['system_metadata'])
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def cpus(self, strategy='cpu_state'):
        self.flags(cpu_power_management=True,
                   cpu_power_management_strategy=strategy, group='libvirt')
        self.flags(cpu_dedicated_set='1-4', group='compute')
        numa = objects.InstanceNUMATopology(self.context,
            instance_uuid=hotplug.UUID, cells=[objects.InstanceNUMACell(
                id=0, cpuset={0, 1}, pcpuset=set(), memory=1024,
                cpu_pinning_raw={'0': '2', '1': '8'}, cpuset_reserved={3})])
        numa.create()
        from nova.compute import local_power_contract
        from oslo_serialization import jsonutils
        saved = db.instance_extra_get_by_instance_uuid(
            self.context, hotplug.UUID, columns=['numa_topology'])
        loaded = objects.Instance.get_by_uuid(self.context, hotplug.UUID)
        self.assertEqual(local_power_contract.numa_binding(
            jsonutils.loads(saved['numa_topology'])),
            self.driver.cpu_api.stop_plan(loaded,
                jsonutils.loads(saved['numa_topology']))['numa'])

    def test_cpu_actual_privsep_busy_is_explicit_best_effort(self):
        self.cpus()
        # Fake sysfs only; execute actual decorated Core privsep function.
        from nova.tests import fixtures
        self.useFixture(fixtures.PrivsepFixture())
        from nova.virt.libvirt.cpu import core
        with mock.patch.object(core, 'exists', return_value=True), \
                mock.patch('nova.filesystem.write_sys',
                    side_effect=exception.DeviceBusy(
                        file_path='fake-online')) as write, \
                mock.patch('nova.filesystem.read_sys', return_value='1'):
            self.stop()
        self.assertEqual(2, write.call_count)
        self.assert_stopped(['shutdown'])
        result = self.record()['phase_results']['stop_cpu']['output']
        self.assertEqual('completed_best_effort', result['outcome'])
        self.assertEqual([dict(cpu=2, returned=False, observed=True),
                          dict(cpu=3, returned=False, observed=True)],
                         result['targets'])

    def test_cpu_governor_nonapplied_is_typed_best_effort(self):
        self.cpus('governor')
        from nova.tests import fixtures
        self.useFixture(fixtures.PrivsepFixture())
        from nova.virt.libvirt.cpu import core
        with mock.patch.object(core, 'exists', return_value=True), \
                mock.patch('nova.filesystem.write_sys') as write, \
                mock.patch('nova.filesystem.read_sys',
                           return_value='performance'):
            self.stop()
        self.assertEqual(2, write.call_count)
        self.assert_stopped(['shutdown'])
        values = self.record()[
            'phase_results']['stop_cpu']['output']['targets']
        self.assertEqual([dict(cpu=i, returned='performance',
                               observed='performance') for i in (2, 3)],
                         values)

    def test_cpu_partial_reply_loss_retains_confirmed_domain(self):
        self.cpus()
        from nova.virt.libvirt.cpu import core
        with mock.patch.object(core, 'set_offline',
                side_effect=[True, TimeoutError(
                    'privsep reply lost')]) as call, \
                mock.patch.object(core, 'get_online', return_value=False):
            self.assertRaises(TimeoutError, self.stop)
        self.assertEqual(2, call.call_count)
        result = self.assert_unknown('stop_cpu')
        self.assertEqual('CONFIRMED', result['phases']['stop_domain']['state'])
        self.duplicate()
        self.assertEqual(['shutdown'], self.events)

    def share(self, shared=False, proto='NFS'):
        from types import SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.virt.libvirt import share_mount
        from nova.virt.libvirt.volume import mount
        mapping = objects.ShareMapping(self.context, uuid=uuids.mapping,
            instance_uuid=hotplug.UUID, share_id=uuids.share, status='active',
            tag='data', export_location='server:/share', share_proto=proto)
        mapping.create()
        intent = share_mount.prepare(self.driver, self.instance, mapping,
                                     'mount')
        self.table = share_mount.expected_mount(intent)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount',
                      lambda path: self.table)
        host_manager = mount._HostMountStateManager()
        host_manager.restore_owned([(intent, share_mount.result(
            intent, 'mounted', self.table))], 'compute1')
        host_manager.host_up(SimpleNamespace(list_guests=lambda **kw: []))
        if shared:
            point = host_manager.state.mountpoints[intent['mountpoint']]
            point.add_attachment(uuids.share, uuids.other)
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__',
                      host_manager)
        self.rmdir = mock.Mock()
        self.stub_out('nova.privsep.path.rmdir', self.rmdir)
        return mapping, host_manager, intent

    def test_actual_share_umount_and_parent_final_status(self):
        mapping, host_manager, intent = self.share()

        def umount(path):
            self.assertEqual(5, self.domain.raw)
            self.assertEqual('active', objects.ShareMapping.
                get_by_instance_uuid_and_share_id(self.context, hotplug.UUID,
                    mapping.share_id).status)
            self.events.append('umount')
            self.table = None
        with mock.patch('nova.privsep.fs.umount_once', umount):
            self.stop()
        self.assert_stopped(['shutdown', 'umount'])
        self.assertEqual('inactive', objects.ShareMapping.
            get_by_instance_uuid_and_share_id(self.context, hotplug.UUID,
                                              mapping.share_id).status)
        self.assertEqual({}, host_manager.state.pending_mounts)
        self.rmdir.assert_not_called()

    def test_share_other_reference_is_retained_without_umount(self):
        mapping, host_manager, intent = self.share(shared=True)
        with mock.patch('nova.privsep.fs.umount_once') as call:
            self.stop()
        call.assert_not_called()
        self.assert_stopped(['shutdown'])
        result = self.record()['phase_results']['mount:' + mapping.uuid]
        self.assertEqual('retained', result['output']['outcome'])

    def lost_share_confirmation(self, committed, shared=False):
        from nova.compute import lun_local_power
        from nova.virt.libvirt.volume import mount
        mapping, singleton, intent = self.share(shared=shared)
        original = lun_local_power.LocalPowerSession.action
        def action(session, name, *args):
            if name == 'confirm' and args[0]['phase'] == 'mount:' + mapping.uuid:
                if committed:
                    original(session, name, *args)
                raise TimeoutError('share confirm reply lost')
            return original(session, name, *args)
        self.stub_out('nova.compute.lun_local_power.LocalPowerSession.action', action)
        def unmount(path):
            self.events.append('umount')
            self.table = None
        with mock.patch('nova.privsep.fs.umount_once', side_effect=unmount):
            self.assertRaises(TimeoutError, self.stop)
        self.assertEqual(['shutdown'] + ([] if shared else ['umount']), self.events)
        path = intent['mountpoint']
        self.assertEqual(1, len(singleton.pending_resources()))
        self.assertEqual(1, len(singleton.state.mountpoints[path].references))
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertEqual(0 if committed else 1, len(refs['pending']))
        singleton.host_down()
        singleton.restore_lifecycle(refs['current'], refs['pending'], 'compute1')
        singleton.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertRaises(exception.DeviceMutationConflict, singleton.state._require_settled, path)
        fresh = mount._HostMountStateManager()
        fresh.restore_lifecycle(refs['current'], refs['pending'], 'compute1')
        fresh.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual(0 if committed else 1, len(fresh.pending_resources()))
        self.duplicate()
        self.assertEqual(['shutdown'] + ([] if shared else ['umount']), self.events)

    def test_share_umount_confirm_failure_keeps_reference_and_quarantine(self):
        self.lost_share_confirmation(False)

    def test_share_umount_committed_lost_confirm_keeps_local_quarantine(self):
        self.lost_share_confirmation(True)

    def test_share_retained_user_confirm_failure_keeps_reference(self):
        self.lost_share_confirmation(False, shared=True)

    def test_old_service_stop_reply_cannot_admit_new_shared_mount_contract(self):
        from nova.compute import local_power_contract
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        db.service_update(self.context, service.id, dict(version=81))
        before = db.instance_get_by_uuid(self.context, hotplug.UUID)
        self.assertEqual(local_power_contract.STOP_READINESS_VERSION,
                         self.manager.require_local_stop(self.context))
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        after = db.instance_get_by_uuid(self.context, hotplug.UUID)
        self.assertEqual(before.device_admission_generation, after.device_admission_generation)
        self.assertEqual(before.task_state, after.task_state)
        self.assertEqual([], self.events)

    def test_umount_reply_loss_remains_pending_across_host_generation(self):
        mapping, host_manager, intent = self.share()
        with mock.patch('nova.privsep.fs.umount_once',
                side_effect=TimeoutError('late umount')) as call:
            self.assertRaises(TimeoutError, self.stop)
        call.assert_called_once()
        self.assert_unknown('mount:' + mapping.uuid)
        self.assertEqual('active', objects.ShareMapping.
            get_by_instance_uuid_and_share_id(self.context, hotplug.UUID,
                                              mapping.share_id).status)
        refs = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1')
        self.assertEqual([dict(intent, action='umount')],
                         [item['reference'] for item in refs['pending']])
        self.table = None
        self.duplicate()
        self.assertTrue(host_manager.state.pending_mounts)
        self.rmdir.assert_not_called()

    def test_nonadmin_api_existing_stop_still_works_with_flags_off(self):
        from nova import context
        self.flags(enable_lun_hotplug=False, device_mutation_enabled=False,
                   group='compute')
        self.context = context.RequestContext('user', 'project')
        self.instance = objects.Instance.get_by_uuid(
            self.context, hotplug.UUID)
        self.stop()
        self.assert_stopped(['shutdown'])

    def enable_conductor(self):
        from nova.conductor import rpcapi as conductor_rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import (
            ConductorWire)
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        return wire

    def test_conductor_no_sql_or_transaction_at_actual_power_and_finish(self):
        from oslo_db import exception as db_exception
        self.enable_conductor()
        original = self.domain.shutdown

        def request():
            self.assertTrue(db.DISABLE_DB_ACCESS)
            self.assertRaises(db_exception.NoEngineContextEstablished,
                              lambda: self.context.session)
            return original()
        self.domain.shutdown = request
        self.stop()
        self.assert_stopped(['shutdown'])

    def test_conductor_lost_dispatch_reply_sends_nothing(self):
        from oslo_serialization import jsonutils
        wire = self.enable_conductor()

        def lose(context, method, request, result):
            if jsonutils.loads(request).get(
                    'objmethod') == 'local_power_dispatch':
                wire.after = None
                raise TimeoutError('dispatch reply lost')
        wire.after = lose
        self.assertRaises(TimeoutError, self.stop)
        self.assert_unknown()
        self.duplicate()
        self.assertEqual([], self.events)

    def test_conductor_lost_claim_reply_sends_nothing(self):
        from oslo_serialization import jsonutils
        wire = self.enable_conductor()

        def lose(context, method, request, result):
            if jsonutils.loads(request).get('objmethod') == 'claim':
                wire.after = None
                raise TimeoutError('claim reply lost')
        wire.after = lose
        self.assertRaises(TimeoutError, self.stop)
        self.assertTrue(self.record()['owner_id'])
        self.assertEqual({}, self.record()['phases'])
        self.duplicate()
        self.assertEqual([], self.events)

    def test_conductor_lost_finish_reply_observes_terminal_no_replay(self):
        from oslo_serialization import jsonutils
        wire = self.enable_conductor()

        def lose(context, method, request, result):
            if jsonutils.loads(request).get(
                    'objmethod') == 'local_power_finish_stop':
                wire.after = None
                raise TimeoutError('finish reply lost')
        wire.after = lose
        self.assertRaises(TimeoutError, self.stop)
        self.assertEqual('succeeded', self.duplicate()['status'])
        self.assert_stopped(['shutdown'])

    def mutate(self, model, values, **filters):
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(model).filter_by(**filters).update(
                values)

    def test_changed_bdm_before_receiver_has_no_effect(self):
        from nova.db.main import models
        original = self.client.call.side_effect

        def delivery(context, method, **kwargs):
            if method == 'stop_instance':
                self.mutate(models.BlockDeviceMapping,
                            {'device_name': '/dev/sdz'}, uuid=self.bdm().uuid)
            return original(context, method, **kwargs)
        self.client.call.side_effect = delivery
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)
        self.assertEqual({}, self.record()['phases'])

    def test_changed_full_topology_before_receiver_has_no_effect(self):
        from nova.db.main import models
        original = self.client.call.side_effect

        def delivery(context, method, **kwargs):
            if method == 'stop_instance':
                self.mutate(models.InstanceLunTopology, {'revision': 100},
                            instance_uuid=hotplug.UUID)
            return original(context, method, **kwargs)
        self.client.call.side_effect = delivery
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def test_lost_owner_after_power_keeps_dispatched_and_stops_children(self):
        from nova.db.main import models
        original = self.domain.shutdown

        def request():
            value = original()
            self.mutate(models.InstanceDeviceMutation,
                {'owner_generation': 99}, id=self.record()['id'])
            return value
        self.domain.shutdown = request
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assert_unknown()
        self.assertEqual(['shutdown'], self.events)
        self.duplicate()
        self.assertEqual(['shutdown'], self.events)

    def test_moved_host_after_power_cannot_finish_or_run_children(self):
        from nova.db.main import models
        original = self.domain.shutdown

        def request():
            value = original()
            self.mutate(models.Instance, {'host': 'compute2'},
                        uuid=hotplug.UUID)
            return value
        self.domain.shutdown = request
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assert_unknown()
        self.assertEqual(['shutdown'], self.events)

    def test_mixed_share_final_write_failure_rolls_back_every_status(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.db.main import pvs_mutation
        from nova.virt.libvirt import share_mount
        first, mounts, intent = self.share()
        second = objects.ShareMapping(self.context, uuid=uuids.second_mapping,
            instance_uuid=hotplug.UUID, share_id=uuids.second_share,
            status='active', tag='second', export_location='server:/share',
            share_proto='NFS')
        second.create()
        other_intent = share_mount.prepare(self.driver, self.instance, second,
                                           'umount')
        self.assertEqual(intent['mountpoint'], other_intent['mountpoint'])
        mounts.state.mountpoints[intent['mountpoint']].add_attachment(
            second.share_id, hotplug.UUID)
        original = pvs_mutation.write_lifecycle_mount_status
        writes = []

        def write(context, instance, intent, result):
            value = original(context, instance, intent, result)
            writes.append(value)
            if len(writes) == 2:
                raise RuntimeError('finish transaction interrupted')
            return value
        with mock.patch('nova.privsep.fs.umount_once', side_effect=lambda *a:
                setattr(self, 'table', None)), mock.patch.object(
                pvs_mutation, 'write_lifecycle_mount_status', write):
            self.assertRaises(RuntimeError, self.stop)
        self.assertEqual(2, len(writes))
        for mapping in (first, second):
            self.assertEqual('active', objects.ShareMapping.
                get_by_instance_uuid_and_share_id(self.context, hotplug.UUID,
                                                  mapping.share_id).status)
        self.assertTrue(all(p['state'] == 'CONFIRMED'
                            for p in self.record()['phases'].values()))
        self.assertEqual('powering-off', objects.Instance.get_by_uuid(
            self.context, hotplug.UUID).task_state)
        self.duplicate()
        self.assertEqual(['shutdown'], self.events)

    def test_omitted_lock_policy_records_stock_default_not_poweroff(self):
        self.stop()
        policy = self.record()['action_receipts']['stop']['before']['policy']
        self.assertEqual('stock_default_no_respawn', policy['lockfailure'])

    def test_late_shutdown_return_cannot_hide_elapsed_timeout(self):
        from types import SimpleNamespace
        self.flags(shutdown_timeout=5)
        # A return after the time budget is still unobserved in time.
        with mock.patch('nova.virt.libvirt.local_power.time', SimpleNamespace(
                monotonic=mock.Mock(side_effect=[0, 100]))):
            self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assert_unknown()
        self.assertEqual(['shutdown'], self.events)

    def test_unqualified_crash_restart_refuses_without_send(self):
        original = self.domain.XMLDesc
        self.domain.XMLDesc = lambda flags=0: original(flags).replace(
            '<on_crash>destroy', '<on_crash>restart')
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def test_raw_shutoff_still_active_is_not_completion(self):
        self.domain.isActive = lambda: 1
        self.assertRaises(exception.DeviceMutationConflict, self.stop, False)
        self.assert_unknown()
        self.assertEqual(['destroy'], self.events)

    def test_clean_shutdown_exception_never_uses_force_fallback(self):
        def request():
            self.events.append('shutdown')
            raise TimeoutError('request outcome unknown')
        self.domain.shutdown = request
        self.assertRaises(TimeoutError, self.stop)
        self.assert_unknown()
        self.duplicate()
        self.assertEqual(['shutdown'], self.events)

    def test_untracked_extra_frontend_refuses_before_send(self):
        for key, value in self.domain.xml.items():
            root = etree.fromstring(value.encode())
            disk = etree.SubElement(root.find('devices'), 'disk',
                                    type='file', device='disk')
            etree.SubElement(disk, 'source', file='/unknown.raw')
            etree.SubElement(disk, 'target', dev='sdz', bus='scsi')
            etree.SubElement(disk, 'address', type='drive', controller='0',
                             bus='0', target='0', unit='9')
            self.domain.xml[key] = etree.tostring(root, encoding='unicode')
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def test_unmanaged_actual_stop_preserves_legacy_native_body(self):
        from oslo_utils.fixture import uuidsentinel as uuids
        self.flags(device_mutation_enabled=False, enable_lun_hotplug=False,
                   group='compute')
        db.instance_create(self.context, dict(uuid=uuids.ordinary,
            project_id='project', user_id='user', host='compute1',
            vm_state='active', task_state=None,
            launched_at=timeutils.utcnow()))
        ordinary = objects.Instance.get_by_uuid(self.context, uuids.ordinary)
        self.domain.UUIDString = lambda: uuids.ordinary
        self.api.stop(self.context, ordinary, do_cast=False)
        self.assertEqual(['shutdown', 'destroy'], self.events)
        current = objects.Instance.get_by_uuid(self.context, uuids.ordinary)
        self.assertEqual('stopped', current.vm_state)
        self.assertIsNone(current.task_state)
        self.assertNotIn('token_id', self.deliveries[-1][1])

    def ordinary_binding(self, target='/dev/sda', kind='disk'):
        from oslo_utils.fixture import uuidsentinel as uuids
        return db.block_device_mapping_create(self.context, dict(
            uuid=uuids.ordinary_bdm, instance_uuid=hotplug.UUID,
            source_type='volume', destination_type='volume',
            volume_id=uuids.ordinary_volume,
            attachment_id=uuids.ordinary_attach,
            device_name=target, device_type=kind, disk_bus='scsi',
            delete_on_termination=False,
            connection_info='{"driver_volume_type":"rbd","data":{}}'),
            legacy=False)

    def test_ordinary_volume_target_must_exist_before_send(self):
        self.ordinary_binding('/dev/sdz')
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def test_ordinary_volume_category_must_match_before_send(self):
        self.ordinary_binding(kind='cdrom')
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def test_network_ordinary_sibling_retained_without_rebuild(self):
        binding = self.ordinary_binding()
        for key, xml in self.domain.xml.items():
            root = etree.fromstring(xml.encode())
            disk = root.find('./devices/disk')
            disk.set('type', 'network')
            source = disk.find('source')
            source.attrib.clear()
            source.set('protocol', 'rbd')
            source.set('name', 'pool/image')
            self.domain.xml[key] = etree.tostring(root, encoding='unicode')
        self.stop()
        self.assert_stopped(['shutdown'])
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, binding.volume_id, hotplug.UUID)
        self.assertEqual(binding.attachment_id, current.attachment_id)
        self.assertEqual(binding.connection_info, current.connection_info)

    def test_legacy_numa_read_cannot_perform_unowned_migration_write(self):
        self.flags(cpu_power_management=True, group='libvirt')
        before = '{"cells": []}'
        db.instance_extra_update_by_uuid(self.context, hotplug.UUID,
                                        {'numa_topology': before})
        with mock.patch.object(objects.InstanceNUMATopology,
                'obj_from_db_obj', side_effect=AssertionError(
                    'unowned NUMA loader')) as migrate:
            self.assertRaises(exception.DeviceMutationConflict, self.stop)
        migrate.assert_not_called()
        current = db.instance_extra_get_by_instance_uuid(
            self.context, hotplug.UUID, columns=['numa_topology'])
        self.assertEqual(before, current['numa_topology'])
        self.assertEqual([], self.events)

    def test_disabled_cpu_does_not_load_or_migrate_old_numa(self):
        before = '{"cells": []}'
        db.instance_extra_update_by_uuid(self.context, hotplug.UUID,
                                        {'numa_topology': before})
        with mock.patch.object(objects.InstanceNUMATopology,
                'obj_from_db_obj', side_effect=AssertionError(
                    'unowned NUMA loader')) as migrate:
            self.stop()
        migrate.assert_not_called()
        current = db.instance_extra_get_by_instance_uuid(
            self.context, hotplug.UUID, columns=['numa_topology'])
        self.assertEqual(before, current['numa_topology'])
        self.assert_stopped(['shutdown'])
        self.assertEqual('not_required', self.record()['phase_results'][
            'stop_cpu']['output']['outcome'])

    def test_enabled_cpu_without_numa_is_explicit_noop(self):
        self.flags(cpu_power_management=True, group='libvirt')
        self.stop()
        self.assert_stopped(['shutdown'])
        self.assertEqual('not_required', self.record()['phase_results'][
            'stop_cpu']['output']['outcome'])

    def test_conductor_rpc_never_runs_inside_native_subcall(self):
        from nova.compute import mutation_native
        wire = self.enable_conductor()
        native_calls = []
        original = mutation_native.NativeControl.native_call

        def native(scope, function, *args, **kwargs):
            native_calls.append(function)
            try:
                return original(scope, function, *args, **kwargs)
            finally:
                native_calls.pop()

        def before(method, request):
            self.assertEqual([], [f.__name__ for f in native_calls])
            return request
        wire.before = before
        with mock.patch.object(mutation_native.NativeControl,
                               'native_call', native):
            self.stop()
        self.assert_stopped(['shutdown'])

    def test_missing_live_id_before_send_refuses(self):
        original = self.domain.XMLDesc

        def xml(flags=0):
            root = etree.fromstring(original(flags).encode())
            root.attrib.pop('id', None)
            return etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc = xml
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def test_crashed_domain_is_not_already_off(self):
        self.domain.raw = 6
        self.assertRaises(exception.DeviceMutationConflict, self.stop)
        self.assertEqual([], self.events)

    def late_stop_witness(self, boundary):
        from types import SimpleNamespace
        self.flags(shutdown_timeout=5)
        self.serials()
        mapping, mounts, intent = self.share()
        wire = self.enable_conductor()
        clock = SimpleNamespace(now=0)
        if boundary == 'owner':
            from oslo_serialization import jsonutils

            def after(context, method, request, result):
                if (self.domain.raw == 5 and
                        jsonutils.loads(request).get('objmethod') ==
                        'local_power_check'):
                    clock.now = 10
            wire.after = after
        else:
            original = self.domain.info

            def info():
                if self.domain.raw == 5:
                    clock.now = 10
                return original()
            self.domain.info = info
        with mock.patch('nova.virt.libvirt.local_power.time', SimpleNamespace(
                monotonic=lambda: clock.now)), mock.patch(
                'nova.console.serial.release_port') as release, mock.patch(
                'nova.privsep.fs.umount_once', side_effect=lambda *a:
                setattr(self, 'table', None)) as umount:
            self.assertRaises(exception.DeviceMutationConflict, self.stop)
        record = self.assert_unknown()
        self.assertEqual({'stop_domain'}, set(record['phases']))
        release.assert_not_called()
        umount.assert_not_called()
        self.assertEqual('active', objects.ShareMapping.
            get_by_instance_uuid_and_share_id(self.context, hotplug.UUID,
                                              mapping.share_id).status)
        self.duplicate()
        self.assertEqual(['shutdown'], self.events)

    def test_late_owner_check_cannot_confirm_first_off_witness(self):
        self.late_stop_witness('owner')

    def test_late_native_read_cannot_confirm_first_off_witness(self):
        self.late_stop_witness('native')

    def qga_runtime(self, state='connected'):
        original = self.domain.XMLDesc

        def xml(flags=0):
            root = etree.fromstring(original(flags).encode())
            if flags == 0 and self.domain.raw != 5:
                root.find('./devices/channel/target').set('state', state)
            return etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc = xml

    @qga_source
    def test_qga_output_state_disappears_after_actual_stop(self):
        self.qga_runtime()
        self.enable_conductor()
        self.stop()
        self.assert_stopped(['shutdown'])

    def qga_persistent_drift(self, child, attribute, value):
        self.qga_runtime()
        original = self.domain.shutdown

        def shutdown():
            result = original()
            root = etree.fromstring(self.domain.xml[2].encode())
            root.find('./devices/channel/' + child).set(attribute, value)
            self.domain.xml[2] = etree.tostring(root, encoding='unicode')
            return result
        self.domain.shutdown = shutdown
        self.assertRaises((exception.DeviceMutationConflict,
                           exception.LunHotplugConflict), self.stop)
        self.assert_unknown()
        self.duplicate()
        self.assertEqual(['shutdown'], self.events)

    @qga_source
    def test_qga_persistent_target_identity_change_stays_unknown(self):
        self.qga_persistent_drift('target', 'name', 'other.agent')

    @qga_source
    def test_qga_persistent_source_change_stays_unknown(self):
        self.qga_persistent_drift('source', 'path', '/different/qga.sock')

    @qga_source
    def test_qga_disconnected_output_state_disappears_after_stop(self):
        self.qga_runtime('disconnected')
        self.stop()
        self.assert_stopped(['shutdown'])

    def test_timely_off_witness_does_not_time_limit_later_children(self):
        from types import SimpleNamespace
        from nova.console import serial
        self.flags(shutdown_timeout=5)
        self.serials()
        clock = SimpleNamespace(now=0)
        original = serial.release_port

        def release(host, port):
            clock.now = 10
            return original(host, port)
        with mock.patch('nova.virt.libvirt.local_power.time', SimpleNamespace(
                monotonic=lambda: clock.now)), mock.patch.object(
                serial, 'release_port', release):
            self.stop()
        self.assert_stopped(['shutdown'])
        self.assertEqual(10, clock.now)

    def ordinary_backend_stop(self, backend):
        from oslo_serialization import jsonutils
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.virt.libvirt.volume import fibrechannel
        from nova.virt.libvirt.volume import nfs
        binding = self.ordinary_binding()
        host = mock.Mock()
        host.find_secret.return_value = None
        if backend == 'nfs':
            volume_driver = nfs.LibvirtNFSVolumeDriver(host)
            ci = dict(driver_volume_type='nfs', serial=binding.volume_id,
                      data=dict(export='192.0.2.10:/cinder',
                                name='volume-' + binding.volume_id,
                                format='raw'))
            ci['data']['device_path'] = volume_driver._get_device_path(ci)
        else:
            volume_driver = object.__new__(
                fibrechannel.LibvirtFibreChannelVolumeDriver)
            volume_driver.host = host
            ci = dict(driver_volume_type='fibre_channel',
                      serial=binding.volume_id, data=dict(
                          target_wwn=['5006016843e00abc'], target_lun=8,
                          device_path='/dev/mapper/ordinary-' + backend,
                          encrypted=True, volume_id=binding.volume_id))
            if backend == 'luks':
                host.find_secret.return_value = mock.Mock()
                host.find_secret.return_value.UUIDString.return_value = (
                    uuids.ordinary_secret)
        conf = volume_driver.get_config(ci, dict(type='disk', dev='sda',
                                                 bus='scsi'))
        generated = conf.format_dom()
        if backend == 'luks':
            self.assertEqual(
                'luks', generated.find('encryption').get('format'))
        elif backend == 'luks2':
            self.assertIsNone(generated.find('encryption'))
            self.assertEqual(ci['data']['device_path'],
                             generated.find('source').get('dev'))
        else:
            self.assertEqual('file', generated.get('type'))
            self.assertEqual(ci['data']['device_path'],
                             generated.find('source').get('file'))
        for key, xml in self.domain.xml.items():
            root = etree.fromstring(xml.encode())
            disk = root.find('./devices/disk')
            disk.set('type', generated.get('type'))
            for tag in ('driver', 'source', 'encryption'):
                old = disk.find(tag)
                if old is not None:
                    disk.remove(old)
                new = generated.find(tag)
                if new is not None:
                    disk.append(copy.deepcopy(new))
            self.domain.xml[key] = etree.tostring(root, encoding='unicode')
        db.block_device_mapping_update(self.context, binding.id,
            {'connection_info': jsonutils.dumps(ci)}, legacy=False)
        before = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, binding.volume_id, hotplug.UUID).obj_to_primitive()
        xml_before = copy.deepcopy(self.domain.xml)
        self.enable_conductor()
        with mock.patch.object(self.driver, '_get_volume_config',
                side_effect=AssertionError('unexpected rebuild')) as build, \
                mock.patch.object(self.driver, '_connect_volume',
                side_effect=AssertionError('unexpected connect')) as connect, \
                mock.patch.object(self.driver, '_disconnect_volume',
                side_effect=AssertionError('unexpected disconnect')) as detach:
            self.stop()
        build.assert_not_called()
        connect.assert_not_called()
        detach.assert_not_called()
        self.assert_stopped(['shutdown'])
        self.assertEqual(xml_before, self.domain.xml)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, binding.volume_id, hotplug.UUID).obj_to_primitive()
        self.assertEqual(before, current)
        self.assertEqual('succeeded', self.record()['status'])
        host.create_secret.assert_not_called()
        host.delete_secret.assert_not_called()

    def test_native_luks1_ordinary_volume_sibling_stops_without_rebuild(self):
        self.ordinary_backend_stop('luks')

    def test_external_luks2_ordinary_sibling_stops_without_rebuild(self):
        self.ordinary_backend_stop('luks2')

    def test_nfs_volume_sibling_stops_without_connect_or_disconnect(self):
        self.ordinary_backend_stop('nfs')
