# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Real object-action serialization with DB access forbidden on compute."""

import contextlib
import copy
from types import SimpleNamespace
from unittest import mock

from oslo_db import exception as db_exception
import oslo_messaging as messaging
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_versionedobjects import base as ovo_base
from oslo_versionedobjects import exception as ovo_exception
import webob

from nova.compute import api as compute_api
from nova.compute import lun_hotplug
from nova.compute import rpcapi as compute_rpcapi
from nova.conductor import manager as conductor_manager
from nova.conductor import rpcapi as conductor_rpcapi
from nova import context as nova_context
from nova.db.main import api as db
from nova.db.main import lun_hotplug as repository
from nova.db.main import models
from nova import exception
from nova import objects
from nova.objects import base
from nova import test
from nova.tests.unit.api.openstack import fakes
from nova.tests.unit.compute import test_lun_hotplug as local
from nova.virt.libvirt import driver as libvirt_driver


class ConductorWire:
    """Replace only transport; use actual client/handler/OVO/DB code.

    Each delivery reconstructs context and OVOs, including repeated delivery.
    The server alone may access DB; its scope always ends before a reply or
    timeout reaches compute. Hooks model faults at the committed RPC boundary.
    """

    def __init__(self, testcase):
        self.testcase = testcase
        self.serializer = base.NovaObjectSerializer()
        self.server = object.__new__(conductor_manager.ConductorManager)
        self.active = False
        self.contexts = []
        self.calls = []
        self.before = None
        self.after = None
        self.server_registry = None
        self.server_cell = None

    def prepare(self, **kwargs):
        return self

    def encode(self, context, value):
        return jsonutils.dumps(
            self.serializer.serialize_entity(context, value))

    def deliver(self, context_data, method, request):
        context = nova_context.RequestContext.from_dict(
            jsonutils.loads(context_data))
        if self.server_cell is not None:
            # Model the fixed receiving conductor's DB, not routing by an
            # arbitrary caller context or by copied cross-cell integer IDs.
            nova_context.set_target_cell(context, self.server_cell)
        self.contexts.append(context)
        self.active = True
        registry_scope = (mock.patch.object(
            ovo_base.VersionedObjectRegistry, 'obj_classes',
            return_value=self.server_registry) if self.server_registry else
            contextlib.nullcontext())
        try:
            with mock.patch.object(db, 'DISABLE_DB_ACCESS', False), \
                    mock.patch.object(base.NovaObject, 'indirection_api',
                                      None), registry_scope:
                arguments = self.serializer.deserialize_entity(
                    context, jsonutils.loads(request))
                try:
                    result = getattr(self.server, method)(context, **arguments)
                except messaging.ExpectedException as error:
                    # oslo.messaging transports the wrapped exception too.
                    raise error.exc_info[1]
                self.testcase.assertRaises(
                    db_exception.NoEngineContextEstablished,
                    lambda: context.session)
                return self.encode(context, result)
        finally:
            self.active = False

    def call(self, context, method, **kwargs):
        self.testcase.assertTrue(db.DISABLE_DB_ACCESS)
        request = self.encode(context, kwargs)
        if self.before:
            request = self.before(method, request)
        context_data = jsonutils.dumps(context.to_dict())
        response = self.deliver(context_data, method, request)
        self.calls.append((method, kwargs.get('objmethod')))
        if self.after:
            self.after(context_data, method, request, response)
        self.testcase.assertTrue(db.DISABLE_DB_ACCESS)
        return self.serializer.deserialize_entity(context,
                                                   jsonutils.loads(response))


