# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Startup authority against the real cell journal and real entry points."""

import copy
import tempfile
from unittest import mock

from nova import test
from nova import exception
from nova import objects
from nova.tests.unit.compute import test_lun_hotplug as core
from nova.tests.unit.compute import test_lun_owned_connection as owned_core
from nova.tests.unit.db.main import test_device_mutation as journal_test
from nova.virt.libvirt import driver as libvirt_driver
from nova.compute import manager
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import uuidutils


class _StartupFixture(test.TestCase):
    repo = journal_test.DeviceMutationTest.repo
    begin = journal_test.DeviceMutationTest.begin
    action = journal_test.DeviceMutationTest.action
    owner = journal_test.DeviceMutationTest.owner
    handoff = journal_test.DeviceMutationTest.handoff
    reserve = journal_test.DeviceMutationTest.reserve
    lun = journal_test.DeviceMutationTest.lun
    create_dispatched = journal_test.DeviceMutationTest.create_dispatched

    def setUp(self):
        super().setUp()
        from nova import context
        from nova.db.main import api as db

        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute',
            version=objects.service.SERVICE_VERSION))
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.flags(lock_path=directory.name, group='oslo_concurrency')
        self.flags(host='compute1')


class StartupAuthorityTest(_StartupFixture):
    def setUp(self):
        super().setUp()
        from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
        self.cell = bind_test_cell(self, uuids.instance)

    def test_startup_passes_winning_native_scope_to_actual_vif_helper(self):
        from nova.network import model as network_model
        from nova.virt.libvirt import vif
        from nova.virt.libvirt import network_adapters
        from nova.compute import lun_startup

        self.flags(device_mutation_enabled=True, group='compute')
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = mock.Mock()
        driver.vif_driver = vif.LibvirtGenericVIFDriver()
        network = [
            network_model.VIF(
                id=uuids.port,
                type='midonet',
                address='52:54:00:00:00:01',
                details={},
                profile={},
            )
        ]
        session = lun_startup.Session(
            self.context, instance, 'compute1', 'startup'
        )
        scopes = []
        original = network_adapters.driver_for_interface

        def owned(driver, scope):
            scopes.append(scope)
            return original(driver, scope)

        with mock.patch.object(
            network_adapters, 'driver_for_interface', side_effect=owned
        ), mock.patch('nova.privsep.network_mutation.legacy_tap') as native:
            session.native(
                'plug_vifs',
                {},
                lambda scope: lun_startup.plug_vifs(
                    driver, instance, network, scope
                ),
                instance,
            )
        native.assert_called_once()
        self.assertEqual('plug_midonet', native.call_args.args[0])
        self.assertEqual(1, len(scopes))
        scopes[0].require_settled()
        self.assertEqual(
            'CONFIRMED', session.record['phases']['plug_vifs']['state']
        )
        session.finish()

    def test_db_failure_refuses_instance_without_legacy_fallback(self):
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = mock.Mock()
        with mock.patch.object(
            objects.InstanceDeviceMutation,
            'startup_admit',
            side_effect=RuntimeError('DB unavailable'),
        ):
            compute._init_instance(self.context, instance)
        self.assertEqual([], compute.driver.mock_calls)

    def test_stale_host_snapshot_cannot_start_moved_instance(self):
        from nova.db.main import api as db

        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        db.instance_update(self.context, instance.uuid, {'host': 'compute2'})
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = mock.Mock()
        compute._init_instance(self.context, instance)
        self.assertEqual([], compute.driver.mock_calls)

    def test_unmanaged_paused_native_admission_excludes_first_lun(self):
        from nova import context as nova_context
        from nova.db.main import api as db
        from nova.db.main import startup
        from oslo_db import exception as db_exception

        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        self.flags(device_mutation_enabled=True, group='compute')
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = mock.Mock()
        compute._get_power_state = lambda i: 1
        effects = []
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.other_instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )

        def native(instance, network):
            self.assertRaises(
                db_exception.NoEngineContextEstablished,
                lambda: self.context.session,
            )
            # Deterministic competing admission while the native grant is live.
            independent = nova_context.get_admin_context()
            from nova.db.main import lun_hotplug

            self.assertRaises(
                exception.LunHotplugConflict,
                lun_hotplug.admit,
                independent,
                instance.uuid,
                'project',
                uuids.volume,
                'attach',
                {},
                uuids.key,
                'compute1',
                'volume_hotplug',
            )
            unrelated = startup.admit(
                independent,
                uuids.unrelated,
                uuids.other_instance,
                'project',
                'compute1',
                'other-process',
                'metadata',
                True,
            )
            startup.finish(
                independent,
                unrelated['id'],
                unrelated['revision'],
                self.owner(unrelated),
                {},
            )
            effects.append('plug')

        compute.driver.plug_vifs.side_effect = native
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            compute._init_instance(self.context, instance)
        self.assertEqual(['plug'], effects)
        self.assertEqual(
            [],
            self.repo.list_open(
                self.context, instance_uuid=instance.uuid, project_id='project'
            ),
        )

    def test_early_metadata_writer_obeys_managed_ownership(self):
        operation, unused = self.lun()
        instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance, expected_attrs=['system_metadata']
        )
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = mock.Mock()
        effects = []
        with mock.patch.object(
            libvirt_driver,
            'REGISTER_IMAGE_PROPERTY_DEFAULTS',
            ['hw_machine_type'],
        ), mock.patch.object(
            driver,
            '_find_default_for_image_property',
            side_effect=lambda *a: effects.append('inference') or 'pc',
        ):
            try:
                driver._register_undefined_instance_details(
                    self.context, instance
                )
            except exception.DeviceMutationConflict:
                pass
        self.assertEqual([], effects)
        self.assertEqual(
            {},
            objects.Instance.get_by_uuid(
                self.context, instance.uuid, expected_attrs=['system_metadata']
            ).system_metadata,
        )
        self.assertEqual(operation, self.lun_record(operation))

    def lun_record(self, operation):
        from nova.db.main import lun_hotplug

        return lun_hotplug.get_operation(self.context, operation['id'])

    def test_unknown_startup_preserves_task_and_receipts(self):
        record, grant = self.create_dispatched()
        record = self.action(
            record, 'mark_unknown', grant=grant, reason_code='lost_reply'
        )
        instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance, expected_attrs=['system_metadata']
        )
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = mock.Mock()
        effects = []
        compute.driver.resume_state_on_host_boot.side_effect = (
            lambda *a: effects.append('resume')
        )
        with mock.patch.object(
            compute, '_get_instance_block_device_info', return_value={}
        ), mock.patch.object(
            compute, '_get_share_info', return_value=[]
        ), mock.patch.object(
            compute,
            '_mount_all_shares',
            side_effect=lambda *a: effects.append('mount'),
        ):
            try:
                compute._resume_guests_state(self.context, instance, [])
            except exception.DeviceMutationConflict:
                pass
        self.assertEqual([], effects)
        from nova.db.main import device_mutation

        self.assertEqual(
            record,
            device_mutation.get(
                self.context,
                record['id'],
                instance_uuid=instance.uuid,
                project_id=instance.project_id,
            ),
        )

    def test_startup_admission_races_lun_in_both_orders(self):
        from nova.db.main import startup
        from nova.db.main import lun_hotplug

        row = startup.admit(
            self.context,
            uuids.startup,
            uuids.instance,
            'project',
            'compute1',
            'startup-process',
            'startup',
            True,
        )
        independent = self.context.elevated()
        self.assertRaises(
            exception.LunHotplugConflict,
            lun_hotplug.admit,
            independent,
            uuids.instance,
            'project',
            uuids.volume2,
            'attach',
            {},
            uuids.key,
            'compute1',
            'volume_hotplug',
        )
        startup.finish(
            self.context, row['id'], row['revision'], self.owner(row), None
        )
        op, unused = self.lun()
        self.assertRaises(
            exception.DeviceMutationConflict,
            startup.admit,
            independent,
            uuids.startup2,
            uuids.instance,
            'project',
            'compute1',
            'startup-process',
            'startup',
            True,
        )
        self.assertEqual(op, self.lun_record(op))

    def test_startup_reservation_blocks_generic_state_write(self):
        from nova.db.main import startup
        from nova.db.main import api as db

        row = startup.admit(
            self.context,
            uuids.startup,
            uuids.instance,
            'project',
            'compute1',
            'startup-process',
            'startup',
            True,
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            db.instance_update,
            self.context,
            uuids.instance,
            {'task_state': 'deleting'},
        )
        self.assertRaises(exception.DeviceMutationConflict, self.begin)
        db.instance_update(self.context, uuids.instance, {'power_state': 1})
        self.assertEqual(
            row,
            startup.check(
                self.context, row['id'], row['revision'], self.owner(row)
            ),
        )

    def test_dispatch_reply_loss_never_reauthorizes_startup(self):
        from nova.db.main import startup

        row = startup.admit(
            self.context,
            uuids.startup,
            uuids.instance,
            'project',
            'compute1',
            'startup-process',
            'startup',
            True,
        )
        row, grant = startup.dispatch(
            self.context,
            row['id'],
            row['revision'],
            self.owner(row),
            'plug_vifs',
            {},
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            startup.dispatch,
            self.context,
            row['id'],
            row['revision'],
            self.owner(row),
            'plug_vifs',
            {},
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            startup.finish,
            self.context,
            row['id'],
            row['revision'],
            self.owner(row),
            None,
        )

    def test_direct_driver_resume_rejects_retained_owner(self):
        self.lun()
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = mock.Mock()
        driver._host.get_guest.side_effect = exception.InstanceNotFound(
            instance_id=instance.uuid
        )
        effects = []
        with mock.patch.object(
            driver,
            '_hard_reboot',
            side_effect=lambda *a: effects.append('power'),
        ):
            try:
                driver.resume_state_on_host_boot(
                    self.context, instance, [], [], {}
                )
            except exception.DeviceMutationConflict:
                pass
        self.assertEqual([], effects)

    def test_direct_driver_cleanup_receivers_require_authority(self):
        record, grant = self.create_dispatched()
        self.action(
            record, 'mark_unknown', grant=grant, reason_code='lost_reply'
        )
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._destroy = mock.Mock()
        driver._get_vpmems = mock.Mock(return_value=[])
        for method, args in (
            (driver.destroy, (self.context, instance, [])),
            (driver.cleanup, (self.context, instance, [])),
            (driver.delete_instance_files, (instance,)),
            (driver.cleanup_lingering_instance_resources, (instance,)),
            (driver._hard_reboot, (self.context, instance, [], [], {})),
        ):
            self.assertRaises(exception.DeviceMutationConflict, method, *args)
        driver._destroy.assert_not_called()
        driver._get_vpmems.assert_not_called()

    def test_pending_mount_reconstructed_before_host_up(self):
        from nova.db.main import startup
        from nova.virt.libvirt.volume import mount
        from nova.tests.unit.virt.libvirt.volume import (
            test_owned_share_mount as mount_fixture)
        Child = mount_fixture.Child

        child = Child('mount', instance=uuids.instance)
        objects.ShareMapping(
            self.context, **child.intent['mapping_before']
        ).create()
        row = startup.admit(
            self.context,
            uuids.startup,
            uuids.instance,
            'project',
            'compute1',
            'process',
            'resume',
            True,
        )
        row = startup.prepare_shares(
            self.context, row['id'], row['revision'], self.owner(row),
            [child.intent])
        row, grant = startup.dispatch(
            self.context,
            row['id'],
            row['revision'],
            self.owner(row),
            'mount:' + child.intent['mapping_uuid'],
            child.intent,
        )
        singleton = mount._HostMountStateManager()

        class State:
            _MountPoint = mount._HostMountState._MountPoint

            def __init__(self, host, generation, pending, owned):
                self.pending = copy.deepcopy(pending)
                self.owned = copy.deepcopy(owned)

        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = mock.Mock()
        with mock.patch.object(
            mount, 'get_manager', return_value=singleton
        ), mock.patch.object(
            mount, '_HostMountState', State
        ), mock.patch.object(
            objects.Service,
            'get_by_compute_host',
            side_effect=exception.ComputeHostNotFound(host='compute1'),
        ):
            driver._set_host_enabled(True)
        self.assertEqual(
            {child.intent['mountpoint']: [dict(version=1,
                reference=child.intent, grant=grant)]}, singleton.state.pending
        )

    def test_periodic_and_event_bypass_requires_owner(self):
        record, grant = self.create_dispatched()
        record = self.action(
            record, 'mark_unknown', grant=grant, reason_code='lost_reply'
        )
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        effects = []
        compute._update_resource_tracker = lambda *a: effects.append('tracker')
        compute.reportclient = mock.Mock()
        compute.reportclient.delete_allocation_for_instance.side_effect = (
            lambda *a, **kw: effects.append('allocations')
        )
        compute._clean_instance_console_tokens = lambda *a: effects.append(
            'console'
        )
        compute._delete_scheduler_instance_info = lambda *a: effects.append(
            'scheduler'
        )
        compute._complete_deletion(self.context, instance)
        self.assertEqual([], effects)
        self.assertEqual(
            record,
            self.repo.get(
                self.context,
                record['id'],
                instance_uuid=instance.uuid,
                project_id=instance.project_id,
            ),
        )

    def test_actual_periodic_receiver_matrix_retains_unknown(self):
        import datetime
        from types import SimpleNamespace

        record, grant = self.create_dispatched()
        record = self.action(
            record, 'mark_unknown', grant=grant, reason_code='lost_reply'
        )
        instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance, expected_attrs=['system_metadata']
        )
        instance.launched_at = datetime.datetime(2000, 1, 1)
        instance.system_metadata['shelved_at'] = '2000-01-01T00:00:00.000000'
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        effects = []
        compute.driver = mock.Mock()
        compute.compute_api = mock.Mock()
        compute.reportclient = mock.Mock()
        compute.instance_events = mock.Mock()
        compute.network_api = mock.Mock()
        for obj, names in (
            (
                compute.driver,
                (
                    'power_off',
                    'delete_instance_files',
                    'cleanup_lingering_instance_resources',
                    'power_update_event',
                ),
            ),
            (
                compute.compute_api,
                ('stop', 'force_stop', 'unrescue', 'confirm_resize'),
            ),
            (compute.instance_events, ('clear_events_for_instance',)),
        ):
            for name in names:
                getattr(obj, name).side_effect = (
                    lambda *a, _name=name, **kw: effects.append(_name)
                )
        for name in (
            '_set_instance_obj_error_state',
            '_delete_instance',
            '_shutdown_instance',
            '_cleanup_volumes',
            'shelve_offload_instance',
        ):
            setattr(
                compute,
                name,
                lambda *a, _name=name, **kw: effects.append(_name),
            )
        compute._running_deleted_instances = lambda *a: [instance]
        allocations = SimpleNamespace(allocations={instance.uuid: {}})
        allocation_get = (
            compute.reportclient.get_allocations_for_resource_provider)
        allocation_get.return_value = allocations
        migration = objects.Migration(
            self.context,
            uuid=uuids.migration,
            instance_uuid=instance.uuid,
            status='finished',
            id=1,
        )
        self.flags(
            instance_build_timeout=1,
            rescue_timeout=1,
            shelved_offload_time=1,
            reclaim_instance_interval=1,
            resize_confirm_window=1,
        )
        with mock.patch.object(
            objects.InstanceList, 'get_by_filters', return_value=[instance]
        ), mock.patch.object(
            objects.MigrationList, 'get_by_filters', return_value=[migration]
        ), mock.patch.object(
            manager.timeutils, 'is_older_than', return_value=True
        ), mock.patch.object(
            manager.cyborg, 'get_client', return_value=mock.Mock()
        ):
            compute._error_out_instances_whose_build_was_interrupted(
                self.context, set(), [uuids.node]
            )
            compute._check_instance_build_time(self.context)
            compute._poll_rescued_instances(self.context)
            compute._poll_shelved_instances(self.context)
            compute._poll_unconfirmed_resizes(self.context)
            compute._reclaim_queued_deletes(self.context)
            compute._run_pending_deletes(self.context)
            for action in ('shutdown', 'reap', 'log', 'noop'):
                self.flags(running_deleted_instance_action=action)
                compute._cleanup_running_deleted_instances(self.context)
            compute._reset_live_migration(self.context, instance)
            compute._complete_partial_deletion(self.context, instance)
            compute.power_update(self.context, instance, 'POWER_OFF')
            compute._stop_unexpected_shutdown_instance(
                self.context, 'active', instance, 1
            )
            instance.host = 'compute2'  # stale supplied target object
            compute._cleanup_incomplete_migrations(self.context)
        self.assertEqual([], effects)
        self.assertEqual(
            record,
            self.repo.get(
                self.context,
                record['id'],
                instance_uuid=instance.uuid,
                project_id=instance.project_id,
            ),
        )

    def test_migration_event_has_separate_boundary_after_power_observation(
        self,
    ):
        from nova.db.main import api as db
        from nova.db.main import models
        from nova.virt import event

        self.lun()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Instance).filter_by(
                uuid=uuids.instance
            ).update({'task_state': 'migrating'})
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = mock.Mock()
        compute.driver.get_info.return_value.state = 3
        compute._get_power_state = lambda *a: 3
        compute.network_api = mock.Mock()
        effects = []
        compute.network_api.migrate_instance_start.side_effect = (
            lambda *a: effects.append('activate_ports')
        )
        migration = objects.Migration(
            self.context,
            uuid=uuids.migration,
            instance_uuid=uuids.instance,
            dest_compute='compute2',
        )
        with mock.patch.object(
            objects.Migration,
            'get_by_instance_and_status',
            return_value=migration,
        ):
            compute.handle_lifecycle_event(
                event.LifecycleEvent(
                    uuids.instance, event.EVENT_LIFECYCLE_POSTCOPY_STARTED
                )
            )
        self.assertEqual([], effects)

    def test_unmanaged_admits_fixed_deferred_boundaries(self):
        # No new native body is claimed: its actual owner is Task5e/f/g/h.
        from nova.db.main import startup

        self.flags(device_mutation_enabled=True, group='compute')
        for action in (
            'delete',
            'reclaim',
            'build_error',
            'migration_reset',
            'stop',
            'migration_event',
            'unrescue',
            'offload',
            'confirm_resize',
            'power_update',
        ):
            row = startup.admit(
                self.context,
                uuidutils.generate_uuid(),
                uuids.instance,
                'project',
                'compute1',
                'process',
                action,
                True,
            )
            self.assertEqual('startup_' + action, row['kind'])
            self.assertEqual({}, row['phases'])
            # Close a no-effect test reservation, without claiming native
            # completion.
            self.repo.revoke_no_inflight(
                self.context,
                row['id'],
                expected_revision=row['revision'],
                expected_owner=self.owner(row),
                action_key=uuidutils.generate_uuid(),
            )


