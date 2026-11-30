# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed conductor publication; SQLite is not host/RR/native qualification."""
import copy
import fixtures
from unittest import mock

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import context, exception, objects, test
from nova.compute import device_mutation
from nova.compute import ordinary_nvme_legacy as contract
from nova.db.main import api as db
from nova.db.main import models
from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell


class LegacyDBTest(test.TestCase):
    NUMBER_OF_CELLS = 2

    def setUp(self):
        super().setUp()
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1', binary='nova-compute', topic='compute',
                                            version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state='spawning'))
        self.cell = bind_test_cell(self, uuids.instance)
        self.ci = dict(driver_volume_type='nvmeof', serial=uuids.volume,
                       data=dict(target_nqn='nqn.test:volume', vol_uuid=uuids.namespace, secret='PRIVATE-CANARY'))
        self.request = contract.request('connect', uuids.instance, 'project', self.cell.uuid, self.ci, {})

    def wire(self):
        from nova.conductor import rpcapi
        from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire): indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api', indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        return wire

    def publish(self, token=uuids.operation):
        return objects.InstanceDeviceMutation.ordinary_nvme_publish(self.context, token,
            'compute1', self.cell.uuid, uuids.executor, self.request)

    def make_guard(self, native=None):
        from nova.virt.libvirt import driver, host, ordinary_nvme_guard
        if native is None:
            native = object.__new__(driver.LibvirtDriver)
            native._host = object.__new__(host.Host)
        guard = ordinary_nvme_guard.Guard(native._host, self.context, 'compute1', driver=native)
        native._host._ordinary_nvme_guard = guard
        return guard

    def test_actual_conductor_unsaved_ci_publication_and_exact_settlement(self):
        wire = self.wire()
        record = self.publish()
        self.assertEqual('call_only', record['action_receipts']['legacy_nvme']['mode'])
        self.assertEqual('current', record['action_receipts']['legacy_nvme']['instance_state'])
        self.assertNotIn('PRIVATE-CANARY', jsonutils.dumps(record))
        state = record['phases']['legacy_nvme_connect']
        self.assertEqual('DISPATCHED', state['state'])
        self.assertTrue(contract.pending(record))
        result = dict(version=1, completed=True, action='connect')
        saved = objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'],
            'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record), state['grant'], result)
        self.assertEqual([], contract.pending(saved))
        self.assertEqual('succeeded', saved['status'])
        self.assertIsNotNone(saved['closed_at'])
        self.assertTrue(wire.calls)

    def test_deleted_absent_and_source_moved_keep_explicit_call_only(self):
        for state in ('deleted', 'absent', 'current'):
            with db.get_context_manager(self.context).writer.using(self.context):
                query = self.context.session.query(models.Instance).filter_by(uuid=uuids.instance)
                if state == 'deleted': query.update(dict(deleted=1))
                elif state == 'absent': query.delete()
                else:
                    self.context.session.add(models.Instance(uuid=uuids.instance, project_id='project',
                        user_id='user', host='destination', vm_state='active', deleted=0,
                        device_admission_generation=0))
            record = self.publish()
            binding = record['action_receipts']['legacy_nvme']
            self.assertEqual(state, binding['instance_state'])
            self.assertEqual('call_only', binding['mode'])
            self.assertEqual('compute1', record['admitted_host'])
            self.assertIn(['all_host', '*'], contract.pending(record)[0]['keys'])
            if state != 'current': self.assertEqual(0, record['admission_generation'])
            # Independent fixture scenarios; not a production uncertainty cleanup.
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.query(models.InstanceDeviceMutation).delete()

    def test_lost_publication_unknown_off_and_foreign_owner_never_release(self):
        record = self.publish()
        grant = record['phases']['legacy_nvme_connect']['grant']
        self.flags(device_mutation_enabled=False, group='compute')
        self.assertRaises(exception.DeviceMutationConflict, self.publish, uuids.other_operation)
        wrong = dict(device_mutation.owner(record), id=uuids.foreign)
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_nvme_confirm, self.context, record['id'],
            'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], wrong, grant,
            dict(version=1, completed=True, action='connect'))
        saved = objects.InstanceDeviceMutation.ordinary_nvme_unknown(self.context, record['id'],
            'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record), grant)
        self.assertEqual('UNKNOWN', saved['phases']['legacy_nvme_connect']['state'])
        values = objects.InstanceDeviceMutation.ordinary_md_reservations(self.context, 'compute1', self.cell.uuid)
        self.assertEqual([record['id']], [value['operation_id'] for value in values['reservations']])
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.ordinary_nvme_confirm, self.context, saved['id'],
            'compute1', self.cell.uuid, saved['request']['consumer'], saved['revision'], device_mutation.owner(saved), grant,
            dict(version=1, completed=True, action='connect'))

    def test_transition_locks_actual_instance_before_journal_after_service(self):
        from sqlalchemy import event
        record = self.publish()
        engine = db.get_engine(context=self.context)
        sql = []
        def capture(conn, cursor, statement, parameters, context_, executemany):
            sql.append(statement.lower())
        event.listen(engine, 'before_cursor_execute', capture)
        try:
            objects.InstanceDeviceMutation.ordinary_nvme_unknown(self.context, record['id'],
                'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record),
                record['phases']['legacy_nvme_connect']['grant'])
        finally:
            event.remove(engine, 'before_cursor_execute', capture)
        barrier = next(i for i, text in enumerate(sql) if text.startswith('update services'))
        own = next(i for i, text in enumerate(sql) if i > barrier and 'from instances' in text)
        journal = next(i for i, text in enumerate(sql) if i > barrier and 'from instance_device_mutations' in text)
        self.assertLess(own, journal)

    def test_runtime_reader_accepts_distinct_consumer_slot_without_bdm(self):
        from nova.compute import ordinary_md_runtime
        self.publish()
        self.wire()
        reader = ordinary_md_runtime.Reader(self.context, 'compute1')
        reader.refresh()
        self.assertEqual('consumer', reader.values[0]['slot'])
        self.assertNotIn('bdm_uuid', reader.values[0])

    def later_delete_boundary(self, enabled=False, outage=False, pending='same'):
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.unit.compute.test_ordinary_nvme_uncertainty import MigrationFlowTest
        from nova.virt.libvirt import driver, host
        from nova.compute import ordinary_md_runtime as runtime
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.flags(host='compute1')
        self.flags(device_mutation_enabled=enabled, group='compute')
        if pending == 'other':
            db.instance_create(self.context, dict(uuid=uuids.other_instance,
                project_id='project', user_id='user', host='compute1'))
            self.request = contract.request('connect', uuids.other_instance,
                'project', self.cell.uuid, self.ci, {})
        record = self.publish() if pending != 'none' else None
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        self.wire()
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        compute = MigrationFlowTest.compute(self)
        native = object.__new__(driver.LibvirtDriver); native._host = object.__new__(host.Host)
        native._destroy = mock.Mock(); native.cleanup = mock.Mock()
        native._device_event_handler = mock.Mock()
        compute._delete_instance = lambda ctxt, inst, bdms: native.destroy(ctxt, inst, [])
        compute._set_instance_obj_error_state = mock.Mock(); compute._instance_update = mock.Mock()
        before = (instance.host, instance.vm_state, instance.task_state)
        import contextlib
        from eventlet import timeout
        with timeout.Timeout(5), (mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_md_reservations',
                side_effect=RuntimeError('PRIVATE-READ-ERROR')) if outage else contextlib.nullcontext()):
            if pending == 'same' or outage:
                error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                    compute.terminate_instance, self.context, instance, [])
                self.assertNotIn('PRIVATE-READ-ERROR', str(error))
            else:
                compute.terminate_instance(self.context, instance, [])
        self.assertEqual(before, (instance.host, instance.vm_state, instance.task_state))
        if pending == 'same' or outage:
            native._destroy.assert_not_called(); native.cleanup.assert_not_called()
        else:
            native._destroy.assert_called_once_with(instance)
            native.cleanup.assert_called_once()
        compute._set_instance_obj_error_state.assert_not_called(); compute._instance_update.assert_not_called()
        compute.volume_api.attachment_delete.assert_not_called()
        return record

    def test_pending_consumer_new_delete_keeps_typed_consequence_feature_off(self):
        self.later_delete_boundary()

    def test_pending_consumer_new_delete_keeps_typed_consequence_feature_on(self):
        self.later_delete_boundary(enabled=True)

    def test_failed_authority_unreadable_classification_cannot_allow_outer_cleanup(self):
        self.later_delete_boundary(outage=True)

    def test_other_instance_pending_does_not_become_this_delete_incomplete(self):
        self.later_delete_boundary(pending='other')

    def test_clear_ordinary_delete_keeps_actual_native_body_route(self):
        self.later_delete_boundary(pending='none')

    def test_require_legacy_unprotected_preserves_typed_pending_even_closed_unknown(self):
        from oslo_utils import timeutils
        record = self.publish()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            objects.InstanceDeviceMutation.require_legacy_unprotected, self.context, uuids.instance)
        record = objects.InstanceDeviceMutation.ordinary_nvme_unknown(self.context, record['id'],
            'compute1', self.cell.uuid, record['request']['consumer'], record['revision'],
            device_mutation.owner(record), record['phases']['legacy_nvme_connect']['grant'])
        with db.get_context_manager(self.context).writer.using(self.context):
            row = self.context.session.query(models.InstanceDeviceMutation).filter_by(id=record['id']).one()
            row.closed_at = timeutils.utcnow(); row.status = 'failed'
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
            objects.InstanceDeviceMutation.require_legacy_unprotected, self.context, uuids.instance)

    def test_direct_driver_failed_admission_classifies_same_instance_pending(self):
        from nova.tests import fixtures as nova_fixtures
        from nova.virt.libvirt import driver, host
        from nova.compute import ordinary_md_runtime as runtime
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.flags(host='compute1')
        self.flags(device_mutation_enabled=False, group='compute')
        self.publish()
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        self.wire()
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        native = object.__new__(driver.LibvirtDriver); native._host = object.__new__(host.Host)
        native._destroy = mock.Mock(); native.cleanup = mock.Mock()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, native.destroy,
                          self.context, instance, [])
        native._destroy.assert_not_called(); native.cleanup.assert_not_called()

    def test_current_classifier_releases_completed_history_and_preserves_unrelated_hold(self):
        record = self.publish()
        objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'], 'compute1',
            self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record),
            record['phases']['legacy_nvme_connect']['grant'], dict(version=1, completed=True, action='connect'))
        self.assertIs(True, objects.InstanceDeviceMutation.require_legacy_unprotected(self.context, uuids.instance))
        peer = self.generic_secret_peer()
        peer.dispatched()
        error = self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.require_legacy_unprotected, self.context, uuids.instance)
        self.assertIs(type(error), exception.DeviceMutationConflict)

    def admit_lun(self):
        from nova.db.main import lun_hotplug
        return lun_hotplug.admit(self.context, instance_uuid=uuids.instance, project_id='project',
            volume_id=uuids.lun_volume, kind='attach', request={'device_type': 'lun'},
            idempotency_key=uuids.key, host='compute1', task_state='volume_hotplug')

    def test_legacy_first_excludes_first_lun_at_actual_admission(self):
        db.instance_update(self.context, uuids.instance, dict(task_state=None))
        self.publish()
        self.assertRaises(exception.LunHotplugConflict, self.admit_lun)

    def test_first_lun_first_excludes_legacy_publication(self):
        db.instance_update(self.context, uuids.instance, dict(task_state=None))
        self.admit_lun()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_current_public_match_is_only_correlation_and_quiescent_topology_coexists(self):
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm, instance_uuid=uuids.instance,
            volume_id=uuids.volume, attachment_id=uuids.attachment, source_type='volume',
            destination_type='volume', device_name='/dev/vdb', connection_info=jsonutils.dumps(self.ci)), legacy=False)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(instance_uuid=uuids.instance))
        record = self.publish()
        correlation = record['action_receipts']['legacy_nvme']
        self.assertEqual('current_public_match', correlation['mode'])
        self.assertEqual(uuids.bdm, correlation['bdm_uuid'])
        self.assertNotIn(['all_host', '*'], contract.pending(record)[0]['keys'])

    def test_publication_reads_peer_journals_before_current_bdm_correlation(self):
        from sqlalchemy import event
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm, instance_uuid=uuids.instance,
            volume_id=uuids.volume, attachment_id=uuids.attachment, source_type='volume',
            destination_type='volume', device_name='/dev/vdb', connection_info=jsonutils.dumps(self.ci)), legacy=False)
        engine, sql = db.get_engine(context=self.context), []
        def capture(conn, cursor, statement, parameters, context_, executemany): sql.append(statement.lower())
        event.listen(engine, 'before_cursor_execute', capture)
        try: self.publish()
        finally: event.remove(engine, 'before_cursor_execute', capture)
        peer = max(i for i, text in enumerate(sql) if 'from instance_device_mutations' in text)
        bdm = next(i for i, text in enumerate(sql) if 'from block_device_mapping' in text)
        self.assertLess(peer, bdm)

    def test_owner_context_confirms_only_after_synchronous_return(self):
        from nova.compute import ordinary_md_runtime as runtime
        from types import SimpleNamespace
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        with guard.consumer(instance, self.ci, 'connect', {}) as call:
            self.assertEqual('DISPATCHED', call.record['phases']['legacy_nvme_connect']['state'])
            self.assertTrue(call.scope._started)
            # Public owner-side OVO between settled native subcalls is allowed.
            reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
            self.assertEqual(call.record['id'], reader.values[0]['operation_id'])
            call.scope.native_call(lambda: None)
        self.assertEqual('succeeded', call.record['status'])
        self.assertFalse(runtime.STATE.pending)
        self.assertFalse(hasattr(instance, '_ordinary_nvme_invocation'))

    def common_chain(self, action, failure=None, initial_build=False, explicit_attach=False,
                     instance_state='current', outer_attach=None, nullable=False):
        import contextlib
        from types import SimpleNamespace
        from os_brick import utils
        from os_brick.initiator import linuxscsi
        from os_brick.initiator.connectors import nvmeof
        from oslo_privsep import comm
        from nova.compute import ordinary_md_runtime as runtime, volume_secret_contract
        from nova.compute import manager, utils as compute_utils
        from nova import exception_wrapper
        from nova.tests.unit import fake_block_device
        from nova.tests import fixtures as nova_fixtures
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.virt.libvirt import driver, host, ordinary_nvme_initialization as origin
        from nova.virt.libvirt.volume import nvme
        self.useFixture(nova_fixtures.LibvirtFixture())
        if outer_attach is not None: explicit_attach = True
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        if initial_build:
            db.instance_update(self.context, uuids.instance,
                dict(vm_state='building', task_state='spawning', launched_at=None))
        if instance_state != 'current':
            with db.get_context_manager(self.context).writer.using(self.context):
                query = self.context.session.query(models.Instance).filter_by(uuid=uuids.instance)
                if instance_state == 'absent': query.delete()
                elif instance_state == 'deleted': query.update(dict(deleted=1))
                elif instance_state == 'moved': query.update(dict(host='destination'))
                else: self.fail('invalid test state')
        self.wire()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project', image_meta={},
                                   host='destination' if instance_state == 'moved' else 'compute1')
        if outer_attach is not None:
            instance = objects.Instance(self.context, uuid=uuids.instance, project_id='project',
                host='compute1', image_ref='', system_metadata={})
        native = object.__new__(driver.LibvirtDriver)
        native._host = object.__new__(host.Host)
        guard = self.make_guard(native)
        effects, calls = [], []
        if explicit_attach:
            self.flags(device_mutation_enabled=False, group='compute')
        instance.save = lambda: effects.append('metadata-save')
        selected_guest = mock.Mock()
        selected_guest.get_power_state.return_value = 1
        selected_guest.attach_device.side_effect = lambda *a, **kw: effects.append('guest-attach')
        original_consumer = guard.consumer
        def consumer(*args, **kwargs):
            call = original_consumer(*args, **kwargs); calls.append(call); return call
        connector = object.__new__(nvmeof.NVMeOFConnector)
        connector._root_helper = 'fixed-test-helper'
        connector.check_multipath = lambda data: None
        def execute(*args, **kwargs):
            self.assertEqual(('blockdev', '--flushbufs', '/dev/nvme4n2'), args)
            self.assertEqual(1, kwargs['attempts'])
            self.assertGreater(calls[0].scope._workers, 1)
            effects.append('flush'); return '', ''
        connector._execute = execute
        connector._linuxscsi = object.__new__(linuxscsi.LinuxSCSI)
        connector._linuxscsi._execute = connector._execute
        connector._linuxscsi._root_helper = connector._root_helper
        connector._connect_target = lambda target: effects.append('connect') or '/dev/nvme4n2'
        connector.connect_volume = lambda *a, **kw: self.fail('unowned connector connect')
        connector.disconnect_volume = lambda *a, **kw: self.fail('unowned connector disconnect')
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector = native._host, connector
        native._attach_encryptor = mock.Mock(side_effect=AssertionError('unowned upper attach'))
        native._detach_encryptor = mock.Mock(side_effect=AssertionError('unowned upper detach'))
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume, data=dict(
            target_nqn='nqn.test:volume', host_nqn='nqn.test:host', vol_uuid=uuids.namespace,
            portals=[['192.0.2.70', '4420', 'tcp']], encrypted=True))
        if nullable: ci.pop('serial')
        link = utils._symlink_name_from_device_path('/dev/nvme4n2')
        if action == 'disconnect': ci['data']['device_path'] = link
        before = copy.deepcopy(ci)
        compute = object.__new__(manager.ComputeManager)
        compute.host, compute.driver = 'compute1', native
        compute.volume_api = mock.Mock()
        compute._notify_about_instance_usage = mock.Mock()
        compute.volume_api.get.return_value = dict(id=uuids.volume, attach_status='detached', size=1)
        compute.volume_api.initialize_connection.return_value = ci
        compute.volume_api.attachment_update.return_value = dict(connection_info=ci)
        compute.volume_api.get_volume_encryption_metadata.return_value = {}
        bdm = objects.BlockDeviceMapping(self.context,
            **fake_block_device.FakeDbBlockDeviceDict(dict(id=1, uuid=uuids.bdm,
                instance_uuid=instance.uuid, source_type='volume', destination_type='volume',
                volume_id=uuids.volume, device_name='/dev/vdb', connection_info=None)))
        if outer_attach == 'attachment': bdm.attachment_id = uuids.attachment
        secret = mock.Mock()
        secret.UUIDString.return_value = uuids.secret
        secret.usageType.return_value = fakelibvirt.VIR_SECRET_USAGE_TYPE_VOLUME
        secret.usageID.return_value = uuids.volume
        secret.XMLDesc.return_value = volume_secret_contract.secret_xml(uuids.secret, uuids.volume)
        def delete_secret():
            self.assertGreater(calls[0].scope._workers, 1)
            effects.append('secret-delete'); return 0
        secret.undefine.side_effect = delete_secret
        connection = mock.Mock()
        connection.secretLookupByUsage.return_value = secret
        connection.secretLookupByUUIDString.return_value = secret
        def publication(*args, **kwargs):
            self.assertGreater(calls[0].scope._workers, 1)
            effects.append('link' if action == 'connect' else 'unlink')
            if failure == 'native': raise comm.PrivsepTimeout('PRIVATE-CANARY')
        confirm = objects.InstanceDeviceMutation.ordinary_nvme_confirm
        def confirmation(*args):
            if not db.DISABLE_DB_ACCESS: return confirm(*args)
            self.assertEqual(0, calls[0].scope._workers)
            result = confirm(*args); effects.append('confirm')
            if failure == 'confirm': raise TimeoutError('PRIVATE-CANARY')
            return result
        real_stat = nvmeof.os.stat
        def stat(path, *args, **kwargs):
            if path == '/dev/nvme4n2': return SimpleNamespace()
            return real_stat(path, *args, **kwargs)
        with contextlib.ExitStack() as stack:
            for patch in (
                mock.patch.object(guard, 'consumer', side_effect=consumer),
                mock.patch.object(native, '_get_volume_driver', return_value=backend),
                mock.patch.object(native._host, 'get_guest', return_value=selected_guest),
                mock.patch.object(native, '_get_volume_config'),
                mock.patch.object(native, '_check_discard_for_attach_volume'),
                mock.patch.object(native, '_build_device_metadata', return_value=None),
                mock.patch.object(native, 'get_volume_connector', return_value={'host': 'compute1'}),
                mock.patch.object(objects.InstanceActionEvent, 'event_start'),
                mock.patch.object(objects.InstanceActionEvent, 'event_finish_with_failure'),
                mock.patch.object(compute_utils, 'add_instance_fault_from_exc'),
                mock.patch.object(compute_utils, 'notify_about_volume_attach_detach'),
                mock.patch.object(exception_wrapper, '_emit_legacy_exception_notification'),
                mock.patch.object(exception_wrapper, '_emit_versioned_exception_notification'),
                mock.patch.object(driver.blockinfo, 'get_info_from_bdm', return_value={'bus': 'virtio'}),
                mock.patch.object(native._host, 'get_connection', return_value=connection),
                mock.patch.object(nvmeof.Target, 'set_portals_controllers'),
                mock.patch.object(nvmeof.Portal, 'can_disconnect', return_value=False),
                mock.patch.object(nvmeof.os, 'stat', side_effect=stat),
                mock.patch.object(nvmeof.os.path, 'realpath', side_effect=lambda path: path),
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root', side_effect=publication),
                mock.patch.object(nvmeof.priv_rootwrap, 'unlink_root', side_effect=publication),
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_confirm', side_effect=confirmation),
            ):
                stack.enter_context(patch)
            bdm_save = stack.enter_context(mock.patch.object(objects.BlockDeviceMapping, 'save'))
            bdm_destroy = stack.enter_context(mock.patch.object(objects.BlockDeviceMapping, 'destroy'))
            initial = stack.enter_context(origin.Initialization(native, instance, [ci], 'initial_build')
                                          if initial_build else contextlib.nullcontext())
            kwargs = dict(nvme_initialization=initial) if initial_build else {}
            def run():
                if outer_attach is not None:
                    return compute.attach_volume(self.context, instance, bdm)
                if explicit_attach:
                    return native.attach_volume(self.context, ci, instance, '/dev/vdb')
                return getattr(native, '_' + action + '_volume')(self.context, ci, instance, **kwargs)
            if failure:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
            else:
                try:
                    run()
                except BaseException as error:
                    import traceback
                    diagnostic = []
                    while error is not None:
                        diagnostic.append((type(error).__name__, [(frame.name, frame.lineno)
                            for frame in traceback.extract_tb(error.__traceback__)]))
                        error = error.__context__
                    self.fail(str(diagnostic))
            if outer_attach is not None:
                self.assertIsNotNone(failure)
                bdm_save.assert_not_called(); bdm_destroy.assert_not_called()
                for name in ('terminate_connection', 'attachment_delete', 'unreserve_volume',
                             'detach', 'attach', 'attachment_complete'):
                    getattr(compute.volume_api, name).assert_not_called()
                compute._notify_about_instance_usage.assert_not_called()
                selected_guest.attach_device.assert_not_called()
                # This fixture deliberately has no persisted incoming BDM.
                # The current manager owns admission before Cinder discovery;
                # it cannot borrow this direct-driver legacy consumer.
                for name in ('attachment_update', 'initialize_connection',
                             'attachment_update_once', 'initialize_connection_once'):
                    getattr(compute.volume_api, name).assert_not_called()
                self.assertEqual([], calls)
                self.assertEqual([], effects)
                self.assertEqual({}, runtime.STATE.pending)
                return effects
        self.assertEqual(1, len(calls))
        call = calls[0]
        self.assertEqual(before, call.ci)
        self.assertEqual('compute1', call.record['admitted_host'])
        self.assertEqual('current' if instance_state == 'moved' else instance_state,
                         call.record['action_receipts']['legacy_nvme']['instance_state'])
        self.assertEqual('call_only', call.record['action_receipts']['legacy_nvme']['mode'])
        if initial_build:
            self.assertEqual(dict(initialization=dict(version=1, origin='initial_build',
                volume_id=uuids.volume)), call.record['request']['arguments'])
            self.assertEqual({0}, initial.claimed)
        elif explicit_attach and not nullable:
            self.assertEqual(dict(initialization=dict(version=1, origin='attach',
                volume_id=uuids.volume)), call.record['request']['arguments'])
        elif action == 'connect':
            self.assertEqual({}, call.record['request']['arguments'])
        if nullable:
            self.assertIsNone(call.record['request']['consumer']['volume_id'])
            self.assertIn(['all_host', '*'], call.record['request']['footprint']['keys'])
            connection.secretLookupByUsage.assert_not_called()
            connection.secretLookupByUUIDString.assert_not_called()
        self.assertFalse(hasattr(instance, '_ordinary_nvme_invocation'))
        if failure:
            self.assertTrue(runtime.STATE.pending)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                getattr(native, '_' + action + '_volume'), self.context, ci, instance)
        else:
            self.assertEqual('succeeded', call.record['status'])
            self.assertFalse(runtime.STATE.pending)
            self.assertEqual(link, ci['data']['device_path'])
        return effects

    def test_common_connect_mints_exact_owner_through_private_encrypted_result(self):
        self.assertEqual(['connect', 'link', 'confirm'], self.common_chain('connect'))

    def test_common_disconnect_owns_secret_delete_and_private_connector(self):
        self.assertEqual(['secret-delete', 'flush', 'unlink', 'confirm'], self.common_chain('disconnect'))

    def test_common_initial_build_derives_one_claim_before_fixed_reentry(self):
        self.assertEqual(['connect', 'link', 'confirm'], self.common_chain('connect', initial_build=True))

    def test_common_explicit_attach_alone_supplies_attach_initialization_origin(self):
        self.assertEqual(['connect', 'link', 'confirm', 'guest-attach', 'metadata-save'],
                         self.common_chain('connect', explicit_attach=True))

    def test_common_nullable_attach_has_hostwide_exclusion_without_secret_or_origin(self):
        self.assertEqual(['connect', 'link', 'confirm', 'guest-attach', 'metadata-save'],
                         self.common_chain('connect', explicit_attach=True, nullable=True))

    def test_common_connect_native_loss_cannot_confirm_or_retry(self):
        self.assertEqual(['connect', 'link'], self.common_chain('connect', 'native'))

    def test_common_connect_committed_lost_confirm_keeps_local_exclusion(self):
        self.assertEqual(['connect', 'link', 'confirm'], self.common_chain('connect', 'confirm'))

    def test_common_disconnect_unlink_loss_cannot_confirm_or_retry(self):
        self.assertEqual(['secret-delete', 'flush', 'unlink'], self.common_chain('disconnect', 'native'))

    def test_common_disconnect_committed_lost_confirm_keeps_local_exclusion(self):
        self.assertEqual(['secret-delete', 'flush', 'unlink', 'confirm'], self.common_chain('disconnect', 'confirm'))

    def test_common_source_disconnect_uses_actual_host_after_instance_moved(self):
        self.assertEqual(['secret-delete', 'flush', 'unlink', 'confirm'],
                         self.common_chain('disconnect', instance_state='moved'))

    def test_common_deleted_instance_disconnect_is_only_call_correlated(self):
        self.assertEqual(['secret-delete', 'flush', 'unlink', 'confirm'],
                         self.common_chain('disconnect', instance_state='deleted'))

    def test_common_absent_instance_disconnect_is_only_call_correlated(self):
        self.assertEqual(['secret-delete', 'flush', 'unlink', 'confirm'],
                         self.common_chain('disconnect', instance_state='absent'))

    def test_outer_legacy_attach_without_persisted_bdm_has_no_discovery(self):
        self.assertEqual([], self.common_chain('connect', 'unpublished_bdm', outer_attach='legacy'))

    def test_outer_attachment_without_persisted_bdm_has_no_discovery(self):
        self.assertEqual([], self.common_chain('connect', 'unpublished_bdm', outer_attach='attachment'))

    def common_publication_loss(self, committed):
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime
        from nova.virt.libvirt import driver, host
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        native = object.__new__(driver.LibvirtDriver)
        native._host = object.__new__(host.Host)
        self.make_guard(native)
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        original = objects.InstanceDeviceMutation.ordinary_nvme_publish
        def lost(*args):
            if not db.DISABLE_DB_ACCESS: return original(*args)
            if committed: original(*args)
            raise TimeoutError('PRIVATE-PUBLISH-CANARY')
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_publish', side_effect=lost), \
                mock.patch.object(native, '_get_volume_driver') as backend:
            error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                native._connect_volume, self.context, self.ci, instance)
            backend.assert_not_called()
        self.assertNotIn('CANARY', str(error))
        self.assertFalse(hasattr(instance, '_ordinary_nvme_invocation'))
        self.assertFalse(runtime.STATE.pending)
        reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual(int(committed), len(reader.values))
        if committed:
            self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
            with mock.patch.object(native, '_get_volume_driver') as backend:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                    native._connect_volume, self.context, self.ci, instance)
                backend.assert_not_called()

    def test_common_prepublication_transport_loss_never_enters_backend(self):
        self.common_publication_loss(False)

    def test_common_committed_publication_loss_survives_fresh_local_state(self):
        self.common_publication_loss(True)

    def extend_chain(self, failure=None, automatic=False):
        from types import SimpleNamespace
        from os_brick.initiator import linuxscsi
        from os_brick.initiator.connectors import nvmeof
        from nova.tests import fixtures as nova_fixtures
        from nova.virt.libvirt import driver, guest, host
        from nova.virt.libvirt.volume import nvme
        from nova.privsep import ordinary_nvme_header as header
        from nova.compute import ordinary_md_runtime as runtime
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        self.useFixture(nova_fixtures.LibvirtFixture())
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        native = object.__new__(driver.LibvirtDriver); native._host = object.__new__(host.Host)
        native._volume_api = mock.Mock()
        guard = self.make_guard(native)
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume, data=dict(
            target_nqn='nqn.test:volume', host_nqn='nqn.test:host', vol_uuid=uuids.namespace,
            portals=[['192.0.2.70', '4420', 'tcp']], encrypted=True, device_path='/dev/md/volume'))
        size, effects = 1 << 24, []
        connector = object.__new__(nvmeof.NVMeOFConnector)
        connector._root_helper = 'fixed-test-helper'
        connector._execute = lambda *args, **kwargs: effects.append('lower') or ('', '')
        connector._linuxscsi = object.__new__(linuxscsi.LinuxSCSI)
        connector._linuxscsi._execute = connector._execute
        if automatic:
            connector.extend_volume = lambda *a, **kw: self.fail('unowned connector extend')
        backend = object.__new__(nvme.LibvirtNVMEVolumeDriver)
        backend.host, backend.connector = native._host, connector
        domain = mock.Mock()
        domain.UUIDString.return_value = instance.uuid; domain.ID.return_value = 7
        domain.info.return_value = [1, 0, 0, 0, 0]
        domain.XMLDesc.return_value = ('<domain><devices><disk type="block" device="disk">'
            '<source dev="/dev/md/volume"/><target dev="vdb" bus="virtio"/><serial>' +
            uuids.volume + '</serial></disk></devices></domain>')
        call = None if automatic else guard.consumer(instance, ci, 'extend', dict(requested_bytes=size))
        original_consumer = guard.consumer
        def consumer(*args, **kwargs):
            nonlocal call
            self.assertIsNone(call)
            call = original_consumer(*args, **kwargs)
            return call
        def metadata(*args):
            self.assertEqual(1, call.scope._workers)
            effects.append('metadata')
            return dict(provider='luks', control_location='back-end')
        native._volume_api.get_volume_encryption_metadata.side_effect = metadata
        def resize(*args, **kwargs):
            self.assertGreater(call.scope._workers, 1)
            effects.append('qemu')
            if failure == 'qemu': raise RuntimeError('PRIVATE-CANARY')
        domain.blockResize.side_effect = resize
        ready = dict(version=1, source=dict(path='/dev/md/volume'), node={}, md=None, state=None)
        proof = dict(version=1, ready=ready, capacity=size, kind='luks1', signature='luks1',
            header=OrdinaryLuksTest().parse(capacity=size), offsets=[])
        original = objects.InstanceDeviceMutation.ordinary_nvme_confirm
        def confirm(*args):
            if not db.DISABLE_DB_ACCESS: return original(*args)
            self.assertEqual(['lower', 'metadata', 'qemu'], effects)
            self.assertEqual(0, call.scope._workers)
            saved = original(*args)
            effects.append('confirm')
            if failure == 'confirm': raise TimeoutError('lost confirmation reply')
            return saved
        with mock.patch.object(native, '_get_volume_driver', return_value=backend), \
                mock.patch('nova.virt.images.privileged_qemu_img_info', side_effect=AssertionError('unowned image query')), \
                mock.patch.object(native._host, 'get_guest', return_value=guest.Guest(domain)), \
                mock.patch.object(nvmeof.utils, 'get_device_size', return_value=size), \
                mock.patch.object(header, 'ready', return_value=ready), \
                mock.patch.object(header, 'inspect', return_value=proof), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_confirm', side_effect=confirm), \
                mock.patch.object(guard, 'consumer', side_effect=consumer):
            def run():
                if automatic:
                    return native.extend_volume(self.context, ci, instance, size)
                with call: native.extend_volume(self.context, ci, instance, size)
            if failure:
                self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
            else: run()
        self.assertEqual(1, domain.blockResize.call_count)
        if failure:
            self.assertTrue(runtime.STATE.pending)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete,
                lambda: guard.consumer(instance, ci, 'extend', dict(requested_bytes=size)).__enter__())
        else:
            self.assertEqual('succeeded', call.record['status'])
            self.assertFalse(runtime.STATE.pending)
        return effects

    def test_actual_lower_driver_upper_guest_and_owner_confirm_share_one_lifetime(self):
        self.assertEqual(['lower', 'metadata', 'qemu', 'confirm'], self.extend_chain())

    def test_common_extend_mints_owner_for_lower_header_qemu_and_confirmation(self):
        self.assertEqual(['lower', 'metadata', 'qemu', 'confirm'], self.extend_chain(automatic=True))

    def test_common_extend_qemu_uncertainty_keeps_full_reservation(self):
        self.assertEqual(['lower', 'metadata', 'qemu'], self.extend_chain('qemu', automatic=True))

    def test_common_extend_committed_lost_confirm_keeps_local_exclusion(self):
        self.assertEqual(['lower', 'metadata', 'qemu', 'confirm'], self.extend_chain('confirm', automatic=True))

    def test_actual_upper_qemu_loss_keeps_durable_and_local_exclusion(self):
        self.assertEqual(['lower', 'metadata', 'qemu'], self.extend_chain('qemu'))

    def test_actual_upper_confirm_loss_cannot_reenter_after_completed_qemu(self):
        self.assertEqual(['lower', 'metadata', 'qemu', 'confirm'], self.extend_chain('confirm'))

    def test_owner_context_timeout_keeps_durable_and_local_exclusion(self):
        from nova.virt.libvirt import ordinary_nvme_native
        from nova.compute import ordinary_md_runtime as runtime
        from types import SimpleNamespace
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        call = guard.consumer(instance, self.ci, 'disconnect', dict(force=True, destroy_secrets=True))
        def run():
            with call:
                call.scope.mark_incomplete()
                raise ordinary_nvme_native.Uncertain()
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        self.assertEqual('UNKNOWN', call.record['phases']['legacy_nvme_disconnect']['state'])
        self.assertTrue(runtime.STATE.pending)
        reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual(call.record['id'], reader.values[0]['operation_id'])
        def retry():
            with guard.consumer(instance, self.ci, 'disconnect', dict(force=True, destroy_secrets=True)):
                self.fail('reentry after unknown')
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, retry)

    def test_real_forced_end_raid_timeout_and_late_worker_keep_journal_and_local_pending(self):
        from types import SimpleNamespace
        from oslo_privsep import comm
        from os_brick import exception as brick_exception
        from os_brick.initiator.connectors import nvmeof
        from nova.virt.libvirt import ordinary_nvme_native
        from nova.compute import ordinary_md_runtime as runtime
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        ci = copy.deepcopy(self.ci); ci['data']['device_path'] = '/dev/md/array'
        call = guard.consumer(instance, ci, 'disconnect', dict(force=True, destroy_secrets=True))
        commands, late = [], []
        def execute(*args, **kw):
            commands.append(args)
            if '--detail' in args: return '/dev/md/array:\n', ''
            late.append(lambda: None)
            raise comm.PrivsepTimeout('PRIVATE-CANARY')
        original = object.__new__(nvmeof.NVMeOFConnector)
        original._execute, original._root_helper = execute, 'fixed-test-helper'
        original._linuxscsi = SimpleNamespace(_execute=execute)
        def run():
            with call:
                copied = ordinary_nvme_native.connector_copy(call.scope, original)
                exc = brick_exception.ExceptionChainer()
                with exc.context(True): copied.end_raid('/dev/md/array')
                target = SimpleNamespace(set_portals_controllers=lambda: self.fail('next effect'), portals=[])
                copied._try_disconnect_all(SimpleNamespace(targets=[target]), exc)
        with mock.patch.object(nvmeof, 'time', SimpleNamespace(sleep=mock.Mock(side_effect=AssertionError('retry')))), \
                mock.patch.object(nvmeof.os, 'remove', side_effect=AssertionError('unlink')):
            error = self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        self.assertNotIn('PRIVATE-CANARY', str(error))
        self.assertEqual(2, len(commands)); self.assertEqual(1, len(late))
        self.assertEqual('UNKNOWN', call.record['phases']['legacy_nvme_disconnect']['state'])
        self.assertTrue(runtime.STATE.pending)
        late[0]()
        reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual(call.record['id'], reader.values[0]['operation_id'])
        self.assertTrue(call.scope.uncertain)
        self.assertTrue(runtime.STATE.pending)

    def test_committed_confirm_reply_loss_keeps_local_quarantine_after_durable_release(self):
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        call = guard.consumer(instance, self.ci, 'connect', {})
        original = objects.InstanceDeviceMutation.ordinary_nvme_confirm
        def lost(*args):
            original(*args)
            raise TimeoutError('confirmation reply lost')
        def run():
            with call: call.scope.native_call(lambda: None)
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_confirm', side_effect=lost):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([], reader.values)
        self.assertTrue(runtime.STATE.pending)
        def retry():
            with guard.consumer(instance, self.ci, 'connect', {}): self.fail('lost reply allowed next call')
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, retry)

    def test_local_committed_confirm_lost_ack_blocks_later_successful_admission(self):
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime, lun_startup
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.flags(device_mutation_enabled=False, group='compute')
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        call = guard.consumer(instance, self.ci, 'connect', {})
        original = objects.InstanceDeviceMutation.ordinary_nvme_confirm
        def lost(*args):
            result = original(*args)
            if db.DISABLE_DB_ACCESS: raise TimeoutError('lost reply')
            return result
        def run():
            with call: call.scope.native_call(lambda: None)
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_confirm', side_effect=lost):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual([], reader.values)
        with mock.patch.object(objects.InstanceDeviceMutation, 'startup_admit', return_value=None) as admit:
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, lun_startup.boundary,
                SimpleNamespace(host='compute1'), self.context, instance, 'delete')
        admit.assert_not_called()
        self.assertTrue(runtime.STATE.pending_instance('compute1', instance.uuid))
        self.assertFalse(runtime.STATE.pending_instance('compute2', instance.uuid))
        self.assertFalse(runtime.STATE.pending_instance('compute1', uuids.other_instance))

    def test_old_service_wrong_cell_and_nonadmin_refuse_before_publication(self):
        from nova.db.main import ordinary_nvme_legacy as repository
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(host='compute1').update(dict(version=81))
        self.wire()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False), \
                mock.patch('nova.objects.base.NovaObject.indirection_api', None):
            with db.get_context_manager(self.context).writer.using(self.context):
                self.assertEqual(0, self.context.session.query(models.InstanceDeviceMutation).count())
                self.context.session.query(models.Service).filter_by(host='compute1').update(dict(version=82))
            self.assertRaises(exception.DeviceMutationConflict, repository.publish,
                self.context, uuids.operation, 'compute1', uuids.foreign_cell, uuids.executor, self.request)
            regular = context.RequestContext('user', 'project', is_admin=False)
            self.assertRaises(exception.DeviceMutationConflict, repository.publish,
                regular, uuids.operation, 'compute1', self.cell.uuid, uuids.executor, self.request)
            with db.get_context_manager(self.context).reader.using(self.context):
                self.assertEqual(0, self.context.session.query(models.InstanceDeviceMutation).count())

    def test_absent_or_deleted_instance_does_not_bypass_retained_active_topology(self):
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceLunTopology(instance_uuid=uuids.instance,
                active_operation_id=uuids.foreign_operation))
        for deleted in (True, False):
            with db.get_context_manager(self.context).writer.using(self.context):
                query = self.context.session.query(models.Instance).filter_by(uuid=uuids.instance)
                if deleted: query.update(dict(deleted=1))
                else: query.delete()
            self.assertRaises(exception.DeviceMutationConflict, self.publish)
        with db.get_context_manager(self.context).reader.using(self.context):
            self.assertEqual(0, self.context.session.query(models.InstanceDeviceMutation).count())

    def test_absent_instance_retained_project_cannot_be_reassigned(self):
        record = self.publish()
        grant = record['phases']['legacy_nvme_connect']['grant']
        objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'],
            'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record), grant,
            dict(version=1, completed=True, action='connect'))
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Instance).filter_by(uuid=uuids.instance).delete()
        self.request['consumer']['project_id'] = 'foreign-project'
        self.assertRaises(exception.DeviceMutationConflict, self.publish, uuids.other_operation)

    def generic_secret_peer(self, volume=uuids.volume, action='connect'):
        from nova.tests.unit.db.main import test_device_mutation_v2
        db.instance_update(self.context, uuids.instance, dict(task_state=None))
        db.instance_create(self.context, dict(uuid=uuids.legacy_instance, project_id='project',
            user_id='user', host='compute1', vm_state='active', task_state='spawning'))
        ci = copy.deepcopy(self.ci)
        if volume is None: ci.pop('serial')
        else: ci['serial'] = volume
        arguments = dict(requested_bytes=4096) if action == 'extend' else {}
        self.request = contract.request(action, uuids.legacy_instance, 'project', self.cell.uuid, ci, arguments)
        # Reuse the named real generic admission/attachment/dispatch fixture;
        # no inherited test cases or fake native phase inserted into the DB.
        peer = test_device_mutation_v2.DeviceMutationV2Test('runTest')
        peer.context = self.context
        return peer

    def test_generic_secret_first_blocks_known_legacy_publication_via_conductor(self):
        peer = self.generic_secret_peer()
        peer.dispatched()
        self.wire()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_generic_secret_first_blocks_unknown_volume_but_allows_unrelated(self):
        peer = self.generic_secret_peer(volume=None)
        peer.dispatched()
        self.wire()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)
        ci = dict(self.ci, serial=uuids.other_volume)
        self.request = contract.request('connect', uuids.legacy_instance, 'project', self.cell.uuid, ci, {})
        record = self.publish()
        self.assertEqual('DISPATCHED', record['phases']['legacy_nvme_connect']['state'])

    def test_legacy_first_blocks_actual_generic_dispatch_then_confirmed_release(self):
        peer = self.generic_secret_peer()
        self.wire()
        record = self.publish()
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False), \
                mock.patch('nova.objects.base.NovaObject.indirection_api', None):
            self.assertRaises(exception.DeviceMutationConflict, peer.dispatched)
            pending = peer.get()
            self.assertEqual('NOT_SENT', pending['phases']['compute_volume_attach']['state'])
        grant = record['phases']['legacy_nvme_connect']['grant']
        objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'],
            'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record), grant,
            dict(version=1, completed=True, action='connect'))
        from nova.compute import device_mutation_repository as repository
        after, actual = repository.dispatch(self.context, pending['id'],
            expected_revision=pending['revision'], owner=device_mutation.owner(pending),
            phase='compute_volume_attach', intent_hash=pending['phases']['compute_volume_attach']['hash'])
        self.assertEqual('DISPATCHED', after['phases']['compute_volume_attach']['state'])

    def test_unknown_volume_legacy_first_blocks_generic_even_after_unknown_and_off(self):
        peer = self.generic_secret_peer(volume=None)
        self.wire()
        record = self.publish()
        grant = record['phases']['legacy_nvme_connect']['grant']
        objects.InstanceDeviceMutation.ordinary_nvme_unknown(self.context, record['id'],
            'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record), grant)
        self.flags(device_mutation_enabled=False, group='compute')
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False), \
                mock.patch('nova.objects.base.NovaObject.indirection_api', None):
            self.assertRaises(exception.DeviceMutationConflict, peer.dispatched)
            self.assertEqual('NOT_SENT', peer.get()['phases']['compute_volume_attach']['state'])

    def test_secret_current_pages_reach_pending_after_confirmed_history(self):
        from nova.db.main import volume_secret
        peer = self.generic_secret_peer()
        for token in ('00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000002'):
            record = self.publish(token)
            objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context, record['id'],
                'compute1', self.cell.uuid, record['request']['consumer'], record['revision'], device_mutation.owner(record),
                record['phases']['legacy_nvme_connect']['grant'], dict(version=1, completed=True, action='connect'))
        peer.dispatched()
        self.wire()
        with mock.patch.object(volume_secret, 'PAGE_SIZE', 1):
            self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def secret_gate_lifetime(self, action):
        import contextlib
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime, volume_secret_contract as secrets
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        active, events = [], []
        @contextlib.contextmanager
        def secret_gate(host, volumes):
            self.assertEqual(('compute1', {uuids.volume}), (host, volumes))
            self.assertEqual([], active)
            active.append('secret'); events.append('secret+')
            try: yield
            finally: self.assertEqual('secret', active.pop()); events.append('secret-')
        @contextlib.contextmanager
        def md_gate(host):
            self.assertEqual(['secret'], active)
            active.append('md'); events.append('md+')
            try: yield
            finally: self.assertEqual('md', active.pop()); events.append('md-')
        original = objects.InstanceDeviceMutation.ordinary_nvme_confirm
        def confirm(*args):
            self.assertEqual(['secret', 'md'], active)
            return original(*args)
        with mock.patch.object(secrets, 'gate', secret_gate), mock.patch.object(runtime, 'gate', md_gate), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_confirm', side_effect=confirm):
            with guard.consumer(instance, self.ci, action, dict(requested_bytes=4096) if action == 'extend' else {}):
                self.assertEqual(['secret', 'md'], active)
        self.assertEqual(['secret+', 'md+', 'md-', 'secret-'], events)
        events.clear()
        def lost(*args):
            confirm(*args)
            raise TimeoutError('confirmation reply lost')
        with mock.patch.object(secrets, 'gate', secret_gate), mock.patch.object(runtime, 'gate', md_gate), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_confirm', side_effect=lost):
            def run():
                with guard.consumer(instance, self.ci, action, dict(requested_bytes=4096) if action == 'extend' else {}):
                    self.assertEqual(['secret', 'md'], active)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, run)
        self.assertEqual(['secret+', 'md+', 'md-', 'secret-'], events)
        self.assertTrue(runtime.STATE.pending)

    def test_legacy_owner_holds_secret_before_md_until_confirm_or_lost_reply(self):
        self.secret_gate_lifetime('connect')

    def test_extend_owner_holds_secret_before_md_until_confirm_or_lost_reply(self):
        self.secret_gate_lifetime('extend')

    def generic_before_extend(self, volume):
        peer = self.generic_secret_peer(volume=volume, action='extend')
        peer.dispatched()
        self.wire()
        self.assertRaises(exception.DeviceMutationConflict, self.publish)

    def test_generic_secret_first_blocks_known_extend(self):
        self.generic_before_extend(uuids.volume)

    def test_generic_secret_first_blocks_nullable_extend(self):
        self.generic_before_extend(None)

    def extend_before_generic(self, volume, unknown):
        peer = self.generic_secret_peer(volume=volume, action='extend')
        self.wire()
        record = self.publish()
        phase = 'legacy_nvme_extend'
        grant = record['phases'][phase]['grant']
        if unknown:
            record = objects.InstanceDeviceMutation.ordinary_nvme_unknown(self.context,
                record['id'], 'compute1', self.cell.uuid, record['request']['consumer'],
                record['revision'], device_mutation.owner(record), grant)
            self.flags(device_mutation_enabled=False, group='compute')
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False), \
                mock.patch('nova.objects.base.NovaObject.indirection_api', None):
            self.assertRaises(exception.DeviceMutationConflict, peer.dispatched)
            pending = peer.get()
            self.assertEqual('NOT_SENT', pending['phases']['compute_volume_attach']['state'])
        if not unknown:
            objects.InstanceDeviceMutation.ordinary_nvme_confirm(self.context,
                record['id'], 'compute1', self.cell.uuid, record['request']['consumer'],
                record['revision'], device_mutation.owner(record), grant,
                dict(version=1, completed=True, action='extend'))
            from nova.compute import device_mutation_repository as repository
            after, actual = repository.dispatch(self.context, pending['id'],
                expected_revision=pending['revision'], owner=device_mutation.owner(pending),
                phase='compute_volume_attach', intent_hash=pending['phases']['compute_volume_attach']['hash'])
            self.assertEqual('DISPATCHED', after['phases']['compute_volume_attach']['state'])

    def test_known_extend_first_blocks_generic_until_confirmed(self):
        self.extend_before_generic(uuids.volume, False)

    def test_nullable_extend_unknown_off_still_blocks_generic(self):
        self.extend_before_generic(None, True)

    def test_enter_reconciliation_base_exception_still_releases_gates(self):
        import contextlib
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime, volume_secret_contract as secrets
        class Interrupted(BaseException):
            pass
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        active = []
        @contextlib.contextmanager
        def gate(name):
            active.append(name)
            try: yield
            finally: self.assertEqual(name, active.pop())
        register = runtime.STATE.register
        def interrupted_registration(*args):
            register(*args)
            raise RuntimeError('after local registration')
        call = guard.consumer(instance, self.ci, 'connect', {})
        with mock.patch.object(secrets, 'gate', side_effect=lambda *args: gate('secret')), \
                mock.patch.object(runtime, 'gate', side_effect=lambda *args: gate('md')), \
                mock.patch.object(runtime.STATE, 'register', side_effect=interrupted_registration), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_unknown', side_effect=Interrupted):
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, call.__enter__)
            self.assertEqual([], active)
        self.assertTrue(runtime.STATE.pending)
        reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
        self.assertEqual(call.record['id'], reader.values[0]['operation_id'])
        self.assertEqual('DISPATCHED', call.record['phases']['legacy_nvme_connect']['state'])

    def test_initial_build_audit_requires_actual_current_initial_instance(self):
        db.instance_update(self.context, uuids.instance,
            dict(vm_state='building', task_state='spawning', launched_at=None))
        self.request = contract.request('connect', uuids.instance, 'project', self.cell.uuid,
            self.ci, dict(initialization=dict(version=1, origin='initial_build', volume_id=uuids.volume)))
        self.wire()
        record = self.publish()
        self.assertEqual(self.request['arguments'], record['phases']['legacy_nvme_connect']['intent']['request']['arguments'])
        self.assertEqual('DISPATCHED', record['phases']['legacy_nvme_connect']['state'])

    def test_initial_build_publication_refuses_restoration_states_and_prior_launch(self):
        from oslo_utils import timeutils
        baseline = dict(vm_state='building', task_state='spawning', launched_at=None,
                        host='compute1', project_id='project')
        self.request = contract.request('connect', uuids.instance, 'project', self.cell.uuid,
            self.ci, dict(initialization=dict(version=1, origin='initial_build', volume_id=uuids.volume)))
        self.wire()
        for change in (dict(vm_state='active'), dict(task_state='rebuild_spawning'),
                       dict(launched_at=timeutils.utcnow()), dict(host='compute2'),
                       dict(project_id='foreign')):
            with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
                db.instance_update(self.context, uuids.instance, dict(baseline, **change))
            self.assertRaises(exception.DeviceMutationConflict, self.publish)
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False):
            db.instance_update(self.context, uuids.instance, baseline)
            with db.get_context_manager(self.context).writer.using(self.context):
                self.context.session.add(models.InstanceLunTopology(instance_uuid=uuids.instance))
        self.assertRaises(exception.DeviceMutationConflict, self.publish)
        with mock.patch('nova.db.main.api.DISABLE_DB_ACCESS', False), db.get_context_manager(self.context).reader.using(self.context):
            self.assertEqual(0, self.context.session.query(models.InstanceDeviceMutation).count())

    def test_live_initial_claim_binds_only_its_actual_legacy_call_and_cannot_repeat(self):
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime
        from nova.virt.libvirt import driver, ordinary_nvme_initialization as origin
        from nova.virt.libvirt.host import Host
        db.instance_update(self.context, uuids.instance,
            dict(vm_state='building', task_state='spawning', launched_at=None))
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        native = object.__new__(driver.LibvirtDriver); native._host = object.__new__(Host)
        guard = self.make_guard(native)
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        with origin.Initialization(native, instance, [self.ci], 'initial_build') as initial:
            claim = initial.claim(native, instance, self.ci)
            call = guard.consumer(instance, self.ci, 'connect', {}, initialization=claim, driver=native)
            with call:
                claim.check(native, instance, call.scope)
                self.assertIs(claim, call.scope._ordinary_nvme_permit.initialization)
                call.scope.native_call(lambda: None)
            self.assertEqual('CONFIRMED', call.record['phases']['legacy_nvme_connect']['state'])
            self.assertEqual(dict(initialization=claim.audit()), call.record['request']['arguments'])
            repeated = guard.consumer(instance, self.ci, 'connect', {}, initialization=claim, driver=native)
            self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, repeated.__enter__)
            self.assertIsNone(repeated.record)
        self.assertNotIn('PRIVATE-CANARY', jsonutils.dumps(call.record))

    def incomplete_call(self, failure):
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime
        from nova.virt.libvirt import ordinary_nvme_native
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.wire()
        guard = self.make_guard()
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        call = guard.consumer(instance, self.ci, 'connect', {})
        publish = objects.InstanceDeviceMutation.ordinary_nvme_publish
        confirm = objects.InstanceDeviceMutation.ordinary_nvme_confirm
        def lost_publish(*args):
            publish(*args)
            raise TimeoutError('PRIVATE-TRANSPORT-CANARY')
        def lost_confirm(*args):
            confirm(*args)
            raise TimeoutError('PRIVATE-TRANSPORT-CANARY')
        def run():
            with call:
                if failure == 'native':
                    ordinary_nvme_native._leaf(call.scope,
                        lambda: (_ for _ in ()).throw(RuntimeError('PRIVATE-NATIVE-CANARY')))
                if failure == 'owner': raise RuntimeError('PRIVATE-OWNER-CANARY')
        with mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_publish',
                side_effect=lost_publish if failure == 'publish' else publish), \
                mock.patch.object(objects.InstanceDeviceMutation, 'ordinary_nvme_confirm',
                side_effect=lost_confirm if failure == 'confirm' else confirm):
            error = self.assertRaises(exception.NovaException, run)
        self.assertEqual('OrdinaryNVMeConsumerIncomplete', type(error).__name__)
        self.assertNotIn('CANARY', str(error))
        self.assertFalse(hasattr(instance, '_ordinary_nvme_invocation'))
        reader = runtime.Reader(self.context, 'compute1'); reader.refresh()
        if failure == 'confirm':
            self.assertEqual([], reader.values)
            self.assertTrue(runtime.STATE.pending)
        else:
            self.assertEqual(1, len(reader.values))
        self.assertRaises(exception.NovaException, lambda: guard.consumer(instance, self.ci, 'connect', {}).__enter__())

    def test_publication_lost_reply_has_safe_incomplete_consequence(self):
        self.incomplete_call('publish')

    def test_lost_publication_fresh_boundary_reads_durable_exclusion_with_flag_off(self):
        from types import SimpleNamespace
        from nova.compute import ordinary_md_runtime as runtime, lun_startup
        self.incomplete_call('publish')
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', runtime.State())
        self.flags(device_mutation_enabled=False, group='compute')
        self.assertRaises(exception.OrdinaryNVMeConsumerIncomplete, lun_startup.boundary,
            SimpleNamespace(host='compute1'), self.context,
            SimpleNamespace(uuid=uuids.instance, project_id='project'), 'delete')
        self.assertFalse(runtime.STATE.pending)

    def test_confirmation_lost_reply_has_safe_incomplete_consequence(self):
        self.incomplete_call('confirm')

    def test_native_uncertainty_has_safe_incomplete_consequence(self):
        self.incomplete_call('native')

    def test_owner_error_has_safe_incomplete_consequence(self):
        self.incomplete_call('owner')

    def test_owner_missing_capability_refuses_before_publication_and_invocation(self):
        from types import SimpleNamespace
        from nova.virt.libvirt import driver, host
        self.wire()
        native = object.__new__(driver.LibvirtDriver); native._host = object.__new__(host.Host)
        guard = self.make_guard(native)
        guard._driver = native
        native._host._ordinary_nvme_guard = guard
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        effects = []
        with mock.patch.object(objects.InstanceDeviceMutation, 'require_ordinary_nvme_contract',
                               side_effect=AttributeError('old conductor')):
            try:
                with guard.consumer(instance, self.ci, 'connect', {}):
                    effects.append('entered')
            except exception.OrdinaryNVMeConsumerIncomplete:
                pass
        self.assertEqual([], effects)
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            with db.get_context_manager(self.context).reader.using(self.context):
                self.assertEqual(0, self.context.session.query(models.InstanceDeviceMutation).count())

    def test_owner_unassociated_driver_cannot_publish(self):
        from types import SimpleNamespace
        from nova.virt.libvirt import host, ordinary_nvme_guard
        self.wire()
        guard = ordinary_nvme_guard.Guard(object.__new__(host.Host), self.context, 'compute1')
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        effects = []
        try:
            with guard.consumer(instance, self.ci, 'connect', {}):
                effects.append('entered')
        except exception.OrdinaryNVMeConsumerIncomplete:
            pass
        self.assertEqual([], effects)