class LunConductorBoundaryTest(local.LunExecutorFixture, test.TestCase):
    def setUp(self):
        super().setUp()
        self.wire = ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            self.indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      self.indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        testcase = self

        class CheckedEvents(list):
            def append(self, event):
                testcase.assert_compute_boundary()
                super().append(event)

        self.events = CheckedEvents()
        self.domain.events = self.volume_api.events = self.events
        # Check read-only native entry too, before any actual domain effects.
        original = self.domain.info

        def checked_info():
            self.assert_compute_boundary()
            return original()
        self.domain.info = checked_info

    def assert_compute_boundary(self):
        self.assertTrue(db.DISABLE_DB_ACCESS)
        self.assertIs(base.NovaObject.indirection_api, self.indirection)
        self.assertFalse(self.wire.active)
        for context in [self.context] + self.wire.contexts[-1:]:
            self.assertRaises(db_exception.NoEngineContextEstablished,
                              lambda: context.session)

    def use_real_naming_helper(self):
        self.instance.flavor = objects.Flavor(
            id=1, name='tiny', flavorid='1', vcpus=1, memory_mb=512,
            root_gb=1, ephemeral_gb=0, swap=0, extra_specs={})
        self.instance.old_flavor = None
        self.instance.new_flavor = None
        self.instance.save()
        driver = object.__new__(libvirt_driver.LibvirtDriver)
        self.driver.get_device_name_for_instance.side_effect = (
            driver.get_device_name_for_instance)

    def admit(self, kind='attach'):
        operation, replay = objects.VolumeHotplugOperation.admit(
            self.context, local.UUID, 'project', local.VOLUME, kind,
            local.REQUEST if kind == 'attach' else {'version': 1},
            uuids.key if kind == 'attach' else uuids.detach_key,
            'compute1', 'volume_hotplug')
        self.assertFalse(replay)
        self.assertIsInstance(operation, objects.VolumeHotplugOperation)
        return operation

    def execute(self, operation):
        return self.manager.execute_lun_hotplug(
            self.context, operation.id, self.instance)

    def current(self, operation):
        return objects.VolumeHotplugOperation.get_by_id(self.context,
                                                       operation.id)

    def topology(self):
        return objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, local.UUID)

    def resource_snapshot(self):
        return copy.deepcopy(dict(
            events=list(self.events), xml=self.domain.xml,
            attachments=self.volume_api.records, volume=self.volume_api.volume,
            connected=self.connected, topology=dict(self.topology()),
            bdms=[dict(b) for b in objects.BlockDeviceMappingList.
                  get_by_instance_uuid(self.context, local.UUID)]))

    def assert_guard(self, operation, active=True):
        self.assertEqual(operation.id if active else None,
                         self.topology().active_operation_id)
        self.assertEqual('volume_hotplug' if active else None,
                         objects.Instance.get_by_uuid(
                             self.context, local.UUID).task_state)

    def operation_for(self, kind):
        if kind == 'detach':
            self.assertEqual('succeeded', self.execute(self.admit())['status'])
            self.events.clear()
        return self.admit(kind)

    def test_compute_direct_repository_access_is_forbidden(self):
        self.assertRaises(exception.DBNotAllowed, repository.get_topology,
                          self.context, local.UUID)
        self.assertEqual([], self.wire.calls)

    def test_scoped_replay_and_latest_reads_cross_conductor(self):
        attached = self.admit()
        self.assertEqual('succeeded', self.execute(attached)['status'])
        detached = self.admit('detach')
        self.assertEqual('succeeded', self.execute(detached)['status'])
        operation_type = objects.VolumeHotplugOperation
        replay = operation_type.get_replay(
            self.context, local.UUID, 'project', local.VOLUME, 'detach',
            {'version': 1}, uuids.detach_key)
        self.assertEqual(detached.id, replay.id)
        self.assertEqual('succeeded', replay.status)
        self.assertTrue(replay.native_intents)
        latest = operation_type.get_latest_by_instance(
            self.context, local.UUID, 'project', [local.VOLUME])
        self.assertEqual([detached.id], [op.id for op in latest])
        self.assertIsInstance(latest[0], operation_type)
        for instance_uuid, project in ((uuids.other, 'project'),
                                       (local.UUID, 'other')):
            self.assertIsNone(operation_type.get_replay(
                self.context, instance_uuid, project, local.VOLUME,
                'detach', {'version': 1}, uuids.detach_key))
            self.assertEqual([], operation_type.get_latest_by_instance(
                self.context, instance_uuid, project, [local.VOLUME]))
        self.assertEqual([], operation_type.get_latest_by_instance(
            self.context, local.UUID, 'project', [uuids.other_volume]))
        self.assertRaises(exception.LunHotplugConflict,
                          operation_type.get_replay,
                          self.context, local.UUID, 'project', local.VOLUME,
                          'attach', local.REQUEST, uuids.detach_key)
        self.assert_compute_boundary()

    def test_http_admission_executor_status_and_replay_roundtrip(self):
        self.context.project_id = 'project'
        self.context.roles = ['admin', 'member', 'reader']
        self.use_real_naming_helper()
        queued = []
        header = 'OpenStack-Volume-Hotplug-Operation-ID'
        path = '/v2.1/servers/%s/os-volume_attachments' % local.UUID

        def get_instance(context, instance_id, **kwargs):
            return objects.Instance.get_by_uuid(context, instance_id)

        def enqueue(context, operation_id, instance):
            queued.append((context, operation_id, instance))

        def request(method, url, key, body=None, version='2.108'):
            req = webob.Request.blank(url, method=method)
            req.headers['OpenStack-API-Version'] = 'compute ' + version
            req.headers['Idempotency-Key'] = key
            if body is not None:
                req.content_type = 'application/json'
                req.body = jsonutils.dump_as_bytes(body)
            return req.get_response(fakes.wsgi_app_v21(
                fake_auth_context=self.context))

        with mock.patch('nova.volume.cinder.API',
                        return_value=self.volume_api), \
                mock.patch.object(compute_api.API, 'get',
                                  side_effect=get_instance), \
                mock.patch.object(compute_rpcapi.ComputeAPI,
                                  'preflight_lun_hotplug',
                                  side_effect=self.manager.
                                  preflight_lun_hotplug), \
                mock.patch.object(compute_rpcapi.ComputeAPI,
                                  'execute_lun_hotplug', side_effect=enqueue):
            body = {'volumeAttachment': dict(volumeId=local.VOLUME,
                                             device_type='lun',
                                             delete_on_termination='false')}
            accepted = request('POST', path, uuids.key, body)
            self.assertEqual(200, accepted.status_int, accepted.text)
            operation_id = accepted.headers[header]
            self.assertEqual([], self.events)
            self.assertEqual(1, len(queued))
            self.assertEqual(local.REQUEST, objects.VolumeHotplugOperation.
                             get_by_id(self.context, operation_id).request)
            self.assertEqual('succeeded', self.manager.execute_lun_hotplug(
                *queued.pop())['status'])
            effects = list(self.events)
            self.assertEqual(8, len(effects))
            shown = request('GET', accepted.headers['Location'], uuids.key)
            self.assertEqual(200, shown.status_int, shown.text)
            self.assertEqual('succeeded',
                             shown.json['volumeHotplugOperation']['status'])
            self.assertNotIn('native_intents', shown.text)
            self.assertNotIn('/dev/mapper', shown.text)
            replay = request('POST', path, uuids.key, body)
            self.assertEqual(200, replay.status_int, replay.text)
            self.assertEqual(operation_id, replay.headers[header])
            self.assertEqual([], queued)
            self.assertEqual(effects, self.events)
            self.flags(enable_lun_hotplug=False, group='compute')
            detached = request('DELETE', path + '/' + local.VOLUME,
                               uuids.detach_key, version='2.1')
            self.assertEqual(202, detached.status_int, detached.text)
            self.assertEqual(1, len(queued))
            self.assertEqual('succeeded', self.manager.execute_lun_hotplug(
                *queued.pop())['status'])
            effects = list(self.events)
            self.assertFalse(objects.BlockDeviceMappingList.
                             get_by_instance_uuid(self.context, local.UUID))
            replay = request('DELETE', path + '/' + local.VOLUME,
                             uuids.detach_key, version='2.1')
            self.assertEqual(202, replay.status_int, replay.text)
            self.assertEqual(detached.headers[header], replay.headers[header])
            self.assertEqual([], queued)
            self.assertEqual(effects, self.events)
            shown = request('GET', detached.headers['Location'], uuids.key)
            self.assertEqual('succeeded',
                             shown.json['volumeHotplugOperation']['status'])
            self.assert_compute_boundary()

    def test_executor_rechecks_capacity_after_api_admission(self):
        queued = []
        api = object.__new__(compute_api.API)
        api.volume_api = self.volume_api
        api.compute_rpcapi = SimpleNamespace(
            preflight_lun_hotplug=self.manager.preflight_lun_hotplug,
            execute_lun_hotplug=lambda *args: queued.append(args))
        operation = api.attach_lun_volume(
            self.context, self.instance, local.VOLUME, local.REQUEST,
            uuids.key)
        self.assertEqual(1, len(queued))
        self.assertEqual([], self.events)
        self.driver.get_device_name_for_instance.side_effect = (
            exception.TooManyDiskDevices(maximum=1))
        self.assertEqual('failed', self.execute(operation)['status'])
        self.assertEqual([], self.events)
        self.assertFalse(objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, local.UUID))
        self.assertRaises(exception.LunHotplugNotFound,
            objects.InstanceLunTopology.get_by_instance_uuid,
            self.context, local.UUID)
        self.assert_compute_boundary()

    def test_real_libvirt_naming_helper_from_preflight_to_executor(self):
        self.use_real_naming_helper()
        self.assertTrue(self.manager.preflight_lun_hotplug(
            self.context, self.instance)['attach_capacity'])
        operation = self.admit()
        result = self.execute(operation)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(8, len(self.events))
        self.assert_compute_boundary()

    def test_preflight_uses_serialized_conductor_reads(self):
        result = self.manager.preflight_lun_hotplug(
            self.context, self.instance)
        self.assertEqual(1, result['version'])
        self.assertEqual([], self.events)
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, local.UUID).task_state)
        self.assert_compute_boundary()

    def test_attach_detach_crosses_real_conductor_boundary(self):
        operation = self.admit()
        self.assertEqual('succeeded', self.execute(operation)['status'])
        topology = self.topology()
        self.assertEqual(local.native_test.WWID,
                         topology.allocations[local.VOLUME]['wwid'])
        self.assertEqual(8, len(self.events))
        self.events.clear()
        detached = self.admit('detach')
        self.flags(enable_lun_hotplug=False,
                   lun_hotplug_allowed_volume_type_ids=[], group='compute')
        self.assertEqual('succeeded', self.execute(detached)['status'])
        self.assertEqual(['detach_disk_live', 'detach_disk_config',
                          'disconnect', 'attachment_delete'], self.events)
        self.assertEqual({}, self.topology().allocations)
        self.assertEqual(topology.controllers, self.topology().controllers)
        self.assertIsNone(self.topology().active_operation_id)
        self.assertFalse(self.connected)
        self.assertEqual({}, self.volume_api.records)
        self.assertEqual([], list(objects.BlockDeviceMappingList.
                                  get_by_instance_uuid(self.context,
                                                       local.UUID)))
        for xml in self.domain.xml.values():
            self.assertNotIn('ua-' + local.VOLUME, xml)
        before = copy.deepcopy(self.events)
        self.execute(detached)
        self.assertEqual(before, self.events)
        self.assert_compute_boundary()

    def test_protected_json_and_identity_round_trip(self):
        protected = {'secret': 'test-only-secret', 'types': [1, True, None,
                                                           {'nested': 2.5}]}
        self.volume_api.connection['private_metadata'] = protected
        operation = self.admit()
        self.assertEqual('succeeded', self.execute(operation)['status'])
        current = self.current(operation)
        saved = current.native_intents['bdm_connected']['payload']['arguments']
        ci = jsonutils.loads(saved['values']['connection_info'])
        self.assertEqual(protected, ci['data']['private_metadata'])
        self.assertEqual(local.native_test.WWID, saved['identity']['wwid'])
        self.assertEqual(saved['identity']['connection_ref'][
            'connection_sha256'], lun_hotplug.digest(ci))
        primitive = current.obj_to_primitive()
        restored = self.wire.serializer.deserialize_entity(
            self.context, jsonutils.loads(jsonutils.dumps(primitive)))
        self.assertEqual(dict(current), dict(restored))
        self.assertIsNot(current, restored)
        self.assertIsNot(current.native_intents, restored.native_intents)
        self.assertNotIn('private_metadata', self.execute(operation))

    def test_changed_local_object_intent_is_never_writer_authority(self):
        mutated = []

        def mutate(method, request):
            data = jsonutils.loads(request)
            if method == 'object_action':
                # Facade sends an ID-only object for every journal mutation.
                self.assertEqual({'id'}, set(
                    data['objinst']['nova_object.data']))
                if data['objmethod'] in ('write_bdm', 'write_detach'):
                    mutated.append(data['objmethod'])
                    data['objinst']['nova_object.data'].update(
                        request={'version': 99},
                        native_intents={'forged': {'payload': {
                            'connection_info': 'untrusted',
                            'wwid': 'wrong', 'xml': '<wrong/>'}}})
            return jsonutils.dumps(data)

        self.wire.before = mutate
        attached = self.admit()
        self.assertEqual('succeeded', self.execute(attached)['status'])
        self.assertEqual('succeeded', self.execute(self.admit('detach'))[
            'status'])
        self.assertEqual(4, mutated.count('write_bdm'))
        self.assertEqual(2, mutated.count('write_detach'))
        self.assertEqual(local.REQUEST, self.current(attached).request)
        self.assertNotIn('forged', self.current(attached).native_intents)
        self.assertEqual({}, self.topology().allocations)

    def test_stale_revision_remote_action_cannot_claim_twice(self):
        operation = self.admit()
        stale = operation.obj_clone()
        operation.claim(operation.revision, 'compute1', 'first-executor')
        self.assertRaises(exception.LunHotplugConflict, stale.claim,
                          stale.revision, 'compute1', 'second-executor')
        self.assertEqual('first-executor', self.current(operation).executor_id)
        self.assertEqual([], self.events)
        self.assert_guard(operation)

    def test_old_object_contract_is_refused_without_backport(self):
        operation = self.admit()
        self.assertRaises(exception.ObjectActionError,
                          operation.obj_to_primitive, target_version='1.0')
        primitive = operation.obj_to_primitive()
        primitive['nova_object.version'] = '1.0'
        old = base.NovaObject.obj_from_primitive(primitive, self.context)
        for method in (old.write_bdm, old.write_detach):
            self.assertRaises(exception.ObjectActionError, method,
                              old.revision, 'bdm_create', {})
        self.assertEqual(dict(operation), dict(self.current(operation)))
        self.assertEqual([], self.events)

    def test_old_conductor_rejects_new_class_contract_before_claim(self):
        operation = self.admit()

        class OldOperation(objects.VolumeHotplugOperation):
            VERSION = '1.0'

        registry = dict(base.NovaObjectRegistry.obj_classes())
        registry['VolumeHotplugOperation'] = [OldOperation]
        self.wire.server_registry = registry
        self.assertRaises(ovo_exception.IncompatibleObjectVersion,
                          self.execute, operation)
        self.wire.server_registry = None
        self.assertIsNone(self.current(operation).executor_id)
        self.assertEqual([], self.events)
        self.assert_guard(operation)


