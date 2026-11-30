# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed unresolved consequence through actual compute reporting wrappers."""
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from nova import context, exception, exception_wrapper, objects, test
from nova.compute import manager, utils


class ReportingTest(test.NoDBTestCase):
    def chain(self, failure):
        class Compute:
            host = 'compute1'
            _instance_update = mock.Mock()

            @exception_wrapper.wrap_exception('compute', 'nova-compute')
            @manager.reverts_task_state
            @utils.wrap_instance_event(prefix='compute')
            @manager.wrap_instance_fault
            def operation(self, context, instance):
                raise exception.OrdinaryNVMeConsumerIncomplete()

        instance = objects.Instance(uuid=uuids.instance, task_state='spawning', host='compute1', node='node')
        with mock.patch.object(objects.InstanceActionEvent, 'event_start'), \
                mock.patch.object(objects.InstanceActionEvent, 'event_finish_with_failure') as finish, \
                mock.patch.object(utils, 'add_instance_fault_from_exc') as fault, \
                mock.patch.object(exception_wrapper, '_emit_legacy_exception_notification') as legacy, \
                mock.patch.object(exception_wrapper, '_emit_versioned_exception_notification') as versioned:
            selected = {'event': finish, 'fault': fault, 'notification': legacy}.get(failure)
            if selected is not None: selected.side_effect = RuntimeError('REPORTING-PRIVATE-CANARY')
            error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                Compute().operation, context.get_admin_context(), instance)
            self.assertNotIn('CANARY', str(error))
            self.assertIsInstance(finish.call_args.kwargs['exc_val'], exception.OrdinaryNVMeConsumerIncomplete)
            Compute._instance_update.assert_not_called()
        self.assertNotIn('REPORTING-PRIVATE-CANARY', self.stdlog.logger.output)
        self.assertEqual(('compute1', 'node', 'spawning'), (instance.host, instance.node, instance.task_state))

    def test_reporting_chain_preserves_task(self):
        self.chain(None)

    def test_event_reporting_failure_preserves_incomplete(self):
        self.chain('event')

    def test_fault_reporting_failure_preserves_incomplete(self):
        self.chain('fault')

    def test_notification_failure_preserves_incomplete(self):
        self.chain('notification')

    def test_graceful_event_does_not_swallow_fixed_incomplete(self):
        for failure in (exception.InstanceActionNotFound(request_id='missing', instance_uuid=uuids.instance), RuntimeError('REPORT-CANARY')):
            with mock.patch.object(objects.InstanceActionEvent, 'event_start'), \
                    mock.patch.object(objects.InstanceActionEvent, 'event_finish_with_failure', side_effect=failure):
                def run():
                    with utils.EventReporter(context.get_admin_context(), 'event', 'compute1', uuids.instance,
                                             graceful_exit=True):
                        raise exception.OrdinaryNVMeConsumerIncomplete()
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)

    def test_fixed_exception_survives_actual_rpc_serialization_without_payload(self):
        import sys
        from oslo_messaging._drivers import common
        try:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        except exception.OrdinaryNVMeConsumerIncomplete:
            encoded = common.serialize_remote_exception(sys.exc_info())
        decoded = common.deserialize_remote_exception(encoded, ['nova.exception'])
        self.assertIsInstance(decoded, exception.OrdinaryNVMeConsumerIncomplete)
        self.assertEqual({'code': 409}, decoded.kwargs)
        error = exception.OrdinaryNVMeConsumerIncomplete(message='PRIVATE-CANARY', code=500)
        self.assertNotIn('PRIVATE-CANARY', str(error))
        self.assertEqual({'code': 409}, error.kwargs)


