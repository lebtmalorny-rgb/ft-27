# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import contextlib
from types import SimpleNamespace
from unittest import mock

from webob import exc
import oslo_messaging as messaging
import fixtures
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils

from nova.api.openstack.compute import volumes
from nova.compute import api as compute_api
from nova.compute import device_mutation_repository as repository
from nova.compute import manager
from nova.conductor import rpcapi as conductor_rpcapi
from nova import context
from nova.db.main import api as db
from nova.db.main import models
from nova import objects
from nova import test
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire
from nova.tests.unit.api.openstack import fakes


class StorageSwapTest(test.TestCase):
    def setUp(self):
        super().setUp()
        self.flags(
            lock_path=self.useFixture(fixtures.TempDir()).path,
            group="oslo_concurrency",
        )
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
            connection_info=jsonutils.dumps(
                dict(
                    driver_volume_type='iscsi',
                    serial=uuids.volume,
                    data=dict(device_path='/dev/old'),
                )
            ),
        )
        self.bdm.create()
        self.instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance
        )
        self.api = object.__new__(compute_api.API)
        # This fixture explicitly exercises the admitted typed storage path.
        # Its shared-secret prerequisite uses the actual serialized handler
        # and conductor checks, rather than an absent/fabricated capability.
        from nova.compute import device_mutation_wire, rpcapi
        from nova.tests.unit.compute.test_device_mutation_wire import SerializedComputeWire
        from nova.virt.libvirt import driver as lv_driver
        self.flags(device_mutation_enabled=True, group='compute')
        readiness_compute = object.__new__(manager.ComputeManager)
        readiness_compute.host = 'compute1'
        readiness_compute.driver = object.__new__(lv_driver.LibvirtDriver)
        self.secret_wire = SerializedComputeWire(readiness_compute)
        self.patch(rpcapi.ComputeAPI, 'router', property(lambda rpc: self.secret_wire))
        readiness = device_mutation_wire.Transport(object.__new__(rpcapi.ComputeAPI))
        self.api._storage_mutation_transport = SimpleNamespace(
            require_storage_contract=lambda context, host, version: version,
            require_volume_secret_contract=readiness.require_volume_secret_contract,
        )
        self.controller = object.__new__(volumes.VolumeAttachmentController)
        self.controller.compute_api = self.api
        self.req = SimpleNamespace(environ={'nova.context': self.context})
        self.body = {
            'volumeAttachment': dict(
                volumeId=uuids.volume, delete_on_termination=True
            )
        }

    def update(self):
        self.controller._update_volume_regular(
            self.req, self.instance, uuids.volume, self.body
        )

    def records(self):
        with db.get_context_manager(self.context).reader.using(self.context):
            return self.context.session.query(
                models.InstanceDeviceMutation
            ).all()

    def test_attribute_put_has_atomic_exact_bdm_receipt(self):
        self.update()
        records = self.records()
        self.assertEqual(1, len(records))
        record = repository.get(
            self.context,
            records[0].id,
            instance_uuid=uuids.instance,
            project_id='project',
        )
        self.assertEqual('volume_attributes', record['kind'])
        self.assertEqual('succeeded', record['status'])
        self.bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertTrue(self.bdm.delete_on_termination)
        self.assertEqual(uuids.volume, self.bdm.volume_id)
        self.assertEqual(uuids.attachment, self.bdm.attachment_id)

    def test_native_luks_swap_refuses_before_combined_attribute_save(self):
        from nova.compute import storage_update
        from nova import exception

        self.api.volume_api = SimpleNamespace(
            get_volume_encryption_metadata=lambda *args: dict(
                provider='luks', control_location='front-end'
            )
        )
        body = {
            'volumeAttachment': dict(
                volumeId=uuids.volume2, delete_on_termination=True
            )
        }
        self.assertRaises(
            exception.DeviceMutationUnsupported,
            storage_update.combined,
            self.controller,
            self.req,
            self.instance,
            uuids.volume,
            body,
            self.api._storage_mutation_transport,
        )
        self.assertEqual([], self.records())
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertFalse(bdm.delete_on_termination)

    def _combined_missing_encryption(
        self, missing, invalid_attribute=False, deny_policy=False
    ):
        from cinderclient import exceptions as cinder_exception
        from nova import exception

        events = []

        def metadata(context, volume_id):
            events.append(volume_id)
            if volume_id == missing:
                raise cinder_exception.NotFound(404)
            return {}

        self.api.volume_api = self.controller.volume_api = SimpleNamespace(
            get_volume_encryption_metadata=metadata
        )
        req = fakes.HTTPRequest.blank(
            '/servers/%s/os-volume_attachments/%s'
            % (uuids.instance, uuids.volume),
            version='2.85',
        )
        req.environ['nova.context'] = self.context
        body = {
            'volumeAttachment': dict(
                volumeId=uuids.volume2, delete_on_termination=True
            )
        }
        if invalid_attribute:
            body['volumeAttachment']['device'] = '/dev/wrong'
        expected = (
            exception.PolicyNotAuthorized
            if deny_policy
            else (
                exc.HTTPBadRequest
                if invalid_attribute or missing == uuids.volume2
                else exc.HTTPNotFound
            )
        )
        with mock.patch(
            'nova.api.openstack.common.get_instance',
            return_value=self.instance,
        ):
            if deny_policy:
                with mock.patch.object(
                    self.context,
                    'can',
                    side_effect=exception.PolicyNotAuthorized(action='swap'),
                ):
                    self.assertRaises(
                        expected,
                        self.controller.update,
                        req,
                        uuids.instance,
                        uuids.volume,
                        body=body,
                    )
            else:
                self.assertRaises(
                    expected,
                    self.controller.update,
                    req,
                    uuids.instance,
                    uuids.volume,
                    body=body,
                )
        self.assertEqual(
            (
                []
                if invalid_attribute or deny_policy
                else (
                    [uuids.volume]
                    if missing == uuids.volume
                    else [uuids.volume, uuids.volume2]
                )
            ),
            events,
        )
        self.assertEqual([], self.records())
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertFalse(current.delete_on_termination)
        self.assertEqual(uuids.attachment, current.attachment_id)

    def test_combined_missing_old_encryption_is_http404_before_effects(self):
        self._combined_missing_encryption(uuids.volume)

    def test_combined_missing_candidate_encryption_is_http400_before_effects(
        self,
    ):
        self._combined_missing_encryption(uuids.volume2)

    def test_combined_attribute_validation_precedes_encryption_reads(self):
        self._combined_missing_encryption(
            uuids.volume2, invalid_attribute=True
        )

    def test_combined_policy_denial_precedes_encryption_reads(self):
        self._combined_missing_encryption(uuids.volume2, deny_policy=True)

    def test_attribute_put_lost_local_reply_keeps_receipt_and_admission(self):
        def lose(context_data, method, request, response):
            value = jsonutils.loads(request)
            if value.get('objmethod') == 'apply_local':
                self.wire.after = None
                raise messaging.MessagingTimeout('attribute reply lost')

        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.update)
        self.bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertTrue(self.bdm.delete_on_termination)
        records = repository.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'
        )
        self.assertEqual(1, len(records))
        self.assertEqual(
            'CONFIRMED', records[0]['phases']['attributes']['state']
        )

    def test_combined_put_keeps_one_token_from_attributes_through_cast(self):
        self._queued_swap()

    def test_combined_put_old_receiver_is_bad_request_before_attributes(self):
        self.api._storage_mutation_transport.require_storage_contract = (
            lambda *args: 1
        )
        self.assertRaises(exc.HTTPBadRequest, self._queued_swap)
        self.assertEqual([], self.records())
        self.assertEqual([], self.swap_events)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertFalse(bdm.delete_on_termination)

    def test_combined_put_admission_refusal_remains_http_conflict(self):
        def lose(context_data, method, request, response):
            if jsonutils.loads(request).get('objmethod') == 'apply_local':
                self.wire.after = None
                raise messaging.MessagingTimeout('attribute reply lost')

        self.wire.after = lose
        self.assertRaises(messaging.MessagingTimeout, self.update)
        self.assertRaises(exc.HTTPConflict, self._queued_swap)
        self.assertEqual([], self.swap_events)
        self.assertEqual(1, len(self.records()))

    def test_swap_target_cannot_overlap_an_existing_unmanaged_attachment(self):
        from nova import exception
        from nova.compute import storage_update
        from nova.compute import storage_contract

        other = objects.BlockDeviceMapping(
            self.context,
            uuid=uuids.bdm2,
            instance_uuid=uuids.instance,
            volume_id=uuids.volume2,
            attachment_id=uuids.attachment2,
            source_type='volume',
            destination_type='volume',
            device_name='/dev/vdc',
            disk_bus=None,
            device_type=None,
            tag=None,
            boot_index=None,
            guest_format=None,
            delete_on_termination=False,
            volume_size=4,
            connection_info=jsonutils.dumps(
                dict(
                    driver_volume_type='iscsi',
                    serial=uuids.volume2,
                    data=dict(device_path='/dev/other'),
                )
            ),
        )
        other.create()
        repository.begin(
            self.context,
            uuids.token,
            instance_uuid=uuids.instance,
            project_id='project',
            kind='volume_attributes',
            request=dict(
                version=1,
                volume_id=uuids.volume2,
                binding=storage_contract.bdm_binding(other),
                attributes={},
            ),
            admitted_host='compute1',
            initial_owner=dict(
                role='api', id=uuids.owner, generation=0, host='api'
            ),
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            storage_update._begin,
            self.context,
            self.instance,
            self.bdm,
            {},
            self.api._storage_mutation_transport,
            new_volume_id=uuids.volume2,
        )
        self.assertEqual(1, len(self.records()))

    def test_untracked_private_swap_helpers_refuse_managed_before_effect(self):
        from nova import exception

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
        compute = object.__new__(manager.ComputeManager)
        compute.volume_api = mock.Mock()
        compute.driver = mock.Mock()
        self.api.volume_api = mock.Mock()
        new = dict(id=uuids.volume2)
        calls = (
            lambda: self.api._swap_volume_legacy(
                self.context, self.instance, dict(id=uuids.volume), new
            ),
            lambda: compute._swap_volume(
                self.context,
                self.instance,
                self.bdm,
                {},
                uuids.volume,
                new,
                None,
                uuids.attachment2,
                True,
            ),
            lambda: compute._init_volume_connection(
                self.context,
                new,
                uuids.volume,
                {},
                self.bdm,
                uuids.attachment2,
                '/dev/vdb',
            ),
        )
        for call in calls:
            self.assertRaises(exception.DeviceMutationConflict, call)
        self.assertEqual([], compute.volume_api.mock_calls)
        self.assertEqual([], compute.driver.mock_calls)
        self.assertEqual([], self.api.volume_api.mock_calls)

    def test_old_conductor_object_refuses_before_attribute_or_admission(self):
        from oslo_versionedobjects import exception as ovo_exception
        from nova.objects import base

        class OldStorage(objects.InstanceDeviceMutation):
            VERSION = '1.2'

        registry = dict(base.NovaObjectRegistry.obj_classes())
        registry['InstanceDeviceMutation'] = [OldStorage]
        self.wire.server_registry = registry
        self.assertRaises(ovo_exception.IncompatibleObjectVersion, self.update)
        self.wire.server_registry = None
        self.assertEqual([], self.records())
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertFalse(bdm.delete_on_termination)

    def test_swap_receiver_stale_bdm_refuses_before_native_effect(self):
        from nova import exception
        from nova.compute import storage_update

        self._queued_swap()
        self.bdm.tag = 'changed'
        self.bdm.save()
        compute = SimpleNamespace(host='compute1', driver=mock.Mock())
        self.assertRaises(
            exception.DeviceMutationConflict,
            storage_update.receive,
            compute,
            self.context,
            self.instance,
            *self.swap_queue[0]
        )
        self.assertEqual([], compute.driver.mock_calls)
        self.assertEqual(['begin', 'create'], self.swap_events)

    def test_swap_receiver_host_drift_refuses_before_native_effect(self):
        from nova import exception
        from nova.compute import storage_update

        self._queued_swap()
        self.instance.host = 'compute2'
        self.instance.save()
        compute = SimpleNamespace(host='compute1', driver=mock.Mock())
        self.assertRaises(
            exception.DeviceMutationConflict,
            storage_update.receive,
            compute,
            self.context,
            self.instance,
            *self.swap_queue[0]
        )
        self.assertEqual([], compute.driver.mock_calls)
        self.assertEqual(['begin', 'create'], self.swap_events)

    def test_swap_writer_stale_revision_refuses_bdm_rebind(self):
        from nova import exception

        def stale(method, request):
            value = jsonutils.loads(request)
            if value.get('objmethod') == 'write_volume_swap_state':
                value['kwargs']['expected_revision'] = 0
                return jsonutils.dumps(value)
            return request

        self.wire.before = stale
        self.assertRaises(exception.DeviceMutationConflict, self._swap_helper)
        self.wire.before = None
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(uuids.attachment, bdm.attachment_id)
        records = repository.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'
        )
        self.assertEqual(1, len(records))
        self.assertNotIn('completion', records[0]['phase_results'])

    def _queued_swap(self, legacy=False, migration=True, new_size=4):
        events, queue, tokens = [], [], []
        if legacy:
            self.bdm.attachment_id = None
            self.bdm.save()
        self.swap_events, self.swap_queue = events, queue
        self.api._record_action_start = lambda *args: None
        if hasattr(self, 'public_wire'):
            original = self.public_wire.cast

            def cast(context, method, **kwargs):
                original(context, method, **kwargs)
                queue.append((kwargs['token_id'], kwargs['handoff_generation'],
                              kwargs['step']))
            self.public_wire.cast = cast
        else:
            self.api._storage_mutation_transport.cast = (
                lambda context, instance, *args: queue.append(args))

        class Cinder:
            def get_volume_encryption_metadata(peer, context, volume_id):
                return (dict(provider='luks2', control_location='front-end',
                             encryption_key_id=uuids.key)
                        if getattr(self, 'swap_encrypted', False) else {})

            def get(peer, context, volume_id):
                bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
                    context, uuids.volume, uuids.instance
                )
                self.assertTrue(bdm.delete_on_termination)
                rows = repository.list_open(
                    context, instance_uuid=uuids.instance, project_id='project'
                )
                self.assertEqual(1, len(rows))
                self.assertEqual('volume_swap', rows[0]['kind'])
                tokens.append(rows[0]['id'])
                return dict(
                    id=volume_id,
                    size=new_size if volume_id == uuids.volume2 else 4,
                    multiattach=False,
                    migration_status=(
                        'migrating' if migration else 'completing'
                    ),
                    attach_status='detached',
                    attachments=(
                        {uuids.instance: {'attachment_id': uuids.attachment}}
                        if volume_id == uuids.volume
                        else {}
                    ),
                )

            def check_availability_zone(peer, *args, **kwargs):
                pass

            def begin_detaching_once(peer, context, volume_id):
                events.append('begin')

            def reserve_volume_once(peer, context, volume_id):
                self.assertEqual(uuids.volume2, volume_id)
                events.append('reserve')

            def initialize_connection_once(
                peer, context, volume_id, connector
            ):
                self.assertEqual(uuids.volume2, volume_id)
                events.append('initialize')
                return dict(
                    driver_volume_type=('fibre_channel' if getattr(
                        self, 'swap_encrypted', False) else 'iscsi'),
                    serial=uuids.volume2,
                    data=(
                        dict(encrypted=True, target_wwn='5006016843e00abc',
                                 target_lun=1)
                        if getattr(self, 'swap_encrypted', False) else
                        {'access_mode': 'ro'}
                        if getattr(self, 'swap_readonly', False)
                        else {}
                    ),
                )

            def terminate_connection_once(peer, context, volume_id, connector):
                self.assertEqual(uuids.volume, volume_id)
                events.append('terminate-old')

            def attachment_create_once(
                peer, context, volume_id, instance_uuid
            ):
                events.append('create')
                return {'id': uuids.attachment2}

            def attachment_update_once(
                peer, context, attachment, connector, mountpoint
            ):
                self.assertEqual(uuids.attachment2, attachment)
                events.append('update')
                return {
                    'connection_info': dict(
                        driver_volume_type=('fibre_channel' if getattr(
                        self, 'swap_encrypted', False) else 'iscsi'),
                        serial=uuids.volume2,
                        data=(
                            dict(encrypted=True, target_wwn='5006016843e00abc',
                                 target_lun=1)
                        if getattr(self, 'swap_encrypted', False) else
                        {'access_mode': 'ro'}
                            if getattr(self, 'swap_readonly', False)
                            else {}
                        ),
                    )
                }

            def attachment_complete_once(peer, context, attachment):
                self.assertEqual(uuids.attachment2, attachment)
                events.append('complete')
                if getattr(self, 'swap_failure', None) == 'complete':
                    raise TimeoutError('attachment completion reply lost')

            def attachment_delete_once(peer, context, attachment):
                self.assertEqual(uuids.attachment, attachment)
                events.append('delete-old')

            def migrate_volume_completion_once(
                peer, context, old, new, error=False
            ):
                events.append('migrate')
                self.assertFalse(error)
                self.assertEqual((uuids.volume, uuids.volume2), (old, new))
                if getattr(self, 'swap_failure', None) == 'migrate':
                    raise TimeoutError('migration completion reply lost')
                return {
                    'save_volume_id': (
                        uuids.volume if migration else uuids.volume2
                    )
                }

        self.api.volume_api = self.controller.volume_api = Cinder()
        req = fakes.HTTPRequest.blank(
            '/servers/%s/os-volume_attachments/%s'
            % (uuids.instance, uuids.volume),
            version='2.85',
        )
        req.environ['nova.context'] = self.context
        body = {
            'volumeAttachment': dict(
                volumeId=uuids.volume2, delete_on_termination=True
            )
        }
        with mock.patch(
            'nova.api.openstack.common.get_instance',
            return_value=self.instance,
        ):
            self.controller.update(
                req, uuids.instance, uuids.volume, body=body
            )
        self.assertEqual(['begin', 'reserve' if legacy else 'create'], events)
        self.assertEqual(1, len(queue))
        self.assertEqual({queue[0][0]}, set(tokens))
        self.assertEqual(1, len(self.records()))

    def test_public_wire_swap_real_helper(self):
        self._swap_helper(real=True, public_wire=True)

    def test_actual_swap_helper_rebinds_bdm_from_known_migration_result(self):
        self._swap_helper()

    def test_swap_native_loss_has_no_finally_callback_or_local_rebind(self):
        self.assertRaises(TimeoutError, self._swap_helper, failure='native')
        self.assertEqual(
            ['begin', 'create', 'update', 'native'], self.swap_events
        )
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(uuids.attachment, bdm.attachment_id)

    def test_swap_complete_loss_stops_delete_old_migration_and_save(self):
        self.assertRaises(TimeoutError, self._swap_helper, failure='complete')
        self.assertEqual(
            ['begin', 'create', 'update', 'native', 'complete'],
            self.swap_events,
        )

    def test_unmanaged_real_swap_allows_independent_nic_native_peer(self):
        self._swap_helper(real=True, nic_change=True)

    def test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot(
        self,
    ):
        self._swap_helper(real=True, encrypted=True)
        self.assertEqual(
            ['open-new', 'link-new', 'close-old', 'unlink-old'],
            self.crypto_events,
        )

    def _encrypted_swap_io(self, stack, fc_path, selected_path, old_selected):
        import os
        from os_brick.initiator import linuxfc
        from os_brick.initiator import linuxscsi
        from nova.privsep import libvirt as privileged
        from nova.virt.libvirt import driver as libvirt_driver
        from nova.virt.libvirt import storage_adapters

        self.crypto_events = []
        removed = []
        old_fc = fc_path.replace('5006016843e00abc', '5006016843e00def')
        old_name = os.path.basename(old_selected)
        original_realpath = storage_adapters.os.path.realpath
        original_exists = storage_adapters.os.path.exists
        stack.enter_context(
            mock.patch.object(
                storage_adapters.os.path,
                'realpath',
                side_effect=lambda path, **kwargs: (
                    '/dev/sdc'
                    if path in (fc_path, selected_path)
                    else (
                        '/dev/sdb'
                        if path == old_fc
                        else (
                            '/dev/dm-1'
                            if path == old_selected
                            else original_realpath(path, **kwargs)
                        )
                    )
                ),
            )
        )
        stack.enter_context(
            mock.patch.object(
                storage_adapters.os.path,
                'exists',
                side_effect=lambda path: (
                    not removed
                    if path
                    in (old_fc, '/dev/sdb', '/sys/block/sdb/device/delete')
                    else (
                        True
                        if path in (fc_path, selected_path, '/dev/sdc')
                        else original_exists(path)
                    )
                ),
            )
        )

        def execute(*args, **kwargs):
            if args[:2] == ('cryptsetup', 'luksOpen'):
                self.assertEqual('/dev/sdc', args[-2])
                self.assertNotIn('copy', self.swap_events)
                self.crypto_events.append('open-new')
            elif args[0] == 'ln':
                self.assertEqual(selected_path, args[-1])
                self.crypto_events.append('link-new')
            elif args[:2] == ('cryptsetup', 'luksClose'):
                self.assertEqual(old_name, args[-1])
                self.assertIn('redefine', self.swap_events)
                self.crypto_events.append('close-old')
            elif 'luksFormat' in args:
                self.fail('Existing LUKS2 header must not be formatted')
            elif args[0] == 'tee':
                self.assertIn('close-old', self.crypto_events)
                removed.append('sdb')
                self.swap_events.append('disconnect')
            return '', ''

        stack.enter_context(
            mock.patch.object(
                storage_adapters.rootwrap, 'execute', side_effect=execute
            )
        )
        stack.enter_context(
            mock.patch.object(
                storage_adapters.brick_utils.priv_rootwrap,
                'link_root',
                side_effect=lambda source, link, **kwargs: self.assertEqual(
                    ('/dev/sdc', selected_path), (source, link)
                ),
            )
        )
        stack.enter_context(
            mock.patch.object(
                linuxfc.LinuxFibreChannel,
                'get_fc_hbas_info',
                return_value=[
                    dict(
                        port_name='1234',
                        node_name='5678',
                        host_device='host1',
                        device_path=(
                            '/sys/devices/pci0000:00/0000:00:01.0/'
                            'host1/fc_host/host1'
                        ),
                    )
                ],
            )
        )

        def wwn(path):
            self.assertEqual(fc_path, path)
            self.swap_events.append('connect')
            return 'ordinary-fc-identity'

        stack.enter_context(
            mock.patch.object(
                linuxscsi.LinuxSCSI, 'get_scsi_wwn', side_effect=wwn
            )
        )
        stack.enter_context(
            mock.patch.object(linuxscsi.glob, 'glob', return_value=[])
        )

        def unlink(path):
            self.assertEqual(old_selected, path)
            self.assertEqual(['sdb'], removed)
            self.crypto_events.append('unlink-old')

        stack.enter_context(
            mock.patch.object(
                storage_adapters.rootwrap, 'unlink_root', side_effect=unlink
            )
        )
        identity = dict(dev=1, ino=2, rdev=3)

        def mapping(path, name):
            self.assertIn(path, (selected_path, old_selected))
            return dict(
                version=1,
                kind='crypt' if path == old_selected else 'absent',
                device_id=(
                    dict(identity, rdev=4)
                    if path == old_selected
                    else identity
                ),
            )

        stack.enter_context(
            mock.patch.object(
                privileged, 'inspect_encryption_mapping', side_effect=mapping
            )
        )
        stack.enter_context(
            mock.patch.object(
                privileged,
                'probe_luks_header_regions',
                side_effect=lambda path: (
                    self.assertEqual('/dev/sdc', path),
                    dict(
                        version=1,
                        device_id=identity,
                        result='header_present',
                        read_offsets=[0],
                    ),
                )[1],
            )
        )
        stack.enter_context(
            mock.patch.object(
                privileged,
                'encryption_mapping_absent',
                side_effect=lambda name: self.assertEqual(old_name, name) or
                True,
            )
        )

        def bind(path, names):
            self.assertEqual(old_fc, path)
            self.assertEqual(['sdb'], names)
            return dict(version=1, names=names)

        stack.enter_context(
            mock.patch.object(
                privileged, 'inspect_connection_devices', side_effect=bind
            )
        )
        stack.enter_context(
            mock.patch.object(
                privileged,
                'connection_devices_absent',
                side_effect=lambda proof: self.assertEqual(['sdb'], removed) or
                True,
            )
        )
        key = SimpleNamespace(
            managed_type=lambda: 'symmetric',
            get_encoded=lambda: b'synthetic-key',
        )
        stack.enter_context(
            mock.patch.object(
                libvirt_driver.key_manager,
                'API',
                return_value=SimpleNamespace(get=lambda *args: key),
            )
        )

    def test_real_swap_copy_pivot_redefine_and_exact_finish(self):
        self._swap_helper(real=True)

    def test_real_swap_copy_loss_cannot_redefine_or_disconnect(self):
        from nova import exception

        self.assertRaises(
            exception.VolumeRebaseFailed,
            self._swap_helper,
            real=True,
            failure='copy',
        )
        self.assertEqual(
            ['begin', 'create', 'update', 'connect', 'undefine', 'copy'],
            self.swap_events,
        )

    def test_real_swap_missing_copy_job_is_not_completion(self):
        from nova import exception

        self.assertRaises(
            exception.VolumeRebaseFailed,
            self._swap_helper,
            real=True,
            failure='missing-job',
        )
        self.assertEqual(
            ['begin', 'create', 'update', 'connect', 'undefine', 'copy'],
            self.swap_events,
        )

    def test_real_swap_existing_job_refuses_before_new_connection(self):
        from nova import exception

        self.assertRaises(
            exception.DeviceMutationConflict,
            self._swap_helper,
            real=True,
            failure='existing-job',
        )
        self.assertEqual(['begin', 'create', 'update'], self.swap_events)

    def test_real_swap_pivot_reply_loss_stops_redefine_and_remote_mutations(
        self,
    ):
        from nova import exception

        self.assertRaises(
            exception.VolumeRebaseFailed,
            self._swap_helper,
            real=True,
            failure='pivot',
        )
        self.assertEqual(
            [
                'begin',
                'create',
                'update',
                'connect',
                'undefine',
                'copy',
                'pivot',
            ],
            self.swap_events,
        )

    def test_real_swap_redefine_reply_loss_stops_old_disconnect_and_cinder(
        self,
    ):
        self.assertRaises(
            TimeoutError, self._swap_helper, real=True, failure='redefine'
        )
        self.assertEqual(
            [
                'begin',
                'create',
                'update',
                'connect',
                'undefine',
                'copy',
                'pivot',
                'redefine',
            ],
            self.swap_events,
        )

    def test_legacy_swap_preserves_old_attachment_mode_and_migration_id(self):
        self._swap_helper(legacy=True)

    def test_simple_swap_uses_new_id_without_migration_callback(self):
        self._swap_helper(migration=False)

    def test_real_swap_resize_preserves_new_size_and_source_only_shape(self):
        self._swap_helper(real=True, new_size=8)

    def test_swap_writer_exact_wire_replay_is_one_commit(self):
        replayed = []

        def replay(context_data, method, request, response):
            if (
                jsonutils.loads(request).get('objmethod') ==
                'write_volume_swap_state'
            ):
                self.wire.after = None
                duplicate = self.wire.deliver(context_data, method, request)
                self.assertEqual(
                    jsonutils.loads(response), jsonutils.loads(duplicate)
                )
                replayed.append(True)

        self.wire.after = replay
        self._swap_helper()
        self.assertEqual([True], replayed)

    def test_managed_swap_preserves_descriptors_and_advances_revision(self):
        self._swap_helper(managed=True)

    def test_readonly_swap_preserves_exact_native_mode(self):
        self._swap_helper(real=True, readonly=True)

    def test_cdrom_swap_preserves_readonly_frontend(self):
        self._swap_helper(device_type='cdrom')

    def test_swap_bdm_and_receipt_roll_back_together(self):
        self._swap_rollback('local')

    def test_swap_finish_revision_and_closure_roll_back_together(self):
        self._swap_rollback('finish')

    def _swap_rollback(self, stage):
        from nova.db.main import device_mutation as storage_db

        original = storage_db._cas

        def abort(context, row, changes):
            result = original(context, row, changes)
            receipts = (
                changes.get('phases', {})
                .get('compute_volume_swap', {})
                .get('local_receipts', {})
            )
            if (
                stage == 'finish' and
                changes.get('status') == 'succeeded' or
                stage == 'local' and
                'bdm_swapped' in receipts
            ):
                raise RuntimeError('after protected swap writes')
            return result

        with mock.patch.object(storage_db, '_cas', side_effect=abort):
            self.assertRaises(RuntimeError, self._swap_helper, managed=True)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, uuids.instance
        )
        self.assertEqual(
            uuids.attachment if stage == 'local' else uuids.attachment2,
            bdm.attachment_id,
        )
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance
        )
        self.assertEqual(7, topology.revision)
        rows = repository.list_open(
            self.context, instance_uuid=uuids.instance, project_id='project'
        )
        self.assertEqual(1, len(rows))
        self.assertNotIn('completion', rows[0]['phase_results'])

    def _swap_helper(
        self,
        failure=None,
        real=False,
        legacy=False,
        migration=True,
        new_size=4,
        managed=False,
        readonly=False,
        device_type=None,
        nic_change=False,
        encrypted=False,
        public_wire=False,
    ):
        from nova.compute import storage_update
        from nova.compute import utils as compute_utils
        from nova.tests.unit.virt.libvirt import test_device_mutation as disks
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.virt.libvirt import storage_adapters

        self.flags(
            lock_path=self.useFixture(fixtures.TempDir()).path,
            group='oslo_concurrency',
        )
        self.swap_encrypted = encrypted
        old_path, new_path = '/dev/old', '/dev/new'
        if encrypted:
            from os_brick import utils as brick_utils
            fc_path = ('/dev/disk/by-path/pci-0000:00:01.0-fc-'
                       '0x5006016843e00abc-lun-1')
            new_path = brick_utils._symlink_name_from_device_path(fc_path)
            old_path = brick_utils._symlink_name_from_device_path(
                fc_path.replace('5006016843e00abc', '5006016843e00def'))
            self.instance.flavor = objects.Flavor(memory_mb=512, vcpus=1,
                root_gb=1, ephemeral_gb=0, swap=0, extra_specs={})
            self.instance.old_flavor = None
            self.instance.new_flavor = None
            self.instance.save()
            self.flags(volume_use_multipath=False, group='libvirt')
            self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                       group='os_brick')
            ci = jsonutils.loads(self.bdm.connection_info)
            ci['driver_volume_type'] = 'fibre_channel'
            ci['data'].update(encrypted=True, device_path=old_path,
                target_wwn='5006016843e00def', target_lun=1)
            self.bdm.connection_info = jsonutils.dumps(ci)
        self.swap_failure = failure
        self.swap_readonly = readonly
        self.bdm.device_type = device_type
        if readonly:
            ci = jsonutils.loads(self.bdm.connection_info)
            ci['data']['access_mode'] = 'ro'
            self.bdm.connection_info = jsonutils.dumps(ci)
        self.bdm.save()
        xml = [
            fixture.XML.replace(fixture.UUID, uuids.instance).replace(
                '</devices>',
                disks.DISK.replace('type="file"', 'type="block"').replace(
                    'file="/fake/volume"', 'dev="%s"' % old_path
                ) +
                '</devices>',
            )
        ]
        if device_type == 'cdrom':
            xml[0] = xml[0].replace(
                'device="disk"><source dev="/dev/old"',
                'device="cdrom"><source dev="/dev/old"',
            )
        if readonly or device_type == 'cdrom':
            xml[0] = xml[0].replace(
                '<source dev="/dev/old"/>',
                '<readonly/><source dev="/dev/old"/>',
            )
        if managed:
            from nova.virt.libvirt import device_mutation as descriptors

            snapshot = descriptors.snapshot(xml[0])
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
                                snapshot['machine'],
                                pci_controllers=snapshot['pci_controllers'],
                                usb_controllers=snapshot['usb_controllers'],
                            )
                        ),
                        preserved_devices=jsonutils.dumps(
                            list(snapshot['devices'].values())
                        ),
                    )
                )
        if public_wire:
            from nova.tests.unit.compute.test_device_mutation_wire import (
                install_wire,
            )
            from nova.virt.libvirt import driver as lv_driver
            public_compute = object.__new__(manager.ComputeManager)
            public_compute.host = 'compute1'
            public_compute.driver = object.__new__(lv_driver.LibvirtDriver)
            self.public_wire = install_wire(self, self.api, public_compute,
                                            '_storage_mutation_transport')
        self._queued_swap(
            legacy=legacy, migration=migration, new_size=new_size
        )
        guest = SimpleNamespace(
            get_power_state=lambda host: 1,
            get_xml_desc=lambda **kwargs: xml[0],
        )
        compute = object.__new__(manager.ComputeManager)
        compute.host = 'compute1'
        compute.volume_api = self.api.volume_api
        compute.driver = SimpleNamespace(
            capabilities={},
            _host=SimpleNamespace(get_guest=lambda instance: guest),
            get_volume_connector=lambda instance: dict(host='compute1'),
        )
        if real:
            from nova.tests import fixtures as nova_fixtures
            from nova.virt.libvirt import config as vconfig
            from nova.virt.libvirt import driver as libvirt_driver
            from nova.virt.libvirt import guest as libvirt_guest

            self.useFixture(nova_fixtures.LibvirtFixture())
            configured = [xml[0]]
            copying = [False]

            def copy_disk(target, destination, flags):
                self.assertEqual('vdb', target)
                self.swap_events.append('copy')
                copying[0] = True
                if failure == 'copy':
                    raise TimeoutError('copy reply lost')

            def abort(target, flags):
                if (
                    flags &
                    libvirt_driver.libvirt.VIR_DOMAIN_BLOCK_JOB_ABORT_PIVOT
                ):
                    self.swap_events.append('pivot')
                    xml[0] = xml[0].replace(old_path, new_path)
                    if nic_change:
                        xml[0] = xml[0].replace(
                            '52:54:00:00:00:01', '52:54:00:00:00:02')
                    copying[0] = False
                    if failure == 'pivot':
                        raise TimeoutError('pivot reply lost')
                else:
                    self.swap_events.append('abort-unowned')

            def read_xml(flags=0):
                if flags & libvirt_driver.libvirt.VIR_DOMAIN_XML_INACTIVE:
                    return configured[0]
                if copying[0]:
                    mirror = (
                        '<mirror type="block" job="copy" ready="yes">'
                        '<source dev="%s"/></mirror>' % new_path
                    )
                    return xml[0].replace(
                        '<target dev="vdb"', mirror + '<target dev="vdb"'
                    )
                return xml[0]

            def redefine(value):
                self.swap_events.append('redefine')
                configured[0] = value
                if failure == 'redefine':
                    raise TimeoutError('redefine reply lost')

            native_guest = libvirt_guest.Guest(
                SimpleNamespace(
                    info=lambda: (1, 512, 512, 1, 0),
                    ID=lambda: 1,
                    XMLDesc=read_xml,
                    isPersistent=lambda: True,
                    undefineFlags=lambda flags: self.swap_events.append(
                        'undefine'
                    ),
                    blockCopy=copy_disk,
                    blockJobAbort=abort,
                    blockResize=lambda target, size, flags: (
                        self.assertEqual(8 * 1024**3, size),
                        self.swap_events.append('resize'),
                    ),
                    blockJobInfo=lambda target, flags=0: (
                        dict(
                            type=libvirt_guest.VIR_DOMAIN_BLOCK_JOB_TYPE_COPY,
                            bandwidth=0,
                            cur=100,
                            end=100,
                        )
                        if (
                            failure == 'existing-job' or
                            copying[0] and
                            failure != 'missing-job'
                        )
                        else {}
                    ),
                )
            )
            driver = object.__new__(libvirt_driver.LibvirtDriver)
            driver._host = SimpleNamespace(
                get_guest=lambda instance: native_guest,
                write_instance_config=redefine,
                find_secret=lambda *args: None,
                supports_amd_sev=False,
            )
            driver._volume_api = self.api.volume_api
            driver.get_volume_connector = lambda instance: dict(
                host='compute1'
            )
            driver.disk_cachemodes = {}
            if not encrypted:
                driver._get_volume_encryption = lambda *args: {}

            def connect(context, ci, instance):
                self.swap_events.append('connect')
                ci['data']['device_path'] = '/dev/new'

            if not encrypted:
                driver._connect_volume = connect
                driver._disconnect_volume = (
                    lambda *args: self.swap_events.append('disconnect'))

            def config(instance, ci, disk_info):
                conf = vconfig.LibvirtConfigGuestDisk()
                conf.source_type = 'block'
                conf.source_path = ci['data']['device_path']
                conf.target_dev = 'vdb'
                conf.target_bus = 'virtio'
                return conf

            if not encrypted:
                driver._get_volume_config = config
            compute.driver = driver

        def driver_factory(driver, scope):
            def native(context, old, new, instance, mountpoint, resize_to):
                self.swap_events.append('native')
                new['data']['device_path'] = '/dev/new'
                xml[0] = xml[0].replace(old_path, new_path)
                if failure == 'native':
                    raise TimeoutError('native pivot reply lost')
                scope.record_switch({'live': xml[0], 'config': xml[0]}, new)

            return SimpleNamespace(
                capabilities={},
                swap_volume=native,
                get_volume_connector=driver.get_volume_connector,
            )

        with contextlib.ExitStack() as stack:
            if encrypted:
                self._encrypted_swap_io(stack, fc_path, new_path, old_path)
            if not real:
                stack.enter_context(
                    mock.patch.object(
                        storage_adapters,
                        'driver_for_swap',
                        side_effect=driver_factory,
                    )
                )
            stack.enter_context(
                mock.patch.object(compute_utils, 'notify_about_volume_swap')
            )
            if public_wire:
                self.public_wire.compute = compute
                result = self.public_wire.deliver(self.public_wire.queue[0])
                duplicate = self.public_wire.deliver(self.public_wire.queue[0])
            else:
                result = storage_update.receive(
                    compute, self.context, self.instance, *self.swap_queue[0])
                duplicate = storage_update.receive(
                    compute, self.context, self.instance, *self.swap_queue[0])
        self.assertEqual(result, duplicate)
        self.assertEqual('succeeded', result['status'])
        save_id = uuids.volume if migration else uuids.volume2
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, save_id, uuids.instance
        )
        self.assertEqual(
            None if legacy else uuids.attachment2, bdm.attachment_id
        )
        self.assertEqual(new_size, bdm.volume_size)
        self.assertTrue(bdm.delete_on_termination)
        ci = jsonutils.loads(bdm.connection_info)
        self.assertEqual(save_id, ci['serial'])
        self.assertEqual(save_id, ci['volume_id'])
        self.assertEqual(save_id, ci['data']['volume_id'])
        self.assertEqual(new_path, ci['data']['device_path'])
        native_events = (
            ['connect', 'undefine', 'copy', 'pivot'] +
            (['resize'] if new_size > 4 else []) +
            ['redefine', 'disconnect']
            if real
            else ['native']
        )
        expected = (
            ['begin', 'reserve', 'initialize']
            if legacy
            else ['begin', 'create', 'update']
        )
        expected += native_events
        expected += ['terminate-old'] if legacy else ['complete', 'delete-old']
        if legacy or migration:
            expected += ['migrate']
        self.assertEqual(expected, self.swap_events)
        if managed:
            topology = objects.InstanceLunTopology.get_by_instance_uuid(
                self.context, uuids.instance
            )
            self.assertEqual(8, topology.revision)
            self.assertEqual(
                list(snapshot['devices'].values()), topology.preserved_devices
            )
            from nova.tests.unit.compute.test_lun_startup import (
                assert_completed_descriptor_startup)
            assert_completed_descriptor_startup(
                self, self.context, self.instance, xml[0])