def lost_response_test(kind, action, phase):
    def test_loss(self):
        operation = self.operation_for(kind)
        captured = []

        def lose(context_data, method, request, response):
            data = jsonutils.loads(request)
            if (method != 'object_action' or data['objmethod'] != action or
                    (phase is not None and data['args'][1] != phase)):
                return
            self.wire.after = None
            captured.append(self.resource_snapshot())
            # A redelivery of the identical serialized object action cannot
            # regain ownership/dispatch or repeat a committed local effect.
            self.assertRaises(exception.LunHotplugConflict, self.wire.deliver,
                              context_data, method, request)
            self.assertEqual(captured[0], self.resource_snapshot())
            raise messaging.MessagingTimeout('lost conductor response')

        self.wire.after = lose
        if action == 'claim':
            self.assertRaises(messaging.MessagingTimeout,
                              self.execute, operation)
        else:
            self.execute(operation)
        self.assertEqual(1, len(captured))
        flow = (lun_hotplug.ATTACH_FLOW if kind == 'attach' else
                lun_hotplug.DETACH_FLOW)
        completed = (flow if action == 'finish' else () if action == 'claim'
                     else flow[:flow.index(phase) + int(action != 'dispatch')])
        native_effects = dict(attachment_create='attachment_create',
                              controller_live='controller_live',
                              controller_config='controller_config',
                              attachment_update='attachment_update',
                              connect='connect', disk_live='disk_live',
                              disk_config='disk_config',
                              attachment_complete='attachment_complete')
        if kind == 'detach':
            native_effects = dict(disk_live='detach_disk_live',
                                  disk_config='detach_disk_config',
                                  disconnect='disconnect',
                                  attachment_delete='attachment_delete')
        self.assertEqual([native_effects[p] for p in completed
                          if p in native_effects], self.events)
        if kind == 'attach':
            self.assertEqual('bdm_create' in completed,
                             bool(captured[0]['bdms']))
            self.assertEqual('attachment_create' in completed,
                             bool(self.volume_api.records))
            self.assertEqual('connect' in completed, self.connected)
        else:
            self.assertEqual('bdm_destroy' not in completed,
                             bool(captured[0]['bdms']))
            self.assertEqual('attachment_delete' not in completed,
                             bool(self.volume_api.records))
            self.assertEqual('disconnect' not in completed, self.connected)
        for scope, flag in (('live', 0), ('config', 2)):
            present = ('disk_' + scope) in completed
            self.assertEqual(present if kind == 'attach' else not present,
                             'ua-' + local.VOLUME in self.domain.xml[flag])
        # Fail handling may change journal status only; resources never advance
        # after uncertainty. Finish is the sole expected terminal case.
        self.assertEqual(captured[0], self.resource_snapshot())
        current = self.current(operation)
        if action == 'finish':
            self.assertEqual('succeeded', current.status)
            self.assert_guard(operation, active=False)
        else:
            self.assert_guard(operation)
            self.assertEqual('running' if action == 'claim' else
                             'needs_reconciliation', current.status)
            if phase:
                self.assertEqual('CONFIRMED' if action == 'confirm' else
                                 'UNKNOWN', current.phases[phase])
        # Simulated process restart must not resume even the same host's claim.
        with mock.patch.object(lun_hotplug, 'executor_identity',
                               return_value='new-process'):
            self.execute(operation)
        self.assertEqual(captured[0], self.resource_snapshot())
        self.assertEqual(dict(current), dict(self.current(operation)))
        self.assert_compute_boundary()
    return test_loss