class DriverUncertaintyTest(test.NoDBTestCase):
    def driver(self):
        from nova.virt.libvirt import driver
        return object.__new__(driver.LibvirtDriver)

    def attach_consequence(self, incomplete):
        from types import SimpleNamespace
        from nova.virt.libvirt import driver as libvirt_driver
        from nova.virt.libvirt.host import Host
        driver = self.driver()
        self.flags(device_mutation_enabled=False, group='compute')
        driver._host = object.__new__(Host)
        driver._host.get_guest = mock.Mock()
        guest = driver._host.get_guest.return_value
        guest.get_power_state.return_value = 1
        error = (exception.OrdinaryNVMeConsumerIncomplete() if incomplete
                 else test.TestingException())
        guest.attach_device.side_effect = error
        driver._connect_volume = mock.Mock()
        driver._disconnect_volume = mock.Mock()
        driver._get_volume_config = mock.Mock()
        driver._check_discard_for_attach_volume = mock.Mock()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project', image_meta={})
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume, data={})
        with mock.patch.object(objects.InstanceDeviceMutation, 'require_legacy_unprotected', return_value=True), \
                mock.patch.object(objects.InstanceLunTopology, 'get_by_instance_uuid',
                                  side_effect=exception.LunHotplugNotFound(resource_id=uuids.instance)), \
                mock.patch.object(libvirt_driver.blockinfo, 'get_info_from_bdm', return_value={'bus': 'virtio'}):
            self.assertRaises(type(error), driver.attach_volume,
                context.get_admin_context(), ci, instance, '/dev/vdb')
        guest.attach_device.assert_called_once()
        if incomplete:
            driver._disconnect_volume.assert_not_called()
        else:
            driver._disconnect_volume.assert_called_once_with(
                mock.ANY, ci, instance, encryption=None)

    def test_attach_fixed_incomplete_cannot_start_disconnect_compensation(self):
        self.attach_consequence(True)

    def test_attach_ordinary_failure_keeps_disconnect_compensation(self):
        self.attach_consequence(False)

    def lxc_connect_consequence(self, incomplete):
        import contextlib
        from types import SimpleNamespace
        from nova.virt.libvirt import driver as libvirt_driver
        driver = self.driver()
        self.flags(virt_type='lxc', group='libvirt')
        driver.virtapi = mock.Mock()
        driver.virtapi.wait_for_instance_event.return_value = contextlib.nullcontext()
        driver.plug_vifs = mock.Mock()
        error = (exception.OrdinaryNVMeConsumerIncomplete() if incomplete
                 else test.TestingException())
        driver._connect_volume = mock.Mock(side_effect=error)
        driver._cleanup = mock.Mock()
        driver._create_domain_cleanup_lxc = mock.Mock()
        instance = SimpleNamespace(uuid=uuids.instance, image_meta={})
        ci = dict(driver_volume_type='nvmeof', data={})
        mapping = dict(block_device_mapping=[dict(boot_index=0, connection_info=ci)])
        with mock.patch.object(libvirt_driver.libvirt_utils, 'get_instance_path', return_value='/unused/instance'), \
                mock.patch.object(libvirt_driver.fileutils, 'ensure_tree') as directory:
            self.assertRaises(type(error), driver._create_guest_with_network,
                context.get_admin_context(), '<domain/>', instance, [], mapping)
            directory.assert_not_called()
        driver._connect_volume.assert_called_once_with(mock.ANY, ci, instance)
        driver._create_domain_cleanup_lxc.assert_not_called()
        if incomplete:
            driver._cleanup.assert_not_called()
        else:
            driver._cleanup.assert_called_once()

    def test_lxc_root_connect_incomplete_cannot_start_guest_cleanup(self):
        self.lxc_connect_consequence(True)

    def test_lxc_root_connect_ordinary_error_keeps_guest_cleanup(self):
        self.lxc_connect_consequence(False)

    def test_non_nvme_common_entries_keep_existing_driver_without_nvme_authority(self):
        from types import SimpleNamespace
        driver = self.driver()
        driver._host = mock.Mock()
        driver._host.get_guest.return_value.get_power_state.return_value = 5
        backend = mock.Mock()
        backend.extend_volume.return_value = 4096
        driver._get_volume_driver = mock.Mock(return_value=backend)
        driver._attach_encryptor, driver._detach_encryptor = mock.Mock(), mock.Mock()
        ci = dict(driver_volume_type='fibre_channel', serial=uuids.volume, data={})
        instance = SimpleNamespace(uuid=uuids.instance)
        driver._connect_volume(None, ci, instance)
        driver._disconnect_volume(None, ci, instance)
        driver.extend_volume(None, ci, instance, 4096)
        backend.connect_volume.assert_called_once_with(ci, instance)
        backend.disconnect_volume.assert_called_once_with(ci, instance, force=False)
        backend.extend_volume.assert_called_once_with(ci, instance, 4096)
        driver._attach_encryptor.assert_called_once_with(None, ci, None)
        driver._detach_encryptor.assert_called_once_with(None, ci, encryption=None, destroy_secrets=True)
        driver._host._ordinary_nvme_guard.consumer.assert_not_called()

    def test_delete_cleanup_stops_at_incomplete_disconnect(self):
        driver = self.driver()
        driver._get_vpmems = mock.Mock(return_value=[])
        driver._disconnect_volume = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        driver._undefine_domain = mock.Mock()
        driver._cleanup_ephemeral_encryption_secrets = mock.Mock()
        instance = mock.Mock(cleaned=False)
        mapping = dict(block_device_mapping=[dict(connection_info={'driver_volume_type': 'nvmeof'})])
        with mock.patch('nova.virt.libvirt.driver.crypto.delete_vtpm_secret') as tpm:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                driver._cleanup, context.get_admin_context(), instance, [], mapping,
                destroy_vifs=False, cleanup_instance_disks=True)
            tpm.assert_not_called()
        driver._undefine_domain.assert_not_called()
        driver._cleanup_ephemeral_encryption_secrets.assert_not_called()

    def test_post_live_migration_stops_before_second_disconnect(self):
        driver = self.driver()
        driver._disconnect_volume = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        mappings = dict(block_device_mapping=[dict(connection_info={'serial': uuids.volume}),
            dict(connection_info={'serial': uuids.second_volume})])
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            driver.post_live_migration, context.get_admin_context(), mock.sentinel.instance, mappings)
        self.assertEqual(1, driver._disconnect_volume.call_count)

    def test_post_live_migration_normal_error_keeps_legacy_continuation(self):
        driver = self.driver()
        driver._disconnect_volume = mock.Mock(side_effect=[test.TestingException(), None])
        mappings = dict(block_device_mapping=[dict(connection_info={'serial': uuids.volume}),
            dict(connection_info={'serial': uuids.second_volume})])
        driver.post_live_migration(context.get_admin_context(), mock.sentinel.instance, mappings)
        self.assertEqual(2, driver._disconnect_volume.call_count)

    def live_monitor_failure(self, incomplete):
        from nova.virt.libvirt import driver as libvirt_driver
        driver = self.driver()
        driver._host = mock.Mock()
        driver.active_migrations = {}
        error = (exception.OrdinaryNVMeConsumerIncomplete() if incomplete
                 else test.TestingException())
        driver._live_migration_monitor = mock.Mock(side_effect=error)
        driver.live_migration_abort = mock.Mock()
        instance = objects.Instance(uuid=uuids.instance)
        data = mock.Mock(block_migration=False)
        with mock.patch.object(libvirt_driver.utils, 'spawn'), \
                mock.patch.object(libvirt_driver.time, 'sleep'):
            self.assertRaises(type(error), driver._live_migration,
                context.get_admin_context(), instance, 'dest', mock.Mock(),
                mock.Mock(), False, data)
        if incomplete:
            driver.live_migration_abort.assert_not_called()
        else:
            driver.live_migration_abort.assert_called_once_with(instance)

    def test_live_monitor_incomplete_does_not_abort_completed_transfer(self):
        self.live_monitor_failure(True)

    def test_live_monitor_normal_failure_preserves_abort(self):
        self.live_monitor_failure(False)


