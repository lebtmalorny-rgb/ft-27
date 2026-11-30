# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Early API refusal over actual cell history; external effects are fake."""
import copy
from unittest import mock

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils

from nova import context, exception, objects, test
from nova.compute import api, device_mutation, storage_contract
from nova.db.main import api as db, models
from nova.tests.unit.db.main import test_ordinary_nvme_attach as incoming
from nova.tests.unit.db.main import test_ordinary_nvme_legacy as legacy
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
from nova.tests.unit.virt.libvirt import test_ordinary_nvme_attach as pure


class LocalDeleteTest(test.TestCase):
    NUMBER_OF_CELLS = 2
    wire = legacy.LegacyDBTest.wire
    binding = incoming.IncomingDBTest.binding
    publish = incoming.IncomingDBTest.publish
    args = incoming.IncomingDBTest.args
    transition = incoming.IncomingDBTest.transition
    mutate_bdm = incoming.IncomingDBTest.mutate_bdm

    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1', binary='nova-compute',
            topic='compute', version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance, project_id='project',
            user_id='user', host='compute1', vm_state='shelved', task_state=None,
            launched_at=timeutils.utcnow(),
            system_metadata={'shelved_image_id': uuids.image}))
        self.cell = bind_test_cell(self, uuids.instance)
        self.request = pure.AttachContractTest.record(self)['request']
        self.request['source_cell_uuid'] = self.cell.uuid
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm,
            instance_uuid=uuids.instance, volume_id=uuids.volume,
            attachment_id=uuids.attachment, device_name='/dev/vdb', disk_bus='virtio',
            source_type='volume', destination_type='volume', device_type='disk',
            connection_info=None))
        self.before = self.binding()
        for key in ('disk_bus', 'device_type', 'tag'):
            self.request['arguments'][key] = self.before[key]
        self.compute_api = api.API()

    def instance(self):
        return objects.Instance.get_by_uuid(self.context, uuids.instance,
                                            expected_attrs=['system_metadata'])

    def test_public_delete_refuses_pending_before_shelved_image_effect(self):
        self.wire()
        record = self.publish()
        self.transition(record, self.before, None)
        self.mutate_bdm(connection_info=jsonutils.dumps(dict(
            driver_volume_type='fibre_channel', data={})))
        events = []
        def image_delete(ctx, image_id):
            events.append(('image', image_id))
            raise exception.OrdinaryNVMeConsumerIncomplete()
        with mock.patch.object(self.compute_api.image_api, 'delete', side_effect=image_delete), \
                mock.patch.object(self.compute_api, '_local_delete', side_effect=lambda *a: events.append('local')):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                              self.compute_api.delete, self.context, self.instance())
        self.assertEqual([], events)
        self.assertIsNone(self.instance().task_state)

    def probe(self):
        return objects.InstanceDeviceMutation.ordinary_nvme_delete_pending(
            self.context, uuids.instance, 'project', self.cell.uuid)

    def reached_image(self, method='delete', expected=True, ctx=None):
        class Reached(BaseException):
            pass
        events = []
        def image_delete(ctx, image_id):
            events.append(('image', image_id))
            raise Reached()
        with mock.patch.object(self.compute_api.image_api, 'delete', side_effect=image_delete):
            self.assertRaises(Reached if expected else exception.OrdinaryNVMeConsumerIncomplete,
                getattr(self.compute_api, method), ctx or self.context, self.instance())
        self.assertEqual([('image', uuids.image)] if expected else [], events)

    def test_closed_reply_distinguishes_pending_from_confirmed_without_writes(self):
        self.wire()
        self.assertEqual(dict(version=1, cell_uuid=self.cell.uuid,
            instance_uuid=uuids.instance, project_id='project', pending=False), self.probe())
        record = self.publish()
        before = objects.InstanceDeviceMutation.get(self.context, record['id'],
            instance_uuid=uuids.instance, project_id='project').obj_to_primitive()
        self.assertTrue(self.probe()['pending'])
        after = objects.InstanceDeviceMutation.get(self.context, record['id'],
            instance_uuid=uuids.instance, project_id='project').obj_to_primitive()
        self.assertEqual(before, after)
        self.transition(record, self.before,
            dict(version=1, completed=True, disposition='not_nvme', protocol='iscsi'))
        self.assertFalse(self.probe()['pending'])
        self.reached_image()

    def test_all_public_delete_entries_refuse_with_removed_bdm_and_both_flags(self):
        self.wire()
        record = self.publish()
        self.transition(record, self.before, None)
        self.mutate_bdm(deleted=1)
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            for method in ('delete', 'soft_delete', 'force_delete'):
                with self.subTest(enabled=enabled, method=method):
                    self.reached_image(method, expected=False)
        self.assertIsNone(self.instance().task_state)

    def test_clear_service81_disabled_preserves_legacy_first_effect_both_flags(self):
        db.service_update(self.context, 1, dict(version=81, disabled=True))
        self.wire()
        for enabled in (False, True):
            self.flags(device_mutation_enabled=enabled, group='compute')
            self.assertFalse(self.probe()['pending'])
            self.reached_image()

    def test_other_instance_pending_does_not_block_selected_instance(self):
        other = copy.deepcopy(self.request)
        other['consumer'].update(instance_uuid=uuids.other_instance, bdm_uuid=uuids.other_bdm,
                                 volume_id=uuids.other_volume, attachment_id=uuids.other_attachment)
        db.instance_create(self.context, dict(uuid=uuids.other_instance, project_id='project',
            host='compute1', vm_state='active', task_state=None))
        db.block_device_mapping_create(self.context, dict(uuid=uuids.other_bdm,
            instance_uuid=uuids.other_instance, volume_id=uuids.other_volume,
            attachment_id=uuids.other_attachment, device_name='/dev/vdb',
            source_type='volume', destination_type='volume', connection_info=None))
        before = storage_contract.bdm_binding(objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.other_volume, uuids.other_instance))
        other['footprint']['keys'] = sorted([['all_host', '*'], ['md_parent', '/dev/md'], ['volume', uuids.other_volume]])
        for key in ('disk_bus', 'device_type', 'tag'):
            other['arguments'][key] = before[key]
        self.wire()
        objects.InstanceDeviceMutation.ordinary_nvme_attach_publish(self.context,
            uuids.other_operation, 'compute1', self.cell.uuid, uuids.executor, other, before)
        self.assertFalse(self.probe()['pending'])
        self.reached_image()

    def test_missing_mapping_null_cell_and_cell0_keep_original_flow_outside_slice(self):
        self.wire()
        mapping = objects.InstanceMapping.get_by_instance_uuid(self.context, uuids.instance)
        mapping.cell_mapping = None; mapping.save()
        self.reached_image()
        mapping.cell_mapping = self.cell_mappings['cell0']; mapping.save()
        self.reached_image()
        mapping.destroy()
        self.reached_image()

    def test_malformed_lost_reply_and_mapping_change_refuse_before_image(self):
        from nova.db.main import ordinary_nvme_delete as reader
        self.wire()
        original = reader.pending
        for mode in ('malformed', 'loss', 'mapping'):
            events = []
            def faulty(*args):
                reply = original(*args)
                events.append('read')
                if mode == 'malformed':
                    reply['pending'] = 0
                elif mode == 'loss':
                    raise TimeoutError('fixed test loss')
                else:
                    mapping = objects.InstanceMapping.get_by_instance_uuid(self.context, uuids.instance)
                    mapping.cell_mapping = self.cell_mappings['cell0']; mapping.save()
                return reply
            with mock.patch.object(reader, 'pending', side_effect=faulty):
                self.reached_image(expected=False)
            self.assertEqual(['read'], events)
            mapping = objects.InstanceMapping.get_by_instance_uuid(self.context, uuids.instance)
            mapping.cell_mapping = self.cell; mapping.save()

    def test_authorization_and_actual_engine_mismatch_refuse(self):
        from nova.db.main import ordinary_nvme_delete as reader
        wrong_project = context.RequestContext('user', 'other')
        self.wire()
        self.reached_image(expected=False, ctx=wrong_project)
        wrong = context.RequestContext.from_dict(self.context.to_dict())
        wrong.db_connection = db.create_context_manager(self.cell_mappings['cell0'].database_connection)
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, reader.pending,
                wrong, uuids.instance, 'project', self.cell.uuid)

    def test_historical_project_and_malformed_pending_record_are_not_clear(self):
        self.wire()
        record = self.publish()
        self.transition(record, self.before,
            dict(version=1, completed=True, disposition='not_nvme', protocol='iscsi'))
        self.assertFalse(self.probe()['pending'])
        for values in (dict(project_id='other'), dict(request='{}')):
            with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.query(models.InstanceDeviceMutation).filter_by(id=record['id']).update(values)
            self.reached_image(expected=False)
            restored = {key: record[key] if key != 'request' else jsonutils.dumps(record[key]) for key in values}
            with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
                with db.get_context_manager(self.context).writer.using(self.context):
                    self.context.session.query(models.InstanceDeviceMutation).filter_by(id=record['id']).update(restored)

    def test_pending_without_current_instance_and_mapping_route_drift_refuses(self):
        from nova.db.main import ordinary_nvme_delete as reader
        self.wire()
        self.publish()
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(dict(deleted=1))
        self.assertTrue(self.probe()['pending'])
        # Same UUID and existing cached manager cannot attest a replaced URL.
        self.cell.database_connection = 'sqlite:////never-opened-delete-route.sqlite'
        self.cell.save()
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, reader.pending,
                self.context, uuids.instance, 'project', self.cell.uuid)

    def test_missing_old_conductor_method_refuses_before_image(self):
        from nova.db.main import ordinary_nvme_delete as reader
        self.wire()
        with mock.patch.object(reader, 'pending', side_effect=AttributeError('old fixed endpoint')):
            self.reached_image(expected=False)

    def test_common_unknown_pending_refuses_actual_public_delete(self):
        from nova.compute import ordinary_nvme_legacy as old
        self.wire()
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume,
                  data=dict(target_nqn='nqn.test:delete', vol_uuid=uuids.namespace))
        request = old.request('connect', uuids.instance, 'project', self.cell.uuid, ci, {})
        record = objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context,
            uuids.operation, 'compute1', self.cell.uuid, uuids.executor, request)
        objects.InstanceDeviceMutation.ordinary_nvme_unknown(self.context,
            record['id'], 'compute1', self.cell.uuid, request['consumer'], record['revision'],
            device_mutation.owner(record), record['phases']['legacy_nvme_connect']['grant'])
        self.mutate_bdm(deleted=1)
        self.reached_image(expected=False)

    def test_swap_unknown_pending_refuses_actual_public_delete(self):
        from nova.tests.unit.virt.libvirt import test_ordinary_nvme_swap as swap
        request = swap.SwapContractTest.record(self)['request']
        request['source_cell_uuid'] = self.cell.uuid
        request['consumer']['old_volume_id'] = uuids.volume
        request['footprint']['keys'] = sorted([['all_host', '*'], ['md_parent', '/dev/md'],
            ['volume', uuids.volume], ['volume', uuids.new_volume]])
        self.wire()
        record = objects.InstanceDeviceMutation.ordinary_nvme_swap_publish(self.context,
            uuids.operation, 'compute1', self.cell.uuid, uuids.executor, request, self.before)
        objects.InstanceDeviceMutation.ordinary_nvme_swap_transition(self.context,
            record['id'], 'compute1', self.cell.uuid, request['consumer'], record['revision'],
            device_mutation.owner(record), record['phases']['legacy_nvme_swap']['grant'], self.before, None)
        self.mutate_bdm(connection_info=jsonutils.dumps(dict(driver_volume_type='iscsi', data={})))
        self.reached_image(expected=False)

    def test_clear_actual_down_host_delete_keeps_legacy_cleanup(self):
        import contextlib
        from nova.compute import utils as compute_utils
        self.wire()
        events = []
        @contextlib.contextmanager
        def notifications(*args, **kwargs):
            yield
        def attachment_delete(ctx, attachment_id):
            self.assertEqual(uuids.attachment, attachment_id)
            events.append('cinder')
        with mock.patch.object(self.compute_api.image_api, 'delete', side_effect=lambda *a: events.append('image')), \
                mock.patch.object(self.compute_api.servicegroup_api, 'service_is_up', return_value=False), \
                mock.patch.object(self.compute_api.network_api, 'deallocate_for_instance', side_effect=lambda *a: events.append('network')), \
                mock.patch.object(self.compute_api.volume_api, 'attachment_delete', side_effect=attachment_delete), \
                mock.patch.object(self.compute_api.placementclient, 'delete_allocation_for_instance', side_effect=lambda *a, **kw: events.append('placement')), \
                mock.patch.object(compute_utils, 'notify_about_instance_delete', new=notifications), \
                mock.patch.object(compute_utils, 'delete_arqs_if_needed', side_effect=lambda *a: events.append('arq')):
            self.compute_api.delete(self.context, self.instance())
        self.assertEqual(['image', 'network', 'cinder', 'arq', 'placement'], events)
        self.assertRaises(exception.InstanceNotFound, self.instance)
        self.assertRaises(exception.VolumeBDMNotFound, self.binding)
        mapping = objects.InstanceMapping.get_by_instance_uuid(self.context, uuids.instance)
        self.assertTrue(mapping.queued_for_delete)