def duplicate_local_write_test(kind, phase):
    def test_duplicate(self):
        operation = self.operation_for(kind)
        duplicates = []
        action = 'write_bdm' if kind == 'attach' else 'write_detach'

        def repeat(context_data, method, request, response):
            data = jsonutils.loads(request)
            if (method != 'object_action' or data['objmethod'] != action or
                    data['args'][1] != phase):
                return
            self.wire.after = None
            before = self.resource_snapshot()
            current = self.current(operation)
            self.assertEqual(data['args'][0] + 1, current.revision)
            self.assertEqual('DISPATCHED', current.phases[phase])
            self.assertRaises(exception.LunHotplugConflict, self.wire.deliver,
                              context_data, method, request)
            self.assertEqual(before, self.resource_snapshot())
            self.assertEqual(dict(current), dict(self.current(operation)))
            duplicates.append(phase)

        self.wire.after = repeat
        self.assertEqual('succeeded', self.execute(operation)['status'])
        self.assertEqual([phase], duplicates)
        self.assertEqual(8 if kind == 'attach' else 4, len(self.events))
        self.assert_guard(operation, active=False)
    return test_duplicate


def local_write_rollback_test(kind, phase):
    def test_rollback(self):
        operation = self.operation_for(kind)
        action = 'write_bdm' if kind == 'attach' else 'write_detach'
        before = []
        revisions = []
        cas = repository._cas

        def snapshot(method, request):
            data = jsonutils.loads(request)
            if (method == 'object_action' and data['objmethod'] == action and
                    data['args'][1] == phase):
                self.wire.before = None
                before.append(self.resource_snapshot())
            return request

        def abort(context, row, changes):
            if (isinstance(row, models.VolumeHotplugOperation) and
                    row.phase == phase and changes == {}):
                self.assertTrue(self.wire.active)
                self.assertFalse(db.DISABLE_DB_ACCESS)
                revisions.append(row.revision)
                result = cas(context, row, changes)
                self.assertEqual(revisions[0] + 1, result['revision'])
                raise RuntimeError('fail after staged effect and receipt')
            return cas(context, row, changes)

        self.wire.before = snapshot
        with mock.patch.object(repository, '_cas', abort):
            self.execute(operation)
        self.assertEqual(1, len(before))
        self.assertEqual(1, len(revisions))
        self.assertEqual(before[0], self.resource_snapshot())
        current = self.current(operation)
        # Only failure's UNKNOWN and status updates committed. The local
        # write's staged revision, BDM, CI/WWID or topology change rolled back.
        self.assertEqual(revisions[0] + 2, current.revision)
        self.assertEqual('UNKNOWN', current.phases[phase])
        self.assert_guard(operation)
        self.execute(operation)
        self.assertEqual(before[0], self.resource_snapshot())
    return test_rollback


