# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

from types import SimpleNamespace
from unittest import mock

import fixtures
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils

from nova.compute import api as compute_api
from nova.compute import device_mutation_repository as repository
from nova.conductor import rpcapi as conductor_rpcapi
from nova import context
from nova.db.main import api as db
from nova import objects
from nova import test
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
from nova.virt.libvirt.volume import nfs


class StorageSnapshotTest(test.TestCase):
    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        self.flags(
            lock_path=self.useFixture(fixtures.TempDir()).path,
            group='oslo_concurrency',
        )
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
                root_device_name='/dev/vda',
                launched_at=timeutils.utcnow(),
            ),
        )

        class CheckedWire(ConductorWire):
            def call(peer, *args, **kwargs):
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                    return super().call(*args, **kwargs)

        self.wire = CheckedWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out(
            'nova.objects.base.NovaObject.indirection_api', indirection
        )
        self.ci = dict(
            driver_volume_type='nfs',
            serial=uuids.volume,
            data=dict(
                export='storage:/share', name='volume.img', format='qcow2'
            ),
        )
        helper = object.__new__(nfs.LibvirtNFSVolumeDriver)
        self.path = helper._get_device_path(self.ci)
        self.ci['data']['device_path'] = self.path
        self.bdm = objects.BlockDeviceMapping(
            self.context,
            uuid=uuids.bdm,
            instance_uuid=uuids.instance,
            volume_id=uuids.volume,
            attachment_id=uuids.attachment,
            source_type='volume',
            destination_type='volume',
            device_name='/dev/vdb',
            disk_bus=None,
            device_type=None,
            tag=None,
            boot_index=None,
            guest_format=None,
            delete_on_termination=False,
            volume_size=4,
            connection_info=jsonutils.dumps(self.ci),
        )
        self.bdm.create()
        self.instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance
        )
        self.bdm.instance = self.instance
        self.bdm.obj_reset_changes(['instance'])
        self.api = object.__new__(compute_api.API)
        self.api._get_bdm_by_volume_id = lambda *args, **kwargs: self.bdm
        self.queue = []
        self.api._storage_snapshot_transport = SimpleNamespace(
            require_storage_contract=lambda context, host, version: version,
            cast=lambda context, instance, *args: self.queue.append(args),
        )
        self.info = dict(
            type='qcow2', snapshot_id=uuids.snapshot, new_file='snapshot.img'
        )

    def create(self):
        return self.api.volume_snapshot_create(
            self.context, uuids.volume, self.info
        )

    def test_create_uses_one_exact_token_before_final_cast(self):
        self.assertEqual(
            {'snapshot': dict(id=None, volumeId=uuids.volume)}, self.create()
        )
        self.assertEqual(1, len(self.queue))
        token, generation, step = self.queue[0]
        record = repository.get(
            self.context,
            token,
            instance_uuid=uuids.instance,
            project_id='project',
        )
        self.assertEqual('volume_snapshot_create', record['kind'])
        self.assertEqual(self.info, record['request']['operation'])
        self.assertEqual(uuids.snapshot, record['request']['snapshot_id'])
        self.assertEqual('snapshot_create', step)
        self.assertEqual(generation, record['handoff']['generation'])
        self.assertEqual({}, record['phases'])

    def test_public_create_preserves_optional_response_id(self):
        from nova.api.openstack.compute import assisted_volume_snapshots as api
        from nova.tests.unit.api.openstack import fakes

        controller = object.__new__(api.AssistedVolumeSnapshotsController)
        controller.compute_api = self.api
        req = fakes.HTTPRequest.blank('/v2/fake/os-assisted-volume-snapshots')
        req.environ['nova.context'] = self.context
        self.info['id'] = uuids.response
        with mock.patch.object(self.context, 'can', return_value=True):
            result = controller.create(
                req,
                body={
                    'snapshot': dict(
                        volume_id=uuids.volume, create_info=self.info
                    )
                },
            )
        self.assertEqual(uuids.response, result['snapshot']['id'])
        self.assertEqual(1, len(self.queue))

    def test_public_delete_binds_actual_controller_volume_id(self):
        from urllib.parse import urlencode
        from nova.api.openstack.compute import assisted_volume_snapshots as api
        from nova.tests.unit.api.openstack import fakes

        controller = object.__new__(api.AssistedVolumeSnapshotsController)
        controller.compute_api = self.api
        operation = dict(
            volume_id=uuids.volume,
            type='qcow2',
            file_to_merge=None,
            merge_target_file=None,
        )
        req = fakes.HTTPRequest.blank(
            '/v2/fake/os-assisted-volume-snapshots?' +
            urlencode({'delete_info': jsonutils.dumps(operation)})
        )
        req.environ['nova.context'] = self.context
        with mock.patch.object(self.context, 'can', return_value=True):
            controller.delete(req, uuids.snapshot)
        self.assertEqual(1, len(self.queue))
        record = repository.get(
            self.context,
            self.queue[0][0],
            instance_uuid=uuids.instance,
            project_id='project',
        )
        self.assertEqual(uuids.volume, record['request']['volume_id'])

    def xml(self, chain):
        from lxml import etree
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture

        root = etree.fromstring(
            fixture.XML.replace(fixture.UUID, uuids.instance).encode()
        )
        disk = etree.SubElement(
            root.find('devices'), 'disk', type='file', device='disk'
        )
        etree.SubElement(disk, 'target', dev='vdb', bus='virtio')
        etree.SubElement(disk, 'serial').text = uuids.volume
        etree.SubElement(disk, 'alias', name='ua-ordinary')
        etree.SubElement(
            disk,
            'address',
            type='pci',
            domain='0',
            bus='0',
            slot='7',
            function='0',
        )
        node = disk
        for index, path in enumerate(chain):
            etree.SubElement(
                node, 'driver' if index == 0 else 'format', type='qcow2'
            )
            etree.SubElement(node, 'source', file=path)
            node = etree.SubElement(
                node,
                'backingStore',
                **({'type': 'file'} if index < len(chain) - 1 else {})
            )
        return etree.tostring(root, encoding='unicode')

    def test_snapshot_backing_proof_preserves_complete_unrelated_frontend(
        self,
    ):
        import os
        from nova.compute import storage_contract
        from nova.compute import storage_mutation
        from nova import exception
        from nova.virt.libvirt import storage_snapshot as native

        before = self.xml([self.path])
        after_path = os.path.join(os.path.dirname(self.path), 'snapshot.img')
        after = self.xml([after_path, self.path])
        baseline = native.capture(
            uuids.instance,
            {'live': before, 'config': before},
            storage_mutation._descriptor_binding(
                storage_contract.bdm_binding(self.bdm)
            ),
            self.ci,
            self.info,
            'volume_snapshot_create',
            running=True,
            topology=None,
        )
        proof = native.verify(baseline, {'live': after, 'config': after})
        self.assertEqual('snapshot_backing', proof['kind'])
        native.verify(
            baseline,
            {
                'live': after.replace(
                    '52:54:00:00:00:01', '52:54:00:00:00:02'
                ),
                'config': after,
            },
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            native.verify,
            baseline,
            {'live': after.replace('slot="7"', 'slot="8"'), 'config': after},
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            native.verify,
            baseline,
            {'live': before, 'config': before},
        )

    def test_actual_snapshot_create_callback_terminal_refresh_and_finish(self):
        self.run_snapshot()
        self.assertEqual(
            ['snapshot', 'callback', 'get', 'refresh'], self.events
        )

    def test_unmanaged_snapshot_allows_independent_nic_native_peer(self):
        self.run_snapshot(nic_change=True)

    def test_create_native_loss_never_sends_error_or_completion_callback(self):
        self.assertRaises(TimeoutError, self.run_snapshot, failure='native')
        self.assertEqual(['snapshot'], self.events)

    def test_create_callback_loss_cannot_poll_refresh_or_complete(self):
        self.assertRaises(TimeoutError, self.run_snapshot, failure='callback')
        self.assertEqual(['snapshot', 'callback'], self.events)
        self.assertEqual(
            1,
            len(
                repository.list_open(
                    self.context,
                    instance_uuid=uuids.instance,
                    project_id='project',
                )
            ),
        )

    def test_actual_snapshot_delete_waits_for_job_and_exact_absence(self):
        self.run_snapshot(delete=True)
        self.assertEqual(
            ['register', 'rebase', 'deregister', 'callback', 'get', 'refresh'],
            self.events,
        )

    def test_missing_delete_job_without_completion_event_is_not_success(self):
        from nova import exception

        self.assertRaises(
            exception.DeviceMutationConflict,
            self.run_snapshot,
            delete=True,
            failure='missing_job',
        )
        self.assertEqual(['register', 'rebase', 'deregister'], self.events)

    def test_stopped_snapshot_delete_uses_one_known_qemu_img_rebase(self):
        self.run_snapshot(delete=True, stopped=True)
        self.assertEqual(
            ['qemu-rebase', 'callback', 'get', 'refresh'], self.events
        )

    def test_live_intermediate_snapshot_delete_keeps_commit_wait(self):
        self.run_snapshot(delete=True, commit=True)
        self.assertEqual(
            ['register', 'commit', 'deregister', 'callback', 'get', 'refresh'],
            self.events,
        )

    def test_legacy_snapshot_refresh_initializes_once_and_saves_receipt(self):
        self.run_snapshot(legacy=True)
        self.assertEqual(
            ['snapshot', 'callback', 'get', 'initialize'], self.events
        )

    def test_snapshot_keeps_existing_error_state_hosted_api_allowance(self):
        self.instance.vm_state = 'error'
        self.instance.save()
        self.run_snapshot()

    def test_quiesced_native_loss_never_sends_unquiesced_fallback(self):
        self.instance.system_metadata = {'image_hw_qemu_guest_agent': 'yes'}
        self.instance.save()
        self.assertRaises(Exception, self.run_snapshot, failure='quiesce')
        self.assertEqual(['snapshot'], self.events)

    def test_delete_native_reply_loss_never_sends_callback(self):
        self.assertRaises(
            TimeoutError, self.run_snapshot, delete=True, failure='job'
        )
        self.assertEqual(['register', 'rebase', 'deregister'], self.events)

    def test_wrong_target_job_event_never_authorizes_callback(self):
        from nova import exception

        self.assertRaises(
            exception.DeviceMutationConflict,
            self.run_snapshot,
            delete=True,
            failure='wrong_event',
        )
        self.assertEqual(['register', 'rebase', 'deregister'], self.events)

    def test_busy_delete_is_not_absence_or_completion(self):
        from nova import exception

        self.assertRaises(
            exception.DeviceMutationConflict,
            self.run_snapshot,
            delete=True,
            failure='busy',
        )
        self.assertEqual(
            ['register', 'rebase', 'deregister', 'callback', 'get'],
            self.events,
        )

    def test_available_without_100_percent_cannot_refresh_or_finish(self):
        from nova import exception

        self.assertRaises(
            exception.DeviceMutationConflict,
            self.run_snapshot,
            failure='progress',
        )
        self.assertEqual(['snapshot', 'callback', 'get'], self.events)

    def test_snapshot_refresh_loss_suppresses_finally_local_save(self):
        self.assertRaises(TimeoutError, self.run_snapshot, failure='refresh')
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(self.ci, jsonutils.loads(bdm.connection_info))
        rows = repository.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'
        )
        self.assertEqual(1, len(rows))
        self.assertNotIn(
            'local_receipts', rows[0]['phases']['compute_snapshot_create']
        )

    def test_snapshot_old_receiver_refuses_before_admission_or_cast(self):
        from nova import exception

        self.api._storage_snapshot_transport.require_storage_contract = (
            lambda *args: 2
        )
        self.assertRaises(exception.DeviceMutationUnsupported, self.create)
        self.assertEqual([], self.queue)
        self.assertEqual(
            [],
            repository.list_open(
                self.context,
                instance_uuid=uuids.instance,
                project_id='project',
            ),
        )

    def test_offline_intermediate_merge_refuses_before_admission(self):
        from nova import exception

        self.instance.vm_state = 'stopped'
        self.instance.save()
        self.assertRaises(
            exception.InstanceInvalidState,
            self.api.volume_snapshot_delete,
            self.context,
            uuids.volume,
            uuids.snapshot,
            dict(
                type='qcow2',
                file_to_merge='old.img',
                merge_target_file='base.img',
            ),
        )
        self.assertEqual([], self.queue)
        self.assertEqual(
            [],
            repository.list_open(
                self.context,
                instance_uuid=uuids.instance,
                project_id='project',
            ),
        )

    def test_snapshot_identity_mismatch_refuses_before_native_and_callback(
        self,
    ):
        from nova import exception

        self.assertRaises(
            exception.DeviceMutationConflict,
            self.run_snapshot,
            failure='initial_identity',
        )
        self.assertEqual([], self.events)

    def test_untracked_managed_snapshot_helpers_refuse_before_effect(self):
        from nova.db.main import models
        from nova import exception
        from nova.virt.libvirt import driver as libvirt_driver

        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(
                models.InstanceLunTopology(
                    instance_uuid=uuids.instance,
                    schema_version=1,
                    revision=0,
                    controllers='[]',
                    allocations='{}',
                    machine='{}',
                    preserved_devices='[]',
                )
            )
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = mock.Mock()
        driver._volume_api = mock.Mock()
        guest = mock.Mock()
        calls = (
            lambda: driver.volume_snapshot_create(
                self.context, self.instance, uuids.volume, self.info
            ),
            lambda: driver._volume_snapshot_create(
                self.context,
                self.instance,
                guest,
                uuids.volume,
                'snapshot.img',
            ),
            lambda: driver.volume_snapshot_delete(
                self.context, self.instance, uuids.volume, uuids.snapshot, {}
            ),
            lambda: driver._volume_snapshot_delete(
                self.context, self.instance, uuids.volume, uuids.snapshot, {}
            ),
            lambda: driver._volume_snapshot_update_status(
                self.context,
                uuids.snapshot,
                'creating',
                instance=self.instance,
            ),
            lambda: driver._volume_refresh_connection_info(
                self.context, self.instance, uuids.volume
            ),
        )
        for call in calls:
            self.assertRaises(exception.DeviceMutationConflict, call)
        self.assertEqual([], driver._host.mock_calls)
        self.assertEqual([], driver._volume_api.mock_calls)
        self.assertEqual([], guest.mock_calls)

    def test_managed_snapshot_preserves_frontend_and_commits_revision(self):
        self.run_snapshot(managed=True)

    def test_managed_snapshot_rejects_concurrent_frontend_change(self):
        from nova import exception

        self.assertRaises(
            exception.DeviceMutationConflict,
            self.run_snapshot,
            managed=True,
            nic_change=True,
        )
        self.assertEqual(['snapshot'], self.events)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance
        )
        self.assertEqual(7, topology.revision)

    def test_snapshot_writer_exact_wire_replay_commits_once(self):
        replies = []

        def replay(context_data, method, request, response):
            if (
                jsonutils.loads(request).get('objmethod') ==
                'write_snapshot_connection'
            ):
                self.wire.after = None
                replies.append(
                    self.wire.deliver(context_data, method, request)
                )
                self.assertEqual(
                    jsonutils.loads(response), jsonutils.loads(replies[0])
                )

        self.wire.after = replay
        self.run_snapshot()
        self.assertEqual(1, len(replies))

    def test_snapshot_lost_writer_reply_retains_one_receipt_without_restart(
        self,
    ):
        import oslo_messaging as messaging
        from nova.compute import storage_snapshot

        def lose(context_data, method, request, response):
            if (
                jsonutils.loads(request).get('objmethod') ==
                'write_snapshot_connection'
            ):
                self.wire.after = None
                raise messaging.MessagingTimeout('CI receipt reply lost')

        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.run_snapshot)
        events = list(self.events)
        observed = storage_snapshot.receive(
            self.compute, self.context, self.instance, *self.queue[0]
        )
        self.assertIn(
            'snapshot_connection_refreshed',
            observed['phases']['compute_snapshot_create']['local_receipts'],
        )
        self.assertNotIn('completion', observed['phase_results'])
        self.assertEqual(events, self.events)

    def test_snapshot_writer_rejects_stale_owner_before_ci_save(self):
        from nova import exception

        def stale(method, request):
            value = jsonutils.loads(request)
            if value.get('objmethod') == 'write_snapshot_connection':
                value['kwargs']['owner']['id'] = uuids.other
                return jsonutils.dumps(value)
            return request

        self.wire.before = stale
        self.assertRaises(exception.DeviceMutationConflict, self.run_snapshot)
        self.wire.before = None
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(self.ci, jsonutils.loads(bdm.connection_info))

    def test_snapshot_ci_and_receipt_rollback_together(self):
        self._snapshot_rollback('local')

    def test_snapshot_topology_and_finish_rollback_together(self):
        self._snapshot_rollback('finish')

    def _snapshot_rollback(self, stage):
        from nova.db.main import device_mutation as storage_db

        original = storage_db._cas

        def abort(context, row, changes):
            result = original(context, row, changes)
            receipts = (
                changes.get('phases', {})
                .get('compute_snapshot_create', {})
                .get('local_receipts', {})
            )
            if (
                stage == 'finish' and
                changes.get('status') == 'succeeded' or
                stage == 'local' and
                'snapshot_connection_refreshed' in receipts
            ):
                raise RuntimeError('protected snapshot writes rolled back')
            return result

        with mock.patch.object(storage_db, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self.run_snapshot, managed=True)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance
        )
        self.assertEqual(7, topology.revision)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(
            'volume.img' if stage == 'local' else 'snapshot.img',
            jsonutils.loads(bdm.connection_info)['data']['name'],
        )
        records = repository.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'
        )
        self.assertEqual(1, len(records))
        self.assertNotIn('completion', records[0]['phase_results'])

    def test_old_snapshot_conductor_refuses_before_admission(self):
        from oslo_versionedobjects import exception as ovo_exception
        from nova.objects import base

        class OldStorage(objects.InstanceDeviceMutation):
            VERSION = '1.3'

        registry = dict(base.NovaObjectRegistry.obj_classes())
        registry['InstanceDeviceMutation'] = [OldStorage]
        self.wire.server_registry = registry
        self.assertRaises(ovo_exception.IncompatibleObjectVersion, self.create)
        self.wire.server_registry = None
        self.assertEqual([], self.queue)
        self.assertEqual(
            [],
            repository.list_open(
                self.context,
                instance_uuid=uuids.instance,
                project_id='project',
            ),
        )

    def test_snapshot_writer_refuses_host_drift(self):
        self._writer_drift('host')

    def test_snapshot_writer_refuses_exact_bdm_drift(self):
        self._writer_drift('bdm')

    def _writer_drift(self, what):
        from nova.db.main import models
        from nova import exception

        def drift(method, request):
            if (
                jsonutils.loads(request).get('objmethod') ==
                'write_snapshot_connection'
            ):
                self.wire.before = None
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
                    with db.get_context_manager(self.context).writer.using(
                        self.context
                    ):
                        if what == 'host':
                            self.context.session.query(
                                models.Instance
                            ).filter_by(uuid=uuids.instance).update(
                                {'host': 'other'}
                            )
                        else:
                            self.context.session.query(
                                models.BlockDeviceMapping
                            ).filter_by(uuid=uuids.bdm).update(
                                {'tag': 'drift'}
                            )
            return request

        self.wire.before = drift
        self.assertRaises(exception.DeviceMutationConflict, self.run_snapshot)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(self.ci, jsonutils.loads(bdm.connection_info))

    def test_snapshot_callback_on_native_event_thread_settles_same_scope(self):
        self.run_snapshot(delete=True, failure='native_thread_event')

    def test_snapshot_selector_is_independent_of_iscsi_connector_selection(
        self,
    ):
        self.flags(iscsi_iface='iser', group='libvirt')
        self.run_snapshot()

    def test_snapshot_unsupported_existing_protocol_refuses_before_admission(
        self,
    ):
        from nova import exception

        self.ci['driver_volume_type'] = 'rbd'
        self.bdm.connection_info = jsonutils.dumps(self.ci)
        self.bdm.save()
        self.assertRaises(exception.DeviceMutationUnsupported, self.create)
        self.assertEqual([], self.queue)
        self.assertEqual(
            [],
            repository.list_open(
                self.context,
                instance_uuid=uuids.instance,
                project_id='project',
            ),
        )

    def test_refresh_preserves_multiattach_and_multipath_identity(self):
        self.run_snapshot(preserve=True)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        ci = jsonutils.loads(bdm.connection_info)
        self.assertIs(ci['multiattach'], True)
        self.assertEqual('existing-id', ci['data']['multipath_id'])

    def test_public_wire_snapshot_create(self):
        self.run_snapshot(public_wire=True)

    def test_public_wire_snapshot_delete(self):
        self.run_snapshot(public_wire=True, delete=True)

    def run_snapshot(
        self,
        failure=None,
        delete=False,
        nic_change=False,
        stopped=False,
        commit=False,
        legacy=False,
        managed=False,
        preserve=False,
        public_wire=False,
    ):
        import copy
        import os
        from nova.compute import manager
        from nova.compute import storage_snapshot
        from nova.tests import fixtures as nova_fixtures
        from nova.virt.libvirt import driver as libvirt_driver
        from nova.virt.libvirt import guest as libvirt_guest

        self.useFixture(nova_fixtures.LibvirtFixture())
        if stopped:
            self.instance.vm_state = 'stopped'
            self.instance.save()
        if legacy:
            self.bdm.attachment_id = None
            self.bdm.save()
        if preserve:
            self.ci['multiattach'] = True
            self.ci['data']['multipath_id'] = 'existing-id'
            self.bdm.connection_info = jsonutils.dumps(self.ci)
            self.bdm.save()
        self.events = events = []
        parent = os.path.join(os.path.dirname(self.path), 'old.img')
        base = os.path.join(os.path.dirname(self.path), 'base.img')
        chain = (
            [self.path, parent, base]
            if commit
            else ([self.path, parent] if delete else [self.path])
        )
        xml = [self.xml(chain)]
        after_path = (
            self.path
            if delete
            else os.path.join(os.path.dirname(self.path), 'snapshot.img')
        )
        for name, value in (
            ('VIR_DOMAIN_EVENT_ID_BLOCK_JOB_2', 901),
            ('VIR_DOMAIN_BLOCK_JOB_COMPLETED', 902),
        ):
            # Fixture event values do not claim libvirt ABI values.
            self.useFixture(
                fixtures.MonkeyPatch(
                    'nova.virt.libvirt.driver.libvirt.' + name, value
                )
            )

        class NativeConnection:
            callback = None

            def domainEventRegisterAny(peer, domain, kind, callback, opaque):
                events.append('register')
                peer.callback = callback
                return 17

            def domainEventDeregisterAny(peer, callback_id):
                self.assertEqual(17, callback_id)
                events.append('deregister')
                peer.callback = None

        connection = NativeConnection()
        refreshed = copy.deepcopy(self.ci)
        if preserve:
            refreshed.pop('multiattach')
            refreshed['data'].pop('multipath_id')
        refreshed['data'].update(
            name='volume.img' if delete else 'snapshot.img',
            device_path=after_path,
        )

        class NativeDomain:
            def ID(peer):
                return 42

            def UUIDString(peer):
                return uuids.instance

            def isActive(peer):
                return not stopped

            def blockJobInfo(peer, target, flags=0):
                return {}

            def blockRebase(peer, target, base, bandwidth, flags=0):
                self.assertEqual('vdb', target)
                self.assertIsNone(base)
                events.append('rebase')
                xml[0] = self.xml([self.path])
                if (
                    connection.callback is not None and
                    failure != 'missing_job'
                ):
                    args = (
                        connection,
                        peer,
                        'wrong' if failure == 'wrong_event' else target,
                        1,
                        902,
                        None,
                    )
                    if failure == 'native_thread_event':
                        from eventlet import patcher

                        thread = patcher.original('threading').Thread(
                            target=connection.callback, args=args
                        )
                        thread.start()
                        thread.join(5)
                        self.assertFalse(thread.is_alive())
                    else:
                        connection.callback(*args)
                if failure == 'job':
                    raise TimeoutError('job reply lost')
                return 0

            def blockCommit(peer, target, base_file, top, bandwidth, flags=0):
                self.assertEqual(
                    ('vdb', 'base.img', 'old.img'), (target, base_file, top)
                )
                events.append('commit')
                xml[0] = self.xml([self.path, base])
                connection.callback(connection, peer, target, 3, 902, None)
                return 0

            def info(peer):
                return [4 if stopped else 1, 0, 0, 1, 0]

            def XMLDesc(peer, flags=0):
                return xml[0]

            def snapshotCreateXML(peer, snapshot_xml, flags=0):
                events.append('snapshot')
                xml[0] = self.xml([after_path, self.path])
                if nic_change:
                    xml[0] = xml[0].replace(
                        '52:54:00:00:00:01', '52:54:00:00:00:02'
                    )
                if failure == 'quiesce':
                    self.assertTrue(
                        flags &
                        libvirt_driver.libvirt.
                        VIR_DOMAIN_SNAPSHOT_CREATE_QUIESCE
                    )
                    raise libvirt_driver.libvirt.libvirtError(
                        'ambiguous quiesced snapshot'
                    )
                if failure == 'native':
                    raise TimeoutError('snapshot reply lost')

        native_guest = libvirt_guest.Guest(NativeDomain())

        class Cinder:
            def update_snapshot_status_once(
                peer, context, snapshot_id, status
            ):
                self.assertEqual(uuids.snapshot, snapshot_id)
                self.assertEqual('deleting' if delete else 'creating', status)
                events.append('callback')
                if failure == 'callback':
                    raise TimeoutError('callback reply lost')

            def get_snapshot(peer, context, snapshot_id):
                if 'callback' not in events:
                    return dict(
                        id=snapshot_id,
                        volume_id=(
                            uuids.volume2
                            if failure == 'initial_identity'
                            else uuids.volume
                        ),
                        status='deleting' if delete else 'creating',
                        progress='0%',
                    )
                self.assertIn('callback', events)
                events.append('get')
                if delete and failure != 'busy':
                    from nova import exception

                    raise exception.SnapshotNotFound(snapshot_id=snapshot_id)
                return dict(
                    id=snapshot_id,
                    volume_id=uuids.volume,
                    status='available',
                    progress='90%' if failure == 'progress' else '100%',
                )

            def initialize_connection_once(
                peer, context, volume_id, connector
            ):
                self.assertEqual(uuids.volume, volume_id)
                events.append('initialize')
                return refreshed

            def attachment_get(peer, context, attachment_id):
                self.assertEqual(uuids.attachment, attachment_id)
                events.append('refresh')
                if failure == 'refresh':
                    raise TimeoutError('refresh reply lost')
                return {'connection_info': refreshed}

        driver = object.__new__(libvirt_driver.LibvirtDriver)
        driver._host = SimpleNamespace(
            get_guest=lambda instance: native_guest,
            get_connection=lambda: connection,
        )
        driver._volume_api = Cinder()
        driver.get_volume_connector = lambda instance: {'host': 'compute1'}
        if stopped:

            def execute(*args, **kwargs):
                self.assertEqual(
                    ('qemu-img', 'rebase', '-b', '', self.path), args
                )
                self.assertEqual(1, kwargs.get('attempts'))
                self.assertIs(kwargs.get('raise_timeout'), True)
                events.append('qemu-rebase')
                xml[0] = self.xml([self.path])
                return '', ''

            self.useFixture(
                fixtures.MockPatchObject(
                    libvirt_driver.processutils, 'execute', side_effect=execute
                )
            )
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.driver = driver
        self.compute = compute
        if managed:
            from nova.db.main import models
            from nova.virt.libvirt import device_mutation as descriptors

            before = descriptors.capture(
                uuids.instance,
                (
                    {'config': xml[0]}
                    if stopped
                    else {'live': xml[0], 'config': xml[0]}
                ),
                running=not stopped,
                topology=None,
            )['snapshot']
            with db.get_context_manager(self.context).writer.using(
                self.context
            ):
                self.context.session.add(
                    models.InstanceLunTopology(
                        instance_uuid=uuids.instance,
                        schema_version=1,
                        revision=7,
                        controllers='[]',
                        allocations='{}',
                        machine=jsonutils.dumps(
                            dict(
                                before['machine'],
                                pci_controllers=before['pci_controllers'],
                                usb_controllers=before['usb_controllers'],
                            )
                        ),
                        preserved_devices=jsonutils.dumps(
                            list(before['devices'].values())
                        ),
                    )
                )
        if public_wire:
            from nova.tests.unit.compute.test_device_mutation_wire import (
                install_wire,
            )

            wire = install_wire(self, self.api, compute,
                                '_storage_snapshot_transport')
        if delete:
            self.api.volume_snapshot_delete(
                self.context,
                uuids.volume,
                uuids.snapshot,
                dict(
                    type='qcow2',
                    file_to_merge='old.img' if commit else None,
                    merge_target_file='base.img' if commit else None,
                ),
            )
        else:
            self.create()
        if public_wire:
            self.assertEqual(1, len(wire.queue))
            record = wire.deliver(wire.queue[0])
            self.assertEqual(record, wire.deliver(wire.queue[0]))
        else:
            record = storage_snapshot.receive(
                compute, self.context, self.instance, *self.queue[0])
        self.assertEqual('succeeded', record['status'])
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(refreshed, jsonutils.loads(current.connection_info))
        if managed:
            topology = objects.InstanceLunTopology.get_by_instance_uuid(
                self.context, uuids.instance
            )
            self.assertEqual(8, topology.revision)
            self.assertEqual(
                list(before['devices'].values()), topology.preserved_devices
            )
        return record