class ManagedStartupTest(core.LunExecutorFixture, test.TestCase):
    admit = core.LunExecutorTest.admit
    executor = core.LunExecutorTest.executor
    execute = core.LunExecutorTest.execute
    operation = core.LunExecutorTest.operation
    bdm = core.LunExecutorTest.bdm

    def completed(self):
        self.assertEqual('succeeded', self.execute(self.admit())['status'])
        self.events.clear()
        self.stub_out('nova.volume.cinder.API', lambda: self.volume_api)
        self.flags(host='compute1', resume_guests_state_on_host_boot=True)
        self.flags(enable_lun_hotplug=False, group='compute')
        from nova.db.main import api as db

        db.instance_update(self.context, core.UUID, {'power_state': 1})
        real = object.__new__(libvirt_driver.LibvirtDriver)
        real._host = self.driver._host
        self.manager.driver = real
        self.local_connector = dict(
            host='compute1', ip='192.0.2.1',
            initiator='iqn.2026-01.test:source',
            wwpns=['1000000000000001'], wwnns=['2000000000000001'])
        real.get_lun_connector = mock.Mock(
            return_value=copy.deepcopy(self.local_connector))
        self.volume_api.records[uuids.attachment]['connector'] = copy.deepcopy(
            self.local_connector)
        real.plug_vifs = lambda *a: self.events.append('vifs')
        self.manager._get_power_state = lambda instance: 4
        self.manager._get_share_info = lambda *a: []
        real._hard_reboot = lambda *a, **kw: self.events.append(
            'legacy_reboot'
        )
        self.domain.running = False
        self.domain.info = lambda: (
            1 if self.domain.running else 4,
            0,
            0,
            0,
            0,
        )
        self.domain.ID = lambda: 1

        def start(flags):
            self.events.append('start')
            self.domain.running = True

        self.domain.createWithFlags = start
        return real

    def _connector_control(self, change=None, protocol=None):
        from nova.compute import lun_startup
        real = self.completed()
        connector = dict(host='compute1', ip='192.0.2.1',
                         wwpns=['1000000000000001', '1000000000000002'],
                         wwnns=['2000000000000001'])
        real.get_lun_connector = mock.Mock(return_value=connector)
        if protocol == 'iscsi':
            from oslo_serialization import jsonutils
            connector['initiator'] = 'iqn.2026-01.test:source'
            ci = dict(driver_volume_type='iscsi', serial=core.VOLUME,
                      data=dict(target_portal='192.0.2.10:3260',
                                target_iqn='iqn.2026-01.test:volume',
                                target_lun=7))
            bdm = self.bdm()
            bdm.connection_info = jsonutils.dumps(ci)
            bdm.save()
            record = self.volume_api.records[uuids.attachment]
            record['connection_info'] = dict(
                ci['data'], driver_volume_type='iscsi')
        attached = copy.deepcopy(connector)
        if change == 'host':
            attached['host'] = 'another-compute'
        elif change == 'initiator':
            attached['wwpns'] = ['1000000000000099']
        elif change == 'iscsi':
            attached['initiator'] = 'iqn.2026-01.test:another-host'
        elif change == 'missing':
            attached = None
        elif change == 'order':
            attached['wwpns'].reverse()
        if change == 'local':
            real.get_lun_connector.side_effect = [
                connector, dict(connector, wwpns=['1000000000000099'])]
        self.volume_api.records[uuids.attachment]['connector'] = attached
        if change == 'ambiguous':
            original_get = self.volume_api.attachment_get

            def ambiguous(*args):
                record = original_get(*args)
                record['connector'] = dict(connector, host='another-host')
                return record
            self.volume_api.attachment_get = ambiguous
        session = lun_startup.Session(
            self.context, self.instance, 'compute1', 'resume')
        if change in (
                'host', 'initiator', 'missing', 'iscsi', 'ambiguous', 'local'):
            self.assertRaises(exception.DeviceMutationConflict,
                              lun_startup.connect_volume, real, self.instance,
                              session, session.bindings[0])
            self.assertEqual([], self.events)
            self.assertEqual({}, session.action('check')['phases'])
        else:
            lun_startup.connect_volume(real, self.instance, session,
                                       session.bindings[0])
            self.assertEqual(['connect'], self.events)

    def test_startup_connector_wrong_host_refuses_before_connect(self):
        self._connector_control('host')

    def test_startup_connector_wrong_fc_initiator_refuses(self):
        self._connector_control('initiator')

    def test_startup_connector_missing_refuses_before_connect(self):
        self._connector_control('missing')

    def test_startup_connector_fc_set_order_is_normalized(self):
        self._connector_control('order')

    def test_startup_wrong_iscsi_initiator_refuses_before_connect(self):
        self._connector_control('iscsi', protocol='iscsi')

    def test_startup_ambiguous_cinder_connector_refuses(self):
        self._connector_control('ambiguous')

    def test_startup_local_connector_drift_before_dispatch_refuses(self):
        self._connector_control('local')

    def test_startup_provenance_cannot_be_rebound(self):
        from nova.compute import lun_startup
        real = self.completed()
        session = lun_startup.Session(
            self.context, self.instance, 'compute1', 'resume')
        binding = session.bindings[0]
        provenance = lun_startup.validate_attachment(
            real, self.instance, session, binding)
        for key, value in (('attachment_id', uuids.wrong_attachment),
                           ('bdm_uuid', uuids.wrong_bdm),
                           ('volume_id', uuids.wrong_volume),
                           ('owner', dict(session.owner, generation=99)),
                           ('connector', dict(provenance['connector'],
                                              protocol='iscsi'))):
            wrong = dict(provenance, **{key: value})
            self.assertRaises(exception.DeviceMutationConflict,
                              session.action, 'connection', binding['uuid'],
                              wrong)
        self.assertEqual([], self.events)
        self.assertEqual({}, session.action('check')['phases'])
        lun_startup.connect_volume(real, self.instance, session, binding)
        self.assertEqual(['connect'], self.events)

    def test_startup_uses_actual_readonly_selected_connector(self):
        from nova.compute import lun_startup
        from nova.tests.unit.virt.libvirt import test_lun_connector
        real = self.completed()
        real.__dict__.pop('get_volume_connector', None)
        real.__dict__.pop('get_lun_connector', None)
        session = lun_startup.Session(
            self.context, self.instance, 'compute1', 'resume')
        with test_lun_connector.read_peers(self, self.local_connector):
            lun_startup.connect_volume(real, self.instance, session,
                                       session.bindings[0])
        self.assertEqual(['connect'], self.events)
        provenance = session.record['action_receipts']['connections'][
            session.bindings[0]['uuid']]
        self.assertEqual('compute1', provenance['connector']['host'])

    def test_direct_managed_metadata_preserves_and_fills_saved_machine(self):
        from nova.db.main import api as db
        from nova.db.main import lun_hotplug

        driver = self.completed()
        self.flags(hw_machine_type=['x86_64=pc-q35-todays-default'],
                   group='libvirt')
        saved = lun_hotplug.get_topology(self.context, core.UUID)
        before_xml = copy.deepcopy(self.domain.xml)
        canonical = {'image_hw_machine_type': 'pc',
                     'image_hw_scsi_model': 'virtio-scsi',
                     'operator_note': 'keep'}
        db.instance_system_metadata_update(
            self.context, core.UUID, canonical, True)
        for missing in (False, True):
            if missing:
                db.instance_system_metadata_update(
                    self.context, core.UUID,
                    {k: v for k, v in canonical.items()
                     if k != 'image_hw_machine_type'}, True)
            instance = objects.Instance.get_by_uuid(
                self.context, core.UUID, expected_attrs=['system_metadata'])
            driver._register_undefined_instance_details(
                self.context, instance)
            self.assertEqual(canonical, objects.Instance.get_by_uuid(
                self.context, core.UUID,
                expected_attrs=['system_metadata']).system_metadata)
            self.assertEqual(canonical, instance.system_metadata)
            self.assertEqual(saved, lun_hotplug.get_topology(
                self.context, core.UUID))
        self.assertEqual(before_xml, self.domain.xml)
        self.assertEqual([], self.events)

    def test_completed_same_owner_startup_continues(self):
        self.completed()
        from nova.db.main import lun_hotplug

        saved = lun_hotplug.get_topology(self.context, core.UUID)
        before_xml = copy.deepcopy(self.domain.xml)
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertEqual(['vifs', 'connect', 'start'], self.events)
        self.assertEqual(before_xml, self.domain.xml)
        self.assertEqual(
            saved, lun_hotplug.get_topology(self.context, core.UUID)
        )
        self.assertIsNone(
            objects.Instance.get_by_uuid(self.context, core.UUID).task_state
        )

    def test_actual_share_mount_waits_for_parent_resume_completion(self):
        from nova.virt.libvirt import share_mount
        from nova.virt.libvirt.volume import mount
        from nova.tests.unit.virt.libvirt.volume import (
            test_owned_share_mount as mount_fixture)
        Child = mount_fixture.Child

        real = self.completed()
        mapping = objects.ShareMapping(
            self.context,
            **Child('mount', instance=core.UUID).intent['mapping_before']
        )
        mapping.create()
        self.manager._get_share_info = lambda *args: [mapping]
        intent = share_mount.prepare(real, self.instance, mapping, 'mount')
        expected = share_mount.expected_mount(intent)
        singleton = mount._HostMountStateManager()
        singleton.host_up(mock.Mock(list_guests=lambda **kw: []))
        singleton.bind_reservations(self.context, 'compute1')
        table = [None]

        def mounted(*args):
            self.events.append('mount')
            table[0] = expected

        original_start = self.domain.createWithFlags

        def start(flags):
            fresh = objects.ShareMapping.get_by_instance_uuid_and_share_id(
                self.context, core.UUID, mapping.share_id
            )
            self.assertEqual('inactive', fresh.status)
            original_start(flags)

        self.domain.createWithFlags = start
        with mock.patch.object(
            mount, '__manager__', singleton
        ), mock.patch.object(
            mount, 'read_mount', side_effect=lambda p: table[0]
        ), mock.patch(
            'nova.privsep.fs.mount', side_effect=mounted
        ), mock.patch.object(
            mount.fileutils, 'ensure_tree'
        ), mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertEqual(['vifs', 'mount', 'connect', 'start'], self.events)
        self.assertEqual(
            'active',
            objects.ShareMapping.get_by_instance_uuid_and_share_id(
                self.context, core.UUID, mapping.share_id
            ).status,
        )
        references = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1'
        )
        self.assertEqual(1, len(references['current']))
        self.assertEqual([], references['pending'])

    def lost_share_mount_confirmation(self, committed):
        from nova.compute import lun_startup
        from nova.virt.libvirt import share_mount
        from nova.virt.libvirt.volume import mount
        from nova.tests.unit.virt.libvirt.volume.test_owned_share_mount import Child
        real = self.completed()
        mapping = objects.ShareMapping(self.context,
            **Child('mount', instance=core.UUID).intent['mapping_before'])
        mapping.create()
        self.manager._get_share_info = lambda *args: [mapping]
        intent = share_mount.prepare(real, self.instance, mapping, 'mount')
        expected = share_mount.expected_mount(intent)
        singleton = mount._HostMountStateManager()
        singleton.host_up(mock.Mock(list_guests=lambda **kw: []))
        singleton.bind_reservations(self.context, 'compute1')
        table = [None]
        self.stub_out('nova.virt.libvirt.volume.mount.__manager__', singleton)
        self.stub_out('nova.virt.libvirt.volume.mount.read_mount', lambda path: table[0])
        self.stub_out('nova.virt.libvirt.volume.mount.fileutils.ensure_tree', lambda *args: None)
        self.stub_out('nova.objects.Instance.get_network_info', lambda *args: [])
        def mounted(*args):
            self.events.append('mount')
            table[0] = expected
        self.stub_out('nova.privsep.fs.mount', mounted)
        original = lun_startup.Session.action
        def action(session, name, *args):
            if name == 'confirm' and args[0]['phase'] == 'mount:' + mapping.uuid:
                if committed:
                    original(session, name, *args)
                raise TimeoutError('share mount confirmation lost')
            return original(session, name, *args)
        self.stub_out('nova.compute.lun_startup.Session.action', action)
        # The manager startup wrapper logs failed resumes and retains ownership.
        self.manager._init_instance(self.context, self.instance)
        self.assertEqual(['vifs', 'mount'], self.events)
        path = intent['mountpoint']
        self.assertEqual(1, len(singleton.pending_resources()))
        self.assertEqual(1, len(singleton.state.mountpoints[path].references))
        refs = objects.InstanceDeviceMutation.startup_mount_references(self.context, 'compute1')
        self.assertEqual(0 if committed else 1, len(refs['pending']))
        self.assertEqual(1 if committed else 0, len(refs['current']))
        singleton.host_down()
        singleton.restore_lifecycle(refs['current'], refs['pending'], 'compute1')
        singleton.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertRaises(exception.DeviceMutationConflict, singleton.state._require_settled, path)
        fresh = mount._HostMountStateManager()
        fresh.restore_lifecycle(refs['current'], refs['pending'], 'compute1')
        fresh.host_up(mock.Mock(list_guests=lambda **kw: []))
        self.assertEqual(0 if committed else 1, len(fresh.pending_resources()))
        self.assertEqual(1, len(fresh.state.mountpoints[path].references))

    def test_share_mount_confirm_failure_keeps_local_and_durable_exclusion(self):
        self.lost_share_mount_confirmation(False)

    def test_share_mount_committed_lost_confirm_keeps_only_local_exclusion(self):
        self.lost_share_mount_confirmation(True)

    def _retained_umount(self, confirmed):
        # Protected later-5e producer fixture: no scope is reconstructed and
        # no unmount is dispatched by startup or by this history test.
        from nova.compute import device_mutation_contract as contract
        from nova.db.main import api as db
        from nova.db.main import device_mutation as journal
        from nova.db.main import startup
        from nova.virt.libvirt import share_mount
        from oslo_utils import timeutils

        self.test_actual_share_mount_waits_for_parent_resume_completion()
        refs = startup.mount_references(self.context, 'compute1')
        intent = copy.deepcopy(refs['current'][0][0])
        intent['action'] = 'umount'
        intent['mapping_before']['status'] = 'active'
        row = startup.admit(
            self.context,
            uuids.release,
            core.UUID,
            'project',
            'compute1',
            'delete-owner',
            'delete',
            True,
        )
        phase = 'mount:' + intent['mapping_uuid']
        grant = dict(
            id=uuids.release_grant,
            token_id=row['id'],
            phase=phase,
            revision=1,
            owner_generation=row['owner_generation'],
            seal_hash=contract.digest({'arguments': intent}),
        )
        state = dict(
            state='CONFIRMED' if confirmed else 'UNKNOWN',
            grant=grant,
            intent={'arguments': intent},
            hash=grant['seal_hash'],
        )
        result = share_mount.result(intent, 'unmounted', None)
        with db.get_context_manager(self.context).writer.using(self.context):
            journal._cas(
                self.context,
                journal._row(self.context, row['id']),
                dict(
                    phases={phase: state},
                    phase_results=(
                        {phase: {'output': result}} if confirmed else {}
                    ),
                    status=(
                        'succeeded' if confirmed else 'needs_reconciliation'
                    ),
                    closed_at=timeutils.utcnow() if confirmed else None,
                ),
            )
        return intent

    def test_current_mount_history_excludes_completed_later_umount(self):
        self._retained_umount(True)
        refs = objects.InstanceDeviceMutation.startup_mount_references(
            self.context, 'compute1'
        )
        self.assertEqual({'current': [], 'pending': []}, refs)

    def test_unknown_last_umount_restores_exclusion_before_host_up(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount

        intent = self._retained_umount(False)
        singleton = mount._HostMountStateManager()
        lun_startup.restore_mounts(
            self.context,
            'compute1',
            singleton,
            SimpleNamespace(list_guests=lambda **kw: []),
        )
        self.assertEqual([intent], [item['reference'] for item in singleton.pending_resources()])
        instance = SimpleNamespace(uuid=uuids.other_instance, host='compute1')
        with mock.patch('nova.privsep.fs.mount') as effect:
            self.assertRaises(
                exception.DeviceMutationConflict,
                singleton.state.mount,
                intent['fstype'],
                intent['export'],
                intent['share_id'],
                intent['mountpoint'],
                instance,
                [],
            )
        effect.assert_not_called()

    def test_managed_frontend_drift_blocks_before_any_startup_effect(self):
        self.completed()
        from lxml import etree

        for key, xml in self.domain.xml.items():
            root = etree.fromstring(xml.encode())
            disk = root.find("devices/disk[@device='lun']")
            disk.find('address').set('unit', '9')
            self.domain.xml[key] = etree.tostring(root, encoding='unicode')
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertEqual([], self.events)

    def test_existing_xml_must_match_confirmed_connection_path(self):
        self.completed()
        self.domain.xml[2] = self.domain.xml[2].replace(
            '/dev/mapper/test-lun', '/dev/mapper/stale-lun'
        )
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertNotIn('start', self.events)

    def test_start_without_running_observation_remains_unknown(self):
        self.completed()
        self.domain.createWithFlags = lambda flags: self.events.append('start')
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        rows = objects.InstanceDeviceMutation.list_open(
            self.context, instance_uuid=core.UUID, project_id='project'
        )
        self.assertEqual(1, len(rows))
        self.assertEqual('UNKNOWN', rows[0]['phases']['resume']['state'])

    def test_running_guest_never_reconnects_or_restarts(self):
        self.completed()
        self.manager._get_power_state = lambda instance: 1
        self.domain.info = lambda: (1, 0, 0, 0, 0)
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertEqual(['vifs'], self.events)

    def test_user_stopped_and_paused_guests_are_not_autostarted(self):
        self.completed()
        from nova.db.main import api as db

        for state in ('stopped', 'paused'):
            db.instance_update(self.context, core.UUID, {'vm_state': state})
            self.events.clear()
            with mock.patch.object(
                objects.Instance, 'get_network_info', return_value=[]
            ):
                self.manager._init_instance(self.context, self.instance)
            self.assertEqual(['vifs'], self.events)

    def test_resume_disabled_retains_existing_power_policy(self):
        self.completed()
        self.flags(resume_guests_state_on_host_boot=False)
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertEqual(['vifs'], self.events)

    def test_missing_domain_refuses_unsealed_mock_guest_before_create(self):
        real = self.completed()
        from nova.compute import lun_startup
        real._host.get_guest.side_effect = exception.InstanceNotFound(
            instance_id=core.UUID)
        session = lun_startup.Session(
            self.context, self.instance, 'compute1', 'resume')
        session.prepared_guest = mock.Mock()
        for binding in session.bindings:
            lun_startup.connect_volume(real, self.instance, session, binding)
        with mock.patch.object(real, '_create_guest') as create:
            self.assertRaises(exception.DeviceMutationConflict, session.native,
                'resume', {}, lambda scope: lun_startup._completed(
                    real.resume_state_on_host_boot, self.context,
                        self.instance,
                    [], [], {}), self.instance)
        create.assert_not_called()

    def test_completed_topology_restores_mixed_ordinary_volume(self):
        self._mixed_restore()

    def test_mixed_restore_keeps_native_luks1(self):
        self._mixed_restore(encryption='luks')

    def test_mixed_restore_keeps_external_luks2(self):
        self._mixed_restore(encryption='luks2')

    def test_mixed_restore_keeps_readonly_cdrom(self):
        self._mixed_restore(device_type='cdrom')

    def test_mixed_restore_keeps_multiattach_disk(self):
        self._mixed_restore(multiattach=True)

    def test_mixed_restore_keeps_iscsi_disk(self):
        self._mixed_restore(protocol='iscsi')

    def test_mixed_restore_keeps_legacy_attachment_binding(self):
        self._mixed_restore(legacy=True)

    def test_mixed_restore_keeps_boot_volume(self):
        self._mixed_restore(boot=True)

    def _mixed_restore(self, encryption=None, device_type='disk',
                       multiattach=False, legacy=False, boot=False,
                       protocol='fibre_channel'):
        real = self.completed()
        from nova.compute import lun_startup
        from nova.compute import storage_contract
        from nova.db.main import api as db
        from oslo_serialization import jsonutils

        from os_brick.initiator.connectors import fibre_channel
        from os_brick.initiator.connectors import iscsi
        brick_connections = []
        events = self.events

        def connect_volume(self, connection_properties):
            # Keep the qualified parent signature and the real owned wrapper.
            brick_connections.append(copy.deepcopy(connection_properties))
            events.append('connect')
            return {'path': '/dev/mapper/test-lun'}

        connector = (iscsi.ISCSIConnector if protocol == 'iscsi' else
                     fibre_channel.FibreChannelConnector)
        self.patch(connector, 'connect_volume', connect_volume)
        binding = storage_contract.bdm_binding(self.bdm())
        binding.update(uuid=uuids.ordinary_bdm, volume_id=uuids.ordinary,
                       attachment_id=uuids.ordinary_attachment,
                       device_name='/dev/sdc', device_type=device_type)
        if protocol == 'iscsi':
            binding['connection_info'] = dict(driver_volume_type='iscsi',
                data=dict(target_portal='192.0.2.10:3260',
                          target_iqn='iqn.2026-01.test:volume', target_lun=7))
        binding['connection_info']['serial'] = uuids.ordinary
        binding['connection_info']['data']['volume_id'] = uuids.ordinary
        if encryption:
            binding['connection_info']['data']['encrypted'] = True
        binding['connection_info']['multiattach'] = multiattach
        if device_type == 'cdrom':
            binding['connection_info']['data']['access_mode'] = 'ro'
        if legacy:
            binding['attachment_id'] = None
        if boot:
            binding['boot_index'] = 0
        values = copy.deepcopy(binding)
        values['connection_info'] = jsonutils.dumps(values['connection_info'])
        db.block_device_mapping_create(self.context, values, legacy=False)
        attachment = copy.deepcopy(self.volume_api.records[uuids.attachment])
        attachment.update(
    id=uuids.ordinary_attachment,
     volume_id=uuids.ordinary)
        if protocol == 'iscsi':
            attachment['connection_info'] = dict(
                binding['connection_info']['data'],
                driver_volume_type=protocol)
        attachment['connection_info']['encrypted'] = bool(encryption)
        self.volume_api.records[uuids.ordinary_attachment] = attachment
        self.volume_api.get = lambda *args: dict(id=uuids.ordinary,
            attachments={self.instance.uuid: {
                'attachment_id': uuids.ordinary_attachment}})
        from lxml import etree
        for key, xml in self.domain.xml.items():
            root = etree.fromstring(xml.encode())
            disk = etree.SubElement(root.find('devices'), 'disk',
                                    type='block', device=device_type)
            etree.SubElement(disk, 'driver', name='qemu', type='raw')
            etree.SubElement(disk, 'source', dev='/dev/mapper/test-lun')
            etree.SubElement(disk, 'target', dev='sdc', bus='scsi')
            etree.SubElement(disk, 'address', type='drive', controller='0',
                             bus='0', target='0', unit='3')
            self.domain.xml[key] = etree.tostring(root, encoding='unicode')
        real._volume_api = self.volume_api
        real._host.find_secret.return_value = None
        self.volume_api.get_volume_encryption_metadata = lambda *args: dict(
            provider=encryption, control_location='front-end',
            encryption_key_id=uuids.key) if encryption else {}
        session = lun_startup.Session(
            self.context, self.instance, 'compute1', 'resume')
        from types import SimpleNamespace
        from nova.privsep import libvirt as privileged
        from nova.virt.libvirt import storage_adapters
        key = SimpleNamespace(get_encoded=lambda: b'synthetic-key',
                              managed_type=lambda: 'symmetric')
        proof = dict(version=1, kind='absent',
                     device_id=dict(dev=1, ino=2, rdev=3))
        with mock.patch.object(privileged, 'inspect_encryption_mapping',
                return_value=proof), mock.patch.object(privileged,
                'probe_luks_header_regions', return_value=dict(
                    version=1, device_id=proof['device_id'],
                    result='header_present', read_offsets=[0])), \
                mock.patch.object(libvirt_driver.key_manager, 'API',
                    return_value=SimpleNamespace(get=lambda *args: key)), \
                mock.patch.object(storage_adapters.rootwrap, 'execute',
                    return_value=('', '')) as execute:
            lun_startup.restore_connections(real, self.instance, session)
        if encryption == 'luks':
            real._host.create_secret.assert_called_once()
            execute.assert_not_called()
        if encryption == 'luks2':
            self.assertEqual(['cryptsetup', 'ln'],
                             [c.args[0] for c in execute.call_args_list])
            real._host.create_secret.assert_not_called()
        self.assertEqual(['connect', 'connect'], self.events)
        self.assertEqual(1, len(brick_connections))
        self.assertEqual(uuids.ordinary, brick_connections[0]['volume_id'])
        if protocol == 'iscsi':
            self.assertEqual('192.0.2.10:3260',
                             brick_connections[0]['target_portal'])
            self.assertEqual('iqn.2026-01.test:volume',
                             brick_connections[0]['target_iqn'])
        else:
            self.assertEqual(binding['connection_info']['data']['target_wwn'],
                             brick_connections[0]['target_wwn'])
        self.assertEqual({'connect:' + self.bdm().uuid,
                          'connect:' + uuids.ordinary_bdm},
                         set(session.record['phase_results']))
        result = session.record['phase_results'][
            'connect:' + uuids.ordinary_bdm]['output']
        self.assertEqual(binding['connection_info']['driver_volume_type'],
                         result['connection_info']['driver_volume_type'])
        ordinary = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.ordinary, core.UUID)
        self.assertEqual(result['connection_info'],
                         jsonutils.loads(ordinary.connection_info))
        self.assertEqual(binding['attachment_id'], ordinary.attachment_id)
        self.assertEqual(binding['boot_index'], ordinary.boot_index)
        session.native('resume', {}, lambda scope: lun_startup._completed(
            real.resume_state_on_host_boot, self.context, self.instance,
            [], [], {}), self.instance)
        self.assertIn('start', self.events)
        session.finish()

    def test_current_cinder_mapping_drift_blocks_startup_connect(self):
        self.completed()
        from nova.volume import cinder
        self.volume_api.records[uuids.attachment]['connection_info'][
            'target_lun'] = 8
        with mock.patch.object(cinder, 'API', return_value=self.volume_api), \
                mock.patch.object(objects.Instance, 'get_network_info',
                                  return_value=[]):
            self.manager._init_instance(self.context, self.instance)
        self.assertNotIn('connect', self.events)
        self.assertNotIn('start', self.events)

    def test_missing_wwid_blocks_before_connect_or_start(self):
        self.completed()
        from nova.db.main import api as db
        from nova.db.main import models
        from oslo_serialization import jsonutils

        with db.get_context_manager(self.context).writer.using(self.context):
            row = self.context.session.query(models.InstanceLunTopology).one()
            allocations = jsonutils.loads(row.allocations)
            allocations[core.VOLUME]['wwid'] = None
            row.allocations = jsonutils.dumps(allocations)
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertNotIn('connect', self.events)
        self.assertNotIn('start', self.events)

    def test_connection_uncertainty_holds_startup_without_cleanup(self):
        self.completed()
        from nova.compute import device_mutation_repository

        def lost(ci, instance):
            self.events.append('connect')
            raise TimeoutError()

        self.driver._get_volume_driver.return_value.connect_volume = lost
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertEqual(['vifs', 'connect'], self.events)
        rows = device_mutation_repository.list_open(
            self.context, instance_uuid=core.UUID, project_id='project'
        )
        self.assertEqual(1, len(rows))
        self.assertEqual('needs_reconciliation', rows[0]['status'])
        self.assertEqual(
            'UNKNOWN',
            next(
                p['state']
                for phase, p in rows[0]['phases'].items()
                if phase.startswith('connect:')
            ),
        )
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            self.manager._init_instance(self.context, self.instance)
        self.assertEqual(['vifs', 'connect'], self.events)

    def test_completed_topology_admits_fixed_deferred_boundaries(self):
        self.completed()
        from nova.db.main import startup
        from nova.db.main import device_mutation as journal

        for action in (
            'delete',
            'reclaim',
            'build_error',
            'migration_reset',
            'stop',
            'migration_event',
            'unrescue',
            'offload',
            'confirm_resize',
            'power_update',
        ):
            row = startup.admit(
                self.context,
                uuidutils.generate_uuid(),
                core.UUID,
                'project',
                'compute1',
                'process',
                action,
                True,
            )
            self.assertEqual('startup_' + action, row['kind'])
            self.assertEqual({}, row['phases'])
            journal.revoke_no_inflight(
                self.context,
                row['id'],
                expected_revision=row['revision'],
                expected_owner=journal._owner(row),
                action_key=uuidutils.generate_uuid(),
            )