class MigrationUncertaintyTest(test.NoDBTestCase):
    def source_resize(self, incomplete):
        from nova.virt import fake
        compute = object.__new__(manager.ComputeManager)
        compute.driver = fake.FakeDriver(None)
        compute.host = 'source'
        compute._revert_allocation = mock.Mock()
        error = (exception.OrdinaryNVMeConsumerIncomplete() if incomplete
                 else test.TestingException())
        compute._resize_instance = mock.Mock(side_effect=error)
        compute._instance_update = mock.Mock()
        instance = objects.Instance(uuid=uuids.instance, task_state='resize_migrating')
        migration = mock.Mock()
        with mock.patch.object(objects.InstanceActionEvent, 'event_start'), \
                mock.patch.object(objects.InstanceActionEvent, 'event_finish_with_failure'), \
                mock.patch.object(utils, 'add_instance_fault_from_exc'), \
                mock.patch.object(exception_wrapper, '_emit_legacy_exception_notification'), \
                mock.patch.object(exception_wrapper, '_emit_versioned_exception_notification'):
            self.assertRaises(type(error), compute.resize_instance,
                context.get_admin_context(), instance, {}, migration,
                mock.sentinel.flavor, False, None)
        compute._resize_instance.assert_called_once()
        if incomplete:
            compute._revert_allocation.assert_not_called()
        else:
            self.assertEqual(1, compute._revert_allocation.call_count)

    def test_source_resize_incomplete_preserves_allocation(self):
        self.source_resize(True)

    def test_source_resize_normal_failure_reverts_allocation(self):
        self.source_resize(False)

    def remote_disconnect(self, incomplete):
        compute = object.__new__(manager.ComputeManager)
        compute.compute_rpcapi = mock.Mock()
        error = (exception.OrdinaryNVMeConsumerIncomplete() if incomplete
                 else test.TestingException())
        compute.compute_rpcapi.remove_volume_connection.side_effect = [error, None]
        bdms = [mock.Mock(volume_id=uuids.volume), mock.Mock(volume_id=uuids.second_volume)]
        args = (context.get_admin_context(), 'dest', bdms,
                objects.Instance(uuid=uuids.instance))
        if incomplete:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                compute._remove_remote_volume_connections, *args)
            self.assertEqual(1, compute.compute_rpcapi.remove_volume_connection.call_count)
        else:
            compute._remove_remote_volume_connections(*args)
            self.assertEqual(2, compute.compute_rpcapi.remove_volume_connection.call_count)

    def test_remote_disconnect_incomplete_stops_rollback(self):
        self.remote_disconnect(True)

    def test_remote_disconnect_normal_error_keeps_continuation(self):
        self.remote_disconnect(False)

    def test_migration_context_preserves_status_on_incomplete(self):
        migration = mock.Mock(status='migrating')
        def run():
            with manager.errors_out_migration_ctxt(migration):
                raise exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        self.assertEqual('migrating', migration.status)
        migration.save.assert_not_called()

    def test_instance_error_context_preserves_incomplete(self):
        compute = object.__new__(manager.ComputeManager)
        compute._set_instance_obj_error_state = mock.Mock()
        compute._instance_update = mock.Mock()
        instance = objects.Instance(uuid=uuids.instance, vm_state='active', task_state='resize_migrating')
        def run():
            with compute._error_out_instance_on_exception(context.get_admin_context(), instance):
                raise exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        compute._set_instance_obj_error_state.assert_not_called()
        compute._instance_update.assert_not_called()
        self.assertEqual(('active', 'resize_migrating'), (instance.vm_state, instance.task_state))

    def test_normal_error_contexts_keep_existing_error_updates(self):
        compute = object.__new__(manager.ComputeManager)
        compute._set_instance_obj_error_state = mock.Mock()
        migration = mock.Mock(status='migrating')
        instance = objects.Instance(uuid=uuids.instance)
        def run():
            with manager.errors_out_migration_ctxt(migration), \
                    compute._error_out_instance_on_exception(context.get_admin_context(), instance):
                raise test.TestingException()
        self.assertRaises(test.TestingException, run)
        self.assertEqual('error', migration.status)
        migration.save.assert_called_once_with()
        compute._set_instance_obj_error_state.assert_called_once_with(instance)


