# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import contextlib
import copy
import importlib
from types import SimpleNamespace
from unittest import mock

import fixtures
import oslo_messaging as messaging
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import device_mutation_repository as repository
from nova.compute import manager
from nova.conductor import rpcapi as conductor_rpcapi
from nova.db.main import api as db
from nova import exception
from nova import objects
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
from nova.tests.unit.db.main import test_device_mutation_v2 as local
from nova.virt import block_device


class DeviceMutationV2ConductorTest(local.DeviceMutationV2Test):
    repo = property(lambda self: repository)
    test_local_write_and_receipt_rollback_together = None
    test_finish_topology_receipt_closure_rollback_and_stale_bdm = None

    def setUp(self):
        super().setUp()

        class CheckedWire(ConductorWire):

            def call(self, *args, **kwargs):
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                    return super().call(*args, **kwargs)
        self.wire = CheckedWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            self.indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      self.indirection)

    @property
    def subject(self):
        return importlib.import_module('nova.compute.device_mutation')

    def manager(self):
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        # Actual fallback path is used, not a mocked name/conflict.

        def fallback(*args):
            raise NotImplementedError()
        compute.driver = SimpleNamespace(capabilities={
            'supports_multiattach': True,
            'supports_tagged_attach_volume': True},
            get_device_name_for_instance=fallback)
        return compute

    def instance_object(self):
        return objects.Instance.get_by_uuid(self.context, uuids.instance)

    def queued(self, **kwargs):
        row, unused = self.begin(**kwargs)
        return self.action(row, 'handoff', next_role='compute',
                           next_host='compute1', next_step='reserve_bdm')

    def receive(self, queued):
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            return self.manager()._reserve_device_mutation(
                self.context, self.instance_object(), queued['id'],
                queued['handoff']['generation'], 'reserve_bdm')

    def test_actual_receiver_two_reservations_and_response_replay(self):
        queued = self.queued()
        first = self.receive(queued)
        second = self.receive(self.queued(token_id=uuids.token2,
            request=dict(local.REQUEST, volume_id=uuids.volume2)))
        self.assertEqual('reserve_attachment', first['handoff']['next_step'])
        names = [r['phase_results']['reserve_bdm']['output']['device_name']
                 for r in (first, second)]
        self.assertEqual(2, len(set(names)))
        self.assertEqual(first, self.receive(queued))
        self.assertEqual(2, len(db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)))

    def test_receiver_lost_claim_and_lost_handoff(self):
        queued = self.queued()

        def lose_claim(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'claim':
                self.wire.after = None
                raise messaging.MessagingTimeout('claim reply lost')
        self.wire.after = lose_claim
        self.assertRaises(messaging.MessagingTimeout, self.receive, queued)
        saved = self.get()
        self.assertTrue(saved['owner_id'])
        self.assertEqual(saved, self.receive(queued))
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))

    def test_receiver_rejects_flow1_and_old_object_before_claim(self):
        from nova.tests.unit.db.main import test_device_mutation as old
        queued = self.queued(request=old.REQUEST)
        self.assertRaises(exception.DeviceMutationConflict, self.receive,
                          queued)
        self.assertIsNone(self.get()['owner_id'])
        obj = objects.InstanceDeviceMutation(self.context, id=uuids.token)
        self.assertRaises(exception.ObjectActionError,
                          obj.obj_to_primitive, target_version='1.0')

    def scope(self):
        # Capture returned dispatch via the production scope constructor.
        original = self.repo.dispatch
        holder = []

        def dispatch(*args, **kwargs):
            if kwargs['phase'] == 'compute_volume_attach':
                scope = self.subject.dispatch_attach(
                    *args, instance_uuid=uuids.instance, project_id='project',
                    **kwargs)
                holder.append(scope)
                return scope.snapshot, scope.grant
            return original(*args, **kwargs)
        # Patch only this test's action dispatch routing, not OVO or SQL.
        action = self.action

        def scoped_action(row, method, **kwargs):
            if method == 'dispatch' and kwargs['phase'] == (
                    'compute_volume_attach'):
                return dispatch(self.context, row['id'],
                    expected_revision=row['revision'], owner=self.owner(row),
                    **kwargs)
            return action(row, method, **kwargs)
        self.action = scoped_action
        try:
            self.dispatched()
        finally:
            self.action = action
        return holder[0]

    def peers(self, error=False):
        events = []
        self.native_events = events

        class VolumeAPI:

            def get(peer, context, volume_id, **kwargs):
                return dict(id=volume_id, size=4, multiattach=False)

            def check_availability_zone(peer, *args, **kwargs):
                pass

            def attachment_update(peer, context, attachment, connector, name):
                self.assertFalse(self.wire.active)
                events.append('update')
                return {'connection_info': {'serial': uuids.volume,
                                            'data': {}}}

            def attachment_complete(peer, *args):
                events.append('complete')
                if error:
                    raise RuntimeError('complete uncertain')

            def attachment_delete(peer, *args):
                events.append('cleanup')
        return VolumeAPI(), SimpleNamespace(capabilities={},
            get_volume_connector=lambda instance: {}), events

    def attach(self, scope, error=False):
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)
        api, driver, events = self.peers(error)
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            scope.run_helper(lambda: device.attach(
                self.context, self.instance_object(), api, driver,
                device_mutation_scope=scope))
        return events

    def test_actual_explicit_and_finally_save_one_receipt(self):
        scope = self.scope()
        initial = scope.snapshot['revision']
        self.assertEqual(['update', 'complete'], self.attach(scope))
        self.assertEqual(initial + 1, self.get()['revision'])
        self.assertEqual(4, self.bdm().volume_size)
        self.assertRaises(exception.DeviceMutationConflict, self.attach, scope)
        self.assertFalse(any(name == 'save'
                             for method, name in self.wire.calls))

    def test_error_after_receipt_skips_finally_write_and_cleanup(self):
        scope = self.scope()
        initial = scope.snapshot['revision']
        self.assertRaises(RuntimeError, self.attach, scope, error=True)
        self.assertEqual(['update', 'complete'], self.native_events)
        self.assertEqual(initial + 1, self.get()['revision'])
        self.assertEqual(4, self.bdm().volume_size)
        self.assertTrue(scope.uncertain)
        self.assertRaises(exception.DeviceMutationConflict, scope.confirm, {})
        self.assertFalse(any(name == 'save'
                             for method, name in self.wire.calls))

    def test_uncertainty_before_save_and_busy_worker_block_confirmation(self):
        scope = self.scope()
        scope.mark_incomplete()
        self.assertRaises(exception.DeviceMutationConflict, self.attach, scope)
        self.assertIsNone(self.bdm().connection_info)
        self.assertRaises(exception.DeviceMutationConflict, scope.confirm, {})

    def test_lost_handoff_response_observes_original_reservation(self):
        queued = self.queued()

        def lose(context_data, method, request, response):
            data = jsonutils.loads(request)
            if data.get('objmethod') == 'handoff_owner':
                self.wire.after = None
                raise messaging.MessagingTimeout('handoff reply lost')
        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.receive, queued)
        saved = self.receive(queued)
        self.assertEqual('api1', saved['handoff']['to_host'])
        self.assertEqual('reserve_attachment', saved['handoff']['next_step'])
        self.assertEqual(1, len(db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)))
        self.assertRaises(exception.DeviceMutationConflict,
            self.manager()._reserve_device_mutation, self.context,
            self.instance_object(), queued['id'],
            queued['handoff']['generation'] + 1, 'reserve_bdm')

    def test_old_conductor_contract_rejects_before_claim(self):
        from oslo_versionedobjects import exception as ovo_exception
        from nova.objects import base
        queued = self.queued()

        class OldMutation(base.NovaObject):
            VERSION = '1.0'
        registry = dict(base.NovaObjectRegistry.obj_classes())
        registry['InstanceDeviceMutation'] = [OldMutation]
        self.wire.server_registry = registry
        self.assertRaises(ovo_exception.IncompatibleObjectVersion,
                          self.receive, queued)
        self.wire.server_registry = None
        self.assertEqual(queued, self.get())

    def test_lost_checkpoint_reply_latches_scope_but_keeps_receipt(self):
        scope = self.scope()

        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == (
                    'write_volume_attach_state'):
                self.wire.after = None
                raise messaging.MessagingTimeout('checkpoint reply lost')
        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.attach, scope)
        self.assertTrue(scope.uncertain)
        self.assertEqual('DISPATCHED', scope.poll()['phases'][
            'compute_volume_attach']['state'])
        self.assertEqual(4, self.bdm().volume_size)
        self.assertRaises(exception.DeviceMutationConflict, self.attach, scope)

    def test_wrong_device_binding_rejects_before_any_native_peer(self):
        scope = self.scope()
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        bdm.attachment_id = uuids.other
        device = block_device.DriverVolumeBlockDevice(bdm)
        api, driver, events = self.peers()
        self.assertRaises(exception.DeviceMutationConflict, scope.run_helper,
            lambda: device.attach(self.context, self.instance_object(), api,
                driver, device_mutation_scope=scope))
        self.assertEqual([], events)
        self.assertIsNone(self.bdm().connection_info)

    def test_parallel_workers_one_receipt_and_sticky_uncertainty(self):
        import eventlet
        scope = self.scope()
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)

        def helper():
            scope.bind_device(device)
            device._device_mutation_scope = scope
            device['connection_info'] = {'serial': uuids.volume, 'data': {}}
            device.volume_size = 4

            def worker():
                with scope.worker():
                    device.save()
            pool = eventlet.GreenPool(2)
            pool.spawn(worker)
            pool.spawn(worker)
            pool.waitall()
            with scope.worker():
                self.assertRaises(exception.DeviceMutationConflict,
                                  scope.confirm, {})
                scope.mark_incomplete()
        scope.run_helper(helper)
        self.assertEqual(scope.grant['revision'] + 1, self.get()['revision'])
        self.assertTrue(scope.uncertain)
        self.assertRaises(exception.DeviceMutationConflict, scope.confirm, {})

    def test_untracked_managed_helper_save_cannot_bypass_local_receipt(self):
        self.completed(managed=True)
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)
        device['connection_info'] = dict(serial=uuids.other_volume, data={})
        self.assertRaises(exception.DeviceMutationConflict, device.save)
        self.assertEqual(uuids.volume,
                         jsonutils.loads(self.bdm().connection_info)['serial'])

    def test_untracked_managed_api_detach_refuses_before_cinder(self):
        from nova.compute import api as compute_api
        self.completed(managed=True)
        api = object.__new__(compute_api.API)
        api.servicegroup_api = SimpleNamespace(
            service_is_up=lambda service: True)
        api.volume_api = SimpleNamespace(begin_detaching=lambda *a: self.fail(
            'untracked Cinder mutation'))
        instance = self.instance_object()
        instance.services = objects.ServiceList(objects=[
            objects.Service(binary='nova-compute')])
        self.assertRaises(exception.DeviceMutationConflict, api._detach_volume,
            self.context, instance, dict(id=uuids.volume))

    def test_untracked_managed_libvirt_detach_refuses_before_domain_call(self):
        from nova.virt.libvirt import driver as libvirt_driver
        self.completed(managed=True)
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = SimpleNamespace(get_guest=lambda *args: self.fail(
            'untracked native domain access'))
        self.assertRaises(exception.DeviceMutationConflict,
            driver.detach_volume,
            self.context, dict(serial=uuids.volume, data={}),
            self.instance_object(), '/dev/vdb')

    def test_untracked_manager_attach_refusal_never_enters_old_cleanup(self):
        import inspect
        from nova.compute import utils as compute_utils
        self.completed(managed=True)
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        compute = self.manager()
        compute.volume_api, compute.driver, events = self.peers()
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        with mock.patch.object(compute_utils,
            'notify_about_volume_attach_detach'):
            self.assertRaises(exception.DeviceMutationConflict,
                inspect.unwrap(manager.ComputeManager.attach_volume),
                compute, self.context, self.instance_object(), bdm)
        self.assertEqual([], events)
        self.assertEqual(1, len(db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)))

    def test_unscoped_actual_helper_save_remains_legacy(self):
        scope = self.scope()
        # A retained scope must not globally redirect another BDM's save.
        db.instance_create(self.context, dict(uuid=uuids.other_instance,
            project_id='project', user_id='user', host='compute1',
            vm_state='active', task_state=None))
        bdm = objects.BlockDeviceMapping(self.context,
            uuid=uuids.other_bdm, instance_uuid=uuids.other_instance,
            volume_id=uuids.volume2, source_type='volume',
            destination_type='volume', device_name='/dev/vdc',
            disk_bus=None, device_type=None, attachment_id=uuids.attachment2,
            boot_index=None, guest_format=None, tag=None)
        bdm.create()
        device = block_device.DriverVolumeBlockDevice(bdm)
        api, driver, events = self.peers()
        # Concurrent live retained scope has no effect on this actual helper.
        scope.run_helper(lambda: device.attach(self.context,
            objects.Instance.get_by_uuid(self.context, uuids.other_instance),
            api, driver))
        stored = db.block_device_mapping_get_all_by_instance(
            self.context, uuids.other_instance)[0]
        self.assertEqual(4, stored.volume_size)
        self.assertEqual(['update', 'complete'], events)
        self.assertIsNone(self.bdm().connection_info)

    def test_readonly_disk_helper_and_managed_finish_bind_actual_ci(self):
        from nova.compute import device_mutation_contract as contract
        from nova.db.main import lun_hotplug
        from nova.db.main import models
        from nova.tests.unit.virt.libvirt import (
            test_device_mutation as fixture)
        from nova.tests.unit.virt.libvirt import (
            test_lun_topology as xmlfixture)
        from nova.virt.libvirt import device_mutation as descriptors

        xml = xmlfixture.XML.replace(xmlfixture.UUID, uuids.instance)
        snap = descriptors.snapshot(xml)
        topology = dict(instance_uuid=uuids.instance, revision=7,
            machine=dict(snap['machine'],
                pci_controllers=snap['pci_controllers'],
                usb_controllers=snap['usb_controllers']),
            preserved_devices=list(snap['devices'].values()),
            controllers=[], allocations={})
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(
                instance_uuid=uuids.instance, schema_version=1, revision=7,
                controllers='[]', allocations='{}',
                machine=jsonutils.dumps(topology['machine']),
                preserved_devices=jsonutils.dumps(
                    topology['preserved_devices'])))
        baseline = descriptors.capture(uuids.instance, {'config': xml},
                                        running=False, topology=topology)
        with mock.patch.dict(local.BASELINE, baseline, clear=True):
            scope = self.scope()
        api, driver, events = self.peers()
        update = api.attachment_update

        def readonly_update(*args):
            result = update(*args)
            result['connection_info']['data']['access_mode'] = 'ro'
            return result
        api.attachment_update = readonly_update
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
            scope.run_helper(lambda: device.attach(
                self.context, self.instance_object(), api, driver,
                device_mutation_scope=scope))
        ci = jsonutils.loads(self.bdm()['connection_info'])
        self.assertEqual('ro', ci['data']['access_mode'])
        self.assertEqual(['update', 'complete'], events)
        binding = dict(fixture.BINDING, volume_id=uuids.volume,
            bdm_uuid=uuids.bdm, attachment_id=uuids.attachment,
            disk_bus=None, device_type=None,
            connection_info_hash=contract.digest(ci))
        disk = fixture.DISK.replace('</disk>', '<readonly/></disk>')
        verification = descriptors.disk_attach(baseline,
            {'config': xml.replace('</devices>', disk + '</devices>')},
            binding, fixture.SOURCE, connection_info=ci)
        result = dict(volume_id=uuids.volume, bdm_uuid=uuids.bdm,
            attachment_id=uuids.attachment, attached=True,
            verification=verification)
        row = scope.confirm(result)
        self.action(row, 'finish', outcome='succeeded', completion=result)
        saved = lun_hotplug.get_topology(self.context, uuids.instance)
        self.assertEqual(8, saved['revision'])
        self.assertEqual(topology['preserved_devices'],
                         saved['preserved_devices'][:-1])
        self.assertTrue(self.get()['phase_results'][
            'compute_volume_attach']['output']['verification']['readonly'])

    def test_actual_api_lost_reserve_reply_retains_bdm_and_admission(self):
        from nova.compute import api as compute_api
        compute = self.manager()
        sends = []

        class Peer:
            def require_volume_secret_contract(peer, context, host, version):
                self.assertEqual(('compute1', 1), (host, version))
                return version

            def require_storage_contract(peer, context, host, version):
                return version

            def reserve(peer, context, instance, token, generation, step):
                sends.append('reserve')
                compute._reserve_device_mutation(context, instance, token,
                                                  generation, step)
                raise messaging.MessagingTimeout('reserve reply lost')

            def reserve_block_device_name(peer, context, instance, device,
                                           volume_id, **kwargs):
                sends.append('legacy-reserve')
                compute.reserve_block_device_name(context, instance, device,
                                                   volume_id, **kwargs)
                raise messaging.MessagingTimeout('reserve reply lost')

        api = object.__new__(compute_api.API)
        api._storage_mutation_transport = Peer()
        api.compute_rpcapi = api._storage_mutation_transport
        instance = self.instance_object()
        self.assertRaises(messaging.MessagingTimeout, api._attach_volume,
            self.context, instance, dict(id=uuids.volume, multiattach=False),
            None, None, None, delete_on_termination=True)
        bdms = db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)
        self.assertEqual(1, len(bdms))
        self.assertTrue(bdms[0]['delete_on_termination'])
        self.assertEqual(['reserve'], sends)
        rows = repository.list_open(self.context, instance_uuid=uuids.instance,
                                    project_id='project')
        self.assertEqual(1, len(rows))
        self.assertEqual(bdms[0]['uuid'], rows[0]['phase_results'][
            'reserve_bdm']['output']['bdm_uuid'])
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def _legacy_attach_case(self, **kwargs):
        return self._receiver_attach_case(**kwargs)

    def _modern_scoped_receiver_case(self, **kwargs):
        return self._receiver_attach_case(incoming_native=True, modern=True,
                                         **kwargs)

    def _receiver_attach_case(self, failure=None, public_wire=True,
                              incoming_foundation=False, incoming_native=False,
                              incoming_running=False, modern=False,
                              protocol='iscsi', crypto=None, crypto_failure=None, managed=False,
                              nfs_block_root=False, keep_native_connector=False, nfs_file_root=None, nfs_cdrom=None,
                              nfs_root_encrypted=False, nfs_kernel_policy=False, nfs_needed=False):
        from nova.compute import api as compute_api
        from nova.compute import storage_mutation
        from nova.compute import utils as compute_utils
        from nova.tests.unit.virt.libvirt import test_device_mutation as disks
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.virt.libvirt import storage_adapters
        owned_factory = storage_adapters.driver_for_attach
        if incoming_native:
            incoming_foundation = True
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'active' if incoming_running else 'stopped'})
        if not modern:
            bdm = self._attached_bdm()
            bdm.attachment_id = None
            bdm.connection_info = None
            bdm.volume_size = None
            bdm.save()
        events, queue = [], []
        self.legacy_attach_events = events
        selected_path = '/dev/nvme4n2' if protocol == 'nvmeof' else '/dev/selected'
        if crypto is not None:
            from os_brick import utils as brick_utils
            self.assertTrue(incoming_native)
            selected_path = brick_utils._symlink_name_from_device_path(
                '/dev/nvme4n2' if protocol == 'nvmeof' else '/dev/sda')
        xml = [fixture.XML.replace(fixture.UUID, uuids.instance)]
        if protocol == 'nfs':
            # The topology fixture omits root storage details. A complete
            # native inventory needs the ordinary root source before sealing.
            xml[0] = xml[0].replace('<disk type="file" device="disk">',
                '<disk type="file" device="disk"><driver name="qemu" type="raw"/>'
                '<source file="/var/lib/nova/instances/%s/disk"/>' % uuids.instance)
            if nfs_block_root:
                xml[0] = xml[0].replace('<disk type="file" device="disk">',
                    '<disk type="block" device="disk">').replace(
                    '<source file="/var/lib/nova/instances/%s/disk"/>' % uuids.instance,
                    '<source dev="/dev/root-volume"/>')
            if nfs_file_root is not None:
                path, fmt = nfs_file_root
                xml[0] = xml[0].replace('/var/lib/nova/instances/%s/disk' % uuids.instance, path).replace(
                    '<driver name="qemu" type="raw"/>', '<driver name="qemu" type="%s"/>' % fmt)
                if nfs_root_encrypted:
                    xml[0] = xml[0].replace('<source file="%s"/>' % path,
                        '<source file="%s"><encryption format="luks">'
                        '<secret type="passphrase" uuid="%s"/></encryption></source>' % (path, uuids.root_secret))
            if nfs_cdrom is not None:
                xml[0] = xml[0].replace('</devices>', nfs_cdrom + '</devices>')
        compute = self.manager()
        compute._notify_about_instance_usage = lambda *args, **kwargs: None

        def connection_info(volume_id):
            data = dict(access_mode='ro', volume_id=volume_id)
            if protocol == 'nfs':
                data.update(export='192.0.2.20:/volumes', name='volume-' + volume_id, format='raw')
            if protocol == 'nvmeof':
                data.update(target_nqn='nqn.test:volume', host_nqn='nqn.test:host',
                    vol_uuid=uuids.namespace, portals=[['192.0.2.70', '4420', 'tcp']])
            if crypto is not None:
                data['encrypted'] = True
                if protocol == 'iscsi':
                    data.update(target_iqn='iqn.2024-01.test:volume', target_portal='192.0.2.70:3260', target_lun=7)
                elif protocol == 'fibre_channel':
                    data.update(target_wwn=['5006016843e00abc'], target_lun=7)
            return dict(driver_volume_type=protocol, data=data)

        class Cinder:
            def get_volume_encryption_metadata(peer, *args):
                raise AssertionError('unbound encryption metadata leaf')

            def get(peer, context, volume_id, **kwargs):
                return dict(id=volume_id, size=4, multiattach=False,
                            attach_status='detached')

            def check_availability_zone(peer, *args, **kwargs):
                pass

            def attachment_create_once(peer, context, volume, instance):
                self.assertTrue(modern)
                self.assertEqual((uuids.volume, uuids.instance),
                                 (volume, instance))
                events.append('create')
                return {'id': uuids.attachment}

            def attachment_update_once(peer, context, attachment, connector,
                                       mountpoint):
                self.assertTrue(modern)
                self.assertEqual((uuids.attachment, '/dev/vdb'),
                                 (attachment, mountpoint))
                self.assertEqual(self.incoming_native_connector, connector)
                events.append('update')
                return {'connection_info': connection_info(uuids.volume)}

            def attachment_complete_once(peer, context, attachment):
                self.assertTrue(modern)
                self.assertEqual(uuids.attachment, attachment)
                events.append('complete')
                if failure == 'attach':
                    raise TimeoutError('attachment complete reply lost')

            def initialize_connection_once(
                peer, context, volume_id, connector):
                events.append('initialize')
                if incoming_native:
                    self.assertEqual(self.incoming_native_connector, connector)
                    return connection_info(volume_id)
                self.assertEqual(dict(host='compute1'), connector)
                return dict(driver_volume_type='iscsi',
                            data=dict(access_mode='ro'))

            def attach_once(peer, context, volume_id,
                            instance_uuid, name, mode='rw'):
                self.assertEqual((uuids.volume, uuids.instance, '/dev/vdb',
                    'ro'),
                                 (volume_id, instance_uuid, name, mode))
                events.append('attach')
                if failure == 'attach':
                    raise TimeoutError('legacy attach reply lost')

            def terminate_connection_once(peer, *args):
                events.append('terminate')

            def detach_once(peer, *args):
                events.append('detach-remote')
        compute.volume_api = Cinder()

        def native(context, ci, instance, mountpoint, **kwargs):
            events.append('native')
            ci['data']['device_path'] = '/dev/selected'
            disk = disks.DISK.replace('type="file"', 'type="block"').replace(
                'file="/fake/volume"', 'dev="/dev/selected"').replace(
                '</disk>', '<readonly/></disk>')
            xml[0] = xml[0].replace('</devices>', disk + '</devices>')
            if failure == 'native':
                raise TimeoutError('legacy native attach reply lost')
        guest = SimpleNamespace(get_power_state=lambda host: 4,
            get_xml_desc=lambda **kwargs: xml[0])
        driver = SimpleNamespace(capabilities={},
            _host=SimpleNamespace(get_guest=lambda instance: guest),
            get_volume_connector=lambda instance: dict(host='compute1'),
            attach_volume=native, detach_volume=lambda *a,
                **k: events.append('detach'))
        if public_wire:
            from nova.virt.libvirt import driver as libvirt_driver
            real_driver = object.__new__(libvirt_driver.LibvirtDriver)
            real_driver.__dict__.update(driver.__dict__)
            driver = real_driver
        compute.driver = driver
        if incoming_native:
            from lxml import etree
            from os_brick.initiator.connectors import fibre_channel, iscsi
            from nova.network import model as network_model
            from nova.tests import fixtures as nova_fixtures
            from nova.tests.fixtures import libvirt as fakelibvirt
            from nova.tests.unit import fake_flavor
            from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
            from nova.virt.libvirt import guest as guest_module, host, ordinary_nvme_guard
            from nova.virt.libvirt import ordinary_scoped_attach as incoming
            self.useFixture(nova_fixtures.LibvirtFixture())
            # Keep the actual class methods; only the native domain/remote
            # storage leaves are simulated in this receiver integration case.
            for name in ('attach_volume', 'detach_volume', 'get_volume_connector'):
                driver.__dict__.pop(name, None)
            driver._host = object.__new__(host.Host)
            driver._host._supports_amd_sev = False
            driver._volume_api = compute.volume_api
            driver.disk_cachemodes = {}
            guard = ordinary_nvme_guard.Guard(driver._host, self.context, 'compute1', driver=driver)
            driver._host._ordinary_nvme_guard = guard
            instance = self.instance_object()
            instance.image_ref, instance.system_metadata = '', {'image_architecture': 'x86_64'}
            instance.flavor = fake_flavor.fake_flavor_obj(self.context, vcpus=1, memory_mb=128, root_gb=0)
            instance.old_flavor = instance.new_flavor = None
            instance.info_cache = objects.InstanceInfoCache(self.context, instance_uuid=instance.uuid,
                network_info=network_model.NetworkInfo())
            instance.save()
            domain = mock.Mock()
            domain.UUIDString.return_value = uuids.instance
            domain.info.return_value = (1 if incoming_running else 5, 128, 128, 1, 0)
            domain.ID.return_value = 1 if incoming_running else -1
            domain.isPersistent.return_value = True
            live_xml = [xml[0]]
            domain.XMLDesc.side_effect = lambda flags=0: xml[0] if flags & fakelibvirt.VIR_DOMAIN_XML_INACTIVE or not incoming_running else live_xml[0]
            if failure == 'final-xml':
                self.scoped_after_helper = []
                def drift(*args, **kwargs):
                    root = etree.fromstring(live_xml[0])
                    disk = next(d for d in root.findall('./devices/disk')
                                if d.find('target').get('dev') == 'vdb')
                    disk.find('driver').set('cache', 'writethrough')
                    live_xml[0] = etree.tostring(root).decode()
                    self.scoped_after_helper.append('changed-live-driver')
                compute._notify_about_instance_usage = drift
            self.incoming_native_effects = []
            def send(text, flags=0):
                events.append('native')
                self.assertEqual(fakelibvirt.VIR_DOMAIN_AFFECT_CONFIG |
                    (fakelibvirt.VIR_DOMAIN_AFFECT_LIVE if incoming_running else 0), flags)
                root, disk = etree.fromstring(xml[0]), etree.fromstring(text)
                self.assertEqual(selected_path, disk.find('source').get('file' if protocol == 'nfs' else 'dev'))
                self.assertIsNotNone(disk.find('readonly'))
                occupied = {int(address.get('slot'), 0) for address in
                            root.findall('./devices/*/address[@type="pci"]')}
                slot = next(value for value in range(3, 32) if value not in occupied)
                etree.SubElement(disk, 'address', type='pci', domain='0x0000', bus='0x00',
                                 slot=hex(slot), function='0x0')
                root.find('devices').append(disk)
                xml[0] = etree.tostring(root).decode()
                if incoming_running:
                    disk.find('source').set('index', '17')
                    live_xml[0] = etree.tostring(root).decode()
                if failure == 'native': raise TimeoutError('legacy Guest changed; reply lost')
            domain.attachDeviceFlags.side_effect = send
            testcase = self
            def lower(self, connection_properties):
                testcase.assertIs(testcase.incoming_native_scope, self._mutation_scope)
                testcase.incoming_native_effects.append('lower')
                if failure == 'managed-guest-drift':
                    for observed in (xml, live_xml):
                        root = etree.fromstring(observed[0])
                        root.find('./devices/disk[@device="lun"]/address').set('unit', '9')
                        observed[0] = etree.tostring(root).decode()
                if failure == 'managed-topology-drift':
                    # Simulate a concurrent corruptor outside the compute DB boundary.
                    from nova.db.main import models
                    with mock.patch.object(db, 'DISABLE_DB_ACCESS', False), \
                            db.get_context_manager(testcase.context).writer.using(testcase.context):
                        current = testcase.context.session.query(models.InstanceLunTopology).filter_by(
                            instance_uuid=uuids.instance).one()
                        allocations = jsonutils.loads(current.allocations)
                        allocations[uuids.managed_volume]['unit'] += 1
                        current.allocations = jsonutils.dumps(allocations)
                if crypto is not None:
                    testcase.assertIs(False, connection_properties['encrypted'])
                    testcase.assertIsNot(connection_properties, self._mutation_scope._ordinary_incoming.connection['data'])
                result = dict(path='/dev/sda' if crypto is not None else '/dev/selected', type='block')
                if protocol == 'fibre_channel':
                    result['multipath_id'] = 'actual-fc-multipath-id'
                return result
            initialized = incoming.ScopedCall.__init__
            def initialize(call, *args, **kwargs):
                initialized(call, *args, **kwargs)
                if keep_native_connector:
                    import contextlib
                    leaves = contextlib.ExitStack()
                    self.addCleanup(leaves.close)
                    self.incoming_connector_leaves = leaves
                    with mock.patch.object(self, 'enterContext', new=leaves.enter_context), mock.patch.object(
                            self, 'addCleanup', new=leaves.callback):
                        self.incoming_native_connector, unused = ordinary_connector_fixture.install(self, call, program=True)
                else:
                    self.incoming_native_connector, unused = ordinary_connector_fixture.install(self, call, program=True)
                if crypto is not None:
                    from nova.tests.unit.db.main.test_ordinary_scoped_attach import ScopedAttachDBTest
                    self.enterContext(ScopedAttachDBTest.scoped_crypto_leaves(
                        self, call, driver, connection, crypto, crypto_failure, receiver=True,
                        scsi_source=None if protocol == 'nvmeof' else connection_info(uuids.volume)))
                failed = call._failed
                captured = []
                def report_failure():
                    if not captured:
                        import traceback
                        from testtools import content
                        captured.append(True)
                        self.addDetail('scoped-first-error',
                            content.text_content(traceback.format_exc()))
                    return failed()
                call._failed = report_failure
            self.enterContext(mock.patch.object(incoming.ScopedCall, '__init__', new=initialize))
            if protocol == 'nfs':
                from nova.tests.unit.db.main.test_ordinary_scoped_attach import ScopedAttachDBTest
                discovered = incoming.ScopedCall.discover
                def nfs_discovery(call, *args, **kwargs):
                    nonlocal selected_path
                    value = discovered(call, *args, **kwargs)
                    selected_path = self.enterContext(ScopedAttachDBTest.scoped_nfs_guest_backend(
                        self, call, self.incoming_native_effects, needed=nfs_needed, kernel_policy=nfs_kernel_policy))
                    return value
                self.enterContext(mock.patch.object(incoming.ScopedCall, 'discover', new=nfs_discovery))
            connector = (fibre_channel.FibreChannelConnector
                         if protocol == 'fibre_channel' else iscsi.ISCSIConnector)
            if protocol == 'nvmeof':
                from os_brick.initiator import connector as brick_connector, linuxscsi
                from os_brick.initiator.connectors import nvmeof
                connector = object.__new__(nvmeof.NVMeOFConnector)
                connector._root_helper = 'fixed-test-helper'
                connector._execute = lambda *a, **kw: ('', '')
                connector.check_multipath = lambda props: None
                connector._linuxscsi = object.__new__(linuxscsi.LinuxSCSI)
                connector._linuxscsi._execute = connector._execute
                connector._linuxscsi._root_helper = connector._root_helper
                connector._connect_target = lambda target: self.incoming_native_effects.append('lower') or '/dev/nvme4n2'
                self.enterContext(mock.patch.object(brick_connector.InitiatorConnector, 'factory', return_value=connector))
                self.enterContext(mock.patch.object(nvmeof.Target, 'set_portals_controllers', lambda target: None))
            else:
                self.enterContext(mock.patch.object(connector, 'connect_volume', new=lower))
            missing = fakelibvirt.libvirtError('no secret')
            missing.err = [fakelibvirt.VIR_ERR_NO_SECRET]
            connection = SimpleNamespace(secretLookupByUsage=mock.Mock(side_effect=missing))
            self.enterContext(mock.patch.object(driver._host, 'get_connection', return_value=connection))
            self.enterContext(mock.patch.object(driver._host, 'get_guest', return_value=guest_module.Guest(domain)))
            if protocol == 'nfs':
                self.incoming_nfs_guest = guest_module.Guest(domain)
            self.enterContext(mock.patch.object(driver._host, 'find_secret', side_effect=AssertionError('weak secret lookup')))
            if not keep_native_connector:
                self.enterContext(mock.patch.object(driver, 'get_volume_connector', side_effect=AssertionError('duplicate discovery')))
        if managed:
            from nova.compute import storage_contract
            from nova.tests.unit.db.main.test_ordinary_scoped_attach import managed_fixture
            self.assertTrue(incoming_native)
            topology, xml[0], unused = managed_fixture(self.context, incoming_running,
                xml=xml[0] if protocol == 'nfs' else None)
            live_xml[0] = xml[0]
            self.incoming_managed_topology = copy.deepcopy(topology)
            managed_bdm = db.block_device_mapping_create(self.context, dict(
                uuid=uuids.managed_bdm, instance_uuid=uuids.instance, volume_id=uuids.managed_volume,
                attachment_id=uuids.managed_attachment, device_name='/dev/sdb',
                source_type='volume', destination_type='volume', boot_index=-1,
                disk_bus='scsi', device_type='lun', connection_info=jsonutils.dumps(dict(
                    driver_volume_type='iscsi', serial=uuids.managed_volume,
                    data=dict(volume_id=uuids.managed_volume, device_path='/dev/existing-lun')))))
            self.incoming_managed_binding = storage_contract.bdm_binding(managed_bdm)
            self.patch(self, 'bdm', lambda: next(row for row in db.block_device_mapping_get_all_by_instance(
                self.context, uuids.instance) if row.volume_id == uuids.volume))
        api = object.__new__(compute_api.API)
        api.volume_api = compute.volume_api
        api._record_action_start = lambda *args: None
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda *args: 1,
            cast=lambda context, instance, *args: queue.append(args))
        if public_wire:
            from nova.tests.unit.compute.test_device_mutation_wire import (
                install_wire)
            wire = install_wire(self, api, compute,
                                '_storage_mutation_transport', queue=queue)

        def receive(*args):
            if public_wire:
                return wire.deliver(wire.queue[0])
            return storage_mutation.receive(*args)
        instance = self.instance_object()
        if modern:
            name = api._attach_volume(self.context, instance,
                dict(id=uuids.volume, multiattach=False), '/dev/vdb', None, None)
        else:
            name = api._attach_legacy_volume(self.context, instance, bdm)
        self.assertEqual('/dev/vdb', name)
        self.assertEqual(['create'] if modern else [], events)
        registered = None
        if incoming_foundation:
            from nova.compute import device_mutation_contract as contract
            from nova.compute import ordinary_md_runtime as runtime, ordinary_scoped_attach
            from nova.compute import storage_contract
            from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
            cell = bind_test_cell(self, uuids.instance)
            state = runtime.State(); self.incoming_foundation_state = state
            self.useFixture(fixtures.MockPatchObject(runtime, 'STATE', state))
            original_action = storage_mutation._action
            def incoming_action(context, record, method, **kwargs):
                if method == 'seal' and kwargs['phase'] == contract.attach_phase(record):
                    current = objects.BlockDeviceMapping.get_by_volume_and_instance(context, uuids.volume, uuids.instance)
                    expected = storage_contract.bdm_binding(current)
                    intent = dict(kwargs['intent'], ordinary_incoming=dict(version=1,
                        source_cell_uuid=cell.uuid, binding_sha256=contract.digest(expected)))
                    return objects.InstanceDeviceMutation.ordinary_scoped_attach_seal(
                        context, record['id'], 'compute1', cell.uuid, record['revision'],
                        self.subject.owner(record), intent, expected)
                saved = original_action(context, record, method, **kwargs)
                alter = getattr(self, 'scoped_finish_response', None)
                return alter(saved) if method == 'finish' and alter is not None else saved
            self.useFixture(fixtures.MockPatchObject(storage_mutation, '_action', side_effect=incoming_action))
            def incoming_driver(underlying, scope):
                self.incoming_foundation_scope = scope
                record = scope.snapshot
                self.assertTrue(ordinary_scoped_attach.marked(record))
                state.register('compute1', record, scope)
                if incoming_native:
                    self.incoming_native_scope = scope
                    return owned_factory(underlying, scope)
                if incoming_foundation in ('iscsi', 'nvmeof'):
                    from nova.tests.unit.db.main import test_ordinary_nvme_legacy
                    from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
                    from nova.virt.libvirt import ordinary_scoped_attach as native
                    from nova.volume import cinder
                    guard = test_ordinary_nvme_legacy.LegacyDBTest.make_guard(self)
                    volume_api = cinder.API()
                    ci = dict(driver_volume_type=incoming_foundation,
                              serial=uuids.volume, data=dict(volume_id=uuids.volume))
                    def discover():
                        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
                            scope._context, uuids.volume, uuids.instance)
                        device = block_device.DriverVolumeBlockDevice(current)
                        scope.bind_device(device)
                        call = native.ScopedCall(scope, guard, scope._context,
                            guard._driver, instance, device, volume_api)
                        connector, native_events = ordinary_connector_fixture.install(self, call, program=True)
                        def initialize(context, volume_id, received):
                            self.assertIs(scope._context, context)
                            self.assertEqual((uuids.volume, connector), (volume_id, received))
                            self.assertTrue(call._discovery_collector._consumed)
                            self.assertEqual(2, scope._workers)
                            self.incoming_foundation_reached.append('legacy-export')
                            return ci
                        with mock.patch.object(volume_api, 'initialize_connection_once', side_effect=initialize):
                            self.assertIs(ci, call.discover(dict(id=uuids.volume, size=4)))
                        self.assertEqual(1, scope._workers)
                        self.assertFalse(scope._settled)
                        self.assertEqual('DISPATCHED', scope.snapshot['phases'][scope._phase]['state'])
                        self.assertIn('search', native_events)
                        self.assertEqual(incoming_foundation == 'iscsi', call._md_acknowledged)
                        self.incoming_foundation_reached.append('legacy-selection')
                    scope.run_helper(discover)
                    raise TimeoutError('foundation test stops before lower attach effects')
                expected = storage_contract.bdm_binding(bdm)
                endpoint = objects.InstanceDeviceMutation.ordinary_scoped_attach_current
                def observe(*args):
                    reply = endpoint(*args)
                    current = ordinary_scoped_attach.owner_record(reply['record'], record)
                    self.assertEqual([], [key for key in record if current[key] != record[key]])
                    self.assertEqual([], [key for key in expected if reply['binding'][key] != expected[key]])
                    return reply
                with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_scoped_attach_current', side_effect=observe):
                    scope.run_helper(lambda: scope.incoming_current(expected))
                self.incoming_foundation_reached.append('legacy-current')
                raise TimeoutError('foundation test stops before attach effects')
            registered = incoming_driver
        with mock.patch.object(storage_adapters, 'driver_for_attach',
                               return_value=driver, side_effect=registered), mock.patch.object(
                compute_utils, 'notify_about_volume_attach_detach'):
            if incoming_native:
                self.incoming_native_replay = lambda: receive(compute, self.context, instance, *queue[0])
            result = receive(compute, self.context,
                                               instance, *queue[0])
            duplicate = receive(compute, self.context,
                                                  instance, *queue[0])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(result, duplicate)
        self.assertEqual(['create', 'update', 'native', 'complete'] if modern
                         else ['initialize', 'native', 'attach'], events)
        self.assertEqual(uuids.attachment if modern else None,
                         self.bdm().attachment_id)
        self.assertEqual(4, self.bdm().volume_size)
        self.assertEqual(selected_path, jsonutils.loads(
            self.bdm().connection_info)['data']['device_path'])
        if protocol == 'fibre_channel':
            self.assertEqual('actual-fc-multipath-id', jsonutils.loads(
                self.bdm().connection_info)['data']['multipath_id'])
        if incoming_native:
            self.assertEqual(['lower'], self.incoming_native_effects)
            self.assertEqual({}, self.incoming_foundation_state.pending)
            scope = self.incoming_native_scope
            self.assertTrue(scope._ordinary_incoming._guest_complete)
            self.assertTrue(scope._ordinary_incoming._cinder_complete)
            self.assertEqual('CONFIRMED', result['phases'][scope._phase]['state'])
            self.assertIn('connector_selected', result['phases'][scope._phase]['local_receipts'])
            if protocol == 'nfs':
                from nova.virt.libvirt.volume import mount
                self.assertEqual({}, self.incoming_foundation_state.scoped_mounts)
                output = result['phase_results'][scope._phase]['output']['ordinary_nfs_mount']
                self.incoming_nfs_output = copy.deepcopy(output)
                self.assertEqual('ordinary_nfs_attach', output['reference']['kind'])
                point = mount.get_manager().state.mountpoints[output['resource']['mount']['mountpoint']]
                key = mount.reference_key(mount.runtime_reference(output['reference']))
                self.assertEqual(output['reference'], point.references[key]['binding'])
                from nova.compute import share_reservations
                reader = share_reservations.Reader(self.context, 'compute1')
                reader.refresh()
                self.assertEqual([], reader.values)
        if managed:
            from nova.db.main import lun_hotplug
            current = lun_hotplug.get_topology(self.context, uuids.instance)
            self.assertEqual(8, current['revision'])
            for key in ('machine', 'controllers', 'allocations'):
                self.assertEqual(topology[key], current[key])
            self.assertEqual(topology['preserved_devices'], current['preserved_devices'][:-1])
            self.assertEqual('disk:vdb', current['preserved_devices'][-1]['identity'])
            existing = objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.managed_volume, uuids.instance)
            self.assertEqual(self.incoming_managed_binding, storage_contract.bdm_binding(existing))

        return compute

    def scoped_nfs_subsequent_detach(self, failure=None, running=True, shared=False,
                                   recovery=False, legacy=False, full_connector=False,
                                   collector_program=True, collector_missing=False, local_root=None, managed=False, cdrom=None,
                                   local_chain=None, local_chain_xml=False, root_encrypted=False, nfs_defaults=False, nfs_needed=False):
        import os
        from lxml import etree
        from nova.compute import api as compute_api, lun_startup, storage_mutation
        from nova.compute import ceph_directory_contract as directories
        from nova.privsep import ordinary_nfs_mount as removal
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.tests.unit.compute.test_device_mutation_wire import install_wire
        from nova.virt.libvirt import driver as libvirt_driver, event
        from nova.virt.libvirt.volume import mount
        root_file = None
        if local_root or cdrom == 'iso':
            root_dir = self.useFixture(fixtures.TempDir()).path
            local_mount = root_dir
        if local_chain:
            self.assertEqual('qcow2', local_root)
            local_mount = os.path.realpath(local_mount)
            root_dir = os.path.join(local_mount, 'instance')
            os.mkdir(root_dir)
            cache = os.path.join(local_mount, '_base')
            os.mkdir(cache)
            base_path = os.path.join(cache, 'base')
            with open(base_path, 'wb') as stream:
                stream.write(b'cached-base-must-survive')
                stream.truncate(1024 ** 2)
            base_before = os.stat(base_path)
        if local_root:
            root_path = os.path.join(root_dir, 'disk')
            if local_root == 'raw':
                with open(root_path, 'wb') as stream:
                    if root_encrypted:
                        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
                        stream.write(OrdinaryLuksTest.header(self))
                    else:
                        stream.write(b'local-root-must-survive')
                    stream.truncate((8 if root_encrypted else 1) * 1024 ** 2)
            else:
                from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsGraphFiles
                edge = ('../_base/base' if local_chain == 'relative' else base_path) if local_chain else None
                NfsGraphFiles(root_dir).image('disk', backing=edge, encrypted=root_encrypted, backing_format='raw')
            root_file = (root_path, local_root)
            root_before = os.stat(root_path)
        cdrom_xml = None
        if cdrom:
            self.assertIn(cdrom, ('empty', 'iso'))
            media = etree.Element('disk', type='file', device='cdrom')
            etree.SubElement(media, 'driver', name='qemu', type='raw')
            if cdrom == 'iso':
                media_path = os.path.join(root_dir, 'installer.iso')
                with open(media_path, 'wb') as stream:
                    stream.write(b'cdrom-media-must-survive')
                    stream.truncate(1024 ** 2)
                media_before = os.stat(media_path)
                etree.SubElement(media, 'source', file=media_path)
            etree.SubElement(media, 'target', dev='sdc', bus='scsi', tray='open' if cdrom == 'empty' else 'closed')
            etree.SubElement(media, 'readonly')
            etree.SubElement(media, 'address', type='drive', controller='0', bus='0', target='0', unit='1')
            cdrom_xml = etree.tostring(media).decode()
            cdrom_before = etree.tostring(media, method='c14n')
        compute = self._receiver_attach_case(incoming_native=True, modern=not legacy,
            incoming_running=running, protocol='nfs', nfs_block_root=not local_root,
            keep_native_connector=legacy, nfs_file_root=root_file, managed=managed, nfs_cdrom=cdrom_xml,
            nfs_root_encrypted=root_encrypted, nfs_kernel_policy=nfs_defaults, nfs_needed=nfs_needed)
        if local_root or cdrom == 'iso':
            self.nfs_pinned_abi.local_mount(local_mount)
            from nova.privsep import ordinary_local_file
            self.enterContext(mock.patch.object(ordinary_local_file, 'observe', new=ordinary_local_file._observe))
        elif cdrom == 'empty':
            from nova.privsep import ordinary_local_file
            self.enterContext(mock.patch.object(ordinary_local_file, 'observe',
                side_effect=AssertionError('empty CDROM must not probe a file')))
        if legacy:
            self.incoming_connector_leaves.close()
        native, guest = compute.driver, self.incoming_nfs_guest
        if managed:
            from nova.db.main import lun_hotplug
            managed_before = lun_hotplug.get_topology(self.context, uuids.instance)
            lun_before = etree.tostring(etree.fromstring(guest.get_xml_desc()).find(
                './devices/disk[@device="lun"]'), method='c14n')
        def mutate_topology(context, mode):
            self.assertTrue(managed)
            from nova.db.main import models
            with db.get_context_manager(context).writer.using(context):
                topology = context.session.query(models.InstanceLunTopology).filter_by(
                    instance_uuid=uuids.instance).one()
                if mode == 'topology-revision':
                    topology.revision += 1
                elif mode == 'topology-missing':
                    context.session.delete(topology)
                elif mode == 'topology-active':
                    topology.active_operation_id = uuids.other_operation
                elif mode == 'topology-preserved':
                    topology.preserved_devices = jsonutils.dumps([])
                else:
                    self.assertIn(mode, ('topology-allocation', 'collector-topology-drift'))
                    allocations = jsonutils.loads(topology.allocations)
                    allocations[uuids.managed_volume]['unit'] += 1
                    topology.allocations = jsonutils.dumps(allocations)
        from nova.virt.libvirt.volume import nfs
        native.volume_drivers = {'nfs': nfs.LibvirtNFSVolumeDriver(native._host)}
        ref = self.incoming_nfs_output['reference']
        point_path = self.incoming_nfs_output['resource']['mount']['mountpoint']
        if nfs_defaults:
            ci = jsonutils.loads(self.bdm().connection_info)
            self.assertIsNone(nfs.CONF.libvirt.nfs_mount_options)
            self.assertIsNone(ci['data'].get('options'))
            self.assertEqual([], native.volume_drivers['nfs']._mount_options(ci))
            policy_before = copy.deepcopy(self.nfs_pinned_abi.policies[point_path])
            self.assertIn('vers=' + (nfs_defaults if isinstance(nfs_defaults, str) else '4.2'), policy_before['super_options'])
            self.assertIn('rsize=1048576', policy_before['super_options'])
        if root_encrypted:
            self.enterContext(mock.patch.object(libvirt_driver.key_manager, 'API',
                side_effect=AssertionError('local exclusion must not fetch keys')))
            for action in ('create_secret', 'delete_secret'):
                self.enterContext(mock.patch.object(native._host, action,
                    side_effect=AssertionError('local exclusion must not change secrets')))
        if failure == 'luks-header':
            with open(root_path, 'r+b') as stream:
                stream.seek(65536 if local_root == 'qcow2' else 0)
                stream.write(b'BROKEN')
        if failure in ('external-header', 'external-xml'):
            import struct
            external_path = os.path.join(root_dir, 'unqualified-external-data')
            with open(external_path, 'wb') as stream:
                stream.write(b'external-data-must-survive')
            if failure == 'external-header':
                with open(root_path, 'r+b') as stream:
                    stream.seek(72)
                    stream.write(struct.pack('>Q', 4))
                    stream.seek(128 if root_encrypted else 104)
                    name = external_path.encode()
                    stream.write(struct.pack('>II', 0x44415441, len(name)))
                    stream.write(name + bytes((-len(name)) % 8) + bytes(8))
        if failure == 'root-alias':
            os.unlink(root_path)
            os.link(ref['source'], root_path)
        if failure == 'root-chain':
            from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsGraphFiles
            NfsGraphFiles(root_dir).image('disk', backing='unqualified-base', encrypted=False)
        if failure == 'base-alias':
            os.unlink(base_path)
            os.link(ref['source'], base_path)
        if failure == 'base-mount':
            self.nfs_pinned_abi.mount_ids[base_path] = 92
        if failure == 'cdrom-alias':
            os.unlink(media_path)
            os.link(ref['source'], media_path)
        guests = [guest]
        late_peer = failure == 'peer-joined'
        if shared:
            from nova.privsep import ordinary_nfs_graph
            from nova.virt.libvirt import guest as guest_module
            peer_path = os.path.join(point_path, 'peer-volume')
            if failure == 'peer-alias':
                os.link(ref['source'], peer_path)
            else:
                with open(peer_path, 'wb') as stream:
                    stream.write(b'peer-data-must-survive')
                    stream.truncate(1024 ** 2)
            peer_before = os.stat(peer_path)
            peer_domain = mock.Mock()
            peer_domain.UUIDString.return_value = uuids.peer_instance
            peer_domain.isPersistent.return_value = True
            peer_domain.XMLDesc.return_value = (
                '<domain><uuid>%s</uuid><devices><disk type="file" device="disk">'
                '<driver name="qemu" type="raw"/><source file="%s"/>'
                '<target dev="vdc" bus="virtio"/><serial>%s</serial>'
                '<backingStore/></disk></devices></domain>' %
                (uuids.peer_instance, peer_path, uuids.peer_volume))
            peer_xml = peer_domain.XMLDesc.return_value
            peer_guest = guest_module.Guest(peer_domain)
            if not late_peer:
                guests.append(peer_guest)
            observe = ordinary_nfs_graph.observe_swap
            def observe_peer(source, fmt, expected):
                if source != peer_path:
                    return observe(source, fmt, expected)
                self.assertEqual('raw', fmt)
                self.assertEqual(point_path, expected['mountpoint'])
                return ordinary_nfs_graph._observe_swap(source, fmt, expected)
            self.enterContext(mock.patch.object(ordinary_nfs_graph, 'observe_swap', new=observe_peer))
        fresh = mount._HostMountStateManager()
        self.enterContext(mock.patch.object(mount, '__manager__', fresh))
        self.enterContext(mock.patch.object(native._host, 'list_guests', return_value=guests))
        with mock.patch('os.path.ismount', side_effect=lambda path: path == point_path):
            lun_startup.restore_mounts(self.context, 'compute1', fresh, native._host)
        point = fresh.state.mountpoints[point_path]
        self.assertEqual({('ordinary_nfs_attach', ref['bdm_uuid'], uuids.instance)}, set(point.references))
        events, removed = [], []
        domain = guest._domain
        xml = {scope: guest.get_xml_desc(dump_inactive=scope == 'config') for scope in ('config', 'live')}
        if failure == 'luks-secret-cross-scope':
            xml['live'] = xml['live'].replace(uuids.root_secret, uuids.other_secret)
        if failure == 'external-xml':
            for scope in ('config', 'live'):
                root = etree.fromstring(xml[scope])
                source = next(d.find('source') for d in root.findall('./devices/disk')
                              if d.find('source').get('file') == root_path)
                data = etree.SubElement(source, 'dataStore', type='file')
                etree.SubElement(data, 'format', type='raw')
                etree.SubElement(data, 'source', file=external_path)
                xml[scope] = etree.tostring(root).decode()
        if local_chain_xml or failure in ('base-xml-file', 'base-xml-format', 'base-xml-empty', 'base-xml-index'):
            root = etree.fromstring(xml['live'])
            disk = next(d for d in root.findall('./devices/disk') if d.find('source').get('file') == root_path)
            backing = etree.SubElement(disk, 'backingStore')
            if failure != 'base-xml-empty':
                backing.set('type', 'file')
                backing.set('index', '1')
                etree.SubElement(backing, 'format', type='qcow2' if failure == 'base-xml-format' else 'raw')
                etree.SubElement(backing, 'source', file=base_path + '.other' if failure == 'base-xml-file' else base_path)
            if failure == 'base-xml-index':
                disk.find('source').set('index', '1')
            xml['live'] = etree.tostring(root).decode()
        if failure == 'root-cross-scope':
            with open(root_path + '.other', 'wb') as stream:
                stream.truncate(1024 ** 2)
            xml['live'] = xml['live'].replace(root_path, root_path + '.other')
        if failure == 'cdrom-cross-scope':
            with open(media_path + '.other', 'wb') as stream:
                stream.truncate(1024 ** 2)
            xml['live'] = xml['live'].replace(media_path, media_path + '.other')
        domain.XMLDesc.side_effect = lambda flags=0: xml['config' if flags & fakelibvirt.VIR_DOMAIN_XML_INACTIVE or not running else 'live']
        if local_root and not failure:
            root_xml_before = {scope: etree.tostring(next(d for d in etree.fromstring(xml[scope]).findall(
                './devices/disk') if d.find('source').get('file') == root_path), method='c14n')
                for scope in ('config', 'live')}
        native._device_event_handler = libvirt_driver.AsyncDeviceEventsHandler()
        def detach_device(device, flags):
            scope = 'config' if flags & fakelibvirt.VIR_DOMAIN_AFFECT_CONFIG else 'live'
            root = etree.fromstring(xml[scope])
            disk = next(d for d in root.findall('./devices/disk') if d.find('target').get('dev') == 'vdb')
            root.find('devices').remove(disk)
            xml[scope] = etree.tostring(root).decode()
            events.append('detach-' + scope)
            if nfs_defaults and (scope == 'live' or not running):
                if failure == 'default-policy-drift':
                    self.nfs_pinned_abi.policies[point_path]['super_options'] += ',soft'
                if failure == 'default-mount-replaced':
                    self.nfs_pinned_abi.mount_ids[point_path] = 78
                if failure == 'default-options-drift':
                    self.flags(nfs_mount_options='timeo=700', group='libvirt')
            if failure == 'luks-secret-drift' and (scope == 'live' or not running):
                xml[scope] = xml[scope].replace(uuids.root_secret, uuids.other_secret)
            if failure == 'luks-header-drift' and (scope == 'live' or not running):
                import struct
                with open(root_path, 'r+b') as stream:
                    stream.seek((65536 if local_root == 'qcow2' else 0) + 164)
                    stream.write(struct.pack('>I', 2))
            if failure == 'peer-drift' and (scope == 'live' or not running):
                with open(peer_path + '.replacement', 'wb') as stream:
                    stream.truncate(1024 ** 2)
                os.replace(peer_path + '.replacement', peer_path)
            if late_peer and (scope == 'live' or not running):
                guests.append(peer_guest)
            if failure == 'managed-guest-drift' and (scope == 'live' or not running):
                root = etree.fromstring(xml[scope])
                root.find('./devices/disk[@device="lun"]/source').set('dev', '/dev/foreign-lun')
                xml[scope] = etree.tostring(root).decode()
            if failure == 'cdrom-eject' and (scope == 'live' or not running):
                root = etree.fromstring(xml[scope])
                media = root.find('./devices/disk[@device="cdrom"]')
                media.remove(media.find('source'))
                media.find('target').set('tray', 'open')
                xml[scope] = etree.tostring(root).decode()
            if failure == 'cdrom-drift' and (scope == 'live' or not running):
                with open(media_path + '.replacement', 'wb') as stream:
                    stream.truncate(1024 ** 2)
                os.replace(media_path + '.replacement', media_path)
            if failure in ('base-drift', 'base-gone') and (scope == 'live' or not running):
                if failure == 'base-gone':
                    os.unlink(base_path)
                else:
                    with open(base_path + '.replacement', 'wb') as stream:
                        stream.truncate(1024 ** 2)
                    os.replace(base_path + '.replacement', base_path)
            if failure in ('root-drift', 'root-gone') and (scope == 'live' or not running):
                if failure == 'root-gone':
                    os.unlink(root_path)
                else:
                    with open(root_path + '.replacement', 'wb') as stream:
                        stream.truncate(1024 ** 2)
                    os.replace(root_path + '.replacement', root_path)
            if scope == 'live':
                alias = disk.find('alias')
                native._device_event_handler.notify_waiters(event.DeviceRemovedEvent(
                    uuids.instance, alias.get('name') if alias is not None else None))
        domain.detachDeviceFlags.side_effect = detach_device
        def inspect(before):
            self.assertFalse(shared and not late_peer,
                'a peer still uses this export; no last-user removal preflight')
            selected = before['graph']['directory']['file']
            identity = dict(device=[0, 1], ino=10, mode=0o40755, uid=0, gid=0, mount_unique_id=2**32 + 1)
            epoch = dict(boot_id=uuids.boot, namespace=dict(dev=1, ino=90))
            return dict(version=1, epoch=epoch,
                parents=[dict(path=path, identity=copy.deepcopy(identity)) for path in directories.paths(os.path.dirname(point_path))],
                directory=dict(identity, device=[os.major(selected['dev']), os.minor(selected['dev'])],
                    ino=selected['ino'], mount_unique_id=2**32 + selected['mount_id']),
                parent=dict(version=1, **epoch, mount_unique_id=2**32 + 1,
                    mount=dict(version=1, id=1, parent=2, device=[0, 1], root='/', mountpoint='/',
                        mount_options=['rw'], propagation=[], fstype='ext4')),
                policy=copy.deepcopy(before['policy']))
        def umount(before, witness):
            removal._validate(witness, before)
            self.assertEqual(['begin', 'detach-config'] + (['detach-live'] if running else []), events)
            self.assertTrue(fresh.pending_mounts)
            events.append('umount'); removed.append(True)
            if failure == 'umount-loss':
                raise TimeoutError('unmount happened; reply lost')
            return dict(outcome='unmounted')
        def verify(before, witness):
            self.assertTrue(removed)
            removal._validate(witness, before)
            return dict(outcome='unmounted')
        self.enterContext(mock.patch.object(removal, 'inspect_remove', side_effect=inspect))
        self.enterContext(mock.patch.object(removal, 'umount_owned', side_effect=umount))
        self.enterContext(mock.patch.object(removal, 'verify_removed', side_effect=verify))
        api = compute.volume_api
        api.begin_detaching_once = lambda *args: events.append('begin')
        def delete(*args):
            events.append('cinder-delete')
            if shared:
                # Settled Cinder cleanup can remove the detached file. The
                # remaining user must be checked without reopening that file.
                os.unlink(ref['source'])
            if failure == 'cinder-loss':
                raise TimeoutError('Cinder deletion reply lost')
        api.attachment_delete_once = delete
        if legacy:
            from nova.virt.libvirt import storage_adapters
            from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
            factory = storage_adapters.driver_for_detach
            detach_scopes, connectors, expected_connectors = [], [], []
            def owned_driver(driver, scope):
                self.assertIs(type(scope), storage_mutation._DetachInvocation)
                self.assertIsNot(scope, self.incoming_native_scope)
                detach_scopes.append(scope)
                return factory(driver, scope)
            self.enterContext(mock.patch.object(storage_adapters, 'driver_for_detach', new=owned_driver))
            get_connector = libvirt_driver.LibvirtDriver.get_volume_connector
            def current_connector(driver, instance):
                scope = driver._storage_mutation_scope
                self.assertEqual([scope], detach_scopes)
                self.assertEqual(1, scope._workers)
                scope.require_storage_cleanup()
                self.assertEqual(ref, scope.nfs_mount['selected_attach'])
                events.append('connector')
                call = scope._detach_connector
                if failure == 'copied-call':
                    call = copy.copy(call)
                    scope._detach_connector = call
                self.detach_connector_call = call
                from nova.compute import ordinary_detach_connector as collector_contract
                from nova.compute import ordinary_md_runtime
                reader = ordinary_md_runtime.Reader(self.context, 'compute1')
                reader.refresh()
                self.assertEqual(collector_contract.pending(call.record), reader.values)
                self.assertEqual(7, reader.values[0]['version'])
                self.assertRaises(exception.DeviceMutationConflict,
                    ordinary_md_runtime.STATE.require_host_available, 'compute1')
                self.assertRaises(exception.DeviceMutationConflict, collector_contract.owner, copy.copy(scope))
                failed, errors = call._failed, []
                def report_failure():
                    if not errors:
                        import traceback
                        from testtools import content
                        errors.append(True)
                        self.addDetail('detach-collector-first-error', content.text_content(traceback.format_exc()))
                    return failed()
                call._failed = report_failure
                evidence = {}
                expected, steps = ordinary_connector_fixture.install(self, call, program=collector_program,
                    missing=collector_missing, evidence=evidence)
                expected_connectors.append(expected)
                self.assertIsNot(call, self.incoming_native_scope._ordinary_incoming)
                if failure == 'connector-loss':
                    from os_brick.privileged import ordinary_connector as origin
                    self.enterContext(mock.patch.object(origin, 'read_initiator',
                        side_effect=TimeoutError('connector observation reply lost')))
                if failure == 'identity-loss':
                    from os_brick.privileged import ordinary_connector as origin
                    create = origin.create_identity
                    def lose_identity(*args):
                        create(*args)
                        raise TimeoutError('identity created; reply lost')
                    self.enterContext(mock.patch.object(origin, 'create_identity', new=lose_identity))
                if failure == 'head-loss':
                    from nova.privsep import ordinary_connector_network
                    self.enterContext(mock.patch.object(ordinary_connector_network, 'transport',
                        side_effect=TimeoutError('HEAD reply lost')))
                if failure == 'process-loss':
                    evidence['state']['wait_error'] = OSError('native wait reply lost')
                if failure == 'copied-registry':
                    call.registry.pending[call.key] = copy.copy(call.entry)
                if failure == 'missing-call':
                    del scope._detach_connector
                    self.enterContext(mock.patch.object(storage_adapters, 'connector_properties',
                        side_effect=AssertionError('unsafe subset fallback')))
                if failure == 'foreign-cell':
                    call.cell = uuids.other_cell
                if failure in ('collector-bdm-drift', 'collector-topology-drift'):
                    from nova.db.main import models, ordinary_frontend_detach
                    current = ordinary_frontend_detach.collector_current
                    def drift_current(context, *args):
                        if failure == 'collector-topology-drift':
                            mutate_topology(context, failure)
                        else:
                            with db.get_context_manager(context).writer.using(context):
                                context.session.query(models.BlockDeviceMapping).filter_by(uuid=ref['bdm_uuid']).update(
                                    dict(device_name='/dev/vdz'))
                        return current(context, *args)
                    self.enterContext(mock.patch.object(ordinary_frontend_detach, 'collector_current', new=drift_current))
                result = get_connector(driver, instance)
                self.assertEqual(expected, result)
                self.assertIn('lightos_nqn', call._discovery_collector.used)
                self.assertIn('interfaces', steps)
                if collector_missing:
                    self.assertIn('create-hostnqn', steps)
                    self.assertIn('create-hostid', steps)
                connectors.append(copy.deepcopy(result))
                if failure == 'connector-mutation':
                    result['host'] = 'foreign-compute'
                if failure == 'missing-call-before-cinder':
                    del scope._detach_connector
                return result
            self.enterContext(mock.patch.object(libvirt_driver.LibvirtDriver, 'get_volume_connector', new=current_connector))
            def terminate(context, volume_id, connector):
                self.assertEqual(uuids.volume, volume_id)
                self.assertEqual([connector], connectors)
                self.assertEqual(expected_connectors, connectors)
                if full_connector:
                    self.assertIs(False, connector.get('do_local_attach'))
                    self.assertEqual('nqn.test:host', connector.get('nqn'))
                    self.assertEqual(uuids.system, connector.get('nvme_hostid'))
                scope = detach_scopes[0]
                self.assertIsNone(scope._device._bdm_obj.attachment_id)
                self.assertEqual(2, scope._workers)
                scope.require_storage_cleanup()
                events.append('terminate')
                if failure == 'terminate-loss':
                    raise TimeoutError('Cinder terminate reply lost')
            def remote_detach(context, volume_id, instance_uuid, attachment):
                self.assertEqual((uuids.volume, uuids.instance, uuids.attachment),
                    (volume_id, instance_uuid, attachment))
                self.assertEqual('terminate', events[-1])
                self.assertEqual(2, detach_scopes[0]._workers)
                detach_scopes[0].require_storage_cleanup()
                events.append('detach-remote')
                if shared:
                    os.unlink(ref['source'])
                if failure == 'cinder-loss':
                    raise TimeoutError('Cinder legacy detach reply lost')
            api.terminate_connection_once = terminate
            api.detach_once = remote_detach
            api.attachment_delete_once = mock.Mock(side_effect=AssertionError('modern delete on legacy attachment'))
        api.get_volume_encryption_metadata = lambda *args: {}
        if failure == 'confirm-loss':
            confirm = repository.confirm
            def lose_confirm(*args, **kwargs):
                saved = confirm(*args, **kwargs)
                if kwargs['grant']['phase'] == 'compute_volume_detach':
                    raise TimeoutError('detach confirmation committed; reply lost')
                return saved
            self.enterContext(mock.patch.object(repository, 'confirm', side_effect=lose_confirm))
        if failure == 'registry-loss':
            remove_reference = point.remove_reference
            def lose_registry(reference):
                remove_reference(reference)
                raise TimeoutError('local reference removed; acknowledgment lost')
            point.remove_reference = lose_registry
        if failure == 'secret-appeared':
            lookup = native._host.get_connection().secretLookupByUsage
            lookup.side_effect = None
            lookup.return_value = object()
        if failure == 'old-collector-service':
            from nova.db.main import models
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Service).filter_by(host='compute1', binary='nova-compute').update(
                    dict(version=82))
        topology_failure = failure is not None and failure.startswith('topology-')
        preseal = topology_failure or failure in ('generic-seal', 'missing-history', 'bdm-drift', 'old-collector-service')
        preflight = preseal or failure in ('peer-alias', 'root-alias', 'root-chain', 'root-cross-scope',
            'cdrom-alias', 'cdrom-cross-scope', 'base-alias', 'base-mount',
            'base-xml-file', 'base-xml-format', 'base-xml-empty', 'base-xml-index',
            'luks-header', 'luks-secret-cross-scope', 'external-header', 'external-xml')
        if preseal and failure != 'old-collector-service':
            from nova.db.main import device_mutation as journal, models, ordinary_frontend_detach
            seal = ordinary_frontend_detach.seal
            def changed(context, token, host, cell, revision, owner, intent):
                if failure == 'generic-seal':
                    return journal.seal(context, token, expected_revision=revision, owner=owner,
                        phase='compute_volume_detach', intent=intent)
                if topology_failure:
                    mutate_topology(context, failure)
                else:
                    with db.get_context_manager(context).writer.using(context):
                        if failure == 'missing-history':
                            context.session.query(models.InstanceDeviceMutation).filter_by(
                                id=self.incoming_native_scope.snapshot['id']).delete()
                        else:
                            context.session.query(models.BlockDeviceMapping).filter_by(uuid=ref['bdm_uuid']).update(
                                dict(attachment_id=uuids.foreign_attachment))
                return seal(context, token, host, cell, revision, owner, intent)
            self.enterContext(mock.patch.object(ordinary_frontend_detach, 'seal', new=changed))
        volume = dict(id=uuids.volume, attachments={uuids.instance: dict(attachment_id=uuids.attachment)})
        api.get = lambda *args, **kwargs: copy.deepcopy(volume)
        admitted = object.__new__(compute_api.API)
        admitted.volume_api = api
        admitted._record_action_start = lambda *args: None
        wire = install_wire(self, admitted, compute, '_storage_mutation_transport')
        with mock.patch('nova.compute.utils.notify_about_volume_attach_detach'):
            storage_mutation.detach(admitted, self.context, self.instance_object(), volume,
                                    storage_mutation.selected_transport(admitted))
            if failure:
                expected = exception.DeviceMutationConflict if preflight or failure in (
                    'secret-appeared', 'peer-drift', 'peer-joined', 'root-drift', 'root-gone', 'managed-guest-drift',
                    'cdrom-drift', 'cdrom-eject', 'base-drift', 'base-gone',
                    'luks-secret-drift', 'luks-header-drift', 'default-policy-drift',
                    'default-mount-replaced', 'default-options-drift') else TimeoutError
                if failure in ('external-header', 'external-xml'):
                    expected = exception.DeviceMutationUnsupported
                if failure in ('connector-loss', 'identity-loss', 'head-loss', 'process-loss',
                               'copied-registry', 'copied-call', 'foreign-cell', 'collector-bdm-drift', 'collector-topology-drift'):
                    expected = exception.OrdinaryNVMeConsumerIncomplete
                if failure in ('connector-mutation', 'missing-call', 'missing-call-before-cinder'):
                    expected = exception.DeviceMutationConflict
                self.assertRaises(expected, wire.deliver, wire.queue[0])
                if failure in ('external-header', 'external-xml'):
                    self.assertFalse(any('unqualified-external-data' in path for path, flags in self.nfs_pinned_abi.opens))
                    with open(external_path, 'rb') as stream:
                        self.assertEqual(b'external-data-must-survive', stream.read())
                self.assertEqual(not preflight, bool(fresh.pending_mounts))
                self.assertEqual(failure != 'registry-loss', bool(point.references))
                if failure in ('confirm-loss', 'registry-loss'):
                    self.assertRaises(exception.VolumeBDMNotFound, objects.BlockDeviceMapping.get_by_volume_and_instance,
                        self.context, uuids.volume, uuids.instance)
                else:
                    self.assertEqual(uuids.volume, self.bdm().volume_id)
                if preflight or failure == 'secret-appeared':
                    self.assertEqual(['begin'], events)
                if failure in ('peer-drift', 'peer-joined', 'root-drift', 'root-gone', 'managed-guest-drift',
                        'cdrom-drift', 'cdrom-eject'):
                    self.assertEqual(['begin', 'detach-config', 'detach-live'], events)
                if legacy and failure in ('connector-loss', 'terminate-loss', 'cinder-loss', 'identity-loss',
                        'head-loss', 'process-loss', 'copied-registry', 'copied-call', 'foreign-cell', 'collector-bdm-drift', 'collector-topology-drift',
                        'connector-mutation', 'missing-call', 'missing-call-before-cinder'):
                    self.assertEqual(['begin', 'detach-config'] + (['detach-live'] if running else []) +
                        ([] if shared else ['umount']) + ['connector'] +
                        (['terminate'] if failure in ('terminate-loss', 'cinder-loss') else []) +
                        (['detach-remote'] if failure == 'cinder-loss' else []), events)
                if legacy and not preflight and failure != 'secret-appeared':
                    from nova.compute import ordinary_md_runtime, ordinary_md_reservations
                    key = compute.host, detach_scopes[0].grant['id']
                    self.assertIn(key, ordinary_md_runtime.STATE.pending)
                    self.assertIs(detach_scopes[0], ordinary_md_runtime.STATE.pending[key]['invocation'])
                    durable = ordinary_md_runtime.Reader(self.context, 'compute1')
                    durable.refresh()
                    if failure in ('confirm-loss', 'registry-loss'):
                        self.assertEqual([], durable.values)
                    else:
                        self.assertEqual(1, len(durable.values))
                        ordinary_md_reservations.validate(durable.values[0])
                        self.assertEqual(7, durable.values[0]['version'])
                count = list(events)
                wire.deliver(wire.queue[0])
                self.assertEqual(count, events)
                if managed and not topology_failure and failure != 'collector-topology-drift':
                    from nova.compute import storage_contract
                    self.assertEqual(managed_before, lun_hotplug.get_topology(self.context, uuids.instance))
                    self.assertEqual(self.incoming_managed_binding, storage_contract.bdm_binding(
                        objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.managed_volume, uuids.instance)))
                if not preflight:
                    pending = fresh.pending_mounts[point_path][0]
                    self.assertEqual(3, pending['version'])
                    self.assertEqual(ref, pending['selected_attach'])
                    mount.validate_pending(pending)
                    current = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
                    # A committed confirmation no longer needs a durable
                    # pending entry; its missing local ACK still excludes it.
                    if failure not in ('confirm-loss', 'registry-loss'):
                        self.assertIn(pending, current['pending'])
                    if recovery:
                        self.flags(enable_lun_hotplug=False, group='compute')
                        before_state = fresh.state
                        mounted = not removed
                        recovering = fresh
                        if recovery == 'fresh':
                            from nova.compute import ordinary_md_runtime
                            self.enterContext(mock.patch.object(ordinary_md_runtime, 'STATE', ordinary_md_runtime.State()))
                            recovering = mount._HostMountStateManager()
                            self.enterContext(mock.patch.object(mount, '__manager__', recovering))
                            self.assertEqual({}, recovering.pending_mounts)
                        with mock.patch('os.path.ismount', side_effect=lambda path: mounted and path == point_path):
                            if failure in ('confirm-loss', 'registry-loss'):
                                lun_startup.restore_mounts(self.context, 'compute1', recovering, native._host)
                                self.assertIsNot(before_state, recovering.state)
                                if recovery == 'fresh':
                                    # SQL has positively confirmed native+Cinder
                                    # completion. A new process need not inherit
                                    # a failed local bookkeeping ACK.
                                    self.assertEqual({}, recovering.pending_mounts)
                                    self.assertEqual({}, recovering.owned_mounts)
                                    if shared:
                                        self.assertTrue(recovering.state.mountpoints[point_path].in_use())
                                else:
                                    rebuilt = recovering.state.mountpoints[point_path]
                                    key = ('ordinary_nfs_attach', ref['bdm_uuid'], uuids.instance)
                                    self.assertEqual(ref, rebuilt.references[key]['binding'])
                                    if failure == 'registry-loss':
                                        self.assertNotIn(key, rebuilt.nfs_swaps)
                                    self.assertRaises(exception.DeviceMutationConflict, mount.mount, 'nfs',
                                        ref['export'], 'foreign-volume', point_path,
                                        SimpleNamespace(uuid=uuids.other_instance, host='compute1'))
                            else:
                                # An uncertain detach leaves a current SQL BDM
                                # whose Guest disk is already absent. Refuse
                                # restoration, keeping the pending exclusion.
                                self.assertRaises(exception.DeviceMutationConflict, lun_startup.restore_mounts,
                                    self.context, 'compute1', recovering, native._host)
                                self.assertIsNone(recovering.state)
                        if recovery != 'fresh' or failure not in ('confirm-loss', 'registry-loss'):
                            self.assertEqual([pending], recovering.pending_mounts[point_path])
                        wire.deliver(wire.queue[0])
                        self.assertEqual(count, events)
                return
            result = wire.deliver(wire.queue[0])
            self.assertEqual(result, wire.deliver(wire.queue[0]))
        self.assertEqual('succeeded', result['status'])
        if nfs_defaults:
            self.assertEqual(policy_before, self.nfs_pinned_abi.policies[point_path])
        if cdrom:
            for inactive in (True, False):
                media = etree.fromstring(guest.get_xml_desc(dump_inactive=inactive)).find('./devices/disk[@device="cdrom"]')
                self.assertEqual(cdrom_before, etree.tostring(media, method='c14n'))
            if cdrom == 'iso':
                self.assertEqual((media_before.st_dev, media_before.st_ino),
                    (os.stat(media_path).st_dev, os.stat(media_path).st_ino))
                with open(media_path, 'rb') as stream:
                    self.assertEqual(b'cdrom-media-must-survive', stream.read(len(b'cdrom-media-must-survive')))
        if managed:
            from nova.compute import storage_contract
            current = lun_hotplug.get_topology(self.context, uuids.instance)
            self.assertEqual(9, current['revision'])
            self.assertEqual(managed_before['revision'], result['phases']['compute_volume_detach']['intent']['topology_revision'])
            for key in ('machine', 'controllers', 'allocations'):
                self.assertEqual(managed_before[key], current[key])
            self.assertEqual(self.incoming_managed_topology['preserved_devices'], current['preserved_devices'])
            self.assertEqual(self.incoming_managed_binding, storage_contract.bdm_binding(
                objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.managed_volume, uuids.instance)))
            for inactive in (True, False):
                self.assertEqual(lun_before, etree.tostring(etree.fromstring(guest.get_xml_desc(
                    dump_inactive=inactive)).find('./devices/disk[@device="lun"]'), method='c14n'))
        if local_root:
            for scope in ('config', 'live'):
                root_disk = next(d for d in etree.fromstring(xml[scope]).findall('./devices/disk')
                                 if d.find('source').get('file') == root_path)
                self.assertEqual(root_xml_before[scope], etree.tostring(root_disk, method='c14n'))
            self.assertEqual((root_before.st_dev, root_before.st_ino),
                (os.stat(root_path).st_dev, os.stat(root_path).st_ino))
            if local_chain:
                self.assertEqual((base_before.st_dev, base_before.st_ino),
                    (os.stat(base_path).st_dev, os.stat(base_path).st_ino))
                with open(base_path, 'rb') as stream:
                    self.assertEqual(b'cached-base-must-survive', stream.read(len(b'cached-base-must-survive')))
            if local_root == 'raw' and not root_encrypted:
                with open(root_path, 'rb') as stream:
                    self.assertEqual(b'local-root-must-survive', stream.read(len(b'local-root-must-survive')))
        if legacy:
            from nova.compute import ordinary_md_runtime
            self.assertEqual({}, ordinary_md_runtime.STATE.pending)
            durable = ordinary_md_runtime.Reader(self.context, 'compute1')
            durable.refresh()
            self.assertEqual([], durable.values)
        self.assertEqual(['begin', 'detach-config'] + (['detach-live'] if running else []) +
            ([] if shared else ['umount']) +
            (['connector', 'terminate', 'detach-remote'] if legacy else ['cinder-delete']), events)
        self.assertEqual({}, point.references)
        self.assertEqual({}, fresh.pending_mounts)
        if shared:
            self.assertEqual('retained', result['phase_results']['compute_volume_detach']['output']['ordinary_nfs_mount']['outcome'])
            self.assertIs(point, fresh.owned_mounts[point_path])
            self.assertTrue(point.in_use())
            self.assertEqual({(uuids.peer_instance, peer_path, 'vdc', uuids.peer_volume,
                'virtio', 'disk', 'raw'): 1}, point.observations)
            self.assertEqual(peer_xml, guests[1].get_xml_desc())
            self.assertEqual((peer_before.st_dev, peer_before.st_ino),
                (os.stat(peer_path).st_dev, os.stat(peer_path).st_ino))
            with open(peer_path, 'rb') as stream:
                self.assertEqual(b'peer-data-must-survive', stream.read(22))
        self.assertRaises(exception.VolumeBDMNotFound, objects.BlockDeviceMapping.get_by_volume_and_instance,
            self.context, uuids.volume, uuids.instance)
        self.assertEqual([], objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1').get('nfs_attaches', []))

    def test_scoped_nfs_restored_incoming_detaches_both_scopes_and_finishes(self):
        self.scoped_nfs_subsequent_detach()

    def test_scoped_nfs_restored_detach_with_local_raw_root(self):
        self.scoped_nfs_subsequent_detach(local_root='raw')

    def test_scoped_nfs_cdrom_local_iso_is_preserved(self):
        self.scoped_nfs_subsequent_detach(cdrom='iso')

    def test_scoped_nfs_cdrom_empty_tray_does_not_probe_storage(self):
        self.scoped_nfs_subsequent_detach(cdrom='empty')

    def test_scoped_nfs_cdrom_iso_stopped_guest_is_preserved(self):
        self.scoped_nfs_subsequent_detach(cdrom='iso', running=False)

    def test_scoped_nfs_cdrom_empty_managed_legacy_stopped_guest(self):
        self.scoped_nfs_subsequent_detach(cdrom='empty', managed=True, legacy=True, running=False)

    def test_scoped_nfs_cdrom_iso_managed_legacy_shared_with_local_root(self):
        self.scoped_nfs_subsequent_detach(cdrom='iso', managed=True, legacy=True, shared=True,
            local_root='qcow2', full_connector=True)

    def test_scoped_nfs_cdrom_iso_managed_legacy_stopped_with_local_root(self):
        self.scoped_nfs_subsequent_detach(cdrom='iso', managed=True, legacy=True, running=False, local_root='raw')

    def test_scoped_nfs_cdrom_empty_managed_shared_with_local_root(self):
        self.scoped_nfs_subsequent_detach(cdrom='empty', managed=True, shared=True, local_root='raw')

    def test_scoped_nfs_cdrom_iso_legacy_cinder_loss_preserves_pending(self):
        self.scoped_nfs_subsequent_detach('cinder-loss', cdrom='iso', managed=True, legacy=True,
            shared=True, recovery='fresh')

    def test_scoped_nfs_cdrom_empty_legacy_umount_loss_preserves_pending(self):
        self.scoped_nfs_subsequent_detach('umount-loss', cdrom='empty', managed=True, legacy=True, recovery='fresh')

    def test_scoped_nfs_cdrom_iso_confirm_loss_restores_known_result(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', cdrom='iso', managed=True, shared=True, recovery='fresh')

    def test_scoped_nfs_cdrom_alias_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('cdrom-alias', cdrom='iso')

    def test_scoped_nfs_cdrom_managed_legacy_alias_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('cdrom-alias', cdrom='iso', managed=True, legacy=True)

    def test_scoped_nfs_cdrom_scope_disagreement_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('cdrom-cross-scope', cdrom='iso')

    def test_scoped_nfs_cdrom_replaced_media_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('cdrom-drift', cdrom='iso')

    def test_scoped_nfs_cdrom_legacy_replaced_media_retains_host_exclusion(self):
        self.scoped_nfs_subsequent_detach('cdrom-drift', cdrom='iso', legacy=True)

    def test_scoped_nfs_cdrom_ejected_media_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('cdrom-eject', cdrom='iso')

    def test_scoped_nfs_managed_lun_detach_keeps_allocation_and_binding(self):
        self.scoped_nfs_subsequent_detach(managed=True)

    def test_scoped_nfs_managed_lun_legacy_detach_uses_original_collector(self):
        self.scoped_nfs_subsequent_detach(managed=True, legacy=True, full_connector=True)

    def test_scoped_nfs_managed_lun_stopped_detach_with_local_root(self):
        self.scoped_nfs_subsequent_detach(managed=True, running=False, local_root='raw')

    def test_scoped_nfs_managed_lun_legacy_stopped_detach_with_local_root(self):
        self.scoped_nfs_subsequent_detach(managed=True, running=False, legacy=True, local_root='qcow2')

    def test_scoped_nfs_managed_lun_shared_detach_preserves_both_peers(self):
        self.scoped_nfs_subsequent_detach(managed=True, shared=True, local_root='raw')

    def test_scoped_nfs_managed_lun_legacy_shared_detach_preserves_both_peers(self):
        self.scoped_nfs_subsequent_detach(managed=True, shared=True, legacy=True, local_root='qcow2')

    def test_scoped_nfs_managed_lun_revision_drift_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('topology-revision', managed=True)

    def test_scoped_nfs_managed_lun_allocation_drift_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('topology-allocation', managed=True)

    def test_scoped_nfs_managed_lun_preserved_drift_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('topology-preserved', managed=True)

    def test_scoped_nfs_managed_lun_missing_topology_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('topology-missing', managed=True)

    def test_scoped_nfs_managed_lun_active_operation_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('topology-active', managed=True)

    def test_scoped_nfs_managed_lun_generic_seal_still_refused(self):
        self.scoped_nfs_subsequent_detach('generic-seal', managed=True)

    def test_scoped_nfs_managed_lun_missing_history_still_refused(self):
        self.scoped_nfs_subsequent_detach('missing-history', managed=True)

    def test_scoped_nfs_managed_lun_selected_bdm_drift_still_refused(self):
        self.scoped_nfs_subsequent_detach('bdm-drift', managed=True)

    def test_scoped_nfs_managed_lun_guest_drift_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('managed-guest-drift', managed=True)

    def test_scoped_nfs_managed_lun_legacy_guest_drift_retains_host_exclusion(self):
        self.scoped_nfs_subsequent_detach('managed-guest-drift', managed=True, legacy=True)

    def test_scoped_nfs_managed_lun_collector_checks_current_allocation(self):
        self.scoped_nfs_subsequent_detach('collector-topology-drift', managed=True, legacy=True)

    def test_scoped_nfs_managed_lun_cinder_loss_keeps_topology_and_pending(self):
        self.scoped_nfs_subsequent_detach('cinder-loss', managed=True, shared=True, recovery='fresh')

    def test_scoped_nfs_managed_lun_legacy_confirm_loss_keeps_topology(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', managed=True, legacy=True, shared=True, recovery='fresh')

    def test_scoped_nfs_managed_lun_legacy_umount_loss_keeps_topology(self):
        self.scoped_nfs_subsequent_detach('umount-loss', managed=True, legacy=True, recovery='fresh')

    def test_scoped_nfs_managed_lun_collector_revision_cannot_diverge_from_baseline(self):
        from nova.compute import device_mutation_contract as common
        from nova.compute import ordinary_detach_connector as collector
        self.scoped_nfs_subsequent_detach(managed=True, legacy=True)
        record = copy.deepcopy(self.detach_connector_call.record)
        value = record['phases'][collector.PHASE]
        value.update(state='NOT_SENT', grant=None)
        value.pop('local_receipts', None)
        collector.state(record)
        for revision in (None, 7, True, 8.0):
            changed = copy.deepcopy(record)
            phase = changed['phases'][collector.PHASE]
            phase['intent']['topology_revision'] = revision
            phase['hash'] = common.digest(phase['intent'])
            self.assertRaises(exception.DeviceMutationConflict, collector.state, changed)

    def test_scoped_nfs_restored_detach_with_local_qcow_root(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2')

    def test_scoped_nfs_backing_relative_cache_root_is_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_local_luks_raw_root_is_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='raw', root_encrypted=True)

    def test_scoped_nfs_defaults_use_actual_retained_mount_policy(self):
        self.scoped_nfs_subsequent_detach(nfs_defaults=True)

    def test_scoped_nfs_new_defaults_running_attach_then_detach(self):
        self.scoped_nfs_subsequent_detach(nfs_needed='defaults')
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_new_defaults_stopped_attach_then_detach(self):
        self.scoped_nfs_subsequent_detach(nfs_needed='defaults', running=False)
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_new_defaults_shared_detach_keeps_mount(self):
        self.scoped_nfs_subsequent_detach(nfs_needed='defaults', shared=True)

    def test_scoped_nfs_new_defaults_confirm_loss_restores_without_remount(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', nfs_needed='defaults', recovery='fresh')
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_new_defaults_umount_loss_never_remounts(self):
        self.scoped_nfs_subsequent_detach('umount-loss', nfs_needed='defaults', recovery='fresh')
        self.assertEqual(['mkdir', 'mkdir', 'mount'], self.nfs_effects)

    def test_scoped_nfs_defaults_stopped_guest_keeps_shared_mount(self):
        self.scoped_nfs_subsequent_detach(nfs_defaults=True, running=False, shared=True)

    def test_scoped_nfs_defaults_running_guest_keeps_shared_mount(self):
        self.scoped_nfs_subsequent_detach(nfs_defaults=True, shared=True)

    def test_scoped_nfs_defaults_do_not_replace_negotiated_41_with_42(self):
        self.scoped_nfs_subsequent_detach(nfs_defaults='4.1', shared=True)

    def test_scoped_nfs_defaults_legacy_detach_keeps_managed_lun(self):
        self.scoped_nfs_subsequent_detach(nfs_defaults=True, legacy=True, managed=True, full_connector=True)

    def test_scoped_nfs_defaults_preserve_luks_root_cache_and_cdrom(self):
        self.scoped_nfs_subsequent_detach(nfs_defaults=True, local_root='qcow2', root_encrypted=True,
                                        local_chain='relative', cdrom='iso')

    def test_scoped_nfs_defaults_policy_drift_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('default-policy-drift', nfs_defaults=True)

    def test_scoped_nfs_defaults_replaced_mount_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('default-mount-replaced', nfs_defaults=True)

    def test_scoped_nfs_defaults_config_change_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('default-options-drift', nfs_defaults=True)

    def test_scoped_nfs_defaults_new_peer_prevents_last_user_umount(self):
        self.scoped_nfs_subsequent_detach('peer-joined', nfs_defaults=True, shared=True)

    def test_scoped_nfs_defaults_umount_loss_never_replays(self):
        self.scoped_nfs_subsequent_detach('umount-loss', nfs_defaults=True, recovery='fresh')

    def test_scoped_nfs_defaults_confirm_loss_finishes_fresh_restore(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', nfs_defaults=True, recovery='fresh')

    def test_scoped_nfs_local_luks_qcow_root_and_cache_are_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='relative', root_encrypted=True)

    def test_scoped_nfs_local_luks_stopped_root_is_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='raw', root_encrypted=True, running=False)

    def test_scoped_nfs_local_luks_managed_lun_and_cdrom_are_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='relative', root_encrypted=True,
                                        managed=True, cdrom='iso')

    def test_scoped_nfs_local_luks_shared_legacy_root_is_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', root_encrypted=True, shared=True, legacy=True)

    def test_scoped_nfs_local_luks_bad_header_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('luks-header', local_root='raw', root_encrypted=True)

    def test_scoped_nfs_local_luks_bad_embedded_header_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('luks-header', local_root='qcow2', root_encrypted=True)

    def test_scoped_nfs_local_luks_secret_scope_disagreement_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('luks-secret-cross-scope', local_root='raw', root_encrypted=True)

    def test_scoped_nfs_local_luks_secret_drift_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('luks-secret-drift', local_root='qcow2', root_encrypted=True)

    def test_scoped_nfs_local_luks_public_header_drift_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('luks-header-drift', local_root='qcow2', root_encrypted=True)

    def test_scoped_nfs_local_luks_inode_replacement_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('root-drift', local_root='raw', root_encrypted=True)

    def test_scoped_nfs_local_luks_cinder_loss_never_replays_after_fresh_restore(self):
        self.scoped_nfs_subsequent_detach('cinder-loss', local_root='qcow2', root_encrypted=True, recovery='fresh')

    def test_scoped_nfs_local_luks_confirm_loss_finishes_fresh_restore(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', local_root='raw', root_encrypted=True, recovery='fresh')

    def test_scoped_nfs_local_external_data_header_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('external-header', local_root='qcow2')

    def test_scoped_nfs_local_external_data_xml_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('external-xml', local_root='qcow2')

    def test_scoped_nfs_local_external_data_encrypted_header_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('external-header', local_root='qcow2', root_encrypted=True)

    def test_scoped_nfs_backing_absolute_cache_root_is_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='absolute')

    def test_scoped_nfs_backing_explicit_live_and_omitted_config_agree(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='relative', local_chain_xml=True)

    def test_scoped_nfs_backing_stopped_detach_preserves_cache(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='relative', running=False)

    def test_scoped_nfs_backing_managed_lun_and_cdrom_are_preserved(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='relative', managed=True, cdrom='iso')

    def test_scoped_nfs_backing_shared_legacy_detach_preserves_cache_and_peer(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', local_chain='relative', shared=True, legacy=True)

    def test_scoped_nfs_backing_selected_inode_alias_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('base-alias', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_mount_disagreement_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('base-mount', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_wrong_xml_path_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('base-xml-file', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_wrong_xml_format_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('base-xml-format', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_explicit_empty_xml_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('base-xml-empty', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_duplicate_indices_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('base-xml-index', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_replacement_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('base-drift', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_disappearance_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('base-gone', local_root='qcow2', local_chain='relative')

    def test_scoped_nfs_backing_cinder_loss_never_replays_after_fresh_restore(self):
        self.scoped_nfs_subsequent_detach('cinder-loss', local_root='qcow2', local_chain='relative', recovery='fresh')

    def test_scoped_nfs_backing_confirm_loss_releases_confirmed_fresh_restore(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', local_root='qcow2', local_chain='relative', recovery='fresh')

    def test_scoped_nfs_restored_stopped_detach_with_local_root(self):
        self.scoped_nfs_subsequent_detach(local_root='raw', running=False)

    def test_scoped_nfs_restored_legacy_detach_with_local_root(self):
        self.scoped_nfs_subsequent_detach(local_root='raw', legacy=True, full_connector=True)

    def test_scoped_nfs_restored_shared_detach_with_local_root(self):
        self.scoped_nfs_subsequent_detach(local_root='qcow2', shared=True, legacy=True)

    def test_scoped_nfs_local_root_alias_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('root-alias', local_root='raw')

    def test_scoped_nfs_local_root_missing_backing_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('root-chain', local_root='qcow2')

    def test_scoped_nfs_local_root_scope_disagreement_refused_before_guest(self):
        self.scoped_nfs_subsequent_detach('root-cross-scope', local_root='raw')

    def test_scoped_nfs_local_root_replacement_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('root-drift', local_root='raw')

    def test_scoped_nfs_local_root_disappearance_prevents_umount(self):
        self.scoped_nfs_subsequent_detach('root-gone', local_root='raw')

    def test_scoped_nfs_restored_stopped_detach_finishes_config_only(self):
        self.scoped_nfs_subsequent_detach(running=False)

    def test_scoped_nfs_legacy_detach_full_getters_and_remote_order(self):
        self.scoped_nfs_subsequent_detach(legacy=True)

    def test_scoped_nfs_legacy_detach_full_connector_properties(self):
        self.scoped_nfs_subsequent_detach(legacy=True, full_connector=True)

    def test_scoped_nfs_legacy_stopped_detach_full_getters(self):
        self.scoped_nfs_subsequent_detach(legacy=True, running=False)

    def test_scoped_nfs_legacy_absent_nvme_still_collects_lightos_and_rbd(self):
        self.scoped_nfs_subsequent_detach(legacy=True, collector_program=False)

    def test_scoped_nfs_legacy_creates_missing_identities_under_current_owner(self):
        self.scoped_nfs_subsequent_detach(legacy=True, collector_missing=True)

    def test_scoped_nfs_legacy_identity_reply_loss_retains_host_exclusion(self):
        self.scoped_nfs_subsequent_detach('identity-loss', legacy=True, collector_missing=True, recovery='fresh')

    def test_scoped_nfs_legacy_head_reply_loss_retains_host_exclusion(self):
        self.scoped_nfs_subsequent_detach('head-loss', legacy=True, recovery='fresh')

    def test_scoped_nfs_legacy_process_reply_loss_retains_host_exclusion(self):
        self.scoped_nfs_subsequent_detach('process-loss', legacy=True, recovery='fresh')

    def test_scoped_nfs_legacy_copied_registry_refuses_collector(self):
        self.scoped_nfs_subsequent_detach('copied-registry', legacy=True)

    def test_scoped_nfs_legacy_missing_collector_never_falls_back(self):
        self.scoped_nfs_subsequent_detach('missing-call', legacy=True)

    def test_scoped_nfs_legacy_missing_collector_cannot_bypass_cinder_guard(self):
        self.scoped_nfs_subsequent_detach('missing-call-before-cinder', legacy=True)

    def test_scoped_nfs_legacy_copied_collector_cannot_own_original_entry(self):
        self.scoped_nfs_subsequent_detach('copied-call', legacy=True)

    def test_scoped_nfs_legacy_foreign_cell_refuses_collector(self):
        self.scoped_nfs_subsequent_detach('foreign-cell', legacy=True)

    def test_scoped_nfs_legacy_current_bdm_drift_refuses_collector(self):
        self.scoped_nfs_subsequent_detach('collector-bdm-drift', legacy=True)

    def test_scoped_nfs_legacy_changed_connector_refuses_cinder(self):
        self.scoped_nfs_subsequent_detach('connector-mutation', legacy=True)

    def test_scoped_nfs_legacy_old_compute_refuses_before_guest(self):
        self.scoped_nfs_subsequent_detach('old-collector-service', legacy=True)

    def test_scoped_nfs_legacy_confirmed_collector_requires_exact_receipt(self):
        from nova.compute import ordinary_detach_connector
        self.scoped_nfs_subsequent_detach(legacy=True)
        call = self.detach_connector_call
        self.assertEqual(1, len(ordinary_detach_connector.pending(call.record)))
        confirmed = call.scope.snapshot
        self.assertEqual([], ordinary_detach_connector.pending(confirmed))
        for field in ('output_hash', 'local_receipt_hash', 'grant'):
            with self.subTest(field=field):
                changed = copy.deepcopy(confirmed)
                receipt = changed['phase_results']['compute_volume_detach']
                if field == 'grant':
                    receipt[field]['id'] = uuids.foreign_grant
                else:
                    receipt[field] = 'f' * 64
                self.assertRaises(exception.DeviceMutationConflict, ordinary_detach_connector.pending, changed)

    def test_scoped_nfs_legacy_shared_detach_preserves_peer(self):
        self.scoped_nfs_subsequent_detach(legacy=True, shared=True)

    def test_scoped_nfs_legacy_stopped_shared_detach_preserves_peer(self):
        self.scoped_nfs_subsequent_detach(legacy=True, shared=True, running=False)

    def test_scoped_nfs_legacy_connector_loss_preserves_bdm_and_exclusion(self):
        self.scoped_nfs_subsequent_detach('connector-loss', legacy=True, recovery='fresh')

    def test_scoped_nfs_legacy_terminate_loss_stops_remote_detach_and_bdm_delete(self):
        self.scoped_nfs_subsequent_detach('terminate-loss', legacy=True, shared=True, recovery='fresh')

    def test_scoped_nfs_legacy_terminate_loss_after_unmount_retains_exclusion(self):
        self.scoped_nfs_subsequent_detach('terminate-loss', legacy=True, recovery=True)

    def test_scoped_nfs_legacy_remote_detach_loss_preserves_bdm_and_exclusion(self):
        self.scoped_nfs_subsequent_detach('cinder-loss', legacy=True, shared=True, recovery='fresh')

    def test_scoped_nfs_legacy_fresh_restore_after_confirm_loss_preserves_peer(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', legacy=True, shared=True, recovery='fresh')

    def test_scoped_nfs_legacy_restore_after_registry_loss_retains_exclusion(self):
        self.scoped_nfs_subsequent_detach('registry-loss', legacy=True, shared=True, recovery=True)

    def test_scoped_nfs_detach_preserves_second_guest_and_shared_mount(self):
        self.scoped_nfs_subsequent_detach(shared=True)

    def test_scoped_nfs_stopped_detach_preserves_second_guest_and_shared_mount(self):
        self.scoped_nfs_subsequent_detach(shared=True, running=False)

    def test_scoped_nfs_detach_refuses_peer_alias_of_selected_file(self):
        self.scoped_nfs_subsequent_detach('peer-alias', shared=True)

    def test_scoped_nfs_detach_refuses_peer_file_drift_before_cinder(self):
        self.scoped_nfs_subsequent_detach('peer-drift', shared=True)

    def test_scoped_nfs_detach_refuses_new_peer_before_last_user_unmount(self):
        self.scoped_nfs_subsequent_detach('peer-joined', shared=True)

    def test_scoped_nfs_detach_unmount_reply_loss_retains_original_exclusion(self):
        self.scoped_nfs_subsequent_detach('umount-loss')

    def test_scoped_nfs_detach_cinder_reply_loss_retains_original_exclusion(self):
        self.scoped_nfs_subsequent_detach('cinder-loss')

    def test_scoped_nfs_detach_confirm_reply_loss_retains_original_exclusion(self):
        self.scoped_nfs_subsequent_detach('confirm-loss')

    def test_scoped_nfs_detach_generic_seal_refuses_before_guest(self):
        self.scoped_nfs_subsequent_detach('generic-seal')

    def test_scoped_nfs_detach_missing_incoming_provenance_refuses_before_guest(self):
        self.scoped_nfs_subsequent_detach('missing-history')

    def test_scoped_nfs_detach_current_bdm_drift_refuses_before_guest(self):
        self.scoped_nfs_subsequent_detach('bdm-drift')

    def test_scoped_nfs_detach_appeared_secret_refuses_before_guest(self):
        self.scoped_nfs_subsequent_detach('secret-appeared')

    def test_scoped_nfs_restore_after_umount_loss_keeps_original_exclusion(self):
        self.scoped_nfs_subsequent_detach('umount-loss', recovery=True)

    def test_scoped_nfs_restore_after_cinder_loss_keeps_original_exclusion(self):
        self.scoped_nfs_subsequent_detach('cinder-loss', recovery=True, shared=True)

    def test_scoped_nfs_restore_after_confirm_loss_keeps_original_exclusion(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', recovery=True, shared=True)

    def test_scoped_nfs_restore_after_registry_loss_keeps_original_exclusion(self):
        self.scoped_nfs_subsequent_detach('registry-loss', recovery=True, shared=True)

    def test_scoped_nfs_fresh_restore_after_umount_loss_keeps_durable_exclusion(self):
        self.scoped_nfs_subsequent_detach('umount-loss', recovery='fresh')

    def test_scoped_nfs_fresh_restore_after_cinder_loss_keeps_durable_exclusion(self):
        self.scoped_nfs_subsequent_detach('cinder-loss', recovery='fresh', shared=True)

    def test_scoped_nfs_fresh_restore_after_confirm_loss_preserves_shared_peer(self):
        self.scoped_nfs_subsequent_detach('confirm-loss', recovery='fresh', shared=True)

    def test_scoped_nfs_fresh_restore_after_registry_loss_preserves_shared_peer(self):
        self.scoped_nfs_subsequent_detach('registry-loss', recovery='fresh', shared=True)

    def test_managed_lun_modern_iscsi_receiver_preserves_allocation_and_finishes_once(self):
        self._receiver_attach_case(incoming_native=True, incoming_running=True, modern=True, managed=True)

    def test_managed_lun_legacy_fc_receiver_preserves_allocation_and_finishes_once(self):
        self._receiver_attach_case(incoming_native=True, incoming_running=True, protocol='fibre_channel', managed=True)

    def test_managed_lun_modern_stopped_receiver_preserves_allocation(self):
        self._receiver_attach_case(incoming_native=True, modern=True, managed=True)

    def test_managed_lun_nvme_native_crypto_receiver_preserves_allocation(self):
        self._receiver_attach_case(incoming_native=True, incoming_running=True, modern=True,
                                  protocol='nvmeof', crypto='native', managed=True)

    def test_managed_lun_fc_external_crypto_receiver_preserves_allocation(self):
        self._receiver_attach_case(incoming_native=True, incoming_running=True,
                                  protocol='fibre_channel', crypto='external-luks2', managed=True)

    def assert_managed_retained(self, completed=False):
        from nova.compute import storage_contract
        from nova.db.main import lun_hotplug
        current = lun_hotplug.get_topology(self.context, uuids.instance)
        before = self.incoming_managed_topology
        self.assertEqual(8 if completed else 7, current['revision'])
        for key in ('machine', 'controllers', 'allocations'):
            self.assertEqual(before[key], current[key])
        self.assertEqual(before['preserved_devices'],
                         current['preserved_devices'][:-1] if completed else current['preserved_devices'])
        if completed: self.assertEqual('disk:vdb', current['preserved_devices'][-1]['identity'])
        existing = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.managed_volume, uuids.instance)
        self.assertEqual(self.incoming_managed_binding, storage_contract.bdm_binding(existing))

    def test_legacy_scoped_actual_receiver_guest_bdm_cinder_confirm_finish_and_duplicate(self):
        self._legacy_attach_case(incoming_native=True)

    def test_legacy_scoped_running_receiver_guest_bdm_cinder_confirm_finish_and_duplicate(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True)

    def test_modern_scoped_running_receiver_guest_bdm_cinder_finish_duplicate(self):
        self._modern_scoped_receiver_case(incoming_running=True)

    def test_modern_scoped_stopped_receiver_guest_bdm_cinder_finish_duplicate(self):
        self._modern_scoped_receiver_case()

    def test_modern_scoped_nfs_receiver_finishes_and_adopts_original_mount_reference(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='nfs')

    def test_legacy_scoped_nfs_receiver_finishes_and_adopts_original_mount_reference(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True, protocol='nfs')

    def test_modern_scoped_nfs_stopped_receiver_finishes_and_adopts_reference(self):
        self._modern_scoped_receiver_case(protocol='nfs')

    def test_legacy_scoped_nfs_stopped_receiver_finishes_and_adopts_reference(self):
        self._legacy_attach_case(incoming_native=True, protocol='nfs')

    def test_managed_lun_scoped_nfs_receiver_keeps_allocation_and_finishes(self):
        self._receiver_attach_case(incoming_native=True, incoming_running=True, modern=True,
                                  protocol='nfs', managed=True)

    def scoped_nfs_restoration(self, failure=None):
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        self._modern_scoped_receiver_case(incoming_running=True, protocol='nfs')
        references = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertEqual([self.incoming_nfs_output], references.get('nfs_attaches'))
        fresh = mount._HostMountStateManager()
        native = SimpleNamespace(list_guests=lambda **kwargs: [self.incoming_nfs_guest])
        ref = self.incoming_nfs_output['reference']
        point_path = self.incoming_nfs_output['resource']['mount']['mountpoint']
        key = mount.reference_key(mount.runtime_reference(ref))
        previous = mount.get_manager().state.mountpoints[point_path]
        if failure == 'transient':
            self.incoming_nfs_guest._domain.isPersistent.return_value = False
        if failure == 'readonly':
            from lxml import etree
            read = self.incoming_nfs_guest._domain.XMLDesc.side_effect
            def changed(flags=0):
                root = etree.fromstring(read(flags))
                disk = next(d for d in root.findall('./devices/disk') if d.find('target').get('dev') == ref['target'][5:])
                disk.remove(disk.find('readonly'))
                return etree.tostring(root).decode()
            self.incoming_nfs_guest._domain.XMLDesc.side_effect = changed
        if failure == 'graph-drift':
            import os
            from nova.privsep import ordinary_nfs_graph
            observe = ordinary_nfs_graph.observe_swap
            reads = []
            def replace(source, fmt, expected):
                value = observe(source, fmt, expected)
                reads.append(source)
                if len(reads) == 1:
                    with open(source + '.replacement', 'wb') as stream:
                        stream.truncate(1024 ** 2)
                    os.replace(source + '.replacement', source)
                return value
            self.enterContext(mock.patch.object(ordinary_nfs_graph, 'observe_swap', new=replace))
        with mock.patch.object(mount, '__manager__', fresh), \
                mock.patch('os.path.ismount', side_effect=lambda path: path == point_path):
            if failure:
                self.assertRaises(exception.DeviceMutationConflict,
                    lun_startup.restore_mounts, self.context, 'compute1', fresh, native)
                self.assertEqual({}, fresh.owned_mounts)
                self.assertIsNone(fresh.state)
                return
            lun_startup.restore_mounts(self.context, 'compute1', fresh, native)
            restored = fresh.state.mountpoints[point_path]
            self.assertIsNot(previous, restored)
            self.assertEqual(ref, restored.references[key]['binding'])
            self.assertIn(key, restored.nfs_swaps)
            self.assertEqual([key], list(restored.correlations.values()))

    def test_scoped_nfs_completed_reference_restores_into_fresh_mount_manager(self):
        self.scoped_nfs_restoration()

    def test_scoped_nfs_restoration_rejects_transient_guest(self):
        self.scoped_nfs_restoration('transient')

    def test_scoped_nfs_restoration_rejects_changed_readonly(self):
        self.scoped_nfs_restoration('readonly')

    def test_scoped_nfs_restoration_rejects_file_drift_before_registry(self):
        self.scoped_nfs_restoration('graph-drift')

    def scoped_nfs_publish_loss(self, after=False):
        from nova.compute import device_mutation_repository as repository
        from nova.virt.libvirt import ordinary_nfs_attach
        from nova.virt.libvirt.volume import mount
        original = ordinary_nfs_attach.Mounted.publish
        reached = []
        def lost(mounted, record):
            reached.append('publish')
            if after:
                original(mounted, record)
            raise TimeoutError('local registry publication acknowledgment lost')
        with mock.patch.object(ordinary_nfs_attach.Mounted, 'publish', new=lost):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                self._modern_scoped_receiver_case, incoming_running=True, protocol='nfs')
        scope = self.incoming_native_scope
        current = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('succeeded', current['status'])
        self.assertTrue(scope.uncertain)
        self.assert_scoped_pending(scope, 'nfs')
        point = mount.get_manager().state.mountpoints[scope._ordinary_incoming._nfs_mounted.mountpoint]
        self.assertEqual(after, bool(point.references))
        self.assert_wire_record(current, self.incoming_native_replay())
        self.assertEqual(['publish'], reached)
        self.assert_scoped_pending(scope, 'nfs')

    def test_scoped_nfs_registry_failure_keeps_completed_operation_excluded(self):
        self.scoped_nfs_publish_loss()

    def test_scoped_nfs_registry_written_reply_loss_keeps_original_exclusion(self):
        self.scoped_nfs_publish_loss(after=True)

    def test_scoped_nfs_final_export_substitution_cannot_confirm_current_bdm(self):
        from nova.compute import device_mutation_repository as repository
        from nova.virt.libvirt import ordinary_nfs_attach
        original = ordinary_nfs_attach.Mounted.finalize
        def changed(mounted):
            original(mounted)
            value = mounted.final_output
            value['reference']['export'] = '192.0.2.99:/other'
            value['resource']['mount']['export'] = '192.0.2.99:/other'
        with mock.patch.object(ordinary_nfs_attach.Mounted, 'finalize', new=changed):
            self.assertRaises(exception.DeviceMutationConflict,
                self._modern_scoped_receiver_case, incoming_running=True, protocol='nfs')
        scope = self.incoming_native_scope
        current = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', current['phases'][scope._phase]['state'])
        self.assert_scoped_pending(scope, 'nfs')

    def scoped_nfs_stale_reference(self, field):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='nfs')
        from nova.db.main import models
        with db.get_context_manager(self.context).writer.using(self.context):
            if field == 'host':
                self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(dict(host='compute2'))
            else:
                self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=self.bdm().uuid).update(
                    {field: uuids.other_attachment if field == 'attachment_id' else 1})
        references = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertEqual([], references.get('nfs_attaches', []))

    def test_scoped_nfs_restoration_filters_changed_current_attachment(self):
        self.scoped_nfs_stale_reference('attachment_id')

    def test_scoped_nfs_restoration_filters_deleted_current_bdm(self):
        self.scoped_nfs_stale_reference('deleted')

    def test_scoped_nfs_restoration_filters_instance_moved_to_other_host(self):
        self.scoped_nfs_stale_reference('host')

    def test_modern_scoped_fc_running_receiver_preserves_actual_multipath_id(self):
        self._modern_scoped_receiver_case(incoming_running=True,
                                         protocol='fibre_channel')

    def test_legacy_scoped_fc_running_receiver_preserves_actual_multipath_id(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True,
                                 protocol='fibre_channel')

    def test_modern_scoped_nvme_running_receiver_finishes_and_retires_md_once(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='nvmeof')

    def test_legacy_scoped_nvme_running_receiver_finishes_and_retires_md_once(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True, protocol='nvmeof')

    def test_modern_scoped_nvme_native_encrypted_receiver_finishes_once(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='nvmeof', crypto='native')

    def test_modern_scoped_iscsi_native_encrypted_receiver_finishes_once(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='iscsi', crypto='native')

    def test_modern_scoped_iscsi_native_initialization_receiver_finishes_once(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='iscsi', crypto='native-zero')

    def test_legacy_scoped_fc_external_initialization_receiver_finishes_once(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True,
                                 protocol='fibre_channel', crypto='external-zero')

    def test_legacy_scoped_fc_retained_secret_receiver_finishes_once(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True,
                                 protocol='fibre_channel', crypto='retained')

    def test_modern_scoped_fc_external_encrypted_receiver_finishes_once(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='fibre_channel', crypto='external-luks2')

    def test_legacy_scoped_nvme_retained_secret_receiver_finishes_once(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True,
                                 protocol='nvmeof', crypto='retained')

    def test_modern_scoped_nvme_external_encrypted_receiver_finishes_once(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='nvmeof', crypto='external-luks2')

    def test_modern_scoped_nvme_native_initialization_receiver_finishes_once(self):
        self._modern_scoped_receiver_case(incoming_running=True, protocol='nvmeof', crypto='native-zero')

    def test_legacy_scoped_nvme_external_initialization_receiver_finishes_once(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True,
                                 protocol='nvmeof', crypto='external-zero')

    def test_legacy_scoped_nvme_plain_receiver_finishes_once(self):
        self._legacy_attach_case(incoming_native=True, incoming_running=True,
                                 protocol='nvmeof', crypto='external-plain')

    def scoped_crypto_loss(self, failure, kind, protocol='nvmeof'):
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self._modern_scoped_receiver_case, incoming_running=True,
            protocol=protocol, crypto=kind, crypto_failure=failure)
        scope = self.incoming_native_scope
        current = repository.get(self.context, scope.snapshot['id'],
            instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', current['phases'][scope._phase]['state'])
        self.assertTrue(scope.uncertain)
        self.assertIsNone(self.bdm().connection_info)
        self.assert_scoped_pending(scope, protocol)
        self.assertEqual(['create', 'update'], self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)
        self.assert_wire_record(current, self.incoming_native_replay())
        self.assert_scoped_pending(scope, protocol)
        self.assertEqual(['create', 'update'], self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)

    def test_scoped_nvme_define_loss_never_reaches_guest_bdm_or_replay(self):
        self.scoped_crypto_loss('define-loss', 'native')

    def test_scoped_nvme_format_loss_never_reaches_guest_bdm_or_replay(self):
        self.scoped_crypto_loss('format-loss', 'native-zero')

    def test_scoped_nvme_external_open_loss_never_reaches_guest_bdm_or_replay(self):
        self.scoped_crypto_loss('open-loss', 'external-luks2')

    def test_scoped_scsi_native_format_loss_never_reaches_guest_or_replays(self):
        self.scoped_crypto_loss('format-loss', 'native-zero', protocol='iscsi')

    def test_scoped_scsi_external_format_loss_never_opens_or_replays(self):
        self.scoped_crypto_loss('format-loss', 'external-zero', protocol='fibre_channel')

    def test_scoped_scsi_repeated_format_never_sends_twice(self):
        self.scoped_crypto_loss('repeated-format', 'native-zero', protocol='iscsi')

    def test_scoped_scsi_late_permit_copy_never_formats(self):
        self.scoped_crypto_loss('late-permit-copy', 'native-zero', protocol='iscsi')

    def test_scoped_scsi_copied_crypto_driver_never_reads_secret(self):
        self.scoped_crypto_loss('copied-crypto-driver', 'native', protocol='iscsi')

    def test_scoped_scsi_copied_crypto_context_never_reads_secret(self):
        self.scoped_crypto_loss('copied-crypto-context', 'native', protocol='iscsi')

    def test_scoped_scsi_copied_crypto_permit_never_reads_secret(self):
        self.scoped_crypto_loss('copied-crypto-permit', 'native', protocol='iscsi')

    def test_scoped_scsi_subclass_crypto_permit_never_reads_secret(self):
        self.scoped_crypto_loss('subclass-crypto-permit', 'native', protocol='iscsi')

    def scoped_native_loss(self, failure, modern=False, protocol='iscsi', crypto=None, managed=False):
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self._receiver_attach_case, incoming_native=True,
            incoming_running=True, failure=failure, modern=modern, protocol=protocol, crypto=crypto, managed=managed)
        expected = (['create', 'update'] if modern else ['initialize']) + ['native']
        if failure in ('attach', 'final-xml'):
            expected += ['complete' if modern else 'attach']
        self.assertEqual(expected, self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)
        if failure == 'final-xml':
            self.assertEqual(['changed-live-driver'], self.scoped_after_helper)
        scope = self.incoming_native_scope
        current = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', current['phases'][scope._phase]['state'])
        self.assertTrue(scope.uncertain)
        self.assert_scoped_pending(scope, protocol)
        if failure == 'native':
            self.assertIsNone(self.bdm().connection_info)
        else:
            path = (scope._ordinary_incoming.connection['data']['device_path'] if protocol == 'nfs' else
                    '/dev/nvme4n2' if protocol == 'nvmeof' else '/dev/selected')
            if crypto is not None:
                from os_brick import utils as brick_utils
                path = brick_utils._symlink_name_from_device_path(
                    path if protocol == 'nvmeof' else '/dev/sda')
            self.assertEqual(path,
                jsonutils.loads(self.bdm().connection_info)['data']['device_path'])
        self.assert_wire_record(current, self.incoming_native_replay())
        self.assert_scoped_pending(scope, protocol)
        self.assertEqual(expected, self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)

    def test_legacy_scoped_running_guest_loss_never_saves_cinder_or_replays(self):
        self.scoped_native_loss('native')

    def test_legacy_scoped_running_cinder_loss_keeps_bdm_without_replay(self):
        self.scoped_native_loss('attach')

    def test_modern_scoped_guest_loss_never_saves_cinder_or_replays(self):
        self.scoped_native_loss('native', modern=True)

    def test_modern_scoped_cinder_loss_keeps_bdm_without_replay(self):
        self.scoped_native_loss('attach', modern=True)

    def test_scoped_nfs_guest_reply_loss_keeps_mount_without_replay(self):
        self.scoped_native_loss('native', modern=True, protocol='nfs')

    def test_scoped_nfs_cinder_reply_loss_keeps_bdm_mount_without_replay(self):
        self.scoped_native_loss('attach', modern=True, protocol='nfs')

    def test_modern_scoped_nvme_guest_loss_keeps_md_without_replay(self):
        self.scoped_native_loss('native', modern=True, protocol='nvmeof')

    def test_modern_scoped_nvme_cinder_loss_keeps_md_without_replay(self):
        self.scoped_native_loss('attach', modern=True, protocol='nvmeof')

    def test_scoped_nvme_native_encrypted_guest_loss_keeps_secret_and_md(self):
        self.scoped_native_loss('native', modern=True, protocol='nvmeof', crypto='native')

    def test_scoped_nvme_external_encrypted_guest_loss_keeps_mapping_and_md(self):
        self.scoped_native_loss('native', modern=True, protocol='nvmeof', crypto='external-luks2')

    def test_scoped_nvme_encrypted_cinder_loss_keeps_bdm_secret_and_md(self):
        self.scoped_native_loss('attach', modern=True, protocol='nvmeof', crypto='native')

    def test_scoped_iscsi_native_guest_loss_keeps_secret_without_replay(self):
        self.scoped_native_loss('native', modern=True, crypto='native')

    def test_scoped_fc_external_guest_loss_keeps_mapping_without_replay(self):
        self.scoped_native_loss('native', protocol='fibre_channel', crypto='external-luks2')

    def test_scoped_iscsi_encrypted_cinder_loss_keeps_bdm_and_secret(self):
        self.scoped_native_loss('attach', modern=True, crypto='native')

    def test_scoped_fc_encrypted_cinder_loss_keeps_bdm_and_mapping(self):
        self.scoped_native_loss('attach', protocol='fibre_channel', crypto='external-luks2')

    def test_scoped_iscsi_encrypted_final_xml_drift_keeps_bdm_and_secret(self):
        self.scoped_native_loss('final-xml', modern=True, crypto='native')

    def test_legacy_scoped_nvme_guest_loss_keeps_md_without_replay(self):
        self.scoped_native_loss('native', protocol='nvmeof')

    def test_nvme_final_driver_xml_drift_retains_bdm_and_md(self):
        self.scoped_native_loss('final-xml', modern=True, protocol='nvmeof')

    def test_iscsi_final_driver_xml_drift_retains_bdm_without_new_md_potential(self):
        self.scoped_native_loss('final-xml', modern=True)

    def test_managed_lun_guest_loss_preserves_old_topology_without_replay(self):
        self.scoped_native_loss('native', modern=True, managed=True)
        self.assert_managed_retained()

    def test_managed_lun_cinder_loss_preserves_old_topology_and_new_bdm(self):
        self.scoped_native_loss('attach', protocol='fibre_channel', managed=True)
        self.assert_managed_retained()

    def test_managed_lun_final_xml_drift_preserves_old_topology_without_replay(self):
        self.scoped_native_loss('final-xml', modern=True, managed=True)
        self.assert_managed_retained()

    def scoped_terminal_loss(self, phase, modern=False, protocol='iscsi', crypto=None, managed=False):
        reached = []
        def lose(context_data, method, request, response):
            arguments = jsonutils.loads(request)
            expected_phase = ('compute_volume_attach' if modern
                              else 'compute_volume_attach_legacy')
            if (method == 'object_action' and arguments.get('objmethod') == phase
                    and (phase != 'confirm' or
                         arguments['kwargs']['grant']['phase'] == expected_phase)):
                self.wire.after = None
                reached.append(phase + '-committed')
                raise messaging.MessagingTimeout('terminal commit response lost')
        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self._receiver_attach_case,
            incoming_native=True, incoming_running=True, modern=modern, protocol=protocol, crypto=crypto, managed=managed)
        scope = self.incoming_native_scope
        self.assertEqual([phase + '-committed'], reached)
        current = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('CONFIRMED', current['phases'][scope._phase]['state'])
        self.assertEqual('succeeded' if phase == 'finish' else 'open', current['status'])
        self.assertTrue(scope.uncertain)
        self.assert_scoped_pending(scope, protocol)
        path = (scope._ordinary_incoming.connection['data']['device_path'] if protocol == 'nfs' else
                '/dev/nvme4n2' if protocol == 'nvmeof' else '/dev/selected')
        if crypto is not None:
            from os_brick import utils as brick_utils
            path = brick_utils._symlink_name_from_device_path(
                path if protocol == 'nvmeof' else '/dev/sda')
        self.assertEqual(path,
            jsonutils.loads(self.bdm().connection_info)['data']['device_path'])
        self.assert_wire_record(current, self.incoming_native_replay())
        self.assert_scoped_pending(scope, protocol)
        self.assertEqual(['create', 'update', 'native', 'complete'] if modern
                         else ['initialize', 'native', 'attach'],
                         self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)

    def test_legacy_scoped_confirm_committed_loss_preserves_result_without_replay(self):
        self.scoped_terminal_loss('confirm')

    def test_legacy_scoped_finish_committed_loss_duplicate_returns_completed_result(self):
        self.scoped_terminal_loss('finish')

    def test_modern_scoped_confirm_committed_loss_preserves_result_without_replay(self):
        self.scoped_terminal_loss('confirm', modern=True)

    def test_modern_scoped_finish_committed_loss_duplicate_returns_completed_result(self):
        self.scoped_terminal_loss('finish', modern=True)

    def test_scoped_nfs_confirm_reply_loss_keeps_original_mount_exclusion(self):
        self.scoped_terminal_loss('confirm', modern=True, protocol='nfs')

    def test_scoped_nfs_finish_reply_loss_keeps_original_mount_exclusion(self):
        self.scoped_terminal_loss('finish', modern=True, protocol='nfs')

    def test_modern_scoped_nvme_confirm_loss_keeps_md_without_replay(self):
        self.scoped_terminal_loss('confirm', modern=True, protocol='nvmeof')

    def test_modern_scoped_nvme_finish_loss_keeps_md_without_replay(self):
        self.scoped_terminal_loss('finish', modern=True, protocol='nvmeof')

    def test_legacy_scoped_nvme_finish_loss_keeps_md_without_replay(self):
        self.scoped_terminal_loss('finish', protocol='nvmeof')

    def test_scoped_iscsi_encrypted_confirm_loss_keeps_result_without_replay(self):
        self.scoped_terminal_loss('confirm', modern=True, crypto='native')

    def test_scoped_fc_encrypted_finish_loss_returns_completed_result(self):
        self.scoped_terminal_loss('finish', protocol='fibre_channel', crypto='external-luks2')

    def test_managed_lun_confirm_loss_preserves_topology_without_replay(self):
        self.scoped_terminal_loss('confirm', modern=True, managed=True)
        self.assert_managed_retained()

    def test_managed_lun_finish_loss_commits_topology_once_without_replay(self):
        self.scoped_terminal_loss('finish', protocol='fibre_channel', managed=True)
        self.assert_managed_retained(completed=True)

    def managed_pre_guest_drift(self, failure):
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self._receiver_attach_case, incoming_native=True, incoming_running=True,
            modern=True, managed=True, failure=failure)
        scope = self.incoming_native_scope
        current = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertTrue(scope.uncertain)
        self.assertEqual('UNKNOWN', current['phases'][scope._phase]['state'])
        self.assertIsNone(self.bdm().connection_info)
        self.assertEqual(['create', 'update'], self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)
        self.assert_wire_record(current, self.incoming_native_replay())
        self.assertEqual(['create', 'update'], self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)

    def test_managed_lun_address_drift_refuses_new_guest_effect(self):
        self.managed_pre_guest_drift('managed-guest-drift')
        self.assert_managed_retained()

    def test_managed_lun_same_revision_db_drift_refuses_new_guest_effect(self):
        self.managed_pre_guest_drift('managed-topology-drift')
        from nova.db.main import lun_hotplug
        current = lun_hotplug.get_topology(self.context, uuids.instance)
        self.assertEqual(7, current['revision'])
        self.assertEqual(self.incoming_managed_topology['allocations'][uuids.managed_volume]['unit'] + 1,
                         current['allocations'][uuids.managed_volume]['unit'])

    def test_managed_lun_finish_failure_rolls_back_topology_and_closure_without_replay(self):
        from nova.db.main import device_mutation as journal
        original = journal._cas
        attempts = []
        def fail_finish(context, row, changes):
            result = original(context, row, changes)
            if changes.get('status') == 'succeeded':
                attempts.append('finish-written')
                raise RuntimeError('fail after topology and closure writes')
            return result
        with mock.patch.object(journal, '_cas', side_effect=fail_finish):
            self.assertRaises(RuntimeError, self._receiver_attach_case,
                incoming_native=True, incoming_running=True, modern=True, managed=True)
        self.assertEqual(['finish-written'], attempts)
        scope = self.incoming_native_scope
        current = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertTrue(scope.uncertain)
        self.assertEqual('CONFIRMED', current['phases'][scope._phase]['state'])
        self.assertEqual('open', current['status'])
        self.assertIsNone(current['closed_at'])
        self.assert_managed_retained()
        self.assertIsNotNone(self.bdm().connection_info)
        self.assert_wire_record(current, self.incoming_native_replay())
        self.assert_managed_retained()
        self.assertEqual(['create', 'update', 'native', 'complete'], self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)

    def assert_scoped_pending(self, scope, protocol):
        pending = self.incoming_foundation_state.pending
        if protocol == 'nvmeof':
            self.assertEqual(1, len(pending))
            entry = pending[('compute1', scope.grant['id'])]
            self.assertIs(scope, entry['invocation'])
            self.assertEqual(scope.grant, entry['grant'])
            self.assertFalse(scope._ordinary_incoming._md_acknowledged)
        else:
            self.assertEqual({}, pending)
        if protocol == 'nfs':
            entry = self.incoming_foundation_state.scoped_mounts[('compute1', scope.grant['id'])]
            self.assertIs(scope, entry['invocation'])
            self.assertEqual(scope.grant, entry['grant'])
            self.assertRaises(exception.DeviceMutationConflict,
                self.incoming_foundation_state.require_mount_available, 'compute1')

    def scoped_finish_refusal(self, failure):
        reached = []
        def response(record):
            reached.append('finish-committed')
            changed = copy.deepcopy(record)
            if failure == 'missing-completion':
                del changed['phase_results']['completion']
            elif failure == 'revision':
                changed['revision'] += 1
            elif failure == 'owner':
                changed['owner_id'] = uuids.other_owner
            elif failure == 'closed':
                changed['closed_at'] = None
            elif failure == 'request':
                changed['request']['volume_id'] = uuids.other_volume
            elif failure == 'created':
                changed['created_at'] = '2000-01-01T00:00:00Z'
            return changed
        self.scoped_finish_response = response
        if failure == 'ack-loss':
            from nova.compute import ordinary_md_runtime, ordinary_scoped_attach
            def lose(state, call, record):
                ordinary_scoped_attach.finished_reply(call.scope.snapshot, record)
                reached.append('ack-lost')
                raise TimeoutError('local ACK not delivered')
            self.patch(ordinary_md_runtime.State, 'acknowledge_scoped_finish', lose)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            self._modern_scoped_receiver_case, incoming_running=True, protocol='nvmeof')
        self.assertEqual(['finish-committed'] + (['ack-lost'] if failure == 'ack-loss' else []), reached)
        scope = self.incoming_native_scope
        self.assertTrue(scope.uncertain)
        current = repository.get(self.context, scope.snapshot['id'],
            instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('succeeded', current['status'])
        self.assert_scoped_pending(scope, 'nvmeof')
        self.assert_wire_record(current, self.incoming_native_replay())
        self.assert_scoped_pending(scope, 'nvmeof')
        self.assertEqual(['create', 'update', 'native', 'complete'], self.legacy_attach_events)
        self.assertEqual(['lower'], self.incoming_native_effects)

    def test_nvme_finish_without_completion_keeps_md(self):
        self.scoped_finish_refusal('missing-completion')

    def test_nvme_finish_wrong_revision_keeps_md(self):
        self.scoped_finish_refusal('revision')

    def test_nvme_finish_wrong_owner_keeps_md(self):
        self.scoped_finish_refusal('owner')

    def test_nvme_finish_missing_close_keeps_md(self):
        self.scoped_finish_refusal('closed')

    def test_nvme_finish_changed_request_keeps_md(self):
        self.scoped_finish_refusal('request')

    def test_nvme_finish_changed_created_timestamp_keeps_md(self):
        self.scoped_finish_refusal('created')

    def test_nvme_local_ack_loss_keeps_md_after_successful_finish(self):
        self.scoped_finish_refusal('ack-loss')

    def assert_wire_record(self, current, response):
        from nova.objects import fields
        observed = copy.deepcopy(response)
        for key in ('created_at', 'updated_at', 'closed_at'):
            observed[key] = fields.DateTimeField(nullable=True).coerce(
                None, key, observed[key])
        self.assertEqual(current, observed)

    def test_legacy_actual_receiver_mints_original_scoped_registration(self):
        self.incoming_foundation_reached = []
        self.assertRaises(TimeoutError, self._legacy_attach_case, incoming_foundation=True)
        self.assertEqual(['legacy-current'], self.incoming_foundation_reached)
        self.assertEqual([], self.legacy_attach_events)
        scope = self.incoming_foundation_scope
        state = self.incoming_foundation_state
        self.assertIs(scope, state.pending[('compute1', scope.grant['id'])]['invocation'])
        self.assertTrue(scope.uncertain)
        self.assertIsNone(self.bdm().connection_info)
        record = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', record['phases']['compute_volume_attach_legacy']['state'])

    def _legacy_scoped_discovery_case(self, protocol):
        from nova.compute import ordinary_md_reservations
        self.incoming_foundation_reached = []
        self.assertRaises(TimeoutError, self._legacy_attach_case, incoming_foundation=protocol)
        self.assertEqual(['legacy-export', 'legacy-selection'], self.incoming_foundation_reached)
        self.assertEqual([], self.legacy_attach_events)
        scope = self.incoming_foundation_scope
        state = self.incoming_foundation_state
        key = ('compute1', scope.grant['id'])
        if protocol == 'nvmeof':
            self.assertIs(scope, state.pending[key]['invocation'])
        else:
            self.assertEqual({}, state.pending)
        record = repository.get(self.context, scope.snapshot['id'], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', record['phases']['compute_volume_attach_legacy']['state'])
        self.assertEqual(protocol == 'nvmeof', bool(ordinary_md_reservations.pending(record)))
        self.assertIsNone(self.bdm().connection_info)

    def test_legacy_actual_scoped_export_retires_only_non_nvme_potential(self):
        self._legacy_scoped_discovery_case('iscsi')

    def test_legacy_actual_scoped_export_keeps_nvme_potential(self):
        self._legacy_scoped_discovery_case('nvmeof')

    def test_public_wire_legacy_attach(self):
        self._legacy_attach_case(public_wire=True)

    def test_legacy_attach_keeps_preexisting_binding_and_readonly_success(
        self):
        self._legacy_attach_case()

    def test_legacy_attach_remote_loss_never_compensates_or_replays(self):
        self.assertRaises(
            TimeoutError, self._legacy_attach_case, failure='attach')
        self.assertEqual(['initialize', 'native', 'attach'],
                         self.legacy_attach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_legacy_attach_native_loss_never_compensates_or_saves_ci(self):
        self.assertRaises(
            TimeoutError, self._legacy_attach_case, failure='native')
        self.assertEqual(['initialize', 'native'], self.legacy_attach_events)
        self.assertIsNone(self.bdm().connection_info)

    def _offloaded_legacy_attach(self, fail=False):
        from nova.compute import api as compute_api
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'shelved_offloaded', 'host': None})
        bdm = self._attached_bdm()
        bdm.attachment_id = None
        bdm.connection_info = None
        bdm.device_name = None
        bdm.save()
        events = []
        self.offloaded_events = events

        def attach(context, volume_id, instance_uuid, mountpoint, mode='rw'):
            self.assertEqual((uuids.volume, uuids.instance, None, 'rw'),
                             (volume_id, instance_uuid, mountpoint, mode))
            rows = repository.list_open(context, instance_uuid=instance_uuid,
                                         project_id='project')
            self.assertEqual('volume_attach_legacy_offloaded', rows[0]['kind'])
            events.append('attach')
            if fail:
                raise TimeoutError('legacy offloaded attach reply lost')
        api = object.__new__(compute_api.API)
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda *args: 1)
        api._record_action_start = lambda *args: None
        api.volume_api = SimpleNamespace(
            get=lambda *args: dict(id=uuids.volume, multiattach=False),
            check_availability_zone=lambda *args, **kwargs: None,
            attach_once=attach)
        self.assertIsNone(api._attach_legacy_volume(self.context,
            self.instance_object(), bdm))
        self.assertEqual(['attach'], events)
        self.assertIsNone(self.bdm().attachment_id)
        self.assertIsNone(self.bdm().device_name)
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))

    def test_offloaded_legacy_attach_has_fixed_no_domain_result(self):
        self._offloaded_legacy_attach()

    def test_offloaded_legacy_attach_loss_retains_existing_bdm(self):
        self.assertRaises(
            TimeoutError, self._offloaded_legacy_attach, fail=True)
        self.assertEqual(['attach'], self.offloaded_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def _offloaded_case(self, fail_complete=False, detach=False):
        from nova.compute import api as compute_api
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'shelved_offloaded', 'host': None})
        events = []
        self.offloaded_events = events
        api = object.__new__(compute_api.API)
        api._record_action_start = lambda *args: None
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda *args: 1)

        def create(context, volume_id, instance_uuid):
            rows = repository.list_open(context, instance_uuid=instance_uuid,
                                         project_id='project')
            self.assertEqual(1, len(rows))
            self.assertIsNone(rows[0]['admitted_host'])
            self.assertEqual(1, len(
                db.block_device_mapping_get_all_by_instance(
                context, instance_uuid)))
            events.append('create')
            return dict(id=uuids.attachment)

        def complete(context, attachment_id):
            self.assertEqual(uuids.attachment, attachment_id)
            events.append('complete')
            if fail_complete:
                raise TimeoutError('completion reply lost')

        def delete(context, attachment_id):
            self.assertEqual(uuids.attachment, attachment_id)
            self.assertEqual(1, len(
                db.block_device_mapping_get_all_by_instance(
                context, uuids.instance)))
            events.append('delete')
        api.volume_api = SimpleNamespace(
            check_availability_zone=lambda *args, **kwargs: None,
            attachment_create=create, attachment_create_once=create,
            attachment_complete=complete, attachment_complete_once=complete,
            attachment_delete=delete, attachment_delete_once=delete)
        instance = self.instance_object()
        volume = dict(id=uuids.volume, multiattach=False)
        result = api._attach_volume_shelved_offloaded(self.context, instance,
            volume, '/dev/vdz', 'virtio', 'disk', False)
        self.assertIsNone(result)
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        self.assertIsNone(bdm.device_name)
        self.assertIsNone(bdm.connection_info)
        self.assertEqual('virtio', bdm.disk_bus)
        self.assertEqual(uuids.attachment, bdm.attachment_id)
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))
        self.assertEqual(['create', 'complete'], events)
        if detach:
            api._detach_volume_shelved_offloaded(
                self.context, instance, volume)
            self.assertEqual(['create', 'complete', 'delete'], events)
            self.assertEqual([], db.block_device_mapping_get_all_by_instance(
                self.context, uuids.instance))
            self.assertEqual([], repository.list_open(self.context,
                instance_uuid=uuids.instance, project_id='project'))

    def test_offloaded_attach_preserves_null_host_name_without_compute(self):
        self._offloaded_case()

    def test_offloaded_complete_reply_loss_retains_bdm_and_admission(self):
        self.assertRaises(TimeoutError, self._offloaded_case,
                          fail_complete=True)
        self.assertEqual(['create', 'complete'], self.offloaded_events)
        self.assertEqual(1, len(db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)))
        rows = repository.list_open(self.context, instance_uuid=uuids.instance,
                                    project_id='project')
        self.assertEqual(1, len(rows))
        self.assertEqual('needs_reconciliation', rows[0]['status'])

    def test_offloaded_modern_detach_removes_only_after_known_delete(self):
        self._offloaded_case(detach=True)

    def test_independent_offloaded_tagged_detaches_merge_metadata(self):
        from nova.compute import api as compute_api
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'shelved_offloaded', 'host': None})
        first = self._attached_bdm()
        first.tag = 'data'
        first.save()
        second = objects.BlockDeviceMapping(self.context, **{
            k: getattr(first, k) for k in ('instance_uuid', 'source_type',
                'destination_type', 'disk_bus', 'device_type', 'tag',
                'boot_index', 'guest_format', 'delete_on_termination',
                'volume_size', 'connection_info')}, uuid=uuids.bdm2,
            volume_id=uuids.volume2, attachment_id=uuids.attachment2,
            device_name='/dev/vdc')
        second.create()
        instance = self.instance_object()
        instance.device_metadata = objects.InstanceDeviceMetadata(devices=[
            objects.DiskMetadata(serial=volume, tags=['data'])
            for volume in (uuids.volume, uuids.volume2)])
        instance.save()
        api = object.__new__(compute_api.API)
        api._record_action_start = lambda *args: None
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda context, host, version: version)
        events = []

        def delete(context, attachment):
            events.append(attachment)
            self.assertRaises(exception.LunHotplugConflict, self.lun)
            if attachment == uuids.attachment:
                api._detach_volume_shelved_offloaded(self.context, instance,
                                                     dict(id=uuids.volume2))
                self.assertRaises(exception.LunHotplugConflict, self.lun)
                self.assertEqual(1, len(repository.list_open(self.context,
                    instance_uuid=uuids.instance, project_id='project')))
        api.volume_api = SimpleNamespace(attachment_delete_once=delete)
        api._detach_volume_shelved_offloaded(self.context, instance,
                                             dict(id=uuids.volume))
        self.assertEqual([uuids.attachment, uuids.attachment2], events)
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))
        saved = objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['device_metadata'])
        self.assertEqual([], saved.device_metadata.devices)
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))

    def _offloaded_legacy_detach(self, fail=None, managed=False):
        from nova.compute import api as compute_api
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'shelved_offloaded', 'host': None})
        bdm = self._attached_bdm()
        ci = jsonutils.loads(bdm.connection_info)
        ci['connector'] = dict(host='compute1', initiator='iqn.host')
        bdm.connection_info = jsonutils.dumps(ci)
        bdm.attachment_id = None
        bdm.delete_on_termination = True
        bdm.save()
        if managed:
            from nova.db.main import models
            from nova.tests.unit.virt.libvirt import (
                test_device_mutation as disks)
            from nova.tests.unit.virt.libvirt import (
                test_lun_topology as fixture)
            from nova.virt.libvirt import device_mutation as descriptors
            xml = fixture.XML.replace(fixture.UUID, uuids.instance).replace(
                '</devices>', disks.DISK + '</devices>')
            snapshot = descriptors.snapshot(xml)
            with db.get_context_manager(self.context).writer.using(
                self.context):
                self.context.session.add(models.InstanceLunTopology(
                    instance_uuid=uuids.instance, schema_version=1, revision=7,
                    controllers='[]', allocations='{}',
                    machine=jsonutils.dumps(dict(snapshot['machine'],
                        pci_controllers=snapshot['pci_controllers'],
                        usb_controllers=snapshot['usb_controllers'])),
                    preserved_devices=jsonutils.dumps(list(snapshot[
                        'devices'].values()))))
        events = []
        self.offloaded_events = events

        def invoke(name, *args):
            events.append(name)
            self.assertEqual(1, len(repository.list_open(self.context,
                instance_uuid=uuids.instance, project_id='project')))
            if name == 'terminate':
                self.assertEqual(ci['connector'], args[-1])
            if name == 'detach':
                self.assertEqual(uuids.attachment, args[-1])
            if fail == name:
                raise TimeoutError(name + ' reply lost')
        api = object.__new__(compute_api.API)
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda *args: 1)
        api._record_action_start = lambda *args: None
        api.volume_api = SimpleNamespace(
            begin_detaching_once=lambda *a: invoke('begin', *a),
            terminate_connection_once=lambda *a: invoke('terminate', *a),
            detach_once=lambda *a: invoke('detach', *a),
            delete_once=lambda *a: invoke('delete-volume', *a))
        api._detach_volume_shelved_offloaded(self.context,
            self.instance_object(), dict(id=uuids.volume, attachments={
                uuids.instance: dict(attachment_id=uuids.attachment)}))
        self.assertEqual(
            ['begin', 'terminate', 'detach', 'delete-volume'], events)
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))
        if managed:
            topology = objects.InstanceLunTopology.get_by_instance_uuid(
                self.context, uuids.instance)
            self.assertEqual(8, topology.revision)
            self.assertNotIn('disk:vdb',
                [d['identity'] for d in topology.preserved_devices])

    def test_managed_offloaded_detach_removes_saved_target_without_domain(
        self):
        self._offloaded_legacy_detach(managed=True)

    def test_offloaded_finish_rolls_back_bdm_topology_and_closure(self):
        from nova.db.main import device_mutation as storage_db
        original = storage_db._cas

        def abort(context, row, changes):
            result = original(context, row, changes)
            if changes.get('status') == 'succeeded':
                raise RuntimeError('after offloaded local writes')
            return result
        with mock.patch.object(storage_db, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self._offloaded_legacy_detach,
                              managed=True)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance)
        self.assertEqual(7, topology.revision)
        self.assertIn('disk:vdb',
                      [d['identity'] for d in topology.preserved_devices])
        rows = repository.list_open(self.context, instance_uuid=uuids.instance,
                                     project_id='project')
        self.assertEqual(
            'CONFIRMED', rows[0]['phases']['offloaded_detach']['state'])
        self.assertNotIn('completion', rows[0]['phase_results'])

    def test_offloaded_legacy_exact_termination_detach_and_volume_delete(self):
        self._offloaded_legacy_detach()

    def test_offloaded_legacy_termination_loss_stops_later_mutations(self):
        self.assertRaises(TimeoutError, self._offloaded_legacy_detach,
                          fail='terminate')
        self.assertEqual(['begin', 'terminate'], self.offloaded_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def _attached_bdm(self):
        bdm = objects.BlockDeviceMapping(self.context, uuid=uuids.bdm,
            instance_uuid=uuids.instance, volume_id=uuids.volume,
            attachment_id=uuids.attachment, source_type='volume',
            destination_type='volume', device_name='/dev/vdb', disk_bus=None,
            device_type=None, tag=None, boot_index=None, guest_format=None,
            delete_on_termination=False, volume_size=4,
            connection_info=jsonutils.dumps(dict(driver_volume_type='iscsi',
                serial=uuids.volume, data=dict(device_path='/dev/selected',
                    target_portal='192.0.2.10:3260',
                    target_iqn='iqn.2026-01.test:volume', target_lun=1))))
        bdm.create()
        return bdm

    def test_actual_detach_begin_timeout_retains_original_bdm_and_admission(
        self):
        from nova.compute import api as compute_api
        self._attached_bdm()
        sends = []

        def begin(*args):
            sends.append('begin')
            raise messaging.MessagingTimeout('begin-detaching reply lost')
        api = object.__new__(compute_api.API)
        api.volume_api = SimpleNamespace(begin_detaching=begin,
                                         begin_detaching_once=begin)
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda *args: 1,
            require_volume_secret_contract=lambda context, host, version: version,
            cast=lambda *args: sends.append('cast'))
        api.servicegroup_api = SimpleNamespace(
            service_is_up=lambda service: True)
        instance = self.instance_object()
        instance.services = objects.ServiceList(objects=[
            objects.Service(binary='nova-compute')])
        self.assertRaises(messaging.MessagingTimeout, api._detach_volume,
            self.context, instance, dict(id=uuids.volume, attachments={
                uuids.instance: dict(attachment_id=uuids.attachment)}))
        self.assertEqual(['begin'], sends)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        rows = repository.list_open(self.context, instance_uuid=uuids.instance,
                                    project_id='project')
        self.assertEqual(1, len(rows))
        self.assertEqual(
            'UNKNOWN', rows[0]['phases']['begin_detaching']['state'])
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def _detach_case(self, real=False, failure=None, installed=False,
                     encrypted=False, protocol='iscsi', state='stopped',
                     running=False, opaque=False, legacy=False, managed=False,
                     deny_overlap=False, custom_link=False, nic_change=False,
                     tagged=False, public_wire=False, frontend=False,
                     frontend_current_scsi=False, frontend_current_bus=None):
        from nova.compute import api as compute_api
        from nova.compute import storage_mutation
        from nova.compute import utils as compute_utils
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.tests.unit.virt.libvirt import test_device_mutation as disks
        from nova.virt.libvirt import storage_adapters
        self.flags(host='compute1')
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        db.instance_update(self.context, uuids.instance, {'vm_state': state})
        from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
        cell = bind_test_cell(self, uuids.instance)
        attached = self._attached_bdm()
        current_bus = frontend_current_bus or ('scsi' if frontend_current_scsi else None)
        current_target = 'hdb' if current_bus == 'ide' else 'sdb'
        if current_bus:
            attached.device_name = '/dev/' + current_target
            attached.disk_bus = current_bus
            attached.save()
        if tagged:
            attached.tag = 'data'
            attached.save()
            if not current_bus:
                tagged_instance = self.instance_object()
                tagged_instance.device_metadata = objects.InstanceDeviceMetadata(
                    devices=[objects.DiskMetadata(serial=uuids.earliest_volume if frontend else uuids.volume,
                        tags=['data'], bus=objects.PCIDeviceBus(
                            address='0000:00:07.0'))])
                tagged_instance.save()
        if legacy:
            attached.attachment_id = None
            attached.save()
        if protocol == 'fibre_channel':
            ci = jsonutils.loads(attached.connection_info)
            ci['driver_volume_type'] = protocol
            ci['data']['target_wwn'] = '5006016843e00abc'
            attached.connection_info = jsonutils.dumps(ci)
            attached.save()
        if encrypted:
            ci = jsonutils.loads(attached.connection_info)
            ci['data']['encrypted'] = True
            ci['encrypted'] = True
            attached.connection_info = jsonutils.dumps(ci)
            attached.save()
        selected_path = '/dev/selected'
        if custom_link:
            from os_brick import utils as brick_utils
            selected_path = brick_utils._symlink_name_from_device_path(
                selected_path)
            ci = jsonutils.loads(attached.connection_info)
            ci['data']['device_path'] = selected_path
            attached.connection_info = jsonutils.dumps(ci)
            attached.save()
        if frontend:
            attached = self._saved_detach_frontend(attached, cell, absent=frontend == 'absent')
        empty = fixture.XML.replace(fixture.UUID, uuids.instance)
        if opaque:
            empty = ('<domain type="kvm"><uuid>%s</uuid><os>'
                     '<type arch="aarch64" machine="virt">hvm</type></os>'
                     '<devices><hostdev mode="subsystem" type="mdev">'
                     '<source><address uuid="%s"/></source></hostdev>'
                     '</devices></domain>') % (uuids.instance, uuids.other)
        disk = disks.DISK.replace('type="file"', 'type="block"').replace(
            'file="/fake/volume"', 'dev="%s"' % selected_path)
        if frontend:
            disk = disk.replace('domain="0" bus="0" slot="7" function="0"', 'domain="0x0000" bus="0x00" slot="0x07" function="0x0"')
            if frontend != 'absent':
                disk = disk.replace('<target', '<serial>%s</serial><target' % uuids.old_volume)
        if running:
            disk = disk.replace('</disk>', '<alias name="ua-data"/></disk>')
        if current_bus:
            from lxml import etree
            if current_bus == 'ide':
                controller = '<controller type="ide" index="0"><address type="pci" domain="0x0000" bus="0x00" slot="0x01" function="0x1"/></controller>'
            elif current_bus == 'usb':
                controller = '<controller type="usb" index="0" model="piix3-uhci"><address type="pci" domain="0x0000" bus="0x00" slot="0x06" function="0x0"/></controller>'
            else:
                controller = ''
            empty = empty.replace('</devices>', controller + '</devices>')
            selected_disk = etree.fromstring(disk.encode())
            selected_disk.find('target').set('dev', current_target)
            selected_disk.find('target').set('bus', current_bus)
            selected_disk.remove(selected_disk.find('address'))
            if current_bus == 'usb':
                etree.SubElement(selected_disk, 'address', type='usb', bus='0', port='1')
                # Keep one pre-existing alias even in the explicit running
                # refusal control; duplicate aliases must not mask its gate.
                for extra_alias in selected_disk.findall('alias')[1:]:
                    selected_disk.remove(extra_alias)
            else:
                etree.SubElement(selected_disk, 'address', type='drive', controller='0', bus='0', target='0', unit='1')
            if selected_disk.find('alias') is None:
                etree.SubElement(selected_disk, 'alias', name='ua-data')
            disk = etree.tostring(selected_disk, encoding='unicode')
        xml = [empty.replace('</devices>', disk + '</devices>')]
        live_xml = [xml[0]]
        if managed:
            from nova.db.main import models
            from nova.virt.libvirt import device_mutation as descriptors
            snapshot = descriptors.snapshot(xml[0])
            with db.get_context_manager(self.context).writer.using(
                self.context):
                self.context.session.add(models.InstanceLunTopology(
                    instance_uuid=uuids.instance, schema_version=1, revision=7,
                    controllers='[]', allocations='{}',
                    machine=jsonutils.dumps(dict(snapshot['machine'],
                        pci_controllers=snapshot['pci_controllers'],
                        usb_controllers=snapshot['usb_controllers'])),
                    preserved_devices=jsonutils.dumps(list(snapshot[
                        'devices'].values()))))
        events, queue = [], []
        self.detach_events, self.detach_queue = events, queue
        compute = self.manager()
        compute._notify_volume_usage_detach = lambda *args: None
        compute._notify_about_instance_usage = lambda *args, **kwargs: None
        guest = SimpleNamespace(
            get_power_state=lambda host: 1 if running else 4,
            get_xml_desc=lambda **kwargs: xml[0])
        driver = SimpleNamespace(_host=SimpleNamespace(
            get_guest=lambda instance: guest),
                instance_exists=lambda inst: True)
        if real:
            from nova.tests import fixtures as nova_fixtures
            from nova.virt.libvirt import driver as libvirt_driver
            from nova.virt.libvirt import guest as libvirt_guest
            from nova.virt.libvirt import event as libvirt_event
            self.useFixture(nova_fixtures.LibvirtFixture())

            def xml_desc(*args, **kwargs):
                if failure == 'xml' and 'detach' in events:
                    raise OSError('domain XML observation failed')
                flags = kwargs.get('flags', args[0] if args else 0)
                if (running and not flags &
                        libvirt_driver.libvirt.VIR_DOMAIN_XML_INACTIVE):
                    return live_xml[0]
                return xml[0]

            def detach_device(*args, **kwargs):
                if current_bus == 'usb':
                    from lxml import etree
                    sent = etree.fromstring(args[0].encode())
                    expected = etree.fromstring(disk.encode())
                    self.assertEqual(etree.tostring(expected, method='c14n'),
                                     etree.tostring(sent, method='c14n'))
                    self.assertEqual({'type': 'usb', 'bus': '0', 'port': '1'},
                                     dict(sent.find('address').attrib))
                    self.assertEqual('ua-ordinary', sent.find('alias').get('name'))
                flags = kwargs['flags']
                persistent = bool(
                    flags & libvirt_driver.libvirt.VIR_DOMAIN_AFFECT_CONFIG)
                events.append((
                    'detach-config' if persistent else 'detach-live')
                              if running else 'detach')
                independent = (empty.replace('52:54:00:00:00:01',
                                              '52:54:00:00:00:02')
                               if nic_change else empty)
                if persistent:
                    xml[0] = independent
                else:
                    live_xml[0] = independent
                if failure == 'native':
                    raise TimeoutError('detach completed but reply lost')
                if running and not persistent and failure != 'event-timeout':
                    cls = (libvirt_event.DeviceRemovalFailedEvent
                           if failure == 'event-failed' else
                           libvirt_event.DeviceRemovedEvent)
                    self.assertTrue(
                        driver._device_event_handler.notify_waiters(
                        cls(uuids.instance, 'ua-data')))
            guest = libvirt_guest.Guest(SimpleNamespace(
                info=lambda: (1 if running else 5, 512, 512, 1, 0),
                    ID=lambda: 1,
                XMLDesc=xml_desc, isPersistent=lambda: True,
                detachDeviceFlags=detach_device))
            driver = object.__new__(libvirt_driver.LibvirtDriver)
            def missing_secret(kind, volume):
                self.assertEqual(libvirt_driver.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME, kind)
                self.assertEqual(uuids.volume, volume)
                from nova.tests.fixtures import libvirt as fake_libvirt
                raise fake_libvirt.make_libvirtError(libvirt_driver.libvirt.libvirtError,
                    'No selected secret', error_code=libvirt_driver.libvirt.VIR_ERR_NO_SECRET)
            driver._host = SimpleNamespace(get_guest=lambda instance: guest,
                find_secret=lambda *args: None,
                get_connection=lambda: SimpleNamespace(secretLookupByUsage=missing_secret))
            driver.volume_drivers = {}
            if running:
                self.flags(device_detach_timeout=1, device_detach_attempts=3,
                           group='libvirt')
                driver._device_event_handler = (
                    libvirt_driver.AsyncDeviceEventsHandler())
        compute.driver = driver
        if current_bus:
            from lxml import etree
            from nova.virt.libvirt import config
            device = config.LibvirtConfigGuestDisk()
            device.parse_dom(etree.fromstring(disk.encode()))
            generated = driver._build_disk_metadata(device, {current_target: attached})
            self.assertEqual(None if frontend == 'absent' else uuids.old_volume, device.serial)
            self.assertEqual(uuids.volume, generated.serial)
            bus_class = {'scsi': objects.SCSIDeviceBus, 'ide': objects.IDEDeviceBus, 'usb': objects.USBDeviceBus}[current_bus]
            self.assertIsInstance(generated.bus, bus_class)
            self.assertFalse(generated.bus.obj_attr_is_set('address'))
            devices = [generated]
            if frontend_current_scsi == 'historical':
                generated.serial = uuids.earliest_volume
            elif frontend_current_scsi == 'duplicate':
                devices.append(objects.DiskMetadata(serial=uuids.volume, tags=['other'], bus=bus_class()))
            current_instance = self.instance_object()
            current_instance.device_metadata = objects.InstanceDeviceMetadata(devices=devices)
            current_instance.save()
            stored_metadata = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata
            self.assertEqual(generated.serial, stored_metadata.devices[0].serial)
            self.assertEqual(len(devices), len(stored_metadata.devices))

        class Cinder:
            def get_volume_encryption_metadata(peer, *args):
                return dict(provider='luks2', control_location='front-end',
                            encryption_key_id=uuids.key)

            def begin_detaching_once(peer, *args):
                events.append('begin')
                self.assertRaises(exception.LunHotplugConflict, self.lun)
                if deny_overlap:
                    record = repository.list_open(self.context,
                        instance_uuid=uuids.instance, project_id='project')[0]
                    self.assertRaises(exception.DeviceMutationConflict,
                        repository.begin, self.context, uuids.overlapping,
                        instance_uuid=uuids.instance, project_id='project',
                        kind=record['kind'], request=record['request'],
                        admitted_host='compute1', initial_owner=dict(
                            role='api', id=uuids.other_owner, generation=0,
                            host='api1'))

            def get(peer, context, volume_id, **kwargs):
                return dict(id=volume_id, size=4, multiattach=False)

            def terminate_connection_once(peer, context, volume_id, connector):
                self.assertEqual(dict(host='compute1'), connector)
                rows = repository.list_open(context,
                    instance_uuid=uuids.instance,
                                             project_id='project')
                self.assertEqual(
                    'legacy', rows[0]['request'].get('attachment_mode'))
                events.append('terminate')
                if failure == 'terminate':
                    raise TimeoutError('legacy terminate result lost')

            def detach_once(peer, context, volume_id,
                            instance_uuid, attachment):
                self.assertEqual(uuids.attachment, attachment)
                events.append('detach-remote')

            def attachment_delete_once(peer, context, attachment):
                self.assertEqual(uuids.attachment, attachment)
                current = (
                    objects.BlockDeviceMapping.get_by_volume_and_instance(
                        context, uuids.volume, uuids.instance))
                self.assertEqual(uuids.bdm, current.uuid)
                events.append('delete')
        compute.volume_api = Cinder()
        if real:
            driver._volume_api = compute.volume_api
        api = object.__new__(compute_api.API)
        api.volume_api = compute.volume_api
        api._record_action_start = lambda *args: None
        api.servicegroup_api = SimpleNamespace(
            service_is_up=lambda service: True)
        from nova.compute import device_mutation_wire, rpcapi
        from nova.tests.unit.compute.test_device_mutation_wire import SerializedComputeWire
        from nova.virt.libvirt import driver as lv_driver
        self.flags(device_mutation_enabled=True, group='compute')
        readiness_compute = object.__new__(manager.ComputeManager)
        readiness_compute.host = 'compute1'
        readiness_compute.driver = object.__new__(lv_driver.LibvirtDriver)
        secret_wire = SerializedComputeWire(readiness_compute)
        self.patch(rpcapi.ComputeAPI, 'router', property(lambda rpc: secret_wire))
        readiness = device_mutation_wire.Transport(object.__new__(rpcapi.ComputeAPI))
        api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda *args: 1,
            require_volume_secret_contract=readiness.require_volume_secret_contract,
            cast=lambda context, instance, *args: queue.append(args))
        if public_wire:
            from nova.tests.unit.compute.test_device_mutation_wire import (
                install_wire)
            wire = install_wire(self, api, compute,
                                '_storage_mutation_transport', queue=queue)

        def receive(*args):
            if public_wire:
                return wire.deliver(wire.queue[0])
            return storage_mutation.receive(*args)
        instance = self.instance_object()
        self.detach_compute, self.detach_instance = compute, instance
        instance.services = objects.ServiceList(objects=[
            objects.Service(binary='nova-compute')])
        api._detach_volume(self.context, instance, dict(id=uuids.volume,
            attachments={uuids.instance: dict(
                attachment_id=uuids.attachment)}))
        self.assertEqual(['begin'], events)

        def native_factory(underlying, scope):
            def detach(*args, **kwargs):
                events.append('detach')
                xml[0] = empty
                scope.record_removal(dict(config=empty, **(
                    {'live': empty} if running else {})))
            return SimpleNamespace(instance_exists=lambda inst: True,
                get_volume_connector=lambda inst: dict(host='compute1'),
                detach_volume=detach)
        with contextlib.ExitStack() as stack:
            if current_bus == 'usb' and failure and failure.startswith('usb-'):
                from nova.virt.libvirt import ordinary_usb_detach
                from lxml import etree
                original_configuration = ordinary_usb_detach.configuration
                self.usb_configuration_entries = []
                self.usb_configuration_scopes = []

                def changed_configuration(scope, current_guest, disk_dev, **kwargs):
                    self.usb_configuration_entries.append(True)
                    self.usb_configuration_scopes.append(scope.baseline['scopes'])
                    if len(self.usb_configuration_entries) == 1:
                        root = etree.fromstring(xml[0].encode())
                        selected = root.find('./devices/disk/target[@dev="sdb"]..')
                        if failure == 'usb-source':
                            selected.find('source').set('dev', '/dev/foreign')
                        elif failure == 'usb-target':
                            selected.find('target').set('dev', 'sdc')
                        elif failure == 'usb-address':
                            selected.find('address').set('port', '2')
                        elif failure == 'usb-index':
                            selected.find('source').set('index', '7')
                        elif failure == 'usb-peer':
                            root.find('./devices/controller[@type="usb"]').set('model', 'qemu-xhci')
                        elif failure == 'usb-duplicate':
                            root.find('devices').append(copy.deepcopy(selected))
                        xml[0] = etree.tostring(root, encoding='unicode')
                    return original_configuration(scope, current_guest, disk_dev, **kwargs)
                stack.enter_context(mock.patch.object(ordinary_usb_detach,
                    'configuration', side_effect=changed_configuration))
            if installed:
                self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                           group='os_brick')
                from os_brick.initiator.connectors import iscsi
                from os_brick.initiator import linuxscsi
                from os_brick.initiator import linuxfc
                from nova.privsep import libvirt as privileged
                removed = []

                def execute(*args, **kwargs):
                    if args[:2] == ('cryptsetup', 'luksClose'):
                        events.append('close')
                        if failure == 'close':
                            from oslo_concurrency import processutils
                            if 4 not in kwargs['check_exit_code']:
                                raise processutils.ProcessExecutionError(
                                    exit_code=4)
                    if args[0] == 'tee':
                        events.append('disconnect')
                        removed.append('sdb')
                        if failure == 'disconnect':
                            raise TimeoutError('device deletion reply lost')
                    return '', ''
                stack.enter_context(mock.patch.object(
                    storage_adapters.rootwrap, 'execute', side_effect=execute))
                if custom_link:
                    def unlink(path, **kwargs):
                        self.assertEqual(selected_path, path)
                        self.assertFalse(kwargs.get('no_errors'))
                        events.append('unlink')
                        if failure == 'unlink':
                            raise TimeoutError('link deletion reply lost')
                    stack.enter_context(mock.patch.object(
                        storage_adapters.rootwrap, 'unlink_root',
                        side_effect=unlink))
                stack.enter_context(mock.patch.object(iscsi.ISCSIConnector,
                    '_get_iscsi_nodes', return_value=[(
                        '192.0.2.10:3260', 'iqn.2026-01.test:volume')]))
                stack.enter_context(mock.patch.object(iscsi.ISCSIConnector,
                    '_get_iscsi_sessions_full', return_value=[(
                        'tcp:', '1', '192.0.2.10:3260', '',
                        'iqn.2026-01.test:volume')]))

                def paths(pattern):
                    if '/session1/' in pattern:
                        return ([] if failure == 'empty' else [
                            '/sys/class/scsi_host/host1/device/session1/'
                            'target1:0:0/1:0:0:1/block/sdb'])
                    return []
                stack.enter_context(mock.patch.object(iscsi.glob, 'glob',
                                                       side_effect=paths))
                fc_path = ('/dev/disk/by-path/pci-0000:00:01.0-fc-'
                           '0x5006016843e00abc-lun-1')
                if protocol == 'fibre_channel':
                    stack.enter_context(mock.patch.object(
                        linuxfc.LinuxFibreChannel,
                        'get_fc_hbas_info', return_value=[dict(
                            port_name='5006016843e00def', node_name='node',
                            host_device='host1', device_path=(
                                '/sys/devices/pci0000:00/0000:00:01.0/host1/'
                                'fc_host/host1'))]))
                    original_realpath = linuxscsi.os.path.realpath
                    stack.enter_context(mock.patch.object(linuxscsi.os.path,
                        'realpath', side_effect=lambda path, **kwargs: (
                            '/dev/sdb' if path == fc_path else
                            original_realpath(path, **kwargs))))
                original_exists = linuxscsi.os.path.exists
                stack.enter_context(mock.patch.object(linuxscsi.os.path,
                    'exists', side_effect=lambda path: (
                        failure != 'empty' if path == fc_path else
                        not removed if path in ('/dev/sdb',
                            '/sys/block/sdb/device/delete') else
                        original_exists(path))))
                stack.enter_context(mock.patch.object(linuxscsi.LinuxSCSI,
                    'find_sysfs_multipath_dm', return_value=None))
                stack.enter_context(mock.patch.object(linuxscsi.LinuxSCSI,
                    'requires_flush', return_value=True))

                def binding(path, names):
                    self.assertEqual('/dev/selected', path)
                    self.assertEqual(['sdb'], sorted(names))
                    self.assertEqual([], removed)
                    return dict(version=1, names=['sdb'])

                def absent(proof):
                    self.assertEqual(['sdb'], removed)
                    self.assertEqual(['sdb'], proof['names'])
                    return True
                if encrypted:
                    stack.enter_context(mock.patch(
                        'nova.virt.libvirt.driver.key_manager.API',
                        return_value=object()))
                    stack.enter_context(mock.patch.object(privileged,
                        'inspect_encryption_mapping', return_value=dict(
                            version=1, kind='crypt', device_id=dict(
                                rdev=2049, dev=5, ino=17))))
                    stack.enter_context(mock.patch.object(privileged,
                        'encryption_mapping_absent', create=True,
                        return_value=True))
                stack.enter_context(mock.patch.object(privileged,
                    'inspect_connection_devices', side_effect=binding))
                stack.enter_context(mock.patch.object(privileged,
                    'connection_devices_absent', side_effect=absent))
            elif real:
                stack.enter_context(mock.patch.object(storage_adapters,
                    'iscsi_connector', return_value=SimpleNamespace(
                        disconnect_volume=lambda *args,
                            **kwargs: events.append(
                            'disconnect'))))
            else:
                stack.enter_context(mock.patch.object(storage_adapters,
                    'driver_for_detach', side_effect=native_factory))
            stack.enter_context(mock.patch.object(compute_utils,
                'notify_about_volume_attach_detach'))
            result = receive(compute, self.context, instance,
                                               *queue[0])
            duplicate = receive(compute, self.context,
                                                  instance, *queue[0])
        self.detach_result = result
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(result, duplicate)
        self.assertEqual(['begin'] + (['detach-config', 'detach-live']
                         if running and real else ['detach']) +
                         (['close'] if encrypted else []) +
                         (['disconnect'] if real else []) +
                         (['unlink'] if custom_link else []) +
                         (['terminate', 'detach-remote']
                          if legacy else ['delete']),
                         events)
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))
        if managed:
            from nova.tests.unit.compute.test_lun_startup import (
                assert_completed_descriptor_startup)
            assert_completed_descriptor_startup(
                self, self.context, instance, xml[0])

    def test_public_wire_actual_installed_volume_detach(self):
        self._detach_case(real=True, installed=True, public_wire=True)

    def test_encrypted_link_unlink_loss_stops_cinder_and_retains_bdm(self):
        self.assertRaises(TimeoutError, self._detach_case, real=True,
            installed=True, encrypted=True, custom_link=True, failure='unlink')
        self.assertEqual(['begin', 'detach', 'close', 'disconnect', 'unlink'],
                         self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_encrypted_link_disconnect_success_preserves_binding(self):
        self._detach_case(real=True, installed=True, encrypted=True,
                          custom_link=True)

    def test_installed_fc_disconnect_preserves_complete_native_success(self):
        self._detach_case(real=True, installed=True, protocol='fibre_channel')

    def test_installed_fc_disconnect_loss_retains_bdm(self):
        self.assertRaises(TimeoutError, self._detach_case, real=True,
                          installed=True, protocol='fibre_channel',
                          failure='disconnect')
        self.assertEqual(['begin', 'detach', 'disconnect'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_installed_fc_empty_paths_do_not_prove_detach(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, protocol='fibre_channel',
                failure='empty')
        self.assertEqual(['begin', 'detach'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_installed_luks2_close_preserves_successful_detach(self):
        self._detach_case(real=True, installed=True, encrypted=True)

    def test_installed_luks2_wrong_device_close_never_settles(self):
        from oslo_concurrency import processutils
        self.assertRaises(processutils.ProcessExecutionError,
            self._detach_case, real=True, installed=True, encrypted=True,
            failure='close')
        self.assertEqual(['begin', 'detach', 'close'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_installed_disconnect_finishes_only_after_exact_device_removal(
        self):
        self._detach_case(real=True, installed=True)

    def test_installed_disconnect_loss_has_no_cinder_or_cleanup(self):
        self.assertRaises(TimeoutError, self._detach_case,
                          real=True, installed=True, failure='disconnect')
        self.assertEqual(['begin', 'detach', 'disconnect'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_installed_empty_discovery_cannot_settle_detach(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
                          real=True, installed=True, failure='empty')
        self.assertEqual(['begin', 'detach'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_same_bdm_second_unmanaged_detach_refuses_before_cinder(self):
        self._detach_case(deny_overlap=True)

    def test_bdm_drift_after_dispatch_refuses_before_native_helper(self):
        from nova.db.main import models

        def drift(context_data, method, request, response):
            value = jsonutils.loads(request)
            if (value.get('objmethod') == 'dispatch' and
                    value['kwargs'].get('phase') == 'compute_volume_detach'):
                self.wire.after = None
                with db.get_context_manager(self.context).writer.using(
                    self.context):
                    self.context.session.query(
                        models.BlockDeviceMapping).filter_by(
                        uuid=uuids.bdm).update({'device_name': '/dev/vdc'})
        self.wire.after = drift
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case)
        self.assertEqual(['begin'], self.detach_events)
        self.assertEqual('/dev/vdc', self.bdm().device_name)

    def test_managed_detach_commits_exact_topology_removal(self):
        from nova.db.main import lun_hotplug
        self._detach_case(managed=True)
        topology = lun_hotplug.get_topology(self.context, uuids.instance)
        self.assertEqual(8, topology['revision'])
        self.assertNotIn('disk:vdb', [d['identity']
                         for d in topology['preserved_devices']])

    def test_detach_local_receipt_and_bdm_delete_roll_back_together(self):
        from nova.db.main import device_mutation as storage_db
        original = storage_db._cas

        def abort(context, row, changes):
            result = original(context, row, changes)
            receipts = changes.get('phases', {}).get(
                'compute_volume_detach', {}).get('local_receipts', {})
            if 'storage_detached' in receipts:
                raise RuntimeError('after local delete and receipt')
            return result
        with mock.patch.object(storage_db, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self._detach_case, managed=True)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        rows = repository.list_open(self.context, instance_uuid=uuids.instance,
                                    project_id='project')
        self.assertEqual('needs_reconciliation', rows[0]['status'])
        self.assertFalse(rows[0]['phases']
                         ['compute_volume_detach'].get('local_receipts'))

    def test_detach_finish_topology_and_closure_roll_back_together(self):
        from nova.db.main import device_mutation as storage_db
        from nova.db.main import lun_hotplug
        original = storage_db._cas

        def abort(context, row, changes):
            result = original(context, row, changes)
            if changes.get('status') == 'succeeded':
                raise RuntimeError('after topology and closure writes')
            return result
        with mock.patch.object(storage_db, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self._detach_case, managed=True)
        topology = lun_hotplug.get_topology(self.context, uuids.instance)
        self.assertEqual(7, topology['revision'])
        self.assertIn('disk:vdb', [d['identity']
                      for d in topology['preserved_devices']])
        rows = repository.list_open(self.context, instance_uuid=uuids.instance,
                                    project_id='project')
        self.assertEqual('open', rows[0]['status'])
        self.assertNotIn('completion', rows[0]['phase_results'])
        self.assertEqual(
            'CONFIRMED', rows[0]['phases']['compute_volume_detach']['state'])

    def test_live_detach_waits_for_matching_event_and_both_scope_removals(
        self):
        self._detach_case(real=True, running=True, state='active')

    def test_live_detach_event_timeout_does_not_retry_or_disconnect(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, running=True, state='active', failure='event-timeout')
        self.assertEqual(
            ['begin', 'detach-config', 'detach-live'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_live_detach_failed_event_does_not_retry_or_disconnect(self):
        self.assertRaises(exception.DeviceDetachFailed, self._detach_case,
            real=True, running=True, state='active', failure='event-failed')
        self.assertEqual(
            ['begin', 'detach-config', 'detach-live'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_hosted_legacy_detach_has_named_binding_and_exact_remote_identity(
        self):
        self._detach_case(legacy=True)

    def test_hosted_legacy_terminate_loss_prevents_detach_and_bdm_delete(self):
        self.assertRaises(TimeoutError, self._detach_case, legacy=True,
                          failure='terminate')
        self.assertEqual(['begin', 'detach', 'terminate'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_paused_detach_keeps_live_and_config_scopes(self):
        self._detach_case(state='paused', running=True)

    def test_resized_detach_keeps_observed_live_scope(self):
        self._detach_case(state='resized', running=True)

    def test_soft_deleted_detach_keeps_config_only_scope(self):
        self._detach_case(state='soft-delete')

    def test_shelved_detach_keeps_config_only_scope(self):
        self._detach_case(state='shelved')

    def _change_metadata_peer(self, same_target=False):
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['device_metadata'])
        devices = (instance.device_metadata.devices
                   if instance.device_metadata else [])
        if same_target:
            devices[0].tags = ['drifted']
        else:
            devices.append(objects.NetworkInterfaceMetadata(
                mac='52:54:00:00:00:02', tags=['independent-port']))
        instance.device_metadata = objects.InstanceDeviceMetadata(
            devices=devices)
        instance.save()

    def _metadata_nic_peer(self, writer, same_target=False):
        def append(method, request):
            if jsonutils.loads(request).get('objmethod') == writer:
                self.wire.before = None
                self._change_metadata_peer(same_target=same_target)
            return request
        self.wire.before = append

    def _metadata_replay_peer(self, writer):
        def replay(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == writer:
                self.wire.after = None
                self._change_metadata_peer()
                duplicate = self.wire.deliver(context_data, method, request)
                self.assertEqual(jsonutils.loads(response),
                                 jsonutils.loads(duplicate))
        self.wire.after = replay

    def _assert_nic_metadata(self):
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['device_metadata'])
        nics = [d for d in instance.device_metadata.devices
                if isinstance(d, objects.NetworkInterfaceMetadata)]
        self.assertEqual(1, len(nics))
        self.assertEqual('52:54:00:00:00:02', nics[0].mac)

    def test_tagged_detach_preserves_concurrent_nic_xml_and_metadata(self):
        self._metadata_nic_peer('write_volume_detach_state')
        self._detach_case(real=True, nic_change=True, tagged=True)
        self._assert_nic_metadata()

    def test_tagged_detach_rejects_same_disk_metadata_drift(self):
        self._metadata_nic_peer('write_volume_detach_state', same_target=True)
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, nic_change=True, tagged=True)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_tagged_detach_replay_preserves_later_nic_metadata(self):
        self._metadata_replay_peer('write_volume_detach_state')
        self._detach_case(real=True, nic_change=True, tagged=True)
        self._assert_nic_metadata()

    def test_tagged_attach_replay_preserves_later_nic_metadata(self):
        self._metadata_replay_peer('write_volume_device_metadata')
        self._delayed_attach(nic_change=True, tagged=True)
        self._assert_nic_metadata()

    def test_tagged_attach_finish_rejects_same_disk_metadata_drift(self):
        self._metadata_nic_peer('finish', same_target=True)
        self.assertRaises(exception.DeviceMutationConflict,
            self._delayed_attach, nic_change=True, tagged=True)

    def test_managed_detach_keeps_full_metadata_preimage(self):
        self._metadata_nic_peer('write_volume_detach_state')
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, managed=True, tagged=True)

    def test_historical_attach_keeps_full_metadata_preimage(self):
        self._metadata_nic_peer('write_volume_device_metadata')
        self.assertRaises(exception.DeviceMutationConflict,
                          self._attach_with_metadata)

    def test_unmanaged_real_detach_allows_independent_nic_native_peer(self):
        self._detach_case(real=True, nic_change=True)

    def test_unmanaged_detach_preserves_unrelated_opaque_frontend(self):
        self._detach_case(opaque=True)

    def test_detach_confirmation_links_exact_local_receipt(self):
        self._detach_case()
        state = self.detach_result['phases']['compute_volume_detach']
        saved = self.detach_result['phase_results']['compute_volume_detach']
        self.assertEqual(state['local_receipts']['storage_detached']['hash'],
                         saved.get('local_receipt_hash'))

    def test_detach_local_writer_exact_wire_replay_is_one_commit(self):
        replayed = []

        def replay(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == (
                    'write_volume_detach_state'):
                self.wire.after = None
                duplicate = self.wire.deliver(context_data, method, request)
                self.assertEqual(jsonutils.loads(response),
                                 jsonutils.loads(duplicate))
                replayed.append(True)
        self.wire.after = replay
        self._detach_case()
        self.assertEqual([True], replayed)

    def test_actual_detach_receiver_removes_bdm_after_known_native_and_cinder(
        self):
        self._detach_case()

    def test_real_libvirt_detach_verifies_absence_before_disconnect(self):
        self._detach_case(real=True)

    def test_real_libvirt_detach_reply_loss_never_disconnects_matching_xml(
        self):
        self.assertRaises(TimeoutError, self._detach_case,
                          real=True, failure='native')
        self.assertEqual(['begin', 'detach'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        rows = repository.list_open(self.context, instance_uuid=uuids.instance,
                                    project_id='project')
        self.assertEqual('needs_reconciliation', rows[0]['status'])

    def test_real_guest_swallowed_xml_error_cannot_be_absence(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
                          real=True, failure='xml')
        self.assertEqual(['begin', 'detach'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_private_connector_contract_drift_refuses_before_reservation(self):
        from nova.compute import storage_mutation
        from os_brick.initiator.connectors import iscsi
        transport = SimpleNamespace(require_storage_contract=lambda *args: 1)
        with mock.patch.object(iscsi.ISCSIConnector, '_cleanup_connection',
                               new=lambda self, properties: None):
            self.assertRaises(exception.DeviceMutationUnsupported,
                storage_mutation.preflight, self.context, transport,
                    'compute1')
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))

    def test_storage_old_conductor_refuses_before_reservation(self):
        from nova.compute import storage_mutation
        from nova.objects import base
        from oslo_versionedobjects import exception as ovo_exception

        class OldMutation(base.NovaObject):
            VERSION = '1.1'
        registry = dict(base.NovaObjectRegistry.obj_classes())
        registry['InstanceDeviceMutation'] = [OldMutation]
        self.wire.server_registry = registry
        self.assertRaises(ovo_exception.IncompatibleObjectVersion,
            storage_mutation.preflight, self.context, object(), 'compute1')
        self.wire.server_registry = None
        self.assertEqual([], repository.list_open(self.context,
            instance_uuid=uuids.instance, project_id='project'))
        self.assertEqual([], db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance))

    def _attach_with_metadata(self, address="0000:00:07.0"):
        with mock.patch.dict(local.REQUEST, tag='data'):
            scope = self.scope()
        original_grant = scope.grant
        instance = self.instance_object()
        before = instance.device_metadata
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)
        api, driver, events = self.peers()

        def native(context, connection_info, instance, mountpoint, **kwargs):
            events.append('native')
            instance.device_metadata = objects.InstanceDeviceMetadata(devices=[
                objects.DiskMetadata(serial=uuids.volume, tags=['data'],
                    bus=objects.PCIDeviceBus(address=address))])
            scope.save_device_metadata(instance, before)
        driver.attach_volume = native
        scope.run_helper(lambda: device.attach(self.context, instance, api,
            driver, do_driver_attach=True, device_mutation_scope=scope))
        self.assertEqual(['update', 'native', 'complete'], events)
        self.assertEqual(original_grant, scope.grant)
        receipts = self.get()['phases']['compute_volume_attach'][
            'local_receipts']
        self.assertEqual({'device_metadata_updated', 'bdm_connected'},
                         set(receipts))
        self.assertEqual(original_grant['revision'] + 2,
                         self.get()['revision'])
        saved = objects.Instance.get_by_uuid(self.context, uuids.instance,
                                             expected_attrs=[
                                                 'device_metadata'])
        self.assertEqual(uuids.volume, saved.device_metadata.devices[0].serial)
        self.assertEqual(['data'], saved.device_metadata.devices[0].tags)
        return scope

    def test_attach_metadata_then_ci_have_one_immutable_grant(self):
        scope = self._attach_with_metadata()
        scope.confirm(self.scope_result(scope))

    def test_attach_metadata_wrong_native_address_cannot_confirm(self):
        scope = self._attach_with_metadata(address='0000:00:08.0')
        self.assertRaises(exception.DeviceMutationConflict, scope.confirm,
                          self.scope_result(scope))

    def test_attach_metadata_drift_after_receipt_cannot_confirm(self):
        from nova.db.main import models
        scope = self._attach_with_metadata()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceExtra).filter_by(
                instance_uuid=uuids.instance).update({'device_metadata': None})
        self.assertRaises(exception.DeviceMutationConflict, scope.confirm,
                          self.scope_result(scope))

    def test_installed_iscsi_timeout_blocks_retry_and_cleanup(self):
        from nova.virt.libvirt import storage_adapters
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='os_brick')
        scope = self.scope()
        sends = []

        def execute(*args, **kwargs):
            if args[0] == 'multipathd':
                return 'running', ''
            sends.append(args)
            raise TimeoutError('login result lost')
        connector = storage_adapters.iscsi_connector(scope, 'sudo',
            execute=execute, use_multipath=False, device_scan_attempts=0)
        connector._connect_to_iscsi_portal = lambda props: connector._execute(
            'iscsiadm', '--login')
        props = dict(target_portal='192.0.2.10:3260',
                     target_iqn='iqn.2026-01.test:volume', target_lun=1)
        self.assertRaises(exception.DeviceMutationConflict,
            scope.run_helper, lambda: connector.connect_volume(props))
        self.assertEqual([('iscsiadm', '--login')], sends)
        self.assertTrue(scope.uncertain)
        self.assertEqual('DISPATCHED', self.get()['phases'][
            'compute_volume_attach']['state'])
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_installed_iscsi_success_and_symlink_failure_retain_scope(self):
        from nova.virt.libvirt import storage_adapters
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='os_brick')
        scope = self.scope()
        connector = storage_adapters.iscsi_connector(scope, 'sudo',
            execute=lambda *a, **k: ('', ''), use_multipath=False,
            device_scan_attempts=0)
        connector._connect_to_iscsi_portal = lambda props: ('1', True)
        scsi = connector._linuxscsi._helper
        scsi.get_hctl = lambda *args: ('1', '0', '0', '1')
        scsi.scan_iscsi = lambda *args: None
        scsi.device_name_by_hctl = lambda *args: 'sdb'
        scsi.get_sysfs_wwn = lambda *args: '3600000000000000001'
        props = dict(target_portal='192.0.2.10:3260',
                     target_iqn='iqn.2026-01.test:volume', target_lun=1,
                     encrypted=True)
        calls = []

        def link(*args, **kwargs):
            calls.append(args)
            raise TimeoutError('symlink result lost')
        with mock.patch('os_brick.utils.priv_rootwrap.link_root',
                        side_effect=link):
            self.assertRaises(exception.DeviceMutationConflict,
                scope.run_helper, lambda: connector.connect_volume(props))
        self.assertEqual(1, len(calls))
        self.assertTrue(scope.uncertain)
        self.assertRaises(exception.DeviceMutationConflict,
                          scope.confirm, self.scope_result(scope))

    def test_late_iscsi_worker_records_settlement_after_another_worker_poison(
        self):
        from nova.virt.libvirt import storage_adapters
        scope = self.scope()
        connector = storage_adapters.iscsi_connector(scope, 'sudo',
            execute=lambda *args, **kwargs: self.fail('late native send'),
            use_multipath=True, device_scan_attempts=0)
        progress = dict(stopped_threads=0)

        def helper():
            scope.mark_incomplete()
            connector._connect_vol(0, {}, progress)
        scope.run_helper(helper)
        self.assertEqual(1, progress['stopped_threads'])
        self.assertTrue(scope.uncertain)

    def _native_iscsi_multipath(self, fail=False):
        from eventlet import patcher
        from os_brick.initiator.connectors import iscsi
        from nova.virt.libvirt import storage_adapters
        native = patcher.original('threading')
        owner = native.get_ident()
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='os_brick')
        scope = self.scope()
        calls, thread_ids = [], []

        def execute(*args, **kwargs):
            if args[0] == 'multipathd':
                return 'running', ''
            calls.append(args)
            thread_ids.append(native.get_ident())
            if fail:
                raise TimeoutError('native login reply lost')
            return 'sid', ''
        connector = storage_adapters.iscsi_connector(scope, 'sudo',
            execute=execute, use_multipath=True, device_scan_attempts=0)

        def login(props):
            connector._execute('iscsiadm', '--login', props['target_portal'])
            return 'sid', True
        connector._connect_to_iscsi_portal = login
        scsi = connector._linuxscsi._helper
        scsi.get_hctl = lambda *args: ('1', '0', '0', '1')
        scsi.scan_iscsi = lambda *args: None
        scsi.device_name_by_hctl = lambda *args: 'sdb'
        scsi.get_sysfs_wwn = lambda *args: 'ordinary-wwid'
        scsi.find_sysfs_multipath_dm = lambda *args: 'dm-1'
        scsi.wait_for_mpath_device = lambda *args: None
        props = dict(target_portals=['192.0.2.10:3260', '192.0.2.11:3260'],
            target_iqns=['iqn.2026-01.test:volume'] * 2, target_luns=[1, 1])
        self.mpath_scope, self.mpath_calls = scope, calls
        # Exercise the installed parent/worker bodies using actual native
        # threads. Only login/discovery syscalls and the thread constructor
        # (whose default is monkey-patched by Nova's test runtime) are peers.
        with mock.patch.object(iscsi.executor, 'Thread', native.Thread):
            result = scope.run_helper(lambda: connector.connect_volume(props))
        self.assertTrue(all(identity != owner for identity in thread_ids))
        return result

    def test_installed_iscsi_multipath_joins_native_workers_before_success(
        self):
        result = self._native_iscsi_multipath()
        self.assertEqual('/dev/dm-1', result['path'])
        self.assertEqual(2, len(self.mpath_calls))
        self.assertEqual(0, self.mpath_scope._workers)
        self.assertFalse(self.mpath_scope.uncertain)

    def test_installed_iscsi_native_worker_timeout_blocks_late_send(self):
        self.assertRaises(exception.DeviceMutationConflict,
                          self._native_iscsi_multipath, fail=True)
        self.assertEqual(1, len(self.mpath_calls))
        self.assertEqual(0, self.mpath_scope._workers)
        self.assertTrue(self.mpath_scope.uncertain)

    def _installed_fc(self, failed_read=False):
        from os_brick.initiator.connectors import fibre_channel
        from nova.virt.libvirt import storage_adapters
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='os_brick')
        scope = self.scope()
        connector = storage_adapters.fc_connector(scope, 'sudo',
            execute=lambda *args, **kwargs: ('running', ''),
            use_multipath=False, device_scan_attempts=0)
        fc = connector._linuxfc._helper
        fc.get_fc_hbas_info = lambda: [dict(device_path=(
            '/sys/devices/pci0000:00/0000:00:01.0/host1/fc_host/host1'),
            host_device='host1', port_name='1234', node_name='5678')]
        connector.check_valid_device = lambda path: True
        scsi = connector._linuxscsi._helper

        def wwn(path):
            if failed_read:
                raise TimeoutError('identity observation lost')
            return 'unrestricted-ordinary-wwid'
        scsi.get_scsi_wwn = wwn
        with mock.patch.object(fibre_channel.os.path, 'exists',
                               return_value=True):
            try:
                result = scope.run_helper(lambda: connector.connect_volume(
                    dict(target_wwn='5006016843e00abc', target_lun=1)))
            finally:
                self.fc_scope = scope
        return result

    def test_installed_fc_success_preserves_generic_connector(self):
        result = self._installed_fc()
        self.assertEqual('unrestricted-ordinary-wwid', result['scsi_wwn'])
        self.assertEqual('/dev/disk/by-path/pci-0000:00:01.0-fc-'
                         '0x5006016843e00abc-lun-1', result['path'])
        self.assertFalse(self.fc_scope.uncertain)

    def test_installed_fc_identity_failure_cannot_settle(self):
        self.assertRaises(TimeoutError, self._installed_fc, failed_read=True)
        self.assertTrue(self.fc_scope.uncertain)
        self.assertRaises(exception.DeviceMutationConflict,
                          self.fc_scope.confirm, {})

    def test_actual_api_delayed_attach_receiver_finishes_once(self):
        self._delayed_attach()

    def test_unmanaged_attach_allows_independent_nic_native_peer(self):
        self._delayed_attach(independent=True, nic_change=True)

    def test_independent_unmanaged_tokens_capture_after_preceding_completion(
        self):
        self._delayed_attach(independent=True)

    def test_tagged_attach_preserves_concurrent_nic_xml_and_metadata(self):
        self._metadata_nic_peer('write_volume_device_metadata')
        self._delayed_attach(nic_change=True, tagged=True)
        self._assert_nic_metadata()

    def test_final_claimed_helper_finishes_once_after_caller_transport_timeout(
        self,
    ):
        self._delayed_attach(caller_timeout=True)

    def test_public_wire_complete_attach_and_duplicate(self):
        self._delayed_attach(public_wire=True)

    def test_public_wire_cdrom_complete_attach(self):
        self._delayed_attach(public_wire=True, cdrom=True)

    def test_ordinary_disk_finish_then_startup(self):
        self._delayed_attach(public_wire=True, managed=True)

    def test_ordinary_cdrom_finish_then_startup(self):
        self._delayed_attach(public_wire=True, cdrom=True, managed=True)

    def _delayed_attach(self, independent=False, nic_change=False,
                        tagged=False, caller_timeout=False, public_wire=False,
                        cdrom=False, managed=False):
        from nova.compute import api as compute_api
        from nova.compute import device_mutation as mutation
        from nova.compute import storage_mutation
        from nova.compute import utils as compute_utils
        from nova.tests.unit.virt.libvirt import (
            test_device_mutation as fixture)
        from nova.tests.unit.virt.libvirt import (
            test_lun_topology as xmlfixture)
        from nova.virt.libvirt import storage_adapters
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        events, queue = [], []
        if caller_timeout:
            import eventlet
            entered, resume = eventlet.event.Event(), eventlet.event.Event()
            workers = []
        xml = [xmlfixture.XML.replace(xmlfixture.UUID, uuids.instance)]
        if managed:
            from nova.db.main import models
            from nova.virt.libvirt import device_mutation as descriptors
            snapshot = descriptors.snapshot(xml[0])
            machine = dict(snapshot['machine'],
                pci_controllers=snapshot['pci_controllers'],
                usb_controllers=snapshot['usb_controllers'])
            with db.get_context_manager(self.context).writer.using(
                    self.context):
                self.context.session.add(models.InstanceLunTopology(
                    instance_uuid=uuids.instance, revision=7,
                    machine=jsonutils.dumps(machine), controllers='[]',
                    allocations='{}', active_operation_id=None,
                    preserved_devices=jsonutils.dumps(
                        list(snapshot['devices'].values()))))
        guest = SimpleNamespace(get_power_state=lambda host: 4,
            get_xml_desc=lambda **kwargs: xml[0])
        compute = self.manager()
        if public_wire:
            from nova.virt.libvirt import driver as libvirt_driver
            real_driver = object.__new__(libvirt_driver.LibvirtDriver)
            real_driver.capabilities = compute.driver.capabilities
            real_driver.get_device_name_for_instance = (
                compute.driver.get_device_name_for_instance)
            compute.driver = real_driver
        driver = compute.driver
        driver._host = SimpleNamespace(get_guest=lambda instance: guest)
        driver.get_volume_connector = lambda instance: {'host': 'compute1'}

        def native(context, ci, instance, mountpoint, **kwargs):
            events.append('native')
            if caller_timeout:
                entered.send(True)
                resume.wait()
            second = mountpoint == '/dev/vdc'
            ci['data']['device_path'] = '/dev/sdc' if second else '/dev/sdb'
            disk = fixture.DISK.replace('type="file"', 'type="block"').replace(
                'file="/fake/volume"', 'dev="%s"' % ci['data']['device_path'])
            if cdrom:
                disk = disk.replace('device="disk"', 'device="cdrom"').replace(
                    '</disk>', '<readonly/></disk>')
            if second:
                disk = disk.replace('vdb', 'vdc').replace('slot="7"',
                    'slot="8"').replace(
                    'ua-ordinary', 'ua-second')
            xml[0] = xml[0].replace('</devices>', disk + '</devices>')
            if nic_change:
                xml[0] = xml[0].replace(
                    '52:54:00:00:00:01', '52:54:00:00:00:02')
            if tagged:
                before = instance.device_metadata
                instance.device_metadata = objects.InstanceDeviceMetadata(
                    devices=[objects.DiskMetadata(serial=uuids.volume,
                        tags=['data'], bus=objects.PCIDeviceBus(
                            address='0000:00:07.0'))])
                driver._test_storage_scope.save_device_metadata(
                    instance, before)
        if public_wire:
            original_metadata = mutation._AttachInvocation.save_device_metadata

            def checked_metadata(scope, current, before):
                self.assertEqual({'device_metadata'},
                                 current.obj_what_changed())
                return original_metadata(scope, current, before)
            self.patch(mutation._AttachInvocation, 'save_device_metadata',
                       checked_metadata)
            driver.disk_cachemodes = {}
            driver.volume_drivers = {}
            driver._host.find_secret = lambda *args: None
            driver._host.supports_amd_sev = False

            def attach(config, persistent, live):
                self.assertTrue(persistent)
                self.assertFalse(live)
                events.append('native')
                # Libvirt allocates the address after consuming this config.
                disk = config.to_xml().replace('</disk>',
                    '<address type="pci" domain="0x0000" bus="0x00" '
                    'slot="0x07" function="0x0"/></disk>')
                xml[0] = xml[0].replace('</devices>',
                    disk + '</devices>')
            guest.attach_device = attach
        else:
            driver.attach_volume = native
        compute._notify_about_instance_usage = lambda *args, **kwargs: None

        class Cinder:
            def get_volume_encryption_metadata(peer, *args):
                return {}

            def check_availability_zone(peer, *args, **kwargs):
                pass

            def get(peer, context, volume_id, **kwargs):
                return dict(id=volume_id, size=4, multiattach=False)

            def attachment_create_once(peer, context, volume, instance):
                self.assertRaises(exception.LunHotplugConflict, self.lun)
                events.append('create')
                return {'id': (uuids.attachment2 if volume == uuids.volume2
                               else uuids.attachment)}

            def attachment_update_once(peer, context, attachment, connector,
                                       mountpoint):
                events.append('update')
                return {'connection_info': dict(driver_volume_type='iscsi',
                    serial=(uuids.volume2 if attachment == uuids.attachment2
                            else uuids.volume), data={})}

            def attachment_complete_once(peer, context, attachment):
                events.append('complete')
        compute.volume_api = Cinder()
        if public_wire:
            driver._volume_api = compute.volume_api

        class Peer:
            def require_storage_contract(peer, context, host, version):
                return version

            def reserve(peer, context, instance, token, generation, step):
                return compute._reserve_device_mutation(context, instance,
                                                        token, generation,
                                                            step)

            def require_volume_secret_contract(peer, context, host, version):
                self.assertEqual(('compute1', 1), (host, version))
                return version

            def cast(peer, context, instance, token, generation, step):
                queue.append((token, generation, step))
                if caller_timeout:
                    workers.append(eventlet.spawn(storage_mutation.receive,
                        compute, context, instance, token, generation, step))
                    with eventlet.Timeout(3):
                        entered.wait()
                    raise messaging.MessagingTimeout(
                        'caller transport lost while final helper '
                        'remains active')
        api = object.__new__(compute_api.API)
        api._storage_mutation_transport = Peer()
        if public_wire:
            from nova.compute import rpcapi
            from nova.tests.unit.compute.test_device_mutation_wire import (
                SerializedComputeWire)
            self.flags(device_mutation_enabled=True, group='compute')
            wire = SerializedComputeWire(compute)
            self.patch(rpcapi.ComputeAPI, 'router', property(lambda rpc: wire))
            api.compute_rpcapi = object.__new__(rpcapi.ComputeAPI)
            del api._storage_mutation_transport
            original_cast = wire.cast

            def cast(context, method, **kwargs):
                original_cast(context, method, **kwargs)
                queue.append((kwargs['token_id'],
                              kwargs['handoff_generation'], kwargs['step']))
            wire.cast = cast

        def receive(*args):
            if public_wire:
                return wire.deliver(wire.queue[0])
            return storage_mutation.receive(*args)
        api.volume_api = compute.volume_api
        api._record_action_start = lambda *args: None
        instance = self.instance_object()
        if public_wire:
            instance.flavor = objects.Flavor(memory_mb=512, vcpus=1, root_gb=1,
                ephemeral_gb=0, swap=0, extra_specs={})
            instance.system_metadata = {'image_architecture': 'x86_64'}
            instance.old_flavor = instance.new_flavor = None
            instance.save()
        if caller_timeout:
            self.useFixture(fixtures.MockPatchObject(
                storage_adapters, 'driver_for_attach', return_value=driver))
            self.useFixture(fixtures.MockPatchObject(
                compute_utils, 'notify_about_volume_attach_detach'))
            try:
                self.assertRaises(messaging.MessagingTimeout,
                    api._attach_volume, self.context, instance,
                    dict(id=uuids.volume, multiattach=False), None, None, None)
                self.assertEqual(['create', 'update', 'native'], events)
                pending = repository.get(self.context, queue[0][0],
                    instance_uuid=uuids.instance, project_id='project')
                self.assertIsNotNone(pending['owner_id'])
                self.assertEqual('DISPATCHED', pending['phases'][
                    'compute_volume_attach']['state'])
                self.assertEqual('open', pending['status'])
                self.assertEqual(1, len(objects.BlockDeviceMappingList.
                    get_by_instance_uuid(self.context, uuids.instance)))
                self.assertRaises(exception.LunHotplugConflict, self.lun)
                duplicate = receive(compute, self.context,
                                                      instance, *queue[0])
                self.assertEqual(pending, duplicate)
                self.assertEqual(['create', 'update', 'native'], events)
            finally:
                if workers:
                    resume.send(True)
                    with eventlet.Timeout(3):
                        completed = workers[0].wait()
            self.assertEqual('succeeded', completed['status'])
            self.assertEqual(completed, receive(compute,
                self.context, instance, *queue[0]))
            self.assertEqual(
                ['create', 'update', 'native', 'complete'], events)
            self.assertEqual([], repository.list_open(self.context,
                instance_uuid=uuids.instance, project_id='project'))
            self.assertEqual(1, len(objects.BlockDeviceMappingList.
                get_by_instance_uuid(self.context, uuids.instance)))
            self.assertIn('completion', completed['phase_results'])
            return
        name = api._attach_volume(self.context, instance,
            dict(id=uuids.volume, multiattach=False), None, None,
            'cdrom' if cdrom else None,
            tag='data' if tagged else None)
        self.assertEqual('/dev/vdb', name)
        self.assertEqual(['create'], events)
        if independent:
            second = api._attach_volume(self.context, instance,
                dict(id=uuids.volume2, multiattach=False), None, None, None)
            self.assertEqual('/dev/vdc', second)
            self.assertEqual(2, len(repository.list_open(self.context,
                instance_uuid=uuids.instance, project_id='project')))
        self.assertRaises(exception.LunHotplugConflict, self.lun)

        def native_factory(underlying, scope):
            driver._test_storage_scope = scope
            return driver

        with contextlib.ExitStack() as stack:
            if public_wire:
                connector = SimpleNamespace(connect_volume=lambda props: {
                    'path': '/dev/sdb'})
                stack.enter_context(mock.patch.object(storage_adapters,
                    'iscsi_connector', return_value=connector))
            else:
                stack.enter_context(mock.patch.object(storage_adapters,
                    'driver_for_attach', side_effect=native_factory))
            stack.enter_context(mock.patch.object(compute_utils,
                'notify_about_volume_attach_detach'))
            result = receive(compute, self.context, instance,
                                               *queue[0])
            duplicate = receive(compute, self.context,
                                                  instance, *queue[0])
            if independent:
                second = receive(compute, self.context,
                                                    instance, *queue[1])
                self.assertEqual('succeeded', second['status'])
                baseline = second['phases']['compute_volume_attach'][
                    'intent']['arguments']['baseline']
                self.assertIn(
                    'vdb', baseline['snapshot']['ordinary']['disk_targets'])
                self.assertEqual([], repository.list_open(self.context,
                    instance_uuid=uuids.instance, project_id='project'))
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(result, duplicate)
        self.assertEqual(['create'] * (2 if independent else 1) +
                         ['update', 'native', 'complete'] *
                         (2 if independent else 1), events)
        attached = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance)
        self.assertEqual('/dev/sdb', jsonutils.loads(
            attached.connection_info)['data']['device_path'])
        if managed:
            from nova.tests.unit.compute.test_lun_startup import (
                assert_completed_descriptor_startup)
            assert_completed_descriptor_startup(
                self, self.context, instance, xml[0])

    def _installed_luks2(self, outcome, fail_open=True, mapping='absent',
                         header_id=3, custom_multipath=False,
                         mapping_ids=None):
        from oslo_concurrency import processutils
        from nova.privsep import libvirt as privileged
        from nova.virt.libvirt import storage_adapters
        scope = self.scope()
        calls = []

        def execute(*args, **kwargs):
            calls.append((args, kwargs['attempts']))
            if args[:2] == ('cryptsetup', 'luksOpen') and len(calls) == 1:
                if fail_open:
                    raise processutils.ProcessExecutionError(exit_code=1)
            return '', ''
        probe = dict(version=1, device_id=dict(dev=1, ino=2, rdev=3),
                     result=outcome, read_offsets=[0, 0x4000, 0x8000,
                        0x10000, 0x20000, 0x40000, 0x80000, 0x100000,
                        0x200000, 0x400000])
        key = SimpleNamespace(managed_type=lambda: 'symmetric',
                               get_encoded=lambda: b'synthetic-key')

        selected = ('/dev/disk/by-id/custom-link' if custom_multipath
                    else '/dev/fake-luks')
        raw = '/dev/dm-9' if custom_multipath else selected

        identities = iter(header_id) if isinstance(header_id, list) else None
        mapping_identities = iter(mapping_ids) if mapping_ids else None

        def observe_mapping(path, name):
            self.assertEqual(selected, path)
            if isinstance(mapping, Exception):
                raise mapping
            return dict(version=1, kind=mapping, device_id=dict(
                dev=1, ino=2, rdev=next(mapping_identities)
                if mapping_identities is not None else 3))

        def observe(path):
            self.assertEqual(raw, path)
            if isinstance(outcome, Exception):
                raise outcome
            return dict(probe, device_id=dict(dev=1, ino=2,
                rdev=next(identities) if identities is not None
                else header_id))

        def helper():
            encryptor = storage_adapters.volume_encryptor(scope,
                dict(driver_volume_type='iscsi', data=dict(
                    device_path=selected, **(
                    dict(multipath_id='mpath-selected')
                    if custom_multipath else {}))),
                dict(encryption_key_id=uuids.key, provider='luks2',
                     control_location='front-end'),
                SimpleNamespace(get=lambda *args: key))
            encryptor.attach_volume(self.context)
        self.crypto_scope, self.crypto_calls = scope, calls
        original_realpath = storage_adapters.os.path.realpath
        with mock.patch.object(storage_adapters.os.path, 'realpath',
                side_effect=lambda path, **kwargs: raw if path == selected
                else original_realpath(path, **kwargs)), mock.patch.object(
                privileged, 'probe_luks_header_regions',
                side_effect=observe), mock.patch.object(
                storage_adapters.rootwrap, 'execute', side_effect=execute), \
                mock.patch.object(privileged, 'inspect_encryption_mapping',
                    side_effect=observe_mapping):
            return scope.run_helper(helper)

    def test_installed_luks2_zero_regions_preserve_initial_format_success(
        self):
        self._installed_luks2('zero_regions')
        commands = [args for args, attempts in self.crypto_calls]
        self.assertEqual(['luksOpen', '--batch-mode', 'luksOpen'],
                         [args[1] for args in commands[:3]])
        self.assertEqual('luks2', commands[1][4])
        self.assertEqual('ln', commands[3][0])
        self.assertEqual([1, 1, 1, 1],
                         [attempts for args, attempts in self.crypto_calls])
        self.assertFalse(self.crypto_scope.uncertain)

    def test_installed_luks2_existing_header_success_never_formats(self):
        self._installed_luks2('header_present', fail_open=False)
        self.assertEqual(['cryptsetup', 'ln'],
                         [args[0] for args, attempts in self.crypto_calls])

    def test_luks_exit_one_and_probe_io_failure_never_authorize_format(self):
        self.assertRaises(exception.DeviceMutationConflict,
                          self._installed_luks2, 'header_present')
        self.assertEqual(1, len(self.crypto_calls))
        self.assertTrue(self.crypto_scope.uncertain)

    def test_luks_probe_io_failure_has_zero_format(self):
        self.assertRaises(OSError, self._installed_luks2,
                          OSError('synthetic device I/O failure'))
        self.assertEqual([], self.crypto_calls)
        self.assertTrue(self.crypto_scope.uncertain)

    def test_installed_luks2_existing_mapping_never_reads_decrypted_header(
        self):
        self._installed_luks2(AssertionError('must not read decrypted data'),
                              fail_open=False, mapping='crypt')
        self.assertEqual('fake-luks', self.crypto_calls[0][0][-1])
        self.assertEqual(['cryptsetup', 'ln'],
                         [args[0] for args, attempts in self.crypto_calls])

    def test_installed_luks2_mapping_io_failure_is_not_absence(self):
        self.assertRaises(OSError, self._installed_luks2, 'zero_regions',
                          mapping=OSError('synthetic mapping lookup failure'))
        self.assertEqual([], self.crypto_calls)
        self.assertTrue(self.crypto_scope.uncertain)

    def _native_luks1(self, results, mapping='absent', custom_multipath=False):
        from nova.privsep import libvirt as privileged
        from nova.virt.libvirt import driver as libvirt_driver
        from nova.virt.libvirt import storage_adapters
        scope = self.scope()
        sends = []
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._volume_api = object()
        driver._host = SimpleNamespace(find_secret=lambda *args: None,
            create_secret=lambda *args, **kwargs: sends.append('secret'))
        key = SimpleNamespace(get_encoded=lambda: b'synthetic-key')
        selected = ('/dev/disk/by-id/custom-link' if custom_multipath
                    else '/dev/fake-luks')
        raw = '/dev/dm-9' if custom_multipath else selected
        ci = dict(driver_volume_type='iscsi', serial=uuids.volume,
                  data=dict(device_path=selected, **(
                      dict(multipath_id='mpath-selected')
                      if custom_multipath else {})))
        encryption = dict(provider='luks', control_location='front-end',
                          encryption_key_id=uuids.key)
        proof = dict(version=1, device_id=dict(dev=1, ino=2, rdev=3),
                     result='zero_regions', read_offsets=[0, 0x4000, 0x8000,
                        0x10000, 0x20000, 0x40000, 0x80000, 0x100000,
                        0x200000, 0x400000])
        observations = [dict(proof, result=result, device_id=dict(
            dev=1, ino=2, rdev=number)) for result, number in results]
        self.native_luks_sends, self.native_luks_scope = sends, scope
        original_realpath = storage_adapters.os.path.realpath
        with mock.patch.object(storage_adapters.os.path, 'realpath',
                side_effect=lambda path, **kwargs: raw if path == selected
                else original_realpath(path, **kwargs)), mock.patch.object(
                privileged, 'probe_luks_header_regions',
                side_effect=observations), mock.patch.object(privileged,
                'inspect_encryption_mapping', return_value=dict(version=1,
                    kind=mapping, device_id=dict(dev=1, ino=2, rdev=3))), \
                mock.patch.object(libvirt_driver.key_manager, 'API',
                    return_value=SimpleNamespace(get=lambda *args: key)), \
                mock.patch.object(storage_adapters.rootwrap, 'execute',
                    side_effect=lambda *args, **kwargs: (
                        sends.append(args), ('', ''))[1]):
            owned = storage_adapters.driver_for_attach(driver, scope)
            scope.run_helper(lambda: owned._attach_encryptor(
                self.context, ci, encryption))

    def test_native_luks_mapping_to_first_header_drift_blocks_all_sends(self):
        self.assertRaises(
            exception.DeviceMutationConflict,
            self._native_luks1,
            [('zero_regions', 4), ('zero_regions', 4)],
        )
        self.assertEqual([], self.native_luks_sends)
        self.assertTrue(self.native_luks_scope.uncertain)

    def test_native_luks_custom_multipath_first_header_drift_blocks_secret(
        self,
    ):
        self.assertRaises(
            exception.DeviceMutationConflict,
            self._native_luks1,
            [('header_present', 4)],
            mapping='multipath',
            custom_multipath=True,
        )
        self.assertEqual([], self.native_luks_sends)
        self.assertTrue(self.native_luks_scope.uncertain)

    def test_external_luks_mapping_to_first_header_drift_blocks_all_sends(
        self,
    ):
        self.assertRaises(
            exception.DeviceMutationConflict,
            self._installed_luks2,
            'zero_regions',
            header_id=4,
        )
        self.assertEqual([], self.crypto_calls)
        self.assertTrue(self.crypto_scope.uncertain)

    def test_external_luks_custom_multipath_first_header_drift_blocks_open(
        self,
    ):
        self.assertRaises(
            exception.DeviceMutationConflict,
            self._installed_luks2,
            'header_present',
            fail_open=False,
            header_id=4,
            mapping='multipath',
            custom_multipath=True,
        )
        self.assertEqual([], self.crypto_calls)
        self.assertTrue(self.crypto_scope.uncertain)

    def test_native_luks_custom_multipath_preserves_initial_format(self):
        self._native_luks1(
            [('zero_regions', 3), ('zero_regions', 3)],
            mapping='multipath',
            custom_multipath=True,
        )
        self.assertEqual('/dev/dm-9', self.native_luks_sends[0][-1])
        self.assertEqual('secret', self.native_luks_sends[1])
        self.assertEqual(2, len(self.native_luks_sends))

    def test_external_luks_custom_multipath_preserves_initial_format(self):
        self._installed_luks2(
            'zero_regions', mapping='multipath', custom_multipath=True
        )
        commands = [args for args, attempts in self.crypto_calls]
        self.assertEqual('/dev/dm-9', commands[0][-2])
        self.assertEqual('/dev/dm-9', commands[1][-1])
        self.assertEqual('/dev/disk/by-id/custom-link', commands[-1][-1])
        self.assertEqual(4, len(commands))

    def test_external_luks_after_format_identity_drift_blocks_reopen_and_link(
        self,
    ):
        self.assertRaises(
            exception.DeviceMutationConflict,
            self._installed_luks2,
            'zero_regions',
            header_id=[3, 3, 3, 4],
        )
        self.assertEqual(
            ['luksOpen', '--batch-mode'],
            [args[1] for args, attempts in self.crypto_calls],
        )
        self.assertTrue(self.crypto_scope.uncertain)

    def test_existing_luks_mapping_drift_blocks_open_without_raw_probe(self):
        self.assertRaises(exception.DeviceMutationConflict,
            self._installed_luks2, AssertionError('no decrypted header probe'),
            fail_open=False, mapping='crypt', mapping_ids=[3, 4])
        self.assertEqual([], self.crypto_calls)
        self.assertTrue(self.crypto_scope.uncertain)

    def test_native_luks1_zero_regions_formats_once_then_creates_secret(self):
        self._native_luks1([('zero_regions', 3), ('zero_regions', 3)])
        self.assertEqual('luks1', self.native_luks_sends[0][4])
        self.assertEqual('secret', self.native_luks_sends[1])
        self.assertEqual(2, len(self.native_luks_sends))

    def test_native_luks1_header_opens_without_format(self):
        self._native_luks1([('header_present', 3)])
        self.assertEqual(['secret'], self.native_luks_sends)

    def test_native_luks1_identity_drift_blocks_format_and_secret(self):
        self.assertRaises(exception.DeviceMutationConflict, self._native_luks1,
                          [('zero_regions', 3), ('zero_regions', 4)])
        self.assertEqual([], self.native_luks_sends)
        self.assertTrue(self.native_luks_scope.uncertain)

    def test_native_luks1_existing_crypt_mapping_is_not_blank_raw_device(self):
        self.assertRaises(exception.DeviceMutationUnsupported,
            self._native_luks1, [('zero_regions', 3), ('zero_regions', 3)],
            mapping='crypt')
        self.assertEqual([], self.native_luks_sends)

    def test_real_libvirt_attach_uses_owned_connector_and_guarded_save(self):
        from nova.compute import power_state
        from nova.virt.libvirt import driver as libvirt_driver
        from nova.virt.libvirt import storage_adapters
        scope = self.scope()
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance,
            expected_attrs=['device_metadata', 'info_cache'])
        instance.flavor = objects.Flavor(memory_mb=512, vcpus=1, root_gb=1,
            ephemeral_gb=0, swap=0, extra_specs={})
        instance.system_metadata = {'image_architecture': 'x86_64'}
        instance.obj_reset_changes(recursive=True)
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver.disk_cachemodes = {}
        driver.volume_drivers = {}
        xml = ['<domain><devices/></domain>']
        sends = []

        def attach(conf, persistent, live):
            self.assertTrue(persistent)
            self.assertFalse(live)
            sends.append('attach')
            xml[0] = '<domain><devices>' + \
                conf.to_xml() + '</devices></domain>'
        guest = SimpleNamespace(attach_device=attach,
            get_power_state=lambda host: power_state.SHUTDOWN,
            get_xml_desc=lambda **kwargs: xml[0])
        driver._host = SimpleNamespace(get_guest=lambda instance: guest,
            find_secret=lambda *args: None, supports_amd_sev=False)
        device = block_device.DriverVolumeBlockDevice(
            objects.BlockDeviceMappingList.get_by_instance_uuid(
                self.context, uuids.instance)[0])
        api, unused, events = self.peers()
        driver._volume_api = api
        original_update = api.attachment_update

        def update(*args):
            result = original_update(*args)
            result['connection_info']['driver_volume_type'] = 'iscsi'
            return result
        api.attachment_update = update
        connector = SimpleNamespace(connect_volume=lambda props: {
            'path': '/dev/selected'}, disconnect_volume=lambda *args: (
                sends.append('disconnect')))
        with mock.patch.object(storage_adapters, 'iscsi_connector',
                return_value=connector), mock.patch.object(
                libvirt_driver.LibvirtDriver, 'get_volume_connector',
                return_value={}):
            owned = storage_adapters.driver_for_attach(driver, scope)
            save_metadata = scope.save_device_metadata

            def checked_metadata(obj, before):
                self.assertEqual({'device_metadata'}, obj.obj_what_changed())
                return save_metadata(obj, before)
            scope.save_device_metadata = checked_metadata
            scope.run_helper(lambda: device.attach(self.context, instance,
                api, owned, do_driver_attach=True,
                    device_mutation_scope=scope))
        self.assertEqual(['attach'], sends)
        self.assertEqual(['update', 'complete'], events)
        self.assertEqual({}, driver.volume_drivers)
        self.assertEqual('/dev/selected', device['connection_info']['data'][
            'device_path'])
        self.assertIn('bdm_connected', scope.snapshot['phases'][
            'compute_volume_attach']['local_receipts'])

    def test_libvirt_requested_name_and_cdrom_nullable_defaults(self):
        from nova.virt.libvirt import driver as libvirt_driver
        compute = self.manager()
        compute.driver = object.__new__(libvirt_driver.LibvirtDriver)
        instance = self.instance_object()
        instance.flavor = objects.Flavor(memory_mb=512, vcpus=1, root_gb=1,
            ephemeral_gb=0, swap=0, extra_specs={})
        instance.system_metadata = {'image_architecture': 'x86_64'}
        request = dict(local.REQUEST, device='/dev/vdz', device_type='cdrom')
        queued = self.queued(request=request)
        result = compute._reserve_device_mutation(self.context, instance,
            queued['id'], queued['handoff']['generation'], 'reserve_bdm')
        self.assertNotEqual('/dev/vdz', result['phase_results'][
            'reserve_bdm']['output']['device_name'])
        self.assertEqual('/dev/vdz', result['request']['device'])
        bdm = self.bdm()
        self.assertEqual('cdrom', bdm.device_type)
        self.assertIsNone(bdm.disk_bus)
        self.assertIsNone(bdm.boot_index)

    def test_aba_before_helper_start_prevents_native_send(self):
        scope = self.scope()
        db.instance_update(self.context, uuids.instance, {'host': 'other'})
        db.instance_update(self.context, uuids.instance, {'host': 'compute1'})
        events = []
        self.assertRaises(exception.DeviceMutationConflict, scope.run_helper,
                          lambda: events.append('native'))
        self.assertEqual([], events)

    def scope_result(self, scope):
        from nova.compute import device_mutation_contract as contract
        from nova.tests.unit.virt.libvirt import (
            test_device_mutation as fixture)
        from nova.virt.libvirt import device_mutation as descriptors
        xml = ('<domain type="kvm"><uuid>%s</uuid><os>'
               '<type arch="x86_64" machine="pc-i440fx-8.2">hvm</type>'
               '</os><devices>%s</devices></domain>' %
               (uuids.instance, fixture.DISK))
        binding = dict(fixture.BINDING, volume_id=uuids.volume,
            bdm_uuid=uuids.bdm, attachment_id=uuids.attachment, disk_bus=None,
            device_type=None, connection_info_hash=contract.digest(
                {'serial': uuids.volume, 'data': {}}))
        baseline = scope.snapshot['phases']['compute_volume_attach'][
            'intent']['arguments']['baseline']
        verification = descriptors.disk_attach(baseline, {'config': xml},
                                                binding, fixture.SOURCE)
        return dict(volume_id=uuids.volume, bdm_uuid=uuids.bdm,
                    attachment_id=uuids.attachment, attached=True,
                    verification=verification)

    def test_valid_result_waits_for_all_workers_then_confirms(self):
        scope = self.scope()
        worker = []
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)
        api, driver, events = self.peers()

        def helper():
            pending = scope.worker()
            pending.__enter__()
            worker.append(pending)
            device.attach(self.context, self.instance_object(), api, driver,
                          device_mutation_scope=scope)
        scope.run_helper(helper)
        result = self.scope_result(scope)
        self.assertRaises(exception.DeviceMutationConflict,
                          scope.confirm, result)
        self.assertEqual('DISPATCHED', self.get()['phases'][
            'compute_volume_attach']['state'])
        worker.pop().__exit__(None, None, None)
        confirmed = scope.confirm(result)
        self.assertEqual('CONFIRMED', confirmed['phases'][
            'compute_volume_attach']['state'])
        self.assertEqual(result, confirmed['phase_results'][
            'compute_volume_attach']['output'])

    def test_dispatch_reply_loss_cannot_construct_scope_or_send(self):
        events = []

        def lose(context_data, method, request, response):
            data = jsonutils.loads(request)
            if (data.get('objmethod') == 'dispatch' and
                    data['kwargs']['phase'] == 'compute_volume_attach'):
                self.wire.after = None
                raise messaging.MessagingTimeout('dispatch reply lost')
        self.wire.after = lose

        def attempt():
            scope = self.scope()
            scope.run_helper(lambda: events.append('native'))
        self.assertRaises(messaging.MessagingTimeout, attempt)
        record = self.get()
        self.assertEqual('DISPATCHED', record['phases'][
            'compute_volume_attach']['state'])
        self.assertEqual([], events)

    def test_lost_managed_finish_response_closes_once(self):
        row, grant, result, topology = self.completed(managed=True)
        row = self.action(row, 'confirm', grant=grant, result=result)

        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'finish':
                self.wire.after = None
                replay = self.wire.deliver(context_data, method, request)
                self.assertEqual(jsonutils.loads(response),
                                 jsonutils.loads(replay))
                raise messaging.MessagingTimeout('finish reply lost')
        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.action, row,
                          'finish', outcome='succeeded', completion=result)
        self.assertEqual('succeeded', self.get()['status'])
        from nova.db.main import lun_hotplug
        self.assertEqual(8, lun_hotplug.get_topology(
            self.context, uuids.instance)['revision'])

    def test_receiver_without_handoff_rejects_before_claim(self):
        row, unused = self.begin()
        self.assertRaises(exception.DeviceMutationConflict,
            self.manager()._reserve_device_mutation, self.context,
            self.instance_object(), row['id'], 0, 'reserve_bdm')
        self.assertEqual(row, self.get())

    def test_delayed_winning_receiver_survives_caller_timeout(self):
        import eventlet
        from eventlet import event
        queued = self.queued()
        claimed = event.Event()
        proceed = event.Event()

        def delay(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'claim':
                self.wire.after = None
                claimed.send()
                proceed.wait()
        self.wire.after = delay
        receiver = eventlet.spawn(self.receive, queued)
        claimed.wait()
        # The caller abandons its wait; it does not cancel a winning receiver.
        try:
            raise messaging.MessagingTimeout('caller stopped waiting')
        except messaging.MessagingTimeout:
            busy = self.receive(queued)
        self.assertTrue(busy['owner_id'])
        self.assertEqual({}, busy['phase_results'])
        proceed.send()
        completed = receiver.wait()
        self.assertEqual('reserve_attachment',
                         completed['handoff']['next_step'])
        self.assertEqual(1, len(db.block_device_mapping_get_all_by_instance(
            self.context, uuids.instance)))

    def test_native_worker_contends_with_owner_state_and_settles(self):
        import eventlet
        from eventlet import patcher
        native = patcher.original('threading')
        scope = self.scope()
        entered, finished = native.Event(), native.Event()
        errors = []

        def worker():
            entered.set()
            try:
                with scope.worker():
                    self.assertEqual(uuids.token, scope.snapshot['id'])
                    scope.mark_incomplete()
            except BaseException as error:
                errors.append(error)
            finally:
                finished.set()

        def helper():
            thread = native.Thread(target=worker, daemon=True)
            scope._lock.acquire()
            try:
                thread.start()
                self.assertTrue(entered.wait(1))
                self.assertFalse(finished.is_set())
            finally:
                scope._lock.release()
            eventlet.sleep(0)
            self.assertTrue(finished.wait(1), 'native scope worker stranded')
            thread.join(1)

        scope.run_helper(helper)
        self.assertEqual([], errors)
        self.assertEqual(0, scope._workers)
        self.assertTrue(scope.uncertain)
        self.assertRaises(exception.DeviceMutationConflict, scope.confirm, {})

    def test_yielding_checkpoint_serializes_green_saves_and_native_poison(
            self):
        import eventlet
        from eventlet import event
        from eventlet import patcher
        native = patcher.original('threading')
        scope = self.scope()
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)
        first_reply, release, attempted = (
            event.Event(), event.Event(), event.Event())
        native_finished = native.Event()
        errors, requests = [], []

        def after(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == (
                    'write_volume_attach_state'):
                requests.append('checkpoint')
                first_reply.send()
                release.wait()

        self.wire.after = after

        def native_worker():
            try:
                with scope.worker():
                    self.assertEqual(uuids.token, scope.snapshot['id'])
                    scope.mark_incomplete()
            except BaseException as error:
                errors.append(error)
            finally:
                native_finished.set()

        def save(second=False):
            try:
                if second:
                    attempted.send()
                with scope.worker():
                    device.save()
            except exception.DeviceMutationConflict:
                self.assertTrue(scope.uncertain)

        def helper():
            scope.bind_device(device)
            device._device_mutation_scope = scope
            device['connection_info'] = {'serial': uuids.volume, 'data': {}}
            device.volume_size = 4
            first = eventlet.spawn(save)
            first_reply.wait()
            second = eventlet.spawn(save, True)
            attempted.wait()
            eventlet.sleep(0)
            thread = native.Thread(target=native_worker, daemon=True)
            thread.start()
            try:
                self.assertTrue(native_finished.wait(1),
                                'RPC held native state lock while yielding')
                self.assertEqual(['checkpoint'], requests)
            finally:
                release.send()
            first.wait()
            second.wait()
            thread.join(1)

        scope.run_helper(helper)
        self.assertEqual([], errors)
        self.assertEqual(scope.grant['revision'] + 1,
                         scope.snapshot['revision'])
        self.assertEqual(4, self.bdm().volume_size)
        self.assertEqual(0, scope._workers)
        self.assertTrue(scope.uncertain)
        self.assertRaises(exception.DeviceMutationConflict, scope.confirm,
                          self.scope_result(scope))

    def test_native_worker_rpc_methods_reject_before_transport(self):
        from eventlet import patcher
        native = patcher.original('threading')
        scope = self.scope()
        bdm = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, uuids.instance)[0]
        device = block_device.DriverVolumeBlockDevice(bdm)
        finished = native.Event()
        errors, sent = [], []
        main_thread = native.get_ident()

        def transport(method, request):
            if native.get_ident() != main_thread:
                sent.append(method)
                raise RuntimeError('native worker reached conductor transport')
            return request

        self.wire.before = transport

        def worker():
            try:
                with scope.worker():
                    for action in (scope.poll,
                                   lambda: scope.save(device),
                                   lambda: scope.confirm({}),
                                   lambda: scope.bind_device(device),
                                   lambda: scope.run_helper(lambda: None)):
                        self.assertRaises(exception.DeviceMutationConflict,
                                          action)
                    self.assertEqual(uuids.token, scope.snapshot['id'])
                    scope.mark_incomplete()
            except BaseException as error:
                errors.append(error)
            finally:
                finished.set()

        def helper():
            thread = native.Thread(target=worker, daemon=True)
            thread.start()
            self.assertTrue(finished.wait(1))
            thread.join(1)

        scope.run_helper(helper)
        self.assertEqual([], sent)
        self.assertEqual([], errors)
        self.assertEqual(0, scope._workers)
        self.assertTrue(scope.uncertain)

    def _saved_detach_frontend(self, bdm, cell, absent=False):
        from nova.compute import device_mutation, storage_contract
        from nova.tests.unit.virt.libvirt import test_ordinary_nvme_swap as fixture
        current = jsonutils.loads(bdm.connection_info)
        current.update(serial=uuids.volume, volume_id=uuids.volume)
        current['data']['volume_id'] = uuids.volume
        bdm.volume_id = uuids.old_volume
        bdm.attachment_id = uuids.old_attachment
        bdm.connection_info = jsonutils.dumps(dict(driver_volume_type='nvmeof', data=dict(target_nqn='nqn.test:old', device_path='/dev/nvme1n1')))
        bdm.save()
        before = storage_contract.bdm_binding(bdm)
        request = fixture.SwapContractTest.record(self)['request']
        request['source_cell_uuid'] = cell.uuid
        request['consumer']['new_volume_id'] = uuids.volume
        request['arguments']['new_attachment_id'] = uuids.attachment
        request['arguments']['mountpoint'] = bdm.device_name
        request['footprint']['keys'] = sorted([['all_host', '*'], ['md_parent', '/dev/md'], ['volume', uuids.old_volume], ['volume', uuids.volume]])
        record = objects.InstanceDeviceMutation.ordinary_nvme_swap_publish(self.context, uuids.prior_swap, 'compute1', cell.uuid, uuids.swap_owner, request, before)
        output = dict(version=3, completed=True, disposition='swapped', old_protocol='nvmeof', new_protocol=current['driver_volume_type'], save_volume_id=uuids.volume, nfs=None,
            frontend=dict(version=1, instance_uuid=uuids.instance, bdm_uuid=uuids.bdm, volume_id=uuids.volume, attachment_id=uuids.attachment, target=bdm.device_name, serial=None if absent else uuids.old_volume))
        saved = objects.InstanceDeviceMutation.ordinary_nvme_swap_save(self.context, record['id'], 'compute1', cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record), record['phases']['legacy_nvme_swap']['grant'], before, output, current)
        self.assertEqual('CONFIRMED', saved['phases']['legacy_nvme_swap']['state'])
        return objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, uuids.instance)

    def test_saved_frontend_detach_removes_exact_historical_pci_metadata(self):
        self._detach_case(real=True, tagged=True, frontend=True, public_wire=True)
        metadata = objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata
        self.assertEqual([], metadata.devices)
        args = self.detach_result['phases']['compute_volume_detach']['intent']['arguments']
        self.assertEqual(uuids.old_volume, args['frontend']['frontend']['serial'])
        self.assertEqual('0000:00:07.0', args['frontend_metadata']['address'])

    def test_saved_frontend_untagged_detach_preserves_absent_metadata(self):
        self._detach_case(real=True, frontend=True, public_wire=True)
        args = self.detach_result['phases']['compute_volume_detach']['intent']['arguments']
        self.assertNotIn('frontend_metadata', args)
        self.assertEqual(uuids.old_volume, args['frontend']['frontend']['serial'])
        self.assertIsNone(objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata)

    def test_saved_nullable_frontend_untagged_detach_preserves_absent_metadata(self):
        self._detach_case(real=True, frontend='absent', public_wire=True)
        args = self.detach_result['phases']['compute_volume_detach']['intent']['arguments']
        self.assertNotIn('frontend_metadata', args)
        self.assertIsNone(args['frontend']['frontend']['serial'])

    def test_saved_frontend_selected_metadata_drift_retains_parent(self):
        self._metadata_nic_peer('write_volume_detach_state', same_target=True)
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case, real=True, tagged=True, frontend=True, public_wire=True)
        row = repository.get(self.context, self.detach_queue[0][0], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', row['phases']['compute_volume_detach']['state'])
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_saved_frontend_local_commit_reply_loss_never_replays_or_finishes(self):
        writes = []
        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'write_volume_detach_state':
                writes.append(True)
                self.wire.after = None
                raise TimeoutError('fixed local commit reply lost')
        self.wire.after = lose
        self.assertRaises(TimeoutError, self._detach_case, real=True, tagged=True, frontend=True, public_wire=True)
        row = repository.get(self.context, self.detach_queue[0][0], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('DISPATCHED', row['phases']['compute_volume_detach']['state'])
        self.assertEqual('disk_frontend_v1', row['phases']['compute_volume_detach']['local_receipts']['storage_detached']['output']['metadata_mode'])
        self.assertEqual([True], writes)
        self.assertEqual([], list(objects.BlockDeviceMappingList.get_by_instance_uuid(self.context, uuids.instance)))
        self.assertNotIn('compute_volume_detach', row['phase_results'])

        from nova.compute import storage_mutation
        effects = self.detach_events[:]
        duplicate = storage_mutation.receive(self.detach_compute, self.context, self.detach_instance, *self.detach_queue[0])
        self.assertEqual(row, duplicate)
        self.assertEqual(effects, self.detach_events)
        self.assertEqual([True], writes)

    def test_saved_frontend_active_detach_both_scopes_and_historical_metadata(self):
        self._detach_case(real=True, tagged=True, frontend=True, public_wire=True,
                          state='active', running=True)
        self.assertEqual(['live', 'config'], self.detach_result['phases']['compute_volume_detach']['intent']['arguments']['baseline']['scopes'])
        self.assertEqual([], objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata.devices)

    def test_saved_frontend_scsi_detach_uses_current_producer_metadata(self):
        self._detach_case(real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_scsi=True, public_wire=True, state='active', running=True)
        self.assertEqual([], objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata.devices)
        self.assertEqual(['live', 'config'], self.detach_result['phases']['compute_volume_detach']['intent']['arguments']['baseline']['scopes'])

    def test_saved_nullable_scsi_frontend_current_metadata_stopped_iscsi(self):
        self._detach_case(real=True, installed=True, tagged=True, frontend='absent',
            frontend_current_scsi=True, public_wire=True)
        args = self.detach_result['phases']['compute_volume_detach']['intent']['arguments']
        self.assertIsNone(args['frontend']['frontend']['serial'])
        self.assertEqual(uuids.volume, args['frontend_metadata']['volume_id'])
        self.assertEqual([], objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata.devices)

    def test_current_scsi_frontend_metadata_preserves_concurrent_nic(self):
        self._metadata_nic_peer('write_volume_detach_state')
        self._detach_case(real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_scsi=True, public_wire=True, state='active', running=True)
        self._assert_nic_metadata()

    def test_current_scsi_frontend_metadata_drift_retains_bdm(self):
        self._metadata_nic_peer('write_volume_detach_state', same_target=True)
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_scsi=True, public_wire=True, state='active', running=True)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        row = repository.get(self.context, self.detach_queue[0][0], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', row['phases']['compute_volume_detach']['state'])

    def test_historical_addressless_scsi_metadata_cannot_guess_current_uuid(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_scsi='historical', public_wire=True, state='active', running=True)
        self.assertEqual(['begin'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_duplicate_current_scsi_metadata_cannot_choose_matching_tag(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_scsi='duplicate', public_wire=True, state='active', running=True)
        self.assertEqual(['begin'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_saved_frontend_ide_current_metadata_stopped_fc(self):
        self._detach_case(real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_bus='ide', public_wire=True)
        args = self.detach_result['phases']['compute_volume_detach']['intent']['arguments']
        self.assertEqual(['config'], args['baseline']['scopes'])
        self.assertEqual(dict(version=3, kind='IDEDeviceBus', volume_id=uuids.volume, tag='data'), args['frontend_metadata'])
        self.assertEqual([], objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata.devices)

    def test_saved_nullable_usb_current_metadata_stopped_iscsi(self):
        self._detach_case(real=True, installed=True, tagged=True, frontend='absent',
            frontend_current_bus='usb', public_wire=True)
        args = self.detach_result['phases']['compute_volume_detach']['intent']['arguments']
        self.assertEqual(['config'], args['baseline']['scopes'])
        self.assertIsNone(args['frontend']['frontend']['serial'])
        self.assertEqual(dict(version=3, kind='USBDeviceBus', volume_id=uuids.volume, tag='data'), args['frontend_metadata'])
        self.assertEqual([], objects.Instance.get_by_uuid(self.context, uuids.instance, expected_attrs=['device_metadata']).device_metadata.devices)

    def test_current_ide_frontend_metadata_preserves_concurrent_nic(self):
        self._metadata_nic_peer('write_volume_detach_state')
        self._detach_case(real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_bus='ide', public_wire=True)
        self._assert_nic_metadata()

    def test_current_ide_frontend_metadata_drift_retains_bdm(self):
        self._metadata_nic_peer('write_volume_detach_state', same_target=True)
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, protocol='fibre_channel', tagged=True,
            frontend=True, frontend_current_bus='ide', public_wire=True)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        row = repository.get(self.context, self.detach_queue[0][0], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', row['phases']['compute_volume_detach']['state'])

    def test_historical_usb_metadata_refuses_before_guest(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, tagged=True, frontend=True,
            frontend_current_bus='usb', frontend_current_scsi='historical', public_wire=True)
        self.assertEqual(['begin'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_duplicate_usb_metadata_refuses_before_guest(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, tagged=True, frontend=True,
            frontend_current_bus='usb', frontend_current_scsi='duplicate', public_wire=True)
        self.assertEqual(['begin'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def _usb_before_send_drift(self, failure):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, tagged=True, frontend=True,
            frontend_current_bus='usb', public_wire=True, failure=failure)
        self.assertEqual([True], self.usb_configuration_entries)
        self.assertEqual(['begin'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)

    def test_stopped_usb_fresh_source_drift_no_guest(self):
        self._usb_before_send_drift('usb-source')

    def test_stopped_usb_fresh_target_missing_no_guest(self):
        self._usb_before_send_drift('usb-target')

    def test_stopped_usb_fresh_address_drift_no_guest(self):
        self._usb_before_send_drift('usb-address')

    def test_stopped_usb_fresh_index_drift_no_guest(self):
        self._usb_before_send_drift('usb-index')

    def test_stopped_usb_duplicate_target_no_guest(self):
        self._usb_before_send_drift('usb-duplicate')

    def test_stopped_usb_fresh_controller_drift_no_guest(self):
        self._usb_before_send_drift('usb-peer')

    def test_stopped_usb_committed_config_detach_reply_loss_retains_bdm(self):
        self.assertRaises(TimeoutError, self._detach_case,
            real=True, installed=True, tagged=True, frontend=True,
            frontend_current_bus='usb', public_wire=True, failure='native')
        self.assertEqual(['begin', 'detach'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        row = repository.get(self.context, self.detach_queue[0][0], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', row['phases']['compute_volume_detach']['state'])
        from nova.compute import storage_mutation
        repeated = storage_mutation.receive(self.detach_compute, self.context, self.detach_instance, *self.detach_queue[0])
        self.assertEqual(row, repeated)
        self.assertEqual(['begin', 'detach'], self.detach_events)

    def test_current_usb_frontend_metadata_preserves_concurrent_nic(self):
        self._metadata_nic_peer('write_volume_detach_state')
        self._detach_case(real=True, installed=True, tagged=True,
            frontend=True, frontend_current_bus='usb', public_wire=True)
        self._assert_nic_metadata()

    def test_current_usb_frontend_metadata_drift_retains_bdm(self):
        self._metadata_nic_peer('write_volume_detach_state', same_target=True)
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, tagged=True, frontend='absent',
            frontend_current_bus='usb', public_wire=True)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
        row = repository.get(self.context, self.detach_queue[0][0], instance_uuid=uuids.instance, project_id='project')
        self.assertEqual('UNKNOWN', row['phases']['compute_volume_detach']['state'])

    def test_current_usb_private_configuration_does_not_grant_running_removal(self):
        self.assertRaises(exception.DeviceMutationConflict, self._detach_case,
            real=True, installed=True, tagged=True, frontend=True,
            frontend_current_bus='usb', public_wire=True, state='active', running=True,
            failure='usb-running-profile')
        self.assertEqual([True], self.usb_configuration_entries)
        self.assertEqual([['live', 'config']], self.usb_configuration_scopes)
        self.assertEqual(['begin'], self.detach_events)
        self.assertEqual(uuids.bdm, self.bdm().uuid)
