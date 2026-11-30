# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Incoming current BDM lifetime over serialized conductor calls; fake DB only."""
import copy
from unittest import mock

import fixtures
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import context, exception, objects, test
from nova.compute import device_mutation, ordinary_md_runtime, storage_contract
from nova.compute import ordinary_nvme_attach as contract
from nova.db.main import api as db, models
from nova.tests.unit.db.main import test_ordinary_nvme_legacy as legacy_tests
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
from nova.tests.unit.virt.libvirt import test_ordinary_nvme_attach as pure_tests


class IncomingDBTest(test.TestCase):
    NUMBER_OF_CELLS = 2
    wire = legacy_tests.LegacyDBTest.wire

    def setUp(self):
        super().setUp()
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1', binary='nova-compute', topic='compute',
                                            version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None))
        self.cell = bind_test_cell(self, uuids.instance)
        self.request = pure_tests.AttachContractTest.record(self)['request']
        self.request['source_cell_uuid'] = self.cell.uuid
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm,
            instance_uuid=uuids.instance, volume_id=uuids.volume,
            attachment_id=uuids.attachment, device_name='/dev/vdb', disk_bus='virtio',
            source_type='volume', destination_type='volume', device_type='disk', connection_info=None))
        self.before = self.binding()
        for key in ('disk_bus', 'device_type', 'tag'):
            self.request['arguments'][key] = self.before[key]
        self.ci = dict(driver_volume_type='nvmeof', serial=uuids.volume,
            data=dict(target_nqn='nqn.test:incoming', vol_uuid=uuids.namespace,
                      secret='INCOMING-PRIVATE-CANARY'))

    def binding(self):
        return storage_contract.bdm_binding(objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance))

    def publish(self, token=uuids.operation):
        return objects.InstanceDeviceMutation.ordinary_nvme_attach_publish(self.context,
            token, 'compute1', self.cell.uuid, uuids.executor, self.request, self.before)

    def args(self, record):
        return (self.context, record['id'], 'compute1', self.cell.uuid,
            record['request']['consumer'], record['revision'], device_mutation.owner(record),
            record['phases'][contract.PHASE]['grant'])

    def transition(self, record, before, output):
        return objects.InstanceDeviceMutation.ordinary_nvme_attach_transition(
            *self.args(record), before, output)

    def stage(self, record):
        return objects.InstanceDeviceMutation.ordinary_nvme_attach_stage(
            *self.args(record), self.before, self.ci, 7)

    def test_serialized_incoming_publish_and_not_nvme_leave_bdm_unchanged(self):
        self.wire()
        record = self.publish()
        self.assertEqual('incoming_bdm', record['action_receipts'][contract.KIND]['kind'])
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([(5, 'attach')], [(v['version'], v['slot']) for v in reader.values])
        self.assertRaises(exception.DeviceMutationConflict, self.publish, uuids.second_operation)
        result = self.transition(record, self.before,
            dict(version=1, completed=True, disposition='not_nvme', protocol='iscsi'))
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(self.before, self.binding())
        reader.refresh(); self.assertEqual([], reader.values)

    def test_staged_ci_is_private_and_keeps_owner_until_exact_final_binding(self):
        self.wire()
        record = self.publish()
        result = self.stage(record)
        self.assertEqual({'record', 'binding'}, set(result))
        staged, binding = result['record'], result['binding']
        self.assertEqual('DISPATCHED', staged['phases'][contract.PHASE]['state'])
        self.assertEqual(self.ci, binding['connection_info'])
        self.assertEqual(7, binding['volume_size'])
        self.assertEqual(binding, self.binding())
        self.assertNotIn('INCOMING-PRIVATE-CANARY', jsonutils.dumps(staged))
        self.assertNotIn('connection_info', jsonutils.dumps(staged))
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [v['operation_id'] for v in reader.values])
        self.assertRaises(exception.DeviceMutationConflict, self.stage, staged)
        output = dict(version=1, completed=True, disposition='attached', protocol='nvmeof')
        self.assertRaises(exception.DeviceMutationConflict, self.transition, staged, self.before, output)
        saved = self.transition(staged, binding, output)
        self.assertEqual('CONFIRMED', saved['phases'][contract.PHASE]['state'])
        reader.refresh(); self.assertEqual([], reader.values)
        self.assertRaises(exception.DeviceMutationConflict, self.transition, saved, binding, output)

    def test_stage_loss_or_unknown_never_releases_or_restages(self):
        self.wire()
        record = self.publish()
        staged = self.stage(record)['record']
        saved = self.transition(staged, self.before, None)
        self.assertEqual('UNKNOWN', saved['phases'][contract.PHASE]['state'])
        self.flags(device_mutation_enabled=False, group='compute')
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [v['operation_id'] for v in reader.values])
        self.assertEqual(self.ci, self.binding()['connection_info'])
        self.assertRaises(exception.DeviceMutationConflict, self.stage, saved)

    def mutate_bdm(self, **values):
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.BlockDeviceMapping).filter_by(uuid=uuids.bdm).update(values)

    def test_incoming_requires_current_exact_bdm_not_call_only(self):
        self.wire()
        for change in (dict(deleted=1), dict(attachment_id=uuids.other_attachment),
                       dict(connection_info=jsonutils.dumps(self.ci)), dict(device_name='/dev/vdc')):
            with self.subTest(fields=sorted(change)):
                self.mutate_bdm(**change)
                self.assertRaises(exception.DeviceMutationConflict, self.publish)
                restored = {key: self.before.get(key) for key in change}
                if 'deleted' in restored: restored['deleted'] = 0
                self.mutate_bdm(**restored)
        self.assertEqual([], ordinary_md_runtime.Reader(self.context, 'compute1').values)
        self.assertEqual('DISPATCHED', self.publish()['phases'][contract.PHASE]['state'])

    def test_incoming_missing_moved_deleted_instance_refuses_before_publication(self):
        self.wire()
        for values in (dict(host='destination'), dict(deleted=1), dict(project_id='other')):
            with self.subTest(fields=sorted(values)):
                with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
                    with db.get_context_manager(self.context).writer.using(self.context):
                        self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(values)
                self.assertRaises(exception.DeviceMutationConflict, self.publish)
                with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
                    with db.get_context_manager(self.context).writer.using(self.context):
                        self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(
                            dict(host='compute1', deleted=0, project_id='project'))
        self.assertEqual('DISPATCHED', self.publish()['phases'][contract.PHASE]['state'])

    def test_stale_current_ci_before_stage_and_after_stage_never_confirms(self):
        self.wire()
        record = self.publish()
        changed = copy.deepcopy(self.ci); changed['data']['target_nqn'] = 'nqn.test:other'
        self.mutate_bdm(connection_info=jsonutils.dumps(changed))
        self.assertRaises(exception.DeviceMutationConflict, self.stage, record)
        self.mutate_bdm(connection_info=None)
        result = self.stage(record)
        self.mutate_bdm(connection_info=jsonutils.dumps(changed))
        self.assertRaises(exception.DeviceMutationConflict, self.transition, result['record'], result['binding'],
            dict(version=1, completed=True, disposition='attached', protocol='nvmeof'))
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [v['operation_id'] for v in reader.values])
        saved = self.transition(result['record'], result['binding'], None)
        self.assertEqual('UNKNOWN', saved['phases'][contract.PHASE]['state'])

    def test_stage_and_final_confirmation_require_current_generation(self):
        self.wire()
        record = self.publish()
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
            db.instance_update(self.context, uuids.instance, dict(task_state='deleting'))
        self.assertRaises(exception.DeviceMutationConflict, self.stage, record)
        self.assertRaises(exception.DeviceMutationConflict, self.transition, record, self.before,
            dict(version=1, completed=True, disposition='not_nvme', protocol='rbd'))
        reader = ordinary_md_runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([record['id']], [v['operation_id'] for v in reader.values])

    admit_lun = legacy_tests.LegacyDBTest.admit_lun

    def test_attach_first_excludes_first_lun_at_actual_admission(self):
        self.publish()
        self.assertRaises(exception.LunHotplugConflict, self.admit_lun)

    def test_first_lun_first_excludes_attach_before_discovery(self):
        self.admit_lun()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_all_journal_reads_precede_current_bdm_lock(self):
        from sqlalchemy import event
        engine, sql = db.get_engine(context=self.context), []
        def capture(conn, cursor, statement, parameters, context_, executemany):
            sql.append(statement.lower())
        event.listen(engine, 'before_cursor_execute', capture)
        try:
            self.publish()
        finally:
            event.remove(engine, 'before_cursor_execute', capture)
        barrier = next(i for i, text in enumerate(sql) if text.startswith('update services'))
        own = next(i for i, text in enumerate(sql) if 'from instances' in text)
        peers = [i for i, text in enumerate(sql) if text.startswith('select') and 'from instance_device_mutations' in text]
        bdm = next(i for i, text in enumerate(sql) if 'from block_device_mapping' in text)
        self.assertLess(barrier, own); self.assertLess(own, min(peers)); self.assertLess(max(peers), bdm)

    def secret_peer(self):
        from nova.tests.unit.db.main import test_device_mutation_v2
        db.instance_create(self.context, dict(uuid=uuids.incoming_instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state=None))
        objects.InstanceMapping(self.context, instance_uuid=uuids.incoming_instance,
            project_id='project', cell_mapping=self.cell).create()
        self.mutate_bdm(uuid=uuids.incoming_bdm, instance_uuid=uuids.incoming_instance)
        self.request['consumer'].update(instance_uuid=uuids.incoming_instance, bdm_uuid=uuids.incoming_bdm)
        self.before.update(instance_uuid=uuids.incoming_instance, uuid=uuids.incoming_bdm)
        peer = test_device_mutation_v2.DeviceMutationV2Test('runTest'); peer.context = self.context
        return peer

    def test_secret_first_blocks_incoming_before_discovery(self):
        peer = self.secret_peer(); peer.dispatched(); self.wire()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_incoming_first_blocks_secret_until_exact_non_nvme_release(self):
        peer = self.secret_peer(); self.wire()
        record = self.publish()
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False), \
                mock.patch('nova.objects.base.NovaObject.indirection_api', None):
            self.assertRaises(exception.DeviceMutationConflict, peer.dispatched)
            pending = peer.get()
            self.assertEqual('NOT_SENT', pending['phases']['compute_volume_attach']['state'])
        self.transition(record, self.before, dict(version=1, completed=True, disposition='not_nvme', protocol='nfs'))
        from nova.compute import device_mutation_repository as repository
        saved, grant = repository.dispatch(self.context, pending['id'],
            expected_revision=pending['revision'], owner=device_mutation.owner(pending),
            phase='compute_volume_attach', intent_hash=pending['phases']['compute_volume_attach']['hash'])
        self.assertEqual('DISPATCHED', saved['phases']['compute_volume_attach']['state'])

    def test_provider_serial_remains_private_and_distinct_from_current_volume(self):
        self.ci['data']['volume_id'] = uuids.volume
        self.ci['serial'] = 'provider-original-serial'
        self.wire()
        record = self.publish()
        wrong = copy.deepcopy(self.ci)
        wrong['data']['volume_id'], wrong['serial'] = uuids.foreign_volume, uuids.volume
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_nvme_attach_stage,
            *self.args(record), self.before, wrong, 7)
        result = self.stage(record)
        self.assertEqual('provider-original-serial', result['binding']['connection_info']['serial'])
        self.assertNotIn('provider-original-serial', jsonutils.dumps(result['record']))
        saved = self.transition(result['record'], result['binding'],
            dict(version=1, completed=True, disposition='attached', protocol='nvmeof'))
        self.assertEqual('CONFIRMED', saved['phases'][contract.PHASE]['state'])

    make_guard = legacy_tests.LegacyDBTest.make_guard

    def discover(self, protocol, *, attachment=True, loss=None):
        from nova.compute import ordinary_md_runtime as runtime
        from nova.virt import block_device
        from nova.volume import cinder
        if not attachment:
            self.mutate_bdm(attachment_id=None)
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        obj = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, uuids.instance)
        bdm = block_device.convert_volume(obj)
        guard = self.make_guard()
        request_context = context.RequestContext(user_id='user', project_id='project',
            auth_token='INCOMING-REQUEST-CANARY', is_admin=False).elevated()
        api = cinder.API()
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        call = guard.attach(request_context, guard._driver, instance, bdm, api)
        volume = dict(id=uuids.volume, size=7, multiattach=False)
        from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
        connector, collector_events = ordinary_connector_fixture.install(self, call)
        result = dict(driver_volume_type=protocol, data=dict(volume_id=uuids.volume))
        effects = []
        def discovery(*args):
            self.assertIs(request_context, args[0])
            self.assertEqual((uuids.attachment, connector, '/dev/vdb') if attachment else
                             (uuids.volume, connector), args[1:])
            self.assertGreater(call.scope._workers, 1)
            self.assertEqual('DISPATCHED', call.record['phases'][contract.PHASE]['state'])
            self.assertTrue(runtime.STATE.pending)
            self.assertTrue(call._discovery_collector._consumed)
            self.assertEqual(connector, call._collector_result)
            self.assertEqual(1, collector_events.count('search'))
            self.assertEqual(1, collector_events.count('interfaces'))
            effects.append('discovery')
            if loss == 'discovery': raise TimeoutError('PRIVATE-LOST')
            return dict(connection_info=copy.deepcopy(result)) if attachment else copy.deepcopy(result)
        method = 'attachment_update_once' if attachment else 'initialize_connection_once'
        if loss == 'collector':
            from nova.virt.libvirt import ordinary_connector_identity as bridge
            original_collect = bridge.Owned.collect
            def collected(owner):
                original_collect(owner)
                effects.append('collector-return-lost')
                raise TimeoutError('PRIVATE-COLLECTOR-LOSS')
            self.enterContext(mock.patch.object(bridge.Owned, 'collect', collected))
        if loss in ('consume_loss', 'consumed_result', 'foreign_collector'):
            from nova.virt.libvirt import ordinary_connector_identity as bridge
            original_consume = bridge.Owned.consume
            def consumed(owner):
                value = original_consume(owner)
                effects.append(loss)
                if loss == 'consume_loss': raise TimeoutError('PRIVATE-CONSUMED-LOSS')
                if loss == 'consumed_result': value['host'] = 'wrong-host'
                if loss == 'foreign_collector': call._discovery_collector = copy.copy(owner)
                return value
            self.enterContext(mock.patch.object(bridge.Owned, 'consume', consumed))
        original = objects.InstanceDeviceMutation.ordinary_nvme_attach_transition
        def transition(*args):
            reply = original(*args)
            if db.DISABLE_DB_ACCESS and args[-1] is not None:
                effects.append('confirm')
                if loss == 'confirm': raise TimeoutError('PRIVATE-LOST')
            return reply
        with mock.patch.object(api, method, side_effect=discovery), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_attach_transition', side_effect=transition):
            if loss or protocol not in contract.PROTOCOLS or protocol == 'nvmeof':
                def run():
                    with call:
                        try:
                            call.discover(volume)
                        except exception.OrdinaryNVMeConsumerIncomplete:
                            previous = (list(effects), list(collector_events))
                            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.discover, volume)
                            self.assertEqual(previous, (effects, collector_events))
                            raise
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
                self.assertTrue(runtime.STATE.pending)
                self.assertFalse(call.finished)
            else:
                with call:
                    ci = call.discover(volume)
                    self.assertEqual(protocol, ci['driver_volume_type'])
                    self.assertEqual(uuids.volume, ci['serial'])
                    self.assertTrue(call.finished)
                    self.assertFalse(call._gate._exit_callbacks)
                    self.assertFalse(runtime.STATE.pending)
                    effects.append('native-continuation')
                self.assertEqual(['discovery', 'confirm', 'native-continuation'], effects)
        before_export = loss in ('collector', 'consume_loss', 'consumed_result', 'foreign_collector')
        self.assertEqual(0 if before_export else 1, effects.count('discovery'))
        if before_export:
            self.assertEqual(1, collector_events.count('search'))
            self.assertEqual(1, collector_events.count('interfaces'))
        if loss == 'collector':
            self.assertEqual(['collector-return-lost'], effects)
            self.assertEqual(1, collector_events.count('interfaces'))
        return call

    def test_non_nvme_nfs_discovery_ack_releases_before_native_continuation(self):
        self.discover('nfs')

    def test_legacy_discovery_preserves_caller_context_and_single_result(self):
        self.discover('fibre_channel', attachment=False)

    def test_discovery_and_ack_losses_keep_exact_local_parent(self):
        self.discover('nfs', loss='discovery')

    def test_discovery_confirmed_ack_loss_keeps_exact_local_parent(self):
        # Independent fixture lifetime: retained origin patches from discovery
        # loss must not wrap the next scenario's actual Search fixture again.
        self.discover('nfs', loss='confirm')

    def test_selected_nvme_does_not_finish_at_discovery_return(self):
        self.discover('nvmeof')

    def test_unknown_discovery_protocol_has_no_legacy_fallback(self):
        self.discover('unknown-driver')

    def native_attach(self, *, attachment=True, failure=None, program=False, missing=False, manager=False, public=False, block_overlay=False, overlay_missing=False):
        import contextlib
        from lxml import etree
        from types import SimpleNamespace
        from os_brick.initiator import linuxscsi
        from os_brick.initiator.connectors import nvmeof
        from nova.compute import ordinary_md_runtime as runtime
        from nova.network import model as network_model
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.virt import block_device
        from nova.virt.libvirt import guest as guest_module
        from nova.virt.libvirt.volume import nvme
        from nova.volume import cinder
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.flags(device_mutation_enabled=False, group='compute')
        if not attachment: self.mutate_bdm(attachment_id=None)
        self.mutate_bdm(tag='incoming')
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        instance.image_ref, instance.system_metadata = '', {}
        from nova.tests.unit import fake_flavor
        instance.flavor = fake_flavor.fake_flavor_obj(self.context, vcpus=1, memory_mb=128, root_gb=0)
        instance.info_cache = objects.InstanceInfoCache(self.context, instance_uuid=instance.uuid, network_info=network_model.NetworkInfo())
        instance.device_metadata = None
        instance.obj_reset_changes(recursive=True)
        obj = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, uuids.instance)
        bdm = block_device.convert_volume(obj)
        guard = self.make_guard(); native = guard._driver
        native.disk_cachemodes = {}
        api = cinder.API(); native._volume_api = api
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        call = guard.attach(self.context, native, instance, bdm, api)
        from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
        collector_evidence = {}
        collector_events, manager_entries = [], []
        expected_connector = {'nqn': 'nqn.test:host'}
        def install_collector():
            nonlocal expected_connector, collector_events
            expected_connector, collector_events = ordinary_connector_fixture.install(
                self, call, program=program, missing=missing, evidence=collector_evidence,
                block_overlay=block_overlay, overlay_drift=failure == 'overlay_source_drift', overlay_missing=overlay_missing)
        if not manager:
            install_collector()
        else:
            from nova.compute import manager as manager_module
            from nova.notifications.objects import instance as instance_notification
            from nova import rpc
            self.flags(notification_format='both', group='notifications')
            self.enterContext(mock.patch.object(rpc.NOTIFIER, 'is_enabled', return_value=True))
            compute = object.__new__(manager_module.ComputeManager)
            compute.host, compute.driver, compute.volume_api = 'compute1', native, api
            compute.notifier = mock.Mock()
            def usage(request, event, payload):
                manager_entries.append('usage')
                self.assertEqual('compute.instance.volume.attach', event)
                self.assertEqual(uuids.volume, payload['volume_id'])
                self.assertTrue(runtime.STATE.pending)
                if failure == 'usage':
                    raise TimeoutError('PRIVATE-USAGE-LOSS')
            compute.notifier.info.side_effect = usage
            original_attach = guard.attach
            def admitted(*args):
                nonlocal call
                call = original_attach(*args)
                manager_entries.append('owner-created')
                install_collector()
                if failure == 'entry_context':
                    decorated = call.bdm.attach
                    def wrong_context(context, *args, **kwargs):
                        manager_entries.append('entry-context')
                        return decorated(context.elevated(), *args, **kwargs)
                    self.enterContext(mock.patch.object(call.bdm, 'attach', side_effect=wrong_context))
                if failure in ('entry_context', 'volume_get', 'availability_zone', 'connection_guard', 'old_companion'):
                    saved = call.bdm.save
                    def save_marker():
                        manager_entries.append('unexpected-save')
                        return saved()
                    self.enterContext(mock.patch.object(call.bdm, 'save', side_effect=save_marker))
                if failure == 'final_save':
                    original_save = call.bdm.save
                    save_count = []
                    def lost_final_save():
                        save_count.append(True)
                        result = original_save()
                        if len(save_count) == 2:
                            manager_entries.append('final-save')
                            raise TimeoutError('PRIVATE-FINAL-BDM-SAVE-LOSS')
                        return result
                    self.enterContext(mock.patch.object(call.bdm, 'save', side_effect=lost_final_save))
                if failure == 'collector_reply':
                    from nova.virt.libvirt import ordinary_connector_identity as identity_bridge
                    collected = identity_bridge.Owned.collect
                    def lost_collection(owner):
                        result = collected(owner)
                        manager_entries.append('collector-reply')
                        self.assertTrue(result)
                        raise TimeoutError('PRIVATE-COLLECTOR-REPLY-LOSS')
                    self.enterContext(mock.patch.object(identity_bridge.Owned, 'collect', new=lost_collection))
                if failure == 'old_companion':
                    from os_brick.privileged import ordinary_connector as origin
                    def unavailable():
                        manager_entries.append('old-companion')
                        raise AttributeError('fixed companion endpoint unavailable')
                    self.enterContext(mock.patch.object(origin, 'observe_origin', unavailable))
                return call
            self.enterContext(mock.patch.object(guard, 'attach', side_effect=admitted))
            if failure == 'guard_missing':
                self.enterContext(mock.patch.object(native._host, '_ordinary_nvme_guard', None))
            def generic_connector(*args):
                manager_entries.append('generic-connector')
                self.fail('manager reached unowned generic connector')
            self.enterContext(mock.patch.object(native, 'get_volume_connector', side_effect=generic_connector))
            def notification(payload, request):
                manager_entries.append('notify-' + payload.event_type.phase)
                self.assertEqual(uuids.volume, payload.payload.volume_id)
                self.assertEqual(1, payload.payload.flavor.vcpus)
                if call.scope is not None:
                    self.assertTrue(runtime.STATE.pending)
                    self.assertEqual('DISPATCHED', call.record['phases'][contract.PHASE]['state'])
                if failure == 'notify_' + payload.event_type.phase:
                    raise TimeoutError('PRIVATE-NOTIFICATION-LOSS')
            self.enterContext(mock.patch.object(instance_notification.InstanceActionVolumeNotification,
                                               'emit', new=notification))
        effects = []
        before = '<domain type="kvm"><uuid>%s</uuid><name>instance</name><devices/></domain>' % instance.uuid
        xml = dict(config=before, live=before)
        domain = mock.Mock()
        domain.UUIDString.return_value = instance.uuid
        domain.info.return_value = (1, 128, 128, 1, 0)
        domain.ID.return_value = 1
        domain.isPersistent.return_value = True
        domain.XMLDesc.side_effect = lambda flags=0: xml['config' if flags & fakelibvirt.VIR_DOMAIN_XML_INACTIVE else 'live']
        def owned(label):
            self.assertTrue(runtime.STATE.pending)
            self.assertEqual('DISPATCHED', call.record['phases'][contract.PHASE]['state'])
            effects.append(label)
            if failure == 'pre_guest_attachment' and label == 'connect':
                self.mutate_bdm(attachment_id=uuids.changed_attachment)
            if failure == label: raise TimeoutError('INCOMING-PRIVATE-LOSS')
        def attach_device(text, flags=0):
            owned('guest')
            self.assertEqual(fakelibvirt.VIR_DOMAIN_AFFECT_CONFIG | fakelibvirt.VIR_DOMAIN_AFFECT_LIVE, flags)
            for scope in xml:
                root, disk = etree.fromstring(xml[scope]), etree.fromstring(text)
                self.assertEqual('/dev/nvme4n2', disk.find('source').get('dev'))
                self.assertEqual(uuids.volume, disk.findtext('serial'))
                etree.SubElement(disk, 'address', type='pci', domain='0x0000', bus='0x00', slot='0x04', function='0x0')
                if scope == 'live': disk.find('source').set('index', '17')
                root.find('devices').append(disk); xml[scope] = etree.tostring(root).decode()
            if failure == 'guest_committed': raise TimeoutError('GUEST-COMMITTED-REPLY-LOSS')
        domain.attachDeviceFlags.side_effect = attach_device
        guest = guest_module.Guest(domain)
        connection = mock.Mock()
        missing_secret = fakelibvirt.libvirtError('no secret')
        missing_secret.err = (fakelibvirt.VIR_ERR_NO_SECRET,)
        connection.secretLookupByUsage.side_effect = missing_secret
        connector = object.__new__(nvmeof.NVMeOFConnector)
        connector._root_helper = 'fixed-fake-helper'
        connector.check_multipath = lambda data: None
        connector._execute = lambda *args, **kwargs: self.fail('unexpected process')
        connector._linuxscsi = object.__new__(linuxscsi.LinuxSCSI)
        connector._linuxscsi._execute = connector._execute
        connector._linuxscsi._root_helper = connector._root_helper
        connector._connect_target = lambda target: owned('connect') or '/dev/nvme4n2'
        connector.connect_volume = lambda *args: self.fail('unowned connector')
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector, backend.is_block_dev = native._host, connector, True
        native.volume_drivers = {'nvmeof': backend}
        ci = dict(driver_volume_type='nvmeof', data=dict(target_nqn='nqn.test:incoming',
            host_nqn=expected_connector['nqn'], vol_uuid=uuids.namespace,
            portals=[['192.0.2.70', '4420', 'tcp']]))
        if failure == 'link':
            ci['data']['encrypted'] = True
        def publish_link(source, target, force=False):
            from os_brick import utils
            self.assertEqual('link', failure)
            self.assertEqual(('/dev/nvme4n2', utils._symlink_name_from_device_path('/dev/nvme4n2'), True),
                             (source, target, force))
            owned('link')
        volume = dict(id=uuids.volume, size=7, multiattach=False, attach_status='detached')
        if manager:
            self.enterContext(mock.patch.object(api, 'get', return_value=volume))
            self.enterContext(mock.patch.object(api, 'check_availability_zone'))
            def early_error(*args, **kwargs):
                manager_entries.append(failure)
                raise RuntimeError('PRIVATE-PRE-DISCOVERY-FAILURE')
            if failure == 'volume_get':
                self.enterContext(mock.patch.object(api, 'get', new=early_error))
            elif failure == 'availability_zone':
                self.enterContext(mock.patch.object(api, 'check_availability_zone', new=early_error))
            elif failure == 'connection_guard':
                self.enterContext(mock.patch.object(block_device.brick_utils, 'guard_connection', side_effect=early_error))
            for cleanup in ('attachment_delete', 'unreserve_volume', 'terminate_connection', 'detach'):
                self.enterContext(mock.patch.object(api, cleanup,
                    side_effect=lambda *args, _name=cleanup, **kwargs: manager_entries.append(_name)))
        def discover(*args):
            owned('discover')
            self.assertEqual(expected_connector, args[2])
            self.assertTrue(call._discovery_collector._consumed)
            if failure == 'manager_current_drift':
                self.mutate_bdm(attachment_id=uuids.changed_attachment)
            if program:
                query = call._discovery_collector._version_query
                self.assertTrue(query.closed)
                self.assertFalse(query.unknown)
                self.assertEqual(0, collector_evidence['child'].returncode)
            return dict(connection_info=copy.deepcopy(ci)) if attachment else copy.deepcopy(ci)
        def cinder_complete(*args, **kwargs):
            owned('cinder')
            self.assertIsNotNone(contract.staged(call.record))
            self.assertEqual('/dev/nvme4n2', self.binding()['connection_info']['data']['device_path'])
        metadata_save = instance.save
        def save(*args, **kwargs):
            owned('metadata')
            result = metadata_save(*args, **kwargs)
            if failure == 'index_drift':
                xml['live'] = xml['live'].replace('index="17"', 'index="18"')
            return result
        current_original = objects.InstanceDeviceMutation.ordinary_nvme_attach_current
        def current(*args):
            self.assertEqual(call.thread, runtime.THREAD.get_ident())
            result = current_original(*args)
            if db.DISABLE_DB_ACCESS:
                # Same original owner; closed version coordinator/worker can
                # also be registered during its current observation.
                self.assertIn(call.scope._workers, (1, 2, 3))
                if failure == 'current_loss': raise TimeoutError('CURRENT-READ-LOSS')
                if failure == 'current_binding': result['binding']['attachment_id'] = uuids.changed_attachment
                if failure == 'current_record': result['record']['revision'] += 1
            return result
        stage_original = objects.InstanceDeviceMutation.ordinary_nvme_attach_stage
        def stage(*args):
            result = stage_original(*args)
            if db.DISABLE_DB_ACCESS:
                owned('stage')
                if failure == 'stage_binding':
                    result['binding']['volume_size'] += 1
            return result
        transition_original = objects.InstanceDeviceMutation.ordinary_nvme_attach_transition
        def transition(*args):
            result = transition_original(*args)
            if db.DISABLE_DB_ACCESS and args[-1] is not None:
                self.assertTrue(runtime.STATE.pending)
                self.assertEqual(0, call.scope._workers)
                effects.append('confirm')
                if failure == 'confirm': raise TimeoutError('PRIVATE-CONFIRM-LOSS')
            return result
        real_stat = nvmeof.os.stat
        def stat(path, *args, **kwargs):
            if path == '/dev/nvme4n2': return SimpleNamespace()
            return real_stat(path, *args, **kwargs)
        with contextlib.ExitStack() as stack:
            for patch in (
                mock.patch.object(api, 'attachment_update_once' if attachment else 'initialize_connection_once', side_effect=discover),
                mock.patch.object(api, 'attachment_complete_once' if attachment else 'attach_once', side_effect=cinder_complete),
                mock.patch.object(instance, 'save', side_effect=save),
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_attach_current', side_effect=current),
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_attach_stage', side_effect=stage),
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_attach_transition', side_effect=transition),
                mock.patch.object(native._host, 'get_guest', return_value=guest),
                mock.patch.object(native._host, 'get_connection', return_value=connection),
                mock.patch.object(native, '_sev_enabled', return_value=False),
                mock.patch('nova.virt.libvirt.driver.blockinfo.get_info_from_bdm', return_value=dict(type='disk', bus='virtio', dev='vdb')),
                mock.patch.object(nvmeof.Target, 'set_portals_controllers'),
                mock.patch.object(nvmeof.os, 'stat', side_effect=stat),
                mock.patch.object(nvmeof.os.path, 'realpath', side_effect=lambda path: path),
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root', side_effect=publish_link),
                mock.patch.object(nvmeof.priv_rootwrap, 'unlink_root', side_effect=AssertionError('unowned cleanup')),
            ): stack.enter_context(patch)
            def run():
                if manager:
                    manager_entries.append('manager')
                    if public:
                        objects.InstanceAction.action_start(self.context, instance.uuid, 'attach_volume')
                        compute.attach_volume(self.context, instance, obj)
                    else:
                        compute._attach_volume(self.context, instance, bdm)
                    return
                with call:
                    if failure == 'pre_discovery_attachment':
                        self.mutate_bdm(attachment_id=uuids.changed_attachment)
                    call.discover(volume)
                    if failure == 'pre_connect_deleted':
                        self.mutate_bdm(deleted=1)
                    elif failure == 'pre_connect_attachment':
                        self.mutate_bdm(attachment_id=uuids.changed_attachment)
                    elif failure == 'pre_connect_generation':
                        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
                            with db.get_context_manager(self.context).writer.using(self.context):
                                changed = self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).update(
                                    dict(device_admission_generation=call.record['admission_generation'] + 1))
                                self.assertEqual(1, changed)
                    call.attach_selected()
                    self.assertTrue(runtime.STATE.pending)
                    from nova.virt.libvirt import ordinary_nvme_guard
                    for action in ('connect', 'disconnect', 'extend'):
                        self.assertRaises(exception.DeviceMutationConflict, ordinary_nvme_guard.owned,
                            native._host, instance, call.connection, action)
                    self.assertRaises(exception.DeviceMutationConflict,
                        native._connect_volume, self.context, call.connection, instance)
                    if failure == 'repeat': call.attach_selected()
                    call.complete()
            if failure:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
                self.assertEqual(failure != 'guard_missing', bool(runtime.STATE.pending))
                if failure == 'guest_committed':
                    self.assertEqual(['discover', 'connect', 'guest'], effects)
                    for text in xml.values():
                        self.assertEqual(1, len(etree.fromstring(text).findall('./devices/disk')))
                    self.assertEqual(call.before, self.binding())
                    self.assertIsNone(contract.staged(call.record))
                    self.assertEqual(1, domain.attachDeviceFlags.call_count)
                if failure in ('guest', 'guest_committed', 'metadata', 'index_drift', 'stage', 'stage_binding'):
                    self.assertNotIn('cinder', effects)
                if failure in ('pre_discovery_attachment', 'current_loss', 'current_binding', 'current_record'):
                    self.assertEqual([], effects)
                if failure.startswith('pre_connect_'):
                    self.assertEqual(['discover'], effects)
                if failure == 'pre_guest_attachment':
                    self.assertEqual(['discover', 'connect'], effects)
                if failure == 'link':
                    self.assertEqual(['discover', 'connect', 'link'], effects)
                    self.assertEqual(call.before, self.binding())
                    self.assertIsNone(contract.staged(call.record))
                    domain.attachDeviceFlags.assert_not_called()
                self.assertNotIn('confirm', effects) if failure != 'confirm' else None
                self.assertLessEqual(effects.count('connect'), 1)
                self.assertLessEqual(effects.count('guest'), 1)
                self.assertLessEqual(effects.count('stage'), 1)
                self.assertLessEqual(effects.count('cinder'), 1)
                if failure in ('stage', 'stage_binding', 'cinder', 'confirm', 'repeat'):
                    self.assertEqual('/dev/nvme4n2', self.binding()['connection_info']['data']['device_path'])
            else:
                try: run()
                except BaseException as error:
                    import traceback
                    frames = []
                    while error is not None:
                        frames.append((type(error).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]))
                        error = error.__context__
                    self.fail(str((manager_entries, frames)))
                self.assertEqual(['discover', 'connect', 'guest', 'metadata', 'stage', 'cinder', 'confirm'], effects)
                if manager:
                    self.assertEqual(['manager', 'owner-created', 'notify-start', 'usage', 'notify-end'], manager_entries)
                    compute.notifier.info.assert_called_once()
                self.assertFalse(runtime.STATE.pending)
                self.assertEqual('CONFIRMED', call.record['phases'][contract.PHASE]['state'])
                saved_instance = objects.Instance.get_by_uuid(self.context, instance.uuid)
                self.assertEqual(1, len(saved_instance.device_metadata.devices))
                self.assertEqual(uuids.volume, saved_instance.device_metadata.devices[0].serial)
                self.assertEqual(['incoming'], saved_instance.device_metadata.devices[0].tags)
                self.assertEqual('/dev/nvme4n2', self.binding()['connection_info']['data']['device_path'])
        before_discovery = ('entry_context', 'volume_get', 'availability_zone', 'connection_guard', 'old_companion', 'guard_missing')
        if manager:
            if failure == 'final_save':
                self.assertEqual('final-save', manager_entries[-1])
                self.assertEqual(['discover', 'connect', 'guest', 'metadata', 'stage', 'cinder'], effects)
                self.assertIsNotNone(contract.staged(call.record))
                self.assertEqual('/dev/nvme4n2', self.binding()['connection_info']['data']['device_path'])
            if failure in ('manager_current_drift', 'pre_guest_attachment'):
                self.assertEqual(['discover'] + (['connect'] if failure == 'pre_guest_attachment' else []), effects)
                self.assertEqual(dict(call.before, attachment_id=uuids.changed_attachment), self.binding())
            if failure == 'collector_reply':
                self.assertEqual('collector-reply', manager_entries[-1])
                self.assertEqual([], effects)
                self.assertEqual(call.before, self.binding())
            if failure == 'discover':
                self.assertEqual(['discover'], effects)
                self.assertEqual(call.before, self.binding())
            if failure in ('stage', 'cinder'):
                self.assertEqual(['discover', 'connect', 'guest', 'metadata', 'stage'] +
                                 (['cinder'] if failure == 'cinder' else []), effects)
            if failure in before_discovery:
                self.assertEqual([], effects)
                self.assertEqual(call.before, self.binding())
                self.assertNotIn('unexpected-save', manager_entries)
                if failure == 'guard_missing':
                    self.assertEqual(['manager'], manager_entries)
                else:
                    marker = dict(entry_context='entry-context', old_companion='old-companion').get(failure, failure)
                    self.assertEqual(marker, manager_entries[-1])
                    self.assertEqual(1, manager_entries.count(marker))
            if failure in ('notify_start', 'notify_end', 'usage'):
                last = dict(notify_start='notify-start', notify_end='notify-end', usage='usage')[failure]
                self.assertEqual(last, manager_entries[-1])
                self.assertEqual(1, manager_entries.count(last))
                if failure == 'notify_start':
                    self.assertEqual([], effects)
                    self.assertEqual(call.before, self.binding())
                else:
                    self.assertEqual(['discover', 'connect', 'guest', 'metadata', 'stage', 'cinder'], effects)
                    self.assertEqual('/dev/nvme4n2', self.binding()['connection_info']['data']['device_path'])
                    self.assertIsNotNone(contract.staged(call.record))
                self.assertNotIn('confirm', effects)
            if failure == 'confirm':
                self.assertEqual(1, effects.count('confirm'))
            self.assertFalse({'attachment_delete', 'unreserve_volume', 'terminate_connection', 'detach', 'generic-connector'} & set(manager_entries))
            self.assertEqual(uuids.bdm, self.binding()['uuid'])
            self.assertEqual(0 if failure == 'guard_missing' else 1, manager_entries.count('owner-created'))
        if block_overlay:
            self.assertIn('overlay-absence-held' if overlay_missing else 'overlay-block-held', collector_events)
            self.assertEqual({}, collector_evidence['fds'])
            if failure == 'overlay_source_drift':
                self.assertIs(True, collector_evidence['overlay_drift'])
                self.assertNotIn('overlay-block-complete', collector_events)
                self.assertEqual([], effects)
                self.assertEqual(call.before, self.binding())
                self.assertEqual([], collector_evidence['state']['events'])
            else:
                self.assertIn('overlay-block-complete', collector_events)
        if program and failure not in ('notify_start', 'overlay_source_drift') and failure not in before_discovery:
            query = call._discovery_collector._version_query
            query.thread.join(2)
            self.assertFalse(query.thread.is_alive())
            self.assertEqual(1, len([row for row in collector_evidence['state']['events'] if row[0] == 'spawn']))
            self.assertEqual({}, collector_evidence['fds'])
            self.assertEqual(1, collector_events.count('search'))
            self.assertEqual(3 if missing else 2, collector_events.count('read-hostnqn'))
            self.assertEqual(1 if missing else 0, collector_events.count('create-hostnqn'))
            self.assertEqual(1 if missing else 0, collector_events.count('create-hostid'))
        return call, effects

    def test_private_incoming_actual_guest_config_and_live_then_bdm_and_cinder(self):
        self.native_attach()

    def test_private_incoming_legacy_cinder_branch_keeps_pending_through_stage(self):
        self.native_attach(attachment=False)

    def test_incoming_metadata_loss_never_reaches_cinder(self):
        self.native_attach(failure='metadata')

    def test_incoming_post_guest_valid_index_drift_keeps_parent(self):
        self.native_attach(failure='index_drift')

    def test_incoming_committed_stage_reply_loss_never_completes_cinder(self):
        self.native_attach(failure='stage')

    def test_incoming_staged_binding_reply_mismatch_retains_parent(self):
        self.native_attach(failure='stage_binding')

    def test_incoming_cinder_loss_retains_staged_bdm_and_parent(self):
        self.native_attach(failure='cinder')

    def test_incoming_committed_confirmation_loss_keeps_local_exclusion(self):
        self.native_attach(failure='confirm')

    def test_public_manager_legacy_link_loss_keeps_bdm_without_cleanup(self):
        self.native_attach(attachment=False, program=True, manager=True, public=True, failure='link')

    def test_incoming_repeat_after_native_guest_cannot_connect_again(self):
        self.native_attach(failure='repeat')

    def test_current_deleted_bdm_after_discovery_prevents_connect(self):
        self.native_attach(failure='pre_connect_deleted')

    def test_current_attachment_after_discovery_prevents_connect(self):
        self.native_attach(failure='pre_connect_attachment')

    def test_current_generation_after_discovery_prevents_connect(self):
        self.native_attach(failure='pre_connect_generation')

    def test_current_attachment_after_connect_prevents_guest(self):
        self.native_attach(failure='pre_guest_attachment')

    def test_current_attachment_before_discovery_prevents_remote_export(self):
        self.native_attach(failure='pre_discovery_attachment')

    def test_current_authority_loss_prevents_remote_export(self):
        self.native_attach(failure='current_loss')

    def test_current_binding_reply_mismatch_prevents_remote_export(self):
        self.native_attach(failure='current_binding')

    def test_current_record_reply_mismatch_prevents_remote_export(self):
        self.native_attach(failure='current_record')

    def test_incoming_committed_both_scope_guest_reply_loss_retains_parent(self):
        self.native_attach(failure='guest_committed')

    def identity_bridge(self, *, present=True, program=True, failure=None, missing_dir=False, collection=False):
        import contextlib
        import os
        from os_brick.privileged import ordinary_connector as origins
        from os_brick.privileged import ordinary_connector_identity as identities
        from os_brick.privileged import ordinary_connector_search as search
        from nova.virt import block_device
        from nova.volume import cinder
        from nova.virt.libvirt import ordinary_connector_identity as bridge
        from nova.virt.libvirt import ordinary_connector_process as transport
        from nova.tests.unit.virt.libvirt import test_ordinary_connector_process as process_tests
        clock = transport.time.monotonic
        native, security, env, nodes, fds, native_calls, initial, mechanics_scope, process_state, process = process_tests.ProcessTest.fixture(self)
        self.enterContext(mock.patch.object(native.time, 'monotonic', clock))
        origins.os.getpid = lambda: os.getpid()
        self.enterContext(mock.patch.object(origins, '_INCARNATION', (os.getpid(), origins._INCARNATION[1])))
        if not program:
            del nodes['/usr/bin/nvme']
        elif failure == 'unqualified':
            nodes['/usr/bin/nvme']['data'] = b'UNQUALIFIED-REFERENCE'

        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        obj = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, uuids.instance)
        guard = self.make_guard()
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', ordinary_md_runtime.State())
        self.wire()
        call = guard.attach(self.context, guard._driver, instance, block_device.convert_volume(obj), cinder.API())
        current_original = objects.InstanceDeviceMutation.ordinary_nvme_attach_current
        head_currents = []
        final_currents = []
        def current(*args):
            if db.DISABLE_DB_ACCESS:
                self.assertEqual(call.thread, ordinary_md_runtime.THREAD.get_ident())
                # Owner coordinator and its retained query worker may both
                # be registered. DB affinity is the ORIGINAL owner, not an
                # inference from a zero-native-worker count.
                self.assertIn(call.scope._workers, (1, 2, 3))
                self.assertTrue(ordinary_md_runtime.STATE.lock.acquire(False))
                ordinary_md_runtime.STATE.lock.release()
            reply = current_original(*args)
            if db.DISABLE_DB_ACCESS and failure in ('current_origin_drift', 'origin_scope_incomplete') and 'head' in effects:
                head_currents.append(True)
                if len(head_currents) == 2:
                    if failure == 'current_origin_drift':
                        compute['root']['ino'] += 1
                        effects.append('current-origin-drift')
                    else:
                        effects.append('arm-origin-incomplete')
            if (db.DISABLE_DB_ACCESS and failure == 'final_current_incomplete' and
                    'interfaces' in effects and effects.count('worker-origin') >= 2):
                final_currents.append(True)
                if len(final_currents) == 3:
                    call.scope.mark_incomplete()
                    effects.append('final-current-incomplete')
            return reply
        self.enterContext(mock.patch.object(objects.InstanceDeviceMutation,
            'ordinary_nvme_attach_current', side_effect=current))
        compute = origins._observe('compute')
        worker = copy.deepcopy(compute)
        worker.update(origin='osbrick', incarnation=uuids.worker_process, pid=os.getpid()+1)
        worker['credentials'].update(uid=(0,)*4, gid=(0,)*4, groups=(0,))
        parents = dict(root=compute['root'], etc=dict(compute['root'], ino=10),
                       nvme=dict(compute['root'], ino=11))
        values = dict(hostnqn='nqn.2014-08.org.nvmexpress:uuid:' + uuids.system,
                      hostid=uuids.system)
        files, effects = {}, []
        if missing_dir:
            parents['nvme'] = None
        if present:
            for name in values:
                files[name] = dict(value=values[name], identity=dict(dev=11, ino=20 if name == 'hostnqn' else 21,
                    mode=0o100644, uid=0, gid=0, mount_id=77, size=len(values[name]), mtime_ns=1, ctime_ns=1))
        def owned(step):
            self.assertGreater(call.scope._workers, 1)
            self.assertIs(call, call.scope.session)
            self.assertTrue(ordinary_md_runtime.STATE.pending)
            self.assertFalse(call._discovered)
            effects.append(step)
        def compute_origin():
            owned('compute-origin')
            if failure == 'origin_scope_incomplete' and 'arm-origin-incomplete' in effects:
                call.scope.mark_incomplete()
                effects.append('marked-incomplete')
            if failure == 'late_cache' and 'interfaces' in effects and effects.count('worker-origin') >= 2:
                from oslo_utils import netutils
                netutils._IS_IPV6_ENABLED = None
            if failure == 'late_config' and 'interfaces' in effects and effects.count('worker-origin') >= 2:
                self.flags(my_block_storage_ip='192.0.2.99')
            return copy.deepcopy(compute)
        def worker_origin():
            owned('worker-origin')
            if failure == 'old_companion': raise AttributeError('fixed endpoint unavailable')
            return copy.deepcopy(worker)
        def read(expected, name):
            owned('read-' + name)
            self.assertEqual(compute, expected)
            return dict(version=1, origin=copy.deepcopy(compute), name=name,
                kind='present' if name in files else ('directory_absent' if parents['nvme'] is None else 'file_absent'),
                parents=copy.deepcopy(parents), file=copy.deepcopy(files.get(name)))
        def worker_read(expected, name):
            owned('worker-read-' + name)
            self.assertEqual(worker, expected)
            if failure == 'worker_read_db_drift':
                self.mutate_bdm(attachment_id=uuids.changed_attachment)
                effects.append('persisted-drift')
            return dict(version=1, origin=copy.deepcopy(worker), name=name,
                kind='present' if name in files else ('directory_absent' if parents['nvme'] is None else 'file_absent'),
                parents=copy.deepcopy(parents), file=copy.deepcopy(files.get(name)))
        def dmi(expected):
            owned('dmi'); self.assertEqual(worker, expected)
            return dict(version=1, purpose='system_uuid', origin=copy.deepcopy(worker), kind='read', value=uuids.system)
        actual_selected = search.selected_nvme
        @contextlib.contextmanager
        def selected(expected):
            owned('search'); self.assertEqual(compute, expected)
            with actual_selected(expected) as held:
                yield held
            owned('search-close')
        actual_spawn = native.subprocess.Popen
        def version(*args, **kwargs):
            owned('version')
            return actual_spawn(*args, **kwargs)
        self.enterContext(mock.patch.object(native.subprocess, 'Popen', version))
        def mkdir(expected, before, remote):
            owned('mkdir'); self.assertEqual(worker, expected)
            identities.missing_target(before, remote)
            self.assertIsNone(parents['nvme'])
            parents['nvme'] = dict(compute['root'], ino=111)
            if failure == 'mkdir_loss': raise TimeoutError('PRIVATE-MKDIR-LOSS')
            return worker_read(expected, before['name'])
        def create(expected, before, remote, system):
            owned('create-' + before['name']); self.assertEqual(worker, expected)
            self.assertEqual(uuids.system, system)
            identities.missing_target(before, remote)
            name = before['name']
            self.assertNotIn(name, files)
            files[name] = dict(value=values[name], identity=dict(dev=11, ino=20 if name == 'hostnqn' else 21,
                mode=0o100644, uid=0, gid=0, mount_id=77, size=len(values[name])+(name == 'hostid'),
                mtime_ns=1, ctime_ns=1))
            if failure == 'create_loss': raise TimeoutError('PRIVATE-CREATOR-LOSS')
            reply = worker_read(expected, name)
            if failure == 'worker_restart': worker['incarnation'] = uuids.restarted_worker
            if failure == 'create_wrong_file': reply['file']['identity']['ino'] += 1
            if failure == 'compute_substitution': files[name]['identity']['ino'] += 1
            return reply
        for target, name, leaf in ((origins, 'observe_compute_origin', compute_origin),
                (origins, 'observe_origin', worker_origin), (identities, 'read_identity', read),
                (origins, 'observe_identity', worker_read), (origins, 'read_system_uuid', dmi),
                (origins, 'create_identity', create), (origins, 'mkdir_identity', mkdir),
                (search, 'selected_nvme', selected)):
            self.enterContext(mock.patch.object(target, name, side_effect=leaf))
        expected_connector = None
        if collection:
            from os_brick.initiator import connector
            from oslo_utils import importutils, netutils
            from os_brick.initiator.connectors import nvmeof
            from os_brick.privileged import ordinary_connector_fc as fc
            from nova.privsep import ordinary_connector as native
            from nova.privsep import ordinary_connector_network as network
            from nova.virt.libvirt import ordinary_connector_resolver as resolver
            self.flags(host='compute1', my_block_storage_ip='192.0.2.2')
            self.flags(volume_use_multipath=True, group='libvirt')
            self.enterContext(mock.patch.object(nvmeof.NVMeOFConnector, 'native_multipath_supported', True))
            self.enterContext(mock.patch.object(netutils, '_IS_IPV6_ENABLED', True))
            def initiator(expected):
                owned('initiator'); self.assertEqual(worker, expected)
                result = dict(version=1, purpose='initiator', origin=copy.deepcopy(worker), kind='read', value='iqn.example:host')
                if failure == 'malformed_initiator': result['origin']['incarnation'] = uuids.foreign_worker
                return result
            def names(expected, kind):
                owned(kind); self.assertEqual(compute, expected)
                return ['1000000000000001'] if kind == 'wwpns' else ['2000000000000002']
            def overlay(expected):
                owned('overlay'); self.assertEqual(worker, expected)
                return dict(version=1, kind='overlay', origin=copy.deepcopy(worker))
            def flag(kind):
                owned(kind); return True
            def resolve(expected):
                owned('resolve'); self.assertEqual(compute, expected)
                if failure == 'resolver_loss': raise TimeoutError('PRIVATE-NSS-LOSS')
                return [dict(family=2, address=['127.0.0.1', 6060])]
            def head(namespace, candidates):
                owned('head'); self.assertEqual(compute['namespaces']['net'], namespace)
                self.assertEqual([dict(family=2, address=['127.0.0.1', 6060])], candidates)
                if failure == 'head_loss': raise TimeoutError('PRIVATE-HEAD-LOSS')
                if failure == 'head_compute_drift': compute['root']['ino'] += 1
                return 'found'
            def ips(expected, enabled):
                owned('interfaces'); self.assertEqual(compute, expected); self.assertIs(True, enabled)
                if failure == 'interfaces_db_drift':
                    self.mutate_bdm(attachment_id=uuids.changed_attachment)
                    effects.append('persisted-drift')
                return ['192.0.2.1', '2001:db8::1']
            for target, name, leaf in ((origins, 'read_initiator', initiator),
                    (origins, 'root_overlay', overlay), (fc, 'fc_names', names),
                    (native, 'compute_flag', flag), (resolver, 'resolve', resolve),
                    (network, 'transport', head), (native, 'interface_addresses', ips)):
                self.enterContext(mock.patch.object(target, name, side_effect=leaf))
            returns = dict(BaseLinuxConnector=dict(multipath=True, enforce_multipath=True),
                ISCSIConnector=dict(initiator='iqn.example:host'),
                FibreChannelConnector=dict(wwpns=['1000000000000001'], wwnns=['2000000000000002']),
                RBDConnector=dict(do_local_attach=False),
                NVMeOFConnector={'system uuid': uuids.system, 'nvme_native_multipath': True},
                LightOSConnector=dict(nqn=values['hostnqn'], found_dsc='found', host_ips=['192.0.2.1', '2001:db8::1']))
            if program:
                # Actual nvmeof getter inserts hostid, filesystem UUID (absent
                # for this overlay), system UUID, NQN, then native multipath.
                returns['NVMeOFConnector'] = {'nvme_hostid': values['hostid'],
                    'system uuid': uuids.system, 'nqn': values['hostnqn'],
                    'nvme_native_multipath': True}
            with contextlib.ExitStack() as stack:
                self.assertEqual('x86_64', connector.platform.machine())
                stack.enter_context(mock.patch.object(connector.sys, 'platform', 'linux'))
                for classpath in connector.unix_connector_list:
                    cls = importutils.import_class(classpath)
                    if cls.__name__ in ('FibreChannelConnectorS390X', 'FibreChannelConnectorPPC64'):
                        continue
                    def getter(*args, _name=cls.__name__, **kwargs):
                        return copy.deepcopy(returns.get(_name, {}))
                    stack.enter_context(mock.patch.object(cls, 'get_connector_properties', new=staticmethod(getter)))
                expected_connector = connector.get_connector_properties('unused', '192.0.2.2', True, True, host='compute1')
        reached = []
        collected = []
        def run():
            with call:
                collector = bridge.Owned(call)
                reached.append(collector)
                if collection:
                    actual = collector.collect()
                    collected.append(actual)
                    reached.append('collector-complete')
                    return
                self.assertEqual(uuids.system, collector.system_uuid())
                self.assertIs(program, collector.nvme_present())
                if failure == 'db_drift':
                    self.mutate_bdm(attachment_id=uuids.changed_attachment)
                    effects.append('persisted-drift')
                if failure == 'early_lightos': collector.identity('lightos_nqn')
                if failure == 'reentry': bridge.Owned(call)
                if failure == 'forged_scope':
                    from nova.compute import lun_startup
                    forged = lun_startup.Invocation(call, call.scope.grant, call.scope.intent)
                    forged._started, forged._workers = True, 1
                    call.scope = forged
                if failure == 'foreign_session': call.scope.session = object()
                if program:
                    self.assertEqual(values['hostnqn'], collector.identity('nvme_nqn'))
                    if failure == 'repeat': collector.identity('nvme_nqn')
                    self.assertEqual(values['hostid'], collector.identity('nvme_hostid'))
                self.assertEqual(values['hostnqn'], collector.identity('lightos_nqn'))
                reached.append('identity-complete')
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        if reached:
            query = getattr(reached[0], '_version_query', None)
            if query is not None and query.thread is not None:
                query.thread.join(2)
                self.assertFalse(query.thread.is_alive())
        self.assertEqual({}, fds)
        if collected:
            self.assertEqual(expected_connector, collected[0])
            self.assertEqual(list(expected_connector), list(collected[0]))
        self.assertTrue(ordinary_md_runtime.STATE.pending)
        self.assertFalse(call.finished)
        if failure in ('db_drift', 'worker_read_db_drift', 'interfaces_db_drift'):
            self.assertEqual(dict(self.before, attachment_id=uuids.changed_attachment), self.binding())
        else:
            self.assertEqual(self.before, self.binding())
        return call, reached, effects, files

    def test_owned_identity_bridge_uses_actual_attach_owner_and_two_nqn_reads(self):
        call, reached, effects, files = self.identity_bridge()
        self.assertEqual('identity-complete', reached[-1])
        self.assertEqual(2, effects.count('read-hostnqn'))
        self.assertEqual(1, effects.count('read-hostid'))
        self.assertEqual(1, effects.count('version'))
        self.assertFalse(any(v.startswith('create-') for v in effects))

    def test_owned_identity_bridge_creates_each_missing_identity_then_rereads_compute(self):
        call, reached, effects, files = self.identity_bridge(present=False)
        self.assertEqual('identity-complete', reached[-1])
        self.assertEqual(1, effects.count('create-hostnqn'))
        self.assertEqual(1, effects.count('create-hostid'))
        self.assertEqual(3, effects.count('read-hostnqn'))
        self.assertEqual(2, effects.count('read-hostid'))
        self.assertEqual(len(uuids.system)+1, files['hostid']['identity']['size'])

    def test_owned_identity_bridge_creates_missing_directory_before_exact_files(self):
        call, reached, effects, files = self.identity_bridge(present=False, missing_dir=True)
        self.assertEqual('identity-complete', reached[-1])
        self.assertEqual(1, effects.count('mkdir'))
        self.assertLess(effects.index('mkdir'), effects.index('create-hostnqn'))
        self.assertEqual(1, effects.count('create-hostnqn'))
        self.assertEqual(1, effects.count('create-hostid'))

    def test_owned_identity_complete_search_absence_only_keeps_lightos_existing_read(self):
        call, reached, effects, files = self.identity_bridge(program=False)
        self.assertEqual('identity-complete', reached[-1])
        self.assertNotIn('version', effects)
        self.assertEqual(1, effects.count('read-hostnqn'))
        self.assertNotIn('read-hostid', effects)

    def test_owned_identity_missing_lightos_has_no_dmi_creation_shortcut(self):
        call, reached, effects, files = self.identity_bridge(program=False, present=False)
        self.assertEqual(1, effects.count('read-hostnqn'))
        self.assertFalse(any(v.startswith('create-') for v in effects))
        self.assertEqual({}, files)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_unqualified_real_program_does_not_read_or_create_files(self):
        call, reached, effects, files = self.identity_bridge(present=False, failure='unqualified')
        self.assertIn('search', effects)
        self.assertFalse(any(v.startswith(('read-', 'create-')) for v in effects))
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_committed_create_reply_loss_retains_parent_without_hostid(self):
        call, reached, effects, files = self.identity_bridge(present=False, failure='create_loss')
        self.assertIn('hostnqn', files)
        self.assertNotIn('hostid', files)
        self.assertEqual(1, effects.count('create-hostnqn'))
        self.assertNotIn('read-hostid', effects)
        before = list(effects)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, reached[0].identity, 'nvme_nqn')
        self.assertEqual(before, effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_committed_mkdir_reply_loss_has_no_file_effect(self):
        call, reached, effects, files = self.identity_bridge(present=False, missing_dir=True, failure='mkdir_loss')
        self.assertEqual(1, effects.count('mkdir'))
        self.assertEqual({}, files)
        self.assertFalse(any(v.startswith('create-') for v in effects))
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_changed_worker_or_file_reply_cannot_continue(self):
        # Each case uses a separate actual published owner/DB fixture.
        call, reached, effects, files = self.identity_bridge(present=False, failure='worker_restart')
        self.assertEqual(1, effects.count('create-hostnqn'))
        self.assertNotIn('read-hostid', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_wrong_created_file_reply_cannot_continue(self):
        call, reached, effects, files = self.identity_bridge(present=False, failure='create_wrong_file')
        self.assertEqual(1, effects.count('create-hostnqn'))
        self.assertNotIn('read-hostid', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_compute_reread_substitution_cannot_continue(self):
        call, reached, effects, files = self.identity_bridge(present=False, failure='compute_substitution')
        self.assertEqual(1, effects.count('create-hostnqn'))
        self.assertNotIn('read-hostid', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_second_bridge_cannot_replace_owner_state(self):
        call, reached, effects, files = self.identity_bridge(failure='reentry')
        self.assertEqual(1, effects.count('version'))
        self.assertNotIn('read-hostnqn', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_forged_same_grant_invocation_cannot_read(self):
        call, reached, effects, files = self.identity_bridge(failure='forged_scope')
        self.assertEqual(1, effects.count('version'))
        self.assertNotIn('read-hostnqn', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_foreign_session_cannot_read(self):
        call, reached, effects, files = self.identity_bridge(failure='foreign_session')
        self.assertEqual(1, effects.count('version'))
        self.assertNotIn('read-hostnqn', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_consumed_role_cannot_repeat_before_next_getter(self):
        call, reached, effects, files = self.identity_bridge(failure='repeat')
        self.assertEqual(1, effects.count('read-hostnqn'))
        self.assertNotIn('read-hostid', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_current_bdm_drift_after_version_prevents_identity_effect(self):
        call, reached, effects, files = self.identity_bridge(present=False, failure='db_drift')
        self.assertEqual(1, effects.count('version'))
        self.assertIn('persisted-drift', effects)
        self.assertFalse(any(v.startswith(('read-', 'create-')) for v in effects))
        self.assertNotIn('identity-complete', reached)

    def test_owned_identity_current_bdm_drift_after_worker_read_prevents_creator(self):
        call, reached, effects, files = self.identity_bridge(present=False, failure='worker_read_db_drift')
        self.assertIn('worker-read-hostnqn', effects)
        self.assertIn('persisted-drift', effects)
        self.assertFalse(any(v.startswith('create-') for v in effects))
        self.assertEqual({}, files)

    def test_owned_identity_lightos_cannot_precede_positive_nvme_getters(self):
        call, reached, effects, files = self.identity_bridge(failure='early_lightos')
        self.assertEqual(1, effects.count('version'))
        self.assertNotIn('read-hostnqn', effects)
        self.assertNotIn('identity-complete', reached)

    def test_owned_full_collector_preserves_actual_linux_fields_and_original_order(self):
        call, reached, effects, files = self.identity_bridge(collection=True)
        self.assertEqual('collector-complete', reached[-1], effects)
        expected = ['initiator', 'wwpns', 'wwnns', 'overlay', 'dmi', 'version',
                    'read-hostnqn', 'read-hostid', 'native_multipath',
                    'read-hostnqn', 'resolve', 'head', 'ipv6', 'interfaces']
        observed = [v for v in effects if v not in ('compute-origin', 'worker-origin', 'search', 'search-close')]
        self.assertEqual(expected, observed)
        self.assertFalse(call._discovered)

    def test_owned_collector_origin_drift_after_head_prevents_later_cache_reader(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='head_compute_drift')
        self.assertEqual(1, effects.count('head'))
        self.assertNotIn('ipv6', effects)
        self.assertNotIn('interfaces', effects)
        self.assertNotIn('collector-complete', reached)

    def test_owned_collector_cache_drift_during_final_origin_check_cannot_publish(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='late_cache')
        self.assertEqual(1, effects.count('interfaces'))
        self.assertGreaterEqual(effects.count('worker-origin'), 2)
        self.assertNotIn('collector-complete', reached)

    def test_owned_collector_configuration_drift_during_final_origin_check_cannot_publish(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='late_config')
        self.assertEqual(1, effects.count('interfaces'))
        self.assertGreaterEqual(effects.count('worker-origin'), 2)
        self.assertNotIn('collector-complete', reached)

    def test_owned_full_collector_complete_nvme_absence_preserves_lightos_fields(self):
        call, reached, effects, files = self.identity_bridge(collection=True, program=False)
        self.assertEqual('collector-complete', reached[-1])
        self.assertNotIn('version', effects)
        self.assertNotIn('read-hostid', effects)
        self.assertEqual(1, effects.count('read-hostnqn'))
        self.assertEqual(1, effects.count('head'))

    def test_owned_collector_late_head_loss_retains_created_identity_and_parent(self):
        call, reached, effects, files = self.identity_bridge(collection=True, present=False, failure='head_loss')
        self.assertEqual({'hostnqn', 'hostid'}, set(files))
        self.assertEqual(1, effects.count('create-hostnqn'))
        self.assertEqual(1, effects.count('create-hostid'))
        self.assertEqual(1, effects.count('head'))
        self.assertNotIn('interfaces', effects)
        self.assertNotIn('collector-complete', reached)
        before = list(effects)
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, reached[0].collect)
        self.assertEqual(before, effects)
        self.assertFalse(call._discovered)

    def test_owned_collector_nss_loss_has_no_head_or_interfaces(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='resolver_loss')
        self.assertEqual(1, effects.count('resolve'))
        self.assertNotIn('head', effects)
        self.assertNotIn('interfaces', effects)
        self.assertNotIn('collector-complete', reached)

    def test_owned_collector_old_companion_has_no_reader_or_export(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='old_companion')
        self.assertEqual(1, effects.count('worker-origin'))
        self.assertNotIn('initiator', effects)
        self.assertEqual([], reached)
        self.assertFalse(call._discovered)

    def test_owned_collector_wrong_worker_reply_has_no_later_readers(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='malformed_initiator')
        self.assertEqual(1, effects.count('initiator'))
        self.assertNotIn('wwpns', effects)
        self.assertNotIn('collector-complete', reached)

    def test_owned_collector_current_bdm_drift_after_interfaces_has_no_result(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='interfaces_db_drift')
        self.assertEqual(1, effects.count('interfaces'))
        self.assertIn('persisted-drift', effects)
        self.assertNotIn('collector-complete', reached)
        self.assertFalse(call._discovered)

    def test_owned_collector_origin_drift_in_current_rpc_prevents_next_flag_leaf(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='current_origin_drift')
        self.assertEqual(1, effects.count('head'))
        self.assertIn('current-origin-drift', effects)
        self.assertNotIn('ipv6', effects)
        self.assertNotIn('interfaces', effects)
        self.assertNotIn('collector-complete', reached)

    def test_owned_collector_incomplete_during_origin_observer_prevents_next_flag(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='origin_scope_incomplete')
        self.assertEqual(1, effects.count('head'))
        self.assertIn('marked-incomplete', effects)
        self.assertNotIn('ipv6', effects)
        self.assertNotIn('interfaces', effects)
        self.assertNotIn('collector-complete', reached)

    def test_owned_collector_committed_completion_reply_loss_never_exports(self):
        self.discover('nfs', loss='collector')

    def test_owned_legacy_export_reply_loss_cannot_repeat_collector_or_initialize(self):
        self.discover('fibre_channel', attachment=False, loss='discovery')

    def test_owned_collector_incomplete_during_last_current_rpc_cannot_publish(self):
        call, reached, effects, files = self.identity_bridge(collection=True, failure='final_current_incomplete')
        self.assertIn('final-current-incomplete', effects)
        self.assertNotIn('collector-complete', reached)

    def test_owned_consumption_reply_loss_cannot_repeat_collection_or_export(self):
        self.discover('nfs', loss='consume_loss')

    def test_owned_consumed_connector_substitution_never_exports(self):
        self.discover('nfs', loss='consumed_result')

    def test_owned_same_grant_copied_collector_cannot_supply_export(self):
        self.discover('nfs', loss='foreign_collector')

    def owned_version_process(self, outcome='success'):
        import os
        from os_brick.privileged import ordinary_connector as origins
        from nova.virt import block_device
        from nova.volume import cinder
        from nova.virt.libvirt import ordinary_connector_identity as bridge
        from nova.virt.libvirt import ordinary_connector_process as transport
        from nova.tests.unit.virt.libvirt import test_ordinary_connector_process as process_tests
        clock = transport.time.monotonic
        data = process_tests.ProcessTest.fixture(self)
        native, security, env, nodes, fds, calls, expected, mechanics_scope, state, process = data
        self.enterContext(mock.patch.object(native.time, 'monotonic', clock))
        origins.os.getpid = lambda: os.getpid()
        self.enterContext(mock.patch.object(origins, '_INCARNATION', (os.getpid(), origins._INCARNATION[1])))
        if outcome == 'absent':
            del nodes['/usr/bin/nvme']
        if outcome == 'nonzero':
            state['status'] = 7 << 8
        expected = origins.observe_compute_origin()
        worker = copy.deepcopy(expected)
        worker.update(origin='osbrick', incarnation=uuids.worker_process, pid=os.getpid()+1)
        worker['credentials'].update(uid=(0,)*4, gid=(0,)*4, groups=(0,))
        self.enterContext(mock.patch.object(origins, 'observe_origin', return_value=worker))
        self.enterContext(mock.patch.object(origins, 'read_system_uuid', return_value=dict(
            version=1, purpose='system_uuid', origin=worker, kind='read', value=uuids.system)))
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        obj = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, uuids.instance)
        guard = self.make_guard()
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', ordinary_md_runtime.State())
        self.wire()
        call = guard.attach(self.context, guard._driver, instance, block_device.convert_volume(obj), cinder.API())
        current_original = objects.InstanceDeviceMutation.ordinary_nvme_attach_current
        currents, observed, holders, changed, refused = [], [], [], [], []
        blocked_outcomes = ('owner_timeout', 'owner_interrupt')
        loss_outcomes = blocked_outcomes + ('nohandle', 'start_loss')
        reached, resume = native.threading.Event(), native.threading.Event()
        loss_markers = []
        spawn = native.subprocess.Popen
        if outcome in blocked_outcomes + ('nohandle',):
            def lost_spawn(*args, **kwargs):
                loss_markers.append('constructor')
                reached.set()
                if outcome == 'nohandle':
                    raise OSError('PRIVATE-CONSTRUCTOR-LOSS')
                if not resume.wait(3):
                    raise TimeoutError('fixture did not release constructor')
                return spawn(*args, **kwargs)
            self.enterContext(mock.patch.object(native.subprocess, 'Popen', lost_spawn))
        if outcome in blocked_outcomes:
            import eventlet
            yielding = eventlet.sleep
            def interrupted_wait(delay=0):
                if reached.is_set() and 'owner' not in loss_markers:
                    loss_markers.append('owner')
                    entry = holders[0]._version_query
                    if outcome == 'owner_timeout':
                        entry.deadline = clock() - 1
                    else:
                        raise RuntimeError('PRIVATE-OWNER-INTERRUPTION')
                return yielding(delay)
            self.enterContext(mock.patch.object(eventlet, 'sleep', interrupted_wait))
        if outcome == 'start_loss':
            start = native.threading.Thread.start
            def lost_start(thread):
                start(thread)
                loss_markers.append('started')
                raise RuntimeError('PRIVATE-START-LOSS')
            self.enterContext(mock.patch.object(native.threading.Thread, 'start', lost_start))
        from nova.virt.libvirt import ordinary_connector_program as programs
        def current(*args):
            self.assertEqual(call.thread, ordinary_md_runtime.THREAD.get_ident())
            ready = [entry for entry in native._PENDING.values() if entry.ready and not entry.permitted]
            currents.append(bool(ready))
            if ready and not changed and outcome in ('ready_drift', 'ready_deadline'):
                if outcome == 'ready_drift':
                    self.mutate_bdm(attachment_id=uuids.changed_attachment)
                else:
                    ready[0].deadline = clock() - 1
                changed.append(outcome)
            return current_original(*args)
        self.enterContext(mock.patch.object(objects.InstanceDeviceMutation,
            'ordinary_nvme_attach_current', side_effect=current))
        def run():
            with call:
                collector = bridge.Owned(call)
                holders.append(collector)
                collector.system_uuid()
                if outcome == 'copy':
                    collector._begin('version')
                    try:
                        programs.nvme_version(copy.copy(collector))
                    except exception.DeviceMutationConflict:
                        refused.append('copy')
                    observed.append(programs.nvme_version(collector)['present'])
                else:
                    if outcome == 'dto':
                        try:
                            programs.nvme_version(copy.deepcopy(expected))
                        except exception.DeviceMutationConflict:
                            refused.append('dto')
                    observed.append(collector.nvme_present())
                    if outcome == 'repeat':
                        try:
                            collector.nvme_present()
                        except exception.OrdinaryNVMeConsumerIncomplete:
                            refused.append('repeat')
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        self.assertEqual(uuids.system, holders[0]._system)
        entry = getattr(holders[0], '_version_query', None)
        if outcome in loss_outcomes:
            try:
                self.assertEqual([], observed)
                self.assertTrue(entry.unknown)
                self.assertIsNone(entry.result)
                self.assertIs(native._PENDING[entry.token], entry)
                self.assertGreater(call.scope._workers, 0)
                if outcome in blocked_outcomes:
                    self.assertEqual(['constructor', 'owner'], loss_markers)
                    self.assertTrue(entry.thread.is_alive())
                    self.assertFalse(entry.done)
                    self.assertTrue(fds)
                elif outcome == 'nohandle':
                    self.assertEqual(['constructor'], loss_markers)
                    self.assertTrue(fds)
                    self.assertIsNone(entry.process)
                else:
                    self.assertEqual(['started'], loss_markers)
                    self.assertTrue(entry.start_failed)
                with mock.patch.object(native, 'CAPACITY', 1):
                    self.assertRaises(exception.DeviceMutationConflict,
                                      native._register, call.scope, expected)
                self.assertRaises(exception.DeviceMutationConflict,
                                  programs.nvme_version, holders[0])
            finally:
                resume.set()
                entry.thread.join(2)
                self.assertFalse(entry.thread.is_alive())
                if outcome in ('nohandle', 'start_loss'):
                    process_tests.ProcessTest.dispose_fake_quarantine(self, native, entry)
        if entry is not None and entry.thread is not None:
            entry.thread.join(2)
            self.assertFalse(entry.thread.is_alive())
        if outcome in ('ready_drift', 'ready_deadline'):
            self.assertEqual([outcome], changed)
            self.assertEqual([], observed)
            self.assertIn(True, currents)
            self.assertTrue(entry.unknown)
            self.assertIsNone(entry.result)
            self.assertEqual([], [row for row in state['events'] if row[0] == 'spawn'])
        elif outcome in loss_outcomes:
            self.assertEqual([], observed)
            self.assertIsNone(entry.result)
            self.assertTrue(entry.unknown)
            self.assertEqual(1 if outcome in blocked_outcomes else 0,
                             len([row for row in state['events'] if row[0] == 'spawn']))
            if outcome in blocked_outcomes:
                self.assertTrue(entry.closed)
                self.assertEqual(0, process.returncode)
        elif outcome == 'absent':
            self.assertEqual([False], observed)
            self.assertNotIn(True, currents)
            self.assertEqual([], [row for row in state['events'] if row[0] == 'spawn'])
        else:
            self.assertEqual([outcome != 'nonzero'], observed)
            self.assertIn(True, currents)
            self.assertEqual(1, len([row for row in state['events'] if row[0] == 'spawn']))
            self.assertEqual(7 if outcome == 'nonzero' else 0, process.returncode)
        if outcome in ('copy', 'dto', 'repeat'):
            self.assertEqual([outcome], refused)
        self.assertEqual({}, fds)
        self.assertEqual(dict(self.before, attachment_id=uuids.changed_attachment)
                         if outcome == 'ready_drift' else self.before, self.binding())
        self.assertTrue(ordinary_md_runtime.STATE.pending)
        self.assertFalse(call._discovered)
        self.assertFalse(holders[0]._consumed)

    def test_owned_version_actual_gate_reaches_retained_child_and_current_rendezvous(self):
        self.owned_version_process()

    def test_owned_version_ready_current_bdm_drift_blocks_child(self):
        self.owned_version_process('ready_drift')

    def test_owned_version_ready_reply_after_deadline_cannot_release_child(self):
        self.owned_version_process('ready_deadline')

    def test_owned_version_complete_absence_does_not_spawn(self):
        self.owned_version_process('absent')

    def test_owned_version_settled_nonzero_is_false_not_unknown(self):
        self.owned_version_process('nonzero')

    def test_owned_version_copied_owner_cannot_replace_actual_version_step(self):
        self.owned_version_process('copy')

    def test_owned_version_truthful_origin_dto_is_not_owner(self):
        self.owned_version_process('dto')

    def test_owned_version_success_cannot_be_repeated_before_final_consume(self):
        self.owned_version_process('repeat')

    def test_owned_version_owner_timeout_retains_blocked_spawn_and_discards_late_exit(self):
        self.owned_version_process('owner_timeout')

    def test_owned_version_owner_interruption_retains_blocked_spawn_and_discards_late_exit(self):
        self.owned_version_process('owner_interrupt')

    def test_owned_version_nohandle_keeps_contexts_registration_and_capacity(self):
        self.owned_version_process('nohandle')

    def test_owned_version_started_thread_reply_loss_never_spawns(self):
        self.owned_version_process('start_loss')

    def test_present_version_collector_reaches_full_incoming_attachment_ack(self):
        self.native_attach(program=True)

    def test_present_version_collector_reaches_full_incoming_legacy_ack(self):
        self.native_attach(attachment=False, program=True)

    def test_present_version_missing_identity_creation_reaches_full_incoming_ack(self):
        self.native_attach(program=True, missing=True)

    def test_manager_incoming_owns_collector_guest_bdm_cinder_and_notifications(self):
        self.native_attach(program=True, manager=True)

    def test_manager_incoming_legacy_branch_preserves_lifetime(self):
        self.native_attach(program=True, manager=True, attachment=False)

    def test_public_manager_incoming_reaches_lock_owner_and_final_ack(self):
        self.native_attach(program=True, manager=True, public=True)

    def test_public_manager_start_notification_loss_keeps_bdm_without_export(self):
        self.native_attach(program=True, manager=True, public=True, failure='notify_start')

    def test_public_manager_end_notification_loss_keeps_staged_bdm_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='notify_end')

    def test_public_manager_usage_notification_loss_keeps_staged_bdm_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='usage')

    def test_public_manager_committed_guest_loss_keeps_bdm_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='guest_committed')

    def test_public_manager_committed_final_ack_loss_keeps_bdm_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='confirm')

    def manager_non_nvme(self, *, attachment=True, failure=None, protocol='nfs'):
        from nova.compute import manager as manager_module
        from nova.compute import utils as compute_utils
        from nova.tests.unit.virt.libvirt import ordinary_connector_fixture
        from nova.virt import block_device
        from nova.virt.libvirt import ordinary_nvme_attach as incoming
        from nova.volume import cinder
        if not attachment:
            self.mutate_bdm(attachment_id=None)
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        obj = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, uuids.instance)
        bdm = block_device.convert_volume(obj)
        guard = self.make_guard()
        api = cinder.API()
        compute = object.__new__(manager_module.ComputeManager)
        compute.host, compute.driver, compute.volume_api = 'compute1', guard._driver, api
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', ordinary_md_runtime.State())
        self.wire()
        calls, events, exports, saved, errors = [], [], [], [], []
        original_attach = guard.attach
        def admitted(*args):
            call = original_attach(*args)
            calls.append(call)
            connector, steps = ordinary_connector_fixture.install(self, call)
            exports.append((connector, steps))
            return call
        self.enterContext(mock.patch.object(guard, 'attach', side_effect=admitted))
        # Notification payload construction is covered by native_attach's actual
        # public manager controls. Here only the handoff/BDM/Cinder chain varies.
        self.enterContext(mock.patch.object(compute_utils, 'notify_about_volume_attach_detach'))
        self.enterContext(mock.patch.object(compute, '_notify_about_instance_usage'))
        self.enterContext(mock.patch.object(guard._driver, 'get_volume_connector', side_effect=AssertionError('unexpected generic getter')))
        volume = dict(id=uuids.volume, size=7, multiattach=False, attach_status='detached')
        self.enterContext(mock.patch.object(api, 'get', return_value=volume))
        self.enterContext(mock.patch.object(api, 'check_availability_zone'))
        self.assertIsNone(self.before['volume_size'])
        ci = dict(driver_volume_type=protocol, data=dict(volume_id=uuids.volume))
        def discover(*args):
            events.append('discovery')
            self.assertTrue(ordinary_md_runtime.STATE.pending)
            self.assertEqual(exports[0][0], args[2])
            return dict(connection_info=copy.deepcopy(ci)) if attachment else copy.deepcopy(ci)
        self.enterContext(mock.patch.object(api, 'attachment_update_once' if attachment else 'initialize_connection_once', side_effect=discover))
        for duplicate in ('attachment_update', 'initialize_connection'):
            self.enterContext(mock.patch.object(api, duplicate, side_effect=AssertionError('repeated export')))
        def native(*args, **kwargs):
            events.append('driver')
            self.assertFalse(ordinary_md_runtime.STATE.pending)
            self.assertTrue(calls[0].finished)
            self.assertFalse(calls[0]._gate._exit_callbacks)
            self.assertIs(calls[0].connection, args[1])
            self.assertIs(calls[0].context, args[0])
            if failure == 'ordinary_driver':
                raise RuntimeError('ORDINARY-DRIVER-FAILURE')
        self.enterContext(mock.patch.object(guard._driver, 'attach_volume', side_effect=native))
        self.enterContext(mock.patch.object(api, 'attachment_complete' if attachment else 'attach',
                                           side_effect=lambda *args, **kwargs: events.append('cinder')))
        for cleanup in ('attachment_delete', 'terminate_connection', 'unreserve_volume', 'detach'):
            self.enterContext(mock.patch.object(api, cleanup,
                side_effect=lambda *args, _name=cleanup, **kwargs: events.append(_name)))
        original_save = bdm.save
        def save():
            saved.append(True)
            return original_save()
        self.enterContext(mock.patch.object(bdm, 'save', side_effect=save))
        handoff = incoming.AttachCall.legacy_connection
        def selected(call, *args):
            events.append('handoff')
            values = list(args)
            if failure == 'wrong_context':
                values[1] = values[1].elevated()
            elif failure == 'changed_binding':
                bdm._bdm_obj.attachment_id = uuids.changed_attachment
            elif failure == 'wrong_protocol':
                call.connection['driver_volume_type'] = 'iscsi'
            elif failure == 'repeat':
                handoff(call, *values)
            return handoff(call, *values)
        self.enterContext(mock.patch.object(incoming.AttachCall, 'legacy_connection', new=selected))
        try:
            compute._attach_volume(self.context, instance, bdm)
        except BaseException as error:
            errors.append(type(error))
        if failure and failure != 'ordinary_driver':
            self.assertEqual([exception.OrdinaryNVMeConsumerIncomplete], errors)
            self.assertEqual(['discovery', 'handoff'], events)
            self.assertEqual([], saved)
            self.assertEqual(self.before, self.binding())
        elif failure == 'ordinary_driver':
            self.assertEqual([RuntimeError], errors)
            self.assertIn('driver', events)
            self.assertIn('attachment_delete' if attachment else 'terminate_connection', events)
        else:
            self.assertEqual([], errors)
            self.assertEqual(['discovery', 'handoff', 'driver', 'cinder'], events)
            self.assertTrue(saved)
            self.assertEqual(protocol, self.binding()['connection_info']['driver_volume_type'])
        self.assertEqual(1, events.count('discovery'))
        self.assertEqual(1, exports[0][1].count('search'))
        self.assertTrue(calls[0].finished)
        self.assertEqual('CONFIRMED', calls[0].record['phases'][contract.PHASE]['state'])

    def test_manager_non_nvme_same_ci_handoff_rejects_wrong_context_before_save(self):
        self.manager_non_nvme(failure='wrong_context')

    def test_manager_non_nvme_same_ci_handoff_rejects_changed_binding_before_save(self):
        self.manager_non_nvme(failure='changed_binding')

    def test_manager_non_nvme_same_ci_handoff_rejects_protocol_drift_before_driver(self):
        self.manager_non_nvme(failure='wrong_protocol')

    def test_manager_non_nvme_same_ci_handoff_rejects_repeat_before_save(self):
        self.manager_non_nvme(failure='repeat')

    def test_manager_non_nvme_nfs_handoff_exports_once_and_releases_before_driver(self):
        self.manager_non_nvme()

    def test_manager_non_nvme_fc_legacy_handoff_exports_once_and_releases_before_driver(self):
        self.manager_non_nvme(attachment=False, protocol='fibre_channel')

    def test_manager_non_nvme_driver_failure_after_handoff_keeps_legacy_cleanup(self):
        self.manager_non_nvme(failure='ordinary_driver')

    def test_public_manager_owned_wrong_context_entry_cannot_save_or_compensate(self):
        self.native_attach(program=True, manager=True, public=True, failure='entry_context')

    def test_public_manager_owned_volume_get_error_cannot_save_or_compensate(self):
        self.native_attach(program=True, manager=True, public=True, failure='volume_get')

    def test_public_manager_owned_az_error_cannot_save_or_compensate(self):
        self.native_attach(program=True, manager=True, public=True, failure='availability_zone')

    def test_public_manager_owned_connection_guard_error_cannot_save_or_compensate(self):
        self.native_attach(program=True, manager=True, public=True, failure='connection_guard')

    def test_public_manager_old_companion_refuses_before_export_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='old_companion')

    def test_public_manager_missing_guard_preserves_bdm_without_effect(self):
        self.native_attach(program=True, manager=True, public=True, failure='guard_missing')

    def test_public_manager_collector_reply_loss_cannot_export_or_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='collector_reply')

    def test_public_manager_discovery_reply_loss_keeps_bdm_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='discover')

    def test_public_manager_committed_stage_loss_keeps_bdm_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='stage')

    def test_public_manager_cinder_complete_loss_keeps_staged_bdm_without_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, failure='cinder')

    def test_public_manager_discovery_current_drift_prevents_connect(self):
        self.native_attach(program=True, manager=True, public=True, failure='manager_current_drift')

    def test_public_manager_post_connect_current_drift_prevents_guest(self):
        self.native_attach(program=True, manager=True, public=True, failure='pre_guest_attachment')

    def test_public_manager_update_db_final_save_loss_keeps_parent_before_notifications(self):
        self.native_attach(program=True, manager=True, public=True, failure='final_save')

    def test_public_manager_overlay_block_bind_collector_reaches_final_ack(self):
        self.native_attach(program=True, manager=True, public=True, block_overlay=True)

    def test_public_manager_legacy_overlay_block_bind_collector_reaches_final_ack(self):
        self.native_attach(program=True, manager=True, public=True, block_overlay=True, attachment=False)

    def test_public_manager_overlay_source_drift_prevents_discovery_and_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, block_overlay=True, failure='overlay_source_drift')

    def test_public_manager_unexposed_block_source_collector_reaches_final_ack(self):
        self.native_attach(program=True, manager=True, public=True, block_overlay=True, overlay_missing=True)

    def test_public_manager_appearing_block_source_prevents_discovery_and_cleanup(self):
        self.native_attach(program=True, manager=True, public=True, block_overlay=True, overlay_missing=True, failure='overlay_source_drift')