class MigrationFlowTest(test.NoDBTestCase):
    def compute(self):
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        for name in ('driver', 'network_api', 'volume_api', 'reportclient', 'compute_rpcapi'):
            setattr(compute, name, mock.Mock())
        compute._validate_instance_group_policy = mock.Mock()
        compute._notify_about_instance_usage = mock.Mock()
        for owner, name in ((objects.InstanceActionEvent, 'event_start'),
                            (objects.InstanceActionEvent, 'event_finish_with_failure'),
                            (utils, 'add_instance_fault_from_exc'),
                            (utils, 'notify_about_instance_action'),
                            (exception_wrapper, '_emit_legacy_exception_notification'),
                            (exception_wrapper, '_emit_versioned_exception_notification')):
            patcher = mock.patch.object(owner, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        return compute

    def instance(self):
        return objects.Instance(uuid=uuids.instance, project_id=uuids.project,
            user_id=uuids.user, host='source', node='source-node',
            vm_state='active', task_state='migrating')

    def terminate_failure(self, incomplete):
        compute, instance = self.compute(), self.instance()
        instance.task_state = 'deleting'
        error = (exception.OrdinaryNVMeConsumerIncomplete() if incomplete
                 else test.TestingException())
        compute._delete_instance = mock.Mock(side_effect=error)
        compute._set_instance_obj_error_state = mock.Mock()
        compute._instance_update = mock.Mock()
        self.assertRaises(type(error), compute.terminate_instance,
            context.get_admin_context(), instance, [])
        if incomplete:
            compute._set_instance_obj_error_state.assert_not_called()
            compute._instance_update.assert_not_called()
        else:
            compute._set_instance_obj_error_state.assert_called_once_with(instance)
            self.assertEqual(1, compute._instance_update.call_count)

    def test_terminate_incomplete_preserves_instance_state(self):
        self.terminate_failure(True)

    def test_terminate_normal_error_preserves_error_update(self):
        self.terminate_failure(False)

    def destination_pre_live(self, incomplete):
        error_type = exception.OrdinaryNVMeConsumerIncomplete if incomplete else test.TestingException
        compute, instance = self.compute(), self.instance()
        bdm = mock.Mock(is_volume=True, attachment_id=uuids.old_attachment,
            volume_id=uuids.volume, instance_uuid=instance.uuid, device_name='/dev/vdb')
        driver_bdm = mock.Mock()
        compute.volume_api.attachment_create.return_value = {'id': uuids.new_attachment}
        compute._get_instance_block_device_info = mock.Mock(return_value={
            'block_device_mapping': [driver_bdm]})
        compute.driver.pre_live_migration.side_effect = error_type()
        data = objects.LibvirtLiveMigrateData()
        with mock.patch.object(objects.BlockDeviceMappingList, 'get_by_instance_uuid', return_value=[bdm]):
            self.assertRaises(error_type,
                compute.pre_live_migration, context.get_admin_context(), instance, None, data)
        driver_bdm.save.assert_not_called()
        compute.volume_api.attachment_complete.assert_not_called()
        if incomplete:
            driver_bdm.driver_detach.assert_not_called()
            compute.volume_api.attachment_delete.assert_not_called()
            self.assertEqual(uuids.new_attachment, bdm.attachment_id)
            bdm.save.assert_called_once_with()
        else:
            self.assertEqual(1, driver_bdm.driver_detach.call_count)
            compute.volume_api.attachment_delete.assert_called_once_with(mock.ANY, uuids.new_attachment)
            self.assertEqual(uuids.old_attachment, bdm.attachment_id)
            self.assertEqual(2, bdm.save.call_count)
        self.assertEqual(('source', 'source-node', 'migrating'),
                         (instance.host, instance.node, instance.task_state))

    def test_destination_pre_live_keeps_new_attachment_after_incomplete(self):
        self.destination_pre_live(True)

    def test_destination_pre_live_ordinary_error_keeps_rollback(self):
        self.destination_pre_live(False)

    def test_source_pre_live_does_not_rollback_remote_incomplete(self):
        import contextlib
        compute, instance = self.compute(), self.instance()
        compute._get_neutron_events_for_live_migration = mock.Mock(return_value=[])
        compute._cleanup_pre_live_migration = mock.Mock()
        compute.virtapi = mock.Mock(spec=manager.ComputeVirtAPI)
        compute.virtapi.wait_for_instance_event.return_value = contextlib.nullcontext()
        compute.compute_rpcapi.pre_live_migration.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute._do_pre_live_migration_from_source, context.get_admin_context(), 'dest',
            instance, False, objects.Migration(), objects.LibvirtLiveMigrateData(), [])
        compute._cleanup_pre_live_migration.assert_not_called()

    def test_finish_resize_keeps_source_allocation_after_incomplete(self):
        compute, instance = self.compute(), self.instance()
        compute._finish_resize_helper = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        compute._delete_allocation_after_move = mock.Mock()
        migration = objects.Migration(status='post-migrating', source_compute='source')
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute.finish_resize, context.get_admin_context(), None, {}, instance, migration, None)
        compute._delete_allocation_after_move.assert_not_called()
        self.assertEqual('post-migrating', migration.status)

    def test_unshelve_incomplete_preserves_allocation_and_connections(self):
        from nova.compute import claims
        compute, instance = self.compute(), self.instance()
        instance.image_ref = uuids.image
        instance.key_data = None
        instance.auto_disk_config = False
        compute._prep_block_device = mock.Mock(return_value={})
        compute._get_request_group_mapping = mock.Mock(return_value={})
        compute._terminate_volume_connections = mock.Mock()
        compute._nil_out_instance_obj_host_and_node = mock.Mock()
        compute.rt = mock.Mock()
        claim = claims.NopClaim()
        claim.abort = mock.Mock()
        compute.rt.instance_claim.return_value = claim
        compute.driver.spawn.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        with mock.patch.object(objects.BlockDeviceMappingList, 'get_by_instance_uuid', return_value=[]), \
                mock.patch.object(instance, 'save'):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                compute._unshelve_instance, context.get_admin_context(), instance,
                {'id': uuids.image}, {}, 'dest-node', None, [])
        compute.reportclient.delete_allocation_for_instance.assert_not_called()
        compute._terminate_volume_connections.assert_not_called()
        compute._nil_out_instance_obj_host_and_node.assert_not_called()
        claim.abort.assert_not_called()
        self.assertEqual(('source', 'source-node', 'spawning'),
                         (instance.host, instance.node, instance.task_state))

    def test_snapshot_destination_spawn_incomplete_does_not_rollback(self):
        compute, instance = self.compute(), self.instance()
        instance.system_metadata = {'old_vm_state': 'active'}
        compute._prep_block_device = mock.Mock(return_value={})
        compute._remove_volume_connection = mock.Mock()
        compute.driver.spawn.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        migration = objects.Migration(source_compute='source', dest_compute='dest')
        bdm = mock.Mock(is_volume=True, volume_id=uuids.volume)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute._finish_snapshot_based_resize_at_dest_spawn,
            context.get_admin_context(), instance, migration, objects.ImageMeta(), [bdm])
        compute.network_api.migrate_instance_start.assert_not_called()
        compute._remove_volume_connection.assert_not_called()

    def test_root_detach_incomplete_does_not_roll_cinder_state(self):
        compute, instance = self.compute(), self.instance()
        bdm = mock.Mock(volume_id=uuids.volume, device_name='/dev/vdb', connection_info='{}')
        compute.driver.detach_volume.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute._detach_root_volume, context.get_admin_context(), instance, bdm)
        compute.volume_api.roll_detaching.assert_not_called()

    def test_snapshot_rollback_incomplete_stops_next_volume(self):
        compute, instance = self.compute(), self.instance()
        instance.system_metadata = {'old_vm_state': 'active'}
        compute._prep_block_device = mock.Mock(return_value={})
        compute._remove_volume_connection = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        compute.driver.spawn.side_effect = test.TestingException()
        migration = objects.Migration(source_compute='source', dest_compute='dest')
        bdms = [mock.Mock(is_volume=True, volume_id=value) for value in (uuids.volume, uuids.second_volume)]
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute._finish_snapshot_based_resize_at_dest_spawn,
            context.get_admin_context(), instance, migration, objects.ImageMeta(), bdms)
        self.assertEqual(1, compute._remove_volume_connection.call_count)

    def test_swap_incomplete_skips_cinder_error_and_finally_cleanup(self):
        from nova.compute import storage_mutation
        compute, instance = self.compute(), self.instance()
        bdm = objects.BlockDeviceMapping(device_name='/dev/vdb', attachment_id=None)
        compute._init_volume_connection = mock.Mock(return_value=(
            {'serial': uuids.volume}, {'serial': uuids.second_volume}))
        compute.driver.swap_volume.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        with mock.patch.object(storage_mutation, 'reject_untracked'), \
                mock.patch.object(utils, 'notify_about_volume_swap'):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                compute._swap_volume, context.get_admin_context(), instance, bdm, {},
                uuids.volume, {'id': uuids.second_volume}, 1024, None, True)
        self.assertEqual([], compute.volume_api.mock_calls)

    def test_rebuild_incomplete_keeps_evacuated_allocation(self):
        compute, instance = self.compute(), self.instance()
        compute.rt = mock.Mock()
        compute._set_migration_status = mock.Mock()
        compute._set_instance_obj_error_state = mock.Mock()
        compute._do_rebuild_instance_with_claim = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        compute._notify_instance_rebuild_error = mock.Mock()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute.rebuild_instance, context.get_admin_context(), instance,
            orig_image_ref=None, image_ref=None, injected_files=[], new_pass=None,
            orig_sys_metadata={}, bdms=[], recreate=False, on_shared_storage=True,
            preserve_ephemeral=False, migration=objects.Migration(),
            scheduled_node='source-node', limits={}, request_spec=None, accel_uuids=[])
        compute.rt.delete_allocation_for_evacuated_instance.assert_not_called()
        compute._set_migration_status.assert_not_called()
        compute._notify_instance_rebuild_error.assert_not_called()
        compute._set_instance_obj_error_state.assert_not_called()

    def test_snapshot_revert_incomplete_does_not_complete_attachments(self):
        compute, instance = self.compute(), self.instance()
        instance.system_metadata = {'old_vm_state': 'active'}
        compute._revert_instance_flavor_host_node = mock.Mock()
        compute._revert_allocation = mock.Mock()
        compute._update_volume_attachments = mock.Mock()
        compute._get_instance_block_device_info = mock.Mock(return_value={})
        compute._complete_volume_attachments = mock.Mock()
        compute.driver.finish_revert_migration.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        migration = objects.Migration(source_compute='source', dest_compute='dest', status='reverting')
        with mock.patch.object(instance, 'get_bdms', return_value=[]):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                compute._finish_revert_snapshot_based_resize_at_source,
                context.get_admin_context(), instance, migration)
        compute._complete_volume_attachments.assert_not_called()
        self.assertEqual('reverting', migration.status)

    def test_snapshot_revert_outer_incomplete_retains_stashed_flavor(self):
        compute, instance = self.compute(), self.instance()
        compute._finish_revert_snapshot_based_resize_at_source = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        compute._set_instance_obj_error_state = mock.Mock()
        compute._delete_stashed_flavor_info = mock.Mock()
        migration = objects.Migration(status='reverting')
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute.finish_revert_snapshot_based_resize_at_source,
            context.get_admin_context(), instance, migration)
        compute._delete_stashed_flavor_info.assert_not_called()
        compute._set_instance_obj_error_state.assert_not_called()
        self.assertEqual('reverting', migration.status)

    def test_finish_revert_incomplete_keeps_stashed_flavor(self):
        compute = self.compute()
        compute._finish_revert_resize = mock.Mock(side_effect=exception.OrdinaryNVMeConsumerIncomplete())
        compute._delete_stashed_flavor_info = mock.Mock()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            compute.finish_revert_resize, context.get_admin_context(),
            self.instance(), mock.Mock(), None)
        compute._delete_stashed_flavor_info.assert_not_called()

    def test_finish_resize_incomplete_keeps_selected_flavor(self):
        compute, instance = self.compute(), self.instance()
        instance.system_metadata = {}
        instance.flavor = objects.Flavor(id=1, root_gb=1, swap=0, ephemeral_gb=0)
        instance.new_flavor = objects.Flavor(id=2, root_gb=2, swap=0, ephemeral_gb=0)
        selected = instance.new_flavor
        compute._set_instance_info = mock.Mock(side_effect=lambda inst, flavor: setattr(inst, 'flavor', flavor))
        compute._get_request_group_mapping = mock.Mock(return_value={})
        compute._send_finish_resize_notifications = mock.Mock()
        compute._update_volume_attachments = mock.Mock()
        compute._get_instance_block_device_info = mock.Mock(return_value={})
        compute._complete_volume_attachments = mock.Mock()
        compute.reportclient.get_allocs_for_consumer.return_value = {'allocations': {}}
        compute.driver.finish_migration.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        migration = objects.Migration(old_instance_type_id=1, new_instance_type_id=2, dest_compute='dest')
        with mock.patch.object(instance, 'apply_migration_context'), mock.patch.object(instance, 'save'):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                compute._finish_resize, context.get_admin_context(), instance, migration,
                {}, objects.ImageMeta(), [], None)
        compute._set_instance_info.assert_called_once_with(instance, selected)
        self.assertIs(selected, instance.flavor)
        compute._complete_volume_attachments.assert_not_called()