class StartupProcessDeathTest(core.LunExecutorFixture, test.TestCase):
    _owned_factory_peer = False
    admit = core.LunExecutorTest.admit
    executor = core.LunExecutorTest.executor
    execute = core.LunExecutorTest.execute
    operation = core.LunExecutorTest.operation
    bdm = core.LunExecutorTest.bdm
    prepare_connector = owned_core.LunOwnedConnectionTest.prepare_connector

    def test_real_process_exit_startup_retains_dispatched(self):
        fixture = getattr(owned_core.LunOwnedConnectionTest,
            'test_process_exit_retains_dispatched_'
            'without_reconstructed_scope')
        fixture(self)
        from nova.db.main import lun_hotplug

        topology = lun_hotplug.get_topology(self.context, core.UUID)
        before = lun_hotplug.get_operation(
            self.context, topology['active_operation_id']
        )
        self.manager._init_instance(self.context, self.instance)
        self.assertRaises(
            exception.DeviceMutationConflict,
            self.manager._resume_guests_state,
            self.context,
            self.instance,
            [],
        )
        self.assertEqual(
            before, lun_hotplug.get_operation(self.context, before['id'])
        )
        self.assertEqual([], self.events)
        self.factory.assert_not_called()


class StartupConductorTest(_StartupFixture):
    def setUp(self):
        super().setUp()
        from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
        self.cell = bind_test_cell(self, uuids.instance)

    def test_manager_startup_uses_sql_disabled_ovo_without_native_transaction(
        self,
    ):
        from nova.conductor import rpcapi
        from oslo_db import exception as db_exception
        from nova.tests.unit.compute.test_lun_hotplug_conductor import (
            ConductorWire,
        )

        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out(
            'nova.objects.base.NovaObject.indirection_api', indirection
        )
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        self.flags(device_mutation_enabled=True, group='compute')
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = mock.Mock()
        effects = []

        def native(instance, network):
            self.assertRaises(
                db_exception.NoEngineContextEstablished,
                lambda: self.context.session,
            )
            effects.append('plug')

        compute.driver.plug_vifs.side_effect = native
        compute._get_power_state = lambda instance: 1
        with mock.patch.object(
            objects.Instance, 'get_network_info', return_value=[]
        ):
            compute._init_instance(self.context, instance)
        self.assertEqual(['plug'], effects)
        self.assertEqual(
            [],
            objects.InstanceDeviceMutation.list_open(
                self.context,
                instance_uuid=instance.uuid,
                project_id=instance.project_id,
            ),
        )

    def test_lost_startup_dispatch_reply_grants_no_native_scope(self):
        import oslo_messaging
        from nova.conductor import rpcapi
        from nova.compute import lun_startup
        from nova.tests.unit.compute.test_lun_hotplug_conductor import (
            ConductorWire,
        )
        from oslo_serialization import jsonutils

        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out(
            'nova.objects.base.NovaObject.indirection_api', indirection
        )
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        self.flags(device_mutation_enabled=True, group='compute')
        session = lun_startup.Session(
            self.context, instance, 'compute1', 'startup'
        )
        effects = []

        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'startup_dispatch':
                wire.after = None
                raise oslo_messaging.MessagingTimeout('reply lost')

        wire.after = lose
        self.assertRaises(
            oslo_messaging.MessagingTimeout,
            session.native,
            'plug_vifs',
            {},
            lambda scope: effects.append('native'),
            instance,
        )
        self.assertEqual([], effects)
        record = objects.InstanceDeviceMutation.get(
            self.context,
            session.record['id'],
            instance_uuid=instance.uuid,
            project_id=instance.project_id,
        )
        self.assertEqual('DISPATCHED', record.phases['plug_vifs']['state'])


