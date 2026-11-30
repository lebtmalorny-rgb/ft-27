# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed incomplete consequence through actual task and conductor wrappers."""
from collections import OrderedDict
from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import context, exception, objects, test
from nova.compute import utils
from nova.conductor import manager
from nova.conductor.tasks import cross_cell_migrate as cross, migrate


class CrossCellIncompleteTest(test.NoDBTestCase):
    def chain(self, incomplete):
        ctxt = context.get_admin_context(); ctxt.cell_uuid = uuids.cell
        source = SimpleNamespace(uuid=uuids.instance, _context=ctxt, task_state='resize_migrating',
            vm_state='active', host='source', save=mock.Mock(), refresh=mock.Mock(), instance_type_id=1)
        target = SimpleNamespace(uuid=uuids.instance, task_state='resize_migrated', save=mock.Mock(),
            destroy=mock.Mock(), refresh=mock.Mock())
        migration = SimpleNamespace(dest_compute='dest', source_compute='source',
            status='post-migrating', save=mock.Mock())
        rpc = mock.Mock()
        error = exception.OrdinaryNVMeConsumerIncomplete() if incomplete else test.TestingException()
        rpc.finish_snapshot_based_resize_at_dest.side_effect = error
        finish = cross.FinishResizeAtDestTask(ctxt, target, migration, source, rpc,
                                              None, uuids.image, None)
        finish._copy_latest_fault = mock.Mock(); finish._update_instance_mapping = mock.Mock()
        database = object.__new__(cross.TargetDBSetupTask)
        database._target_cell_instance = target; database.target_ctx = ctxt
        dest = object.__new__(cross.PrepResizeAtDestTask)
        dest.context = ctxt; dest.instance = source
        dest.host_selection = SimpleNamespace(service_host='dest')
        dest._bindings_by_port_id = [uuids.port]
        dest._created_volume_attachment_ids = [uuids.attachment]
        dest.network_api = mock.Mock(); dest.volume_api = mock.Mock()
        before = object.__new__(cross.PrepResizeAtSourceTask)
        before.context = ctxt; before.instance = source; before._image_id = uuids.image
        before.image_api = mock.Mock()
        task = object.__new__(cross.CrossCellMigrationTask)
        task.context = ctxt; task.instance = source; task.source_migration = migration
        task._completed_tasks = OrderedDict((('database', database), ('dest', dest), ('source', before)))
        task._perform_external_api_checks = mock.Mock()
        task._setup_target_cell_db = mock.Mock(return_value=(migration, None))
        task._prep_resize_at_dest = mock.Mock(return_value=migration)
        task._prep_resize_at_source = mock.Mock(return_value=uuids.image)
        task._finish_resize_at_dest = lambda *a: finish.execute()
        outer = object.__new__(migrate.MigrationTask)
        outer.context = ctxt; outer.instance = source; outer._migration = migration
        outer._held_allocations = {'resources': 'fixture'}; outer._source_cn = mock.sentinel.node
        outer._execute = task.execute  # Scheduling leaf replaced; real nested execution/rollback.
        conductor = object.__new__(manager.ComputeTaskManager)
        conductor._get_request_spec_for_cold_migrate = mock.Mock(return_value=mock.Mock())
        conductor._build_cold_migrate_task = mock.Mock(return_value=outer)
        conductor._set_vm_state_and_notify = mock.Mock()
        with mock.patch.object(cross.lun_target, 'refuse_cross_cell'), \
                mock.patch.object(objects.InstanceActionEvent, 'event_start'), \
                mock.patch.object(objects.InstanceActionEvent, 'event_finish_with_failure'), \
                mock.patch.object(utils, 'delete_image') as delete_image, \
                mock.patch.object(migrate, 'revert_allocation_for_migration') as allocation:
            self.assertRaises(type(error), conductor._cold_migrate,
                ctxt, source, SimpleNamespace(id=2), {}, True, None, [])
            if incomplete:
                source.save.assert_not_called(); source.refresh.assert_not_called()
                target.destroy.assert_not_called(); finish._copy_latest_fault.assert_not_called()
                dest.volume_api.attachment_delete.assert_not_called()
                dest.network_api.delete_port_binding.assert_not_called()
                delete_image.assert_not_called(); allocation.assert_not_called()
                conductor._set_vm_state_and_notify.assert_not_called()
                self.assertEqual('resize_migrating', source.task_state)
                self.assertEqual('post-migrating', migration.status)
            else:
                source.save.assert_called_once(); source.refresh.assert_called_once()
                target.destroy.assert_called_once_with(hard_delete=True)
                dest.volume_api.attachment_delete.assert_called_once_with(ctxt, uuids.attachment)
                dest.network_api.delete_port_binding.assert_called_once_with(ctxt, uuids.port, 'dest')
                delete_image.assert_called_once(); allocation.assert_called_once()
                conductor._set_vm_state_and_notify.assert_called_once()
        finish._update_instance_mapping.assert_not_called()

    def test_actual_nested_cross_cell_and_conductor_preserve_incomplete_resources(self):
        self.chain(True)

    def test_ordinary_nested_failure_keeps_existing_rollback(self):
        self.chain(False)

    def test_direct_relevant_rollbacks_preserve_fixed_type_before_any_mutation(self):
        error = exception.OrdinaryNVMeConsumerIncomplete()
        for cls in (cross.TargetDBSetupTask, cross.PrepResizeAtDestTask,
                    cross.PrepResizeAtSourceTask, cross.CrossCellMigrationTask,
                    cross.ConfirmResizeTask, cross.RevertResizeTask, migrate.MigrationTask):
            task = object.__new__(cls)
            caught = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, task.rollback, error)
            self.assertIs(error, caught)