for _kind, _flow, _local in (
        ('attach', lun_hotplug.ATTACH_FLOW,
         ('bdm_create', 'bdm_link', 'bdm_prepare', 'bdm_connected')),
        ('detach', lun_hotplug.DETACH_FLOW,
         ('bdm_destroy', 'allocation_release'))):
    for _action in ('claim', 'finish'):
        setattr(LunConductorBoundaryTest, 'test_lost_%s_%s' % (_kind, _action),
                lost_response_test(_kind, _action, None))
    for _phase in _flow:
        for _action in ('dispatch', 'confirm'):
            setattr(LunConductorBoundaryTest,
                    'test_lost_%s_%s_%s' % (_kind, _action, _phase),
                    lost_response_test(_kind, _action, _phase))
    for _phase in _local:
        setattr(LunConductorBoundaryTest,
                'test_rollback_%s_%s' % (_kind, _phase),
                local_write_rollback_test(_kind, _phase))
        setattr(LunConductorBoundaryTest,
                'test_duplicate_%s_%s' % (_kind, _phase),
                duplicate_local_write_test(_kind, _phase))
        setattr(LunConductorBoundaryTest,
                'test_lost_%s_write_%s' % (_kind, _phase),
                lost_response_test(_kind, 'write_bdm' if _kind == 'attach'
                                   else 'write_detach', _phase))