class ConfirmResizeConsequenceTest(test.NoDBTestCase):
    compute = MigrationFlowTest.compute
    instance = MigrationFlowTest.instance

    def confirm(self, outcome):
        from eventlet import timeout
        compute, instance = self.compute(), self.instance()
        migration = objects.Migration(id=7, status='finished', dest_compute='dest')
        error = (exception.OrdinaryNVMeConsumerIncomplete() if outcome == 'incomplete'
                 else test.TestingException() if outcome == 'error' else None)
        compute._confirm_resize = mock.Mock(side_effect=error)
        compute._delete_allocation_after_move = mock.Mock()
        compute._delete_scheduler_instance_info = mock.Mock()
        compute._delete_stashed_flavor_info = mock.Mock()
        compute._set_instance_obj_error_state = mock.Mock()
        with timeout.Timeout(5), mock.patch.object(objects.Instance, 'get_by_uuid', return_value=instance), \
                mock.patch.object(migration, 'save') as save:
            if error is not None:
                self.assertRaises(type(error), compute.confirm_resize,
                    context.get_admin_context(), instance, migration)
            else:
                compute.confirm_resize(context.get_admin_context(), instance, migration)
            if outcome == 'incomplete':
                for leaf in (compute._delete_allocation_after_move,
                             compute._delete_scheduler_instance_info,
                             compute._delete_stashed_flavor_info,
                             compute._set_instance_obj_error_state, save):
                    leaf.assert_not_called()
                self.assertEqual('finished', migration.status)
                self.assertEqual('migrating', instance.task_state)
            else:
                compute._delete_allocation_after_move.assert_called_once()
                compute._delete_scheduler_instance_info.assert_called_once()
                compute._delete_stashed_flavor_info.assert_called_once()

    def test_actual_confirm_incomplete_preserves_allocations_and_stashed_resources(self):
        self.confirm('incomplete')

    def test_actual_confirm_ordinary_error_keeps_cleanup(self):
        self.confirm('error')

    def test_actual_confirm_success_keeps_cleanup(self):
        self.confirm('success')