def assert_completed_descriptor_startup(case, context, instance, xml):
    """Consume an actual ordinary finish through the real startup receiver."""
    from types import SimpleNamespace
    from nova.virt.libvirt import lun_topology

    case.flags(host='compute1')
    saved = objects.InstanceLunTopology.get_by_instance_uuid(
        context, instance.uuid
    )
    snapshot = lun_topology._snapshot(xml)
    driver = object.__new__(libvirt_driver.LibvirtDriver)
    driver._host = SimpleNamespace(
        get_guest=lambda i: SimpleNamespace(
            uuid=instance.uuid, get_xml_desc=lambda **kw: xml
        )
    )
    effects = []
    driver.plug_vifs = lambda *args: effects.append('plug')
    compute = object.__new__(manager.ComputeManager)
    compute.host = 'compute1'
    compute.driver = driver
    compute._get_power_state = lambda i: 1
    with mock.patch.object(
        objects.Instance, 'get_network_info', return_value=[]
    ):
        from nova.compute import lun_startup

        case.assertTrue(lun_startup.initialize(compute, context, instance))
    case.assertEqual(['plug'], effects)
    current = objects.InstanceLunTopology.get_by_instance_uuid(
        context, instance.uuid
    )
    case.assertEqual(saved.revision, current.revision)
    case.assertEqual(saved.preserved_devices, current.preserved_devices)
    case.assertEqual(snapshot, lun_topology._snapshot(xml))
    case.assertEqual(
        [],
        objects.InstanceDeviceMutation.list_open(
            context,
            instance_uuid=instance.uuid,
            project_id=instance.project_id,
        ),
    )