class ConfirmSnapshotConsequenceTest(test.NoDBTestCase):
    compute = MigrationFlowTest.compute
    instance = MigrationFlowTest.instance

    def confirm(self, outcome):
        from eventlet import timeout
        from types import SimpleNamespace
        from nova.compute import ordinary_nvme_readiness as readiness
        from nova.virt import fake
        compute, instance = self.compute(), self.instance()
        compute.driver = fake.FakeDriver(None)
        peer_context = context.get_admin_context()
        peer_cell = SimpleNamespace(uuid=uuids.target_cell)
        # This NoDB consequence test supplies only the readonly observations.
        # The real receiver guard, reply validation and reporting remain live;
        # two-cell routing/current-row evidence is tested in crosscell.py.
        observation = ('dest', [], peer_context, peer_cell, ('stable-observation',))
        compute.compute_rpcapi.query_ordinary_nvme_instance.return_value = dict(
            version=1, host='dest', cell_uuid=peer_cell.uuid,
            instance_uuid=instance.uuid, project_id=instance.project_id,
            profile='other', pending=False)
        migration = objects.Migration(id=7, status='confirming', dest_compute='dest')
        error = (exception.OrdinaryNVMeConsumerIncomplete() if outcome == 'incomplete'
                 else test.TestingException() if outcome == 'error' else None)
        compute._confirm_snapshot_based_resize_at_source = mock.Mock(side_effect=error)
        compute._delete_allocation_after_move = mock.Mock()
        compute._set_instance_obj_error_state = mock.Mock()
        with timeout.Timeout(5), mock.patch.object(migration, 'save') as save, \
                mock.patch.object(readiness, '_prior', return_value=uuids.source_cell) as prior, \
                mock.patch.object(readiness, '_crosscell_current', return_value=observation) as current:
            if error is not None:
                self.assertRaises(type(error), compute.confirm_snapshot_based_resize_at_source,
                    context.get_admin_context(), instance, migration)
            else:
                compute.confirm_snapshot_based_resize_at_source(
                    context.get_admin_context(), instance, migration)
            compute._confirm_snapshot_based_resize_at_source.assert_called_once()
            self.assertEqual(2, prior.call_count)
            self.assertEqual(2, current.call_count)
            compute.compute_rpcapi.query_ordinary_nvme_instance.assert_called_once_with(
                peer_context, 'dest', 1, instance.uuid, instance.project_id, peer_cell.uuid)
            if outcome == 'incomplete':
                compute._delete_allocation_after_move.assert_not_called()
                compute._set_instance_obj_error_state.assert_not_called()
                save.assert_not_called()
                self.assertEqual('confirming', migration.status)
            else:
                compute._delete_allocation_after_move.assert_called_once()

    def test_actual_snapshot_confirm_incomplete_preserves_allocation(self):
        self.confirm('incomplete')

    def test_actual_snapshot_confirm_ordinary_error_keeps_cleanup(self):
        self.confirm('error')

    def test_actual_snapshot_confirm_success_keeps_cleanup(self):
        self.confirm('success')


class CompletedTransferTest(test.NoDBTestCase):
    """Actual completed-transfer callback, with external services faked."""

    compute = MigrationFlowTest.compute
    instance = MigrationFlowTest.instance

    def transfer(self, failure=None, through_outer=False):
        compute, instance = self.compute(), self.instance()
        compute.host = 'source'
        ctx = context.get_admin_context()
        instance._context = ctx
        instance.progress = 42
        instance.compute_id = 11
        instance.old_flavor = objects.Flavor(id=1)
        instance.new_flavor = objects.Flavor(id=1)
        old_resources = objects.ResourceList(objects=[objects.Resource(
            provider_uuid=uuids.source_provider, resource_class='CUSTOM_PMEM',
            identifier='source-resource')])
        new_resources = objects.ResourceList(objects=[objects.Resource(
            provider_uuid=uuids.dest_provider, resource_class='CUSTOM_PMEM',
            identifier='dest-resource')])
        instance.resources = old_resources
        instance.migration_context = objects.MigrationContext(
            instance_uuid=instance.uuid, migration_id=7,
            old_resources=old_resources, new_resources=new_resources)
        migration = objects.Migration(id=7, uuid=uuids.migration,
            instance_uuid=instance.uuid, source_compute='source',
            source_node='source-node', dest_compute='dest', dest_node='dest-node',
            status='running')
        data = objects.LibvirtLiveMigrateData(migration=migration)
        compute._get_compute_info = mock.Mock(return_value=objects.ComputeNode(
            id=22, host='dest', hypervisor_hostname='dest-node'))
        compute._get_instance_block_device_info = mock.Mock(return_value={})
        compute.driver.post_live_migration.side_effect = exception.OrdinaryNVMeConsumerIncomplete()
        compute._post_live_migration_remove_source_vol_connections = mock.Mock()
        compute._delete_allocation_after_move = mock.Mock()
        compute._set_instance_obj_error_state = mock.Mock()
        compute.rt = mock.Mock()
        saved = []
        def save(selected, **kwargs):
            saved.append(selected.obj_clone())
            if failure == 'save':
                raise RuntimeError('PRIVATE-SAVE-CANARY')
        if failure == 'lookup':
            compute._get_compute_info.side_effect = RuntimeError('PRIVATE-LOOKUP-CANARY')
        if failure == 'node':
            compute._get_compute_info.return_value.hypervisor_hostname = 'foreign-node'
        if failure == 'migration':
            instance.migration_context.migration_id = 8
        if failure == 'compute_id':
            migration.dest_compute_id = 23
        if failure == 'instance':
            migration.instance_uuid = uuids.foreign_instance
        with mock.patch.object(objects.Instance, 'get_network_info', return_value=[]), \
                mock.patch.object(objects.Instance, 'save', new=save), \
                mock.patch.object(objects.Instance, 'drop_migration_context') as drop, \
                mock.patch.object(objects.Instance, 'refresh') as refresh, \
                mock.patch.object(objects.Migration, 'save'), \
                mock.patch.object(objects.BlockDeviceMappingList, 'get_by_instance_uuid', return_value=[]):
            if through_outer:
                compute._waiting_live_migrations = {instance.uuid: (migration, None)}
                compute._do_pre_live_migration_from_source = mock.Mock(return_value=data)
                def completed(context, selected, dest, post, rollback, block, migrate_data):
                    post(context, selected, dest, block, migrate_data)
                compute.driver.live_migration.side_effect = completed
                operation = lambda: compute._do_live_migration(ctx, 'dest', instance, False, migration, data)
            else:
                operation = lambda: compute._post_live_migration_update_host(
                    ctx, instance, 'dest', migrate_data=data, source_bdms=[])
            error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, operation)
            self.assertNotIn('CANARY', str(error))
            drop.assert_not_called()
            refresh.assert_not_called()
        compute._post_live_migration_remove_source_vol_connections.assert_not_called()
        compute.rt.free_pci_device_allocations_for_instance.assert_not_called()
        compute._delete_allocation_after_move.assert_not_called()
        compute.compute_rpcapi.post_live_migration_at_destination.assert_not_called()
        compute._set_instance_obj_error_state.assert_not_called()
        self.assertEqual('running', migration.status)
        self.assertEqual(('migrating', 42), (instance.task_state, instance.progress))
        self.assertNotIn('PRIVATE-', self.stdlog.logger.output)
        if failure:
            self.assertEqual(('source', 'source-node', 11),
                (instance.host, instance.node, instance.compute_id))
            self.assertEqual(1 if failure == 'save' else 0, len(saved))
        else:
            self.assertEqual(1, len(saved))
            self.assertEqual(('dest', 'dest-node', 22),
                (saved[0].host, saved[0].node, saved[0].compute_id))
            self.assertEqual(instance.migration_context.obj_to_primitive(), saved[0].migration_context.obj_to_primitive())
            self.assertEqual(new_resources.obj_to_primitive(), saved[0].resources.obj_to_primitive())
            self.assertEqual(old_resources.obj_to_primitive(), saved[0].migration_context.old_resources.obj_to_primitive())
        return instance, saved, migration

    def test_completed_transfer_retains_source_context_and_publishes_destination(self):
        self.transfer()

    def test_completed_transfer_lookup_failure_retains_original(self):
        self.transfer('lookup')

    def test_completed_transfer_foreign_node_is_not_published(self):
        self.transfer('node')

    def test_completed_transfer_context_mismatch_is_not_published(self):
        self.transfer('migration')

    def test_completed_transfer_lost_save_does_not_mutate_original(self):
        self.transfer('save')

    def test_completed_transfer_outer_does_not_set_error_or_clear_task(self):
        self.transfer(through_outer=True)

    def test_retained_context_feeds_actual_resource_inventory(self):
        from collections import defaultdict
        from nova.compute import resource_tracker
        from nova.pci import manager as pci_manager
        instance, saved, migration = self.transfer()
        migration.instance = saved[0]
        for host, provider, identifier in (
                ('source', uuids.source_provider, 'source-resource'),
                ('dest', uuids.dest_provider, 'dest-resource')):
            rt = object.__new__(resource_tracker.ResourceTracker)
            rt.host = host
            rt.tracked_migrations = {instance.uuid: migration}
            rt.tracked_instances = set()
            rt.assigned_resources = defaultdict(lambda: defaultdict(set))
            rt._populate_assigned_resources(context.get_admin_context(), {})
            self.assertEqual([identifier], [r.identifier for r in
                rt.assigned_resources[provider]['CUSTOM_PMEM']])
        pci = object.__new__(pci_manager.PciDevTracker)
        pci.claims = {instance.uuid: [mock.sentinel.claim]}
        pci.allocations = {instance.uuid: [mock.sentinel.allocation]}
        pci._free_device = mock.Mock()
        pci.clean_usage([], [migration])
        pci._free_device.assert_not_called()
        self.assertIn(instance.uuid, pci.claims)
        self.assertIn(instance.uuid, pci.allocations)

    def test_completed_transfer_published_node_id_mismatch_refuses_save(self):
        self.transfer('compute_id')

    def test_completed_transfer_foreign_migration_instance_refuses_save(self):
        self.transfer('instance')
