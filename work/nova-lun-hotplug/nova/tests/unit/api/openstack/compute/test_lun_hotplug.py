# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Public HTTP contract backed by real cell journal/OVO transactions."""

import copy
from unittest import mock

import fixtures as test_fixtures
from oslo_db import exception as db_exc
from oslo_serialization import jsonutils
import oslo_messaging
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils
import webob

from nova.compute import api as compute
from nova.compute import rpcapi
from nova import context
from nova.db.main import api as db
from nova.db.main import lun_hotplug as repository
from nova import exception
from nova import objects
from nova.policies import volume_hotplug as history_policies
from nova import test
from nova.tests import fixtures
from nova.tests.unit.api.openstack import fakes
from nova.volume import cinder


HEADER = 'OpenStack-Volume-Hotplug-Operation-ID'
REQUEST = dict(version=1, device_type='lun', disk_bus='scsi',
               delete_on_termination=False, device=None, tag=None)


class LunHotplugHTTPTest(test.TestCase):
    def setUp(self):
        super().setUp()
        self.flags(device_mutation_enabled=True, group='compute')
        self.policy = self.useFixture(fixtures.RealPolicyFixture())
        self.context = context.RequestContext(
            'user', 'project', roles=['member', 'reader'])
        self.admin = context.RequestContext(
            'admin', 'admin-project', roles=['admin', 'member', 'reader'])
        db.service_create(self.admin, dict(host='compute1',
            binary='nova-compute', topic='compute'))
        db.instance_create(self.admin, dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None,
            root_device_name='/dev/sda'))
        self.instance = objects.Instance.get_by_uuid(
            self.admin, uuids.instance)
        self.real_get = compute.API.get
        self.get_instance = self.useFixture(test_fixtures.MockPatchObject(
            compute.API, 'get', return_value=self.instance)).mock
        self.preflight = self.useFixture(test_fixtures.MockPatchObject(
            rpcapi.ComputeAPI, 'preflight_lun_hotplug', return_value=dict(
                version=1, machine={}, new_attach_enabled=True,
                initial_source_version=1,
                allowed_volume_type_ids=[uuids.volume_type],
                max_disk_devices=4, attach_capacity=True))).mock
        self.execute = self.useFixture(test_fixtures.MockPatchObject(
            rpcapi.ComputeAPI, 'execute_lun_hotplug')).mock
        self.volume = dict(id=uuids.volume, project_id='project',
                           status='available', attachments=[],
                           volume_type_id=uuids.volume_type,
                           encrypted=False, multiattach=False)
        self.volume_get = self.useFixture(test_fixtures.MockPatchObject(
            cinder.API, 'get_lun_volume', return_value=self.volume)).mock
        self.reservations = self.useFixture(test_fixtures.MockPatchObject(
            cinder.API, 'attachment_get_all', return_value=[])).mock
        self.legacy_attach = self.useFixture(test_fixtures.MockPatchObject(
            compute.API, 'attach_volume', return_value='/dev/vdb')).mock
        self.legacy_detach = self.useFixture(test_fixtures.MockPatchObject(
            compute.API, 'detach_volume')).mock
        self.path = '/v2.1/servers/%s/os-volume_attachments' % uuids.instance

    def http(self, method='POST', body=None, path=None, version='2.108',
             key=uuids.key, ctxt=None):
        req = webob.Request.blank(path or self.path)
        req.method = method
        req.headers['OpenStack-API-Version'] = 'compute ' + version
        if key is not None:
            req.headers['Idempotency-Key'] = key
        if body is not None:
            req.content_type = 'application/json'
            req.body = jsonutils.dump_as_bytes(body)
        return req.get_response(fakes.wsgi_app_v21(
            fake_auth_context=ctxt or self.context))

    def attach(self, **changes):
        body = dict(volumeId=uuids.volume, device_type='lun')
        body.update(changes)
        return self.http(body={'volumeAttachment': body})

    def journal(self, kind='attach', key=uuids.key):
        operation, unused = objects.VolumeHotplugOperation.admit(
            self.admin, uuids.instance, 'project', uuids.volume, kind,
            REQUEST if kind == 'attach' else {'version': 1}, key,
            'compute1', 'volume_hotplug')
        return operation

    def terminal(self, operation):
        operation.finish(operation.revision, 'failed',
                         reason_code=operation.kind + '_rejected')
        return operation

    def bdm(self, device_type='lun', volume_id=uuids.volume,
            bdm_uuid=uuids.bdm, device='/dev/sdb'):
        bdm = objects.BlockDeviceMapping(
            self.admin, uuid=bdm_uuid, instance_uuid=uuids.instance,
            volume_id=volume_id, source_type='volume',
            destination_type='volume', device_type=device_type,
            disk_bus='scsi', device_name=device, boot_index=-1,
            delete_on_termination=False, tag=None,
            attachment_id=uuids.attachment)
        bdm.create()
        return bdm

    def managed(self):
        self.bdm()
        operation = self.journal(key=uuids.attach_key)
        operation.claim(operation.revision, 'compute1', 'executor')
        owner = dict(host='compute1', executor_id='executor', generation=1)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.admin, uuids.instance)
        topology.controllers = [dict(id=uuids.controller, index=1,
                                     alias='ua-scsi', model='virtio-scsi',
                                     pci_address=None, managed=True)]
        topology.allocations = {uuids.volume: dict(
            volume_id=uuids.volume, bdm_uuid=uuids.bdm, alias='ua-lun',
            controller=1, bus=0, target=0, unit=0)}
        operation.update(operation.revision,
                         {'observations': {'invariant_verified': True}},
                         topology=dict(topology), owner=owner)
        operation.finish(operation.revision, 'succeeded', owner=owner)
        return operation

    def test_attach_headers_canonical_request_and_no_legacy_effect(self):
        response = self.attach(delete_on_termination='false')
        self.assertEqual(200, response.status_int, response.text)
        op = objects.VolumeHotplugOperation.get_by_id(
            self.admin, response.headers[HEADER])
        self.assertEqual(REQUEST, op.request)
        self.assertEqual('pending', op.status)
        self.assertEqual(uuids.key, op.idempotency_key)
        self.assertTrue(response.headers['Location'].endswith(
            '/servers/%s/os-volume_hotplug_operations/%s' % (
                uuids.instance, op.id)))
        self.assertIsNone(response.json['volumeAttachment']['device'])
        self.execute.assert_called_once()
        self.legacy_attach.assert_not_called()
        self.assertEqual(0, len(objects.BlockDeviceMappingList.
                               get_by_instance_uuid(self.admin,
                                                    uuids.instance)))

    def test_invalid_shapes_and_old_version_never_admit(self):
        for changes in ({'disk_bus': 'virtio'},
                        {'delete_on_termination': 'true'},
                        {'device': '/dev/vdb'}, {'tag': 'tag'},
                        {'disk_bus': None}):
            with self.subTest(changes=changes):
                self.assertEqual(400, self.attach(**changes).status_int)
        response = self.http(version='2.107', body={'volumeAttachment': {
            'volumeId': uuids.volume, 'device_type': 'lun'}})
        self.assertEqual(400, response.status_int, response.text)
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.admin, uuids.instance)
        self.execute.assert_not_called()

    def test_ordinary_devices_preserve_behavior_and_reject_new_bus(self):
        for device_type in ('disk', 'cdrom'):
            body = {'volumeAttachment': {'volumeId': uuids.volume,
                                        'device_type': device_type}}
            response = self.http(body=body)
            self.assertEqual(200, response.status_int, response.text)
            self.assertNotIn(HEADER, response.headers)
            body['volumeAttachment']['disk_bus'] = 'scsi'
            self.assertEqual(400, self.http(body=body).status_int)
        self.assertEqual(2, self.legacy_attach.call_count)
        self.execute.assert_not_called()

    def test_uuid_normalization_absent_key_and_invalid_key(self):
        body = {'volumeAttachment': {'volumeId': uuids.volume,
                                     'device_type': 'lun'}}
        self.assertEqual(400, self.http(body=body, key='invalid').status_int)
        response = self.http(body=body, key=uuids.key.upper())
        self.assertEqual(200, response.status_int, response.text)
        operation = objects.VolumeHotplugOperation.get_by_id(
            self.admin, response.headers[HEADER])
        self.assertEqual(uuids.key, operation.idempotency_key)
        self.terminal(operation)
        response = self.http(body=body, key=None)
        self.assertEqual(200, response.status_int, response.text)
        generated = objects.VolumeHotplugOperation.get_by_id(
            self.admin, response.headers[HEADER])
        self.assertNotEqual(uuids.key, generated.idempotency_key)
        self.assertEqual(generated.idempotency_key,
                         response.headers['Idempotency-Key'])

    def test_terminal_replay_before_mutable_checks_and_changed_conflict(self):
        operation = self.terminal(self.journal())
        self.volume_get.side_effect = AssertionError('mutable volume read')
        self.preflight.side_effect = AssertionError('mutable compute read')
        db.instance_update(self.admin, uuids.instance,
                           {'task_state': 'unrelated', 'vm_state': 'stopped'})
        response = self.attach(disk_bus='scsi', delete_on_termination=False)
        self.assertEqual(200, response.status_int, response.text)
        self.assertEqual(operation.id, response.headers[HEADER])
        self.assertEqual(409, self.attach(device='/dev/sdc').status_int)
        self.execute.assert_not_called()

    def test_existing_lun_key_cannot_be_reused_for_legacy_disk_attach(self):
        self.journal()
        for version in ('2.1', '2.107', '2.108'):
            response = self.http(version=version, body={'volumeAttachment': {
                'volumeId': uuids.volume}})
            self.assertEqual(409, response.status_int, response.text)
        self.legacy_attach.assert_not_called()

    def test_direct_compute_swap_cannot_replace_managed_lun(self):
        self.managed()
        self.instance.launched_at = timeutils.utcnow()
        api = compute.API()
        old = dict(id=uuids.volume, size=1,
                   attachments={uuids.instance: {'attachment_id':
                                                uuids.attachment}})
        new = dict(id=uuids.replacement, size=1, attach_status='detached')
        with mock.patch.object(api.volume_api, 'begin_detaching') as begin:
            self.assertRaises(exception.LunHotplugConflict, api.swap_volume,
                              self.context, self.instance, old, new)
            begin.assert_not_called()

    def test_capacity_and_volume_admission_reject_before_journal(self):
        for field, value in (('project_id', 'other'), ('status', 'in-use'),
                             ('attachments', [{'id': uuids.attachment}]),
                             ('encrypted', True), ('multiattach', True),
                             ('volume_type_id', uuids.other_type)):
            original = copy.deepcopy(self.volume)
            self.volume[field] = value
            self.assertIn(self.attach().status_int, (400, 403, 409))
            self.volume.clear()
            self.volume.update(original)
        self.reservations.return_value = [{'status': 'reserved'}]
        self.assertEqual(400, self.attach().status_int)
        self.reservations.return_value = []
        self.preflight.return_value['max_disk_devices'] = 1
        self.preflight.return_value['attach_capacity'] = False
        self.assertEqual(403, self.attach().status_int)
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.admin, uuids.instance)
        self.execute.assert_not_called()

    def test_local_rollout_gate_refuses_first_lun_even_if_compute_advertises(
        self,
    ):
        self.flags(device_mutation_enabled=False, group='compute')
        self.assertEqual(400, self.attach().status_int)
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.admin, uuids.instance)
        self.execute.assert_not_called()

    def test_missing_or_wrong_initial_source_capability_never_admits(self):
        for value in (None, True, 0, 2, '1'):
            with self.subTest(value=value):
                self.preflight.return_value['initial_source_version'] = value
                self.assertEqual(400, self.attach().status_int)
                self.assertRaises(exception.LunHotplugNotFound,
                    repository.get_topology, self.admin, uuids.instance)
        self.execute.assert_not_called()

    def test_old_compute_and_disabled_attach_never_create_journal(self):
        self.preflight.side_effect = exception.LunHotplugUnsupported()
        self.assertEqual(400, self.attach().status_int)
        self.preflight.side_effect = None
        self.preflight.return_value['new_attach_enabled'] = False
        self.assertEqual(400, self.attach().status_int)
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.admin, uuids.instance)
        self.execute.assert_not_called()

    def test_lost_execute_reply_retains_pollable_operation_and_no_replay(self):
        self.execute.side_effect = oslo_messaging.MessagingTimeout()
        response = self.attach()
        self.assertEqual(200, response.status_int, response.text)
        operation = objects.VolumeHotplugOperation.get_by_id(
            self.admin, response.headers[HEADER])
        self.assertEqual('pending', operation.status)
        self.assertEqual(operation.id, self.attach().headers[HEADER])
        self.assertEqual(1, self.execute.call_count)
        self.assertEqual(operation.id, objects.InstanceLunTopology.
                         get_by_instance_uuid(self.admin, uuids.instance).
                         active_operation_id)

    def test_old_detach_ignores_new_attach_flag_and_capacity(self):
        self.managed()
        self.volume['status'] = 'in-use'
        self.preflight.return_value.update(new_attach_enabled=False,
                                           max_disk_devices=0,
                                           attach_capacity=False)
        response = self.http('DELETE', path=self.path + '/' + uuids.volume,
                             version='2.1')
        self.assertEqual(202, response.status_int, response.text)
        operation = objects.VolumeHotplugOperation.get_by_id(
            self.admin, response.headers[HEADER])
        self.assertEqual('detach', operation.kind)
        self.assertEqual({'version': 1}, operation.request)
        self.execute.assert_called_once()
        self.legacy_detach.assert_not_called()

    def test_managed_root_detach_rejected_before_admission(self):
        self.managed()
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.admin, uuids.volume, uuids.instance)
        bdm.boot_index = 0
        bdm.save()
        response = self.http('DELETE', path=self.path + '/' + uuids.volume,
                             version='2.1')
        self.assertEqual(409, response.status_int, response.text)
        self.execute.assert_not_called()
        self.assertIsNone(objects.InstanceLunTopology.get_by_instance_uuid(
            self.admin, uuids.instance).active_operation_id)

    def test_policy_runs_before_replay_or_mutable_reads(self):
        self.terminal(self.journal())
        other = context.RequestContext('other', 'other', roles=['member'])
        response = self.http(body={'volumeAttachment': {
            'volumeId': uuids.volume, 'device_type': 'lun'}}, ctxt=other)
        self.assertEqual(403, response.status_int, response.text)
        self.volume_get.assert_not_called()
        self.preflight.assert_not_called()
        self.execute.assert_not_called()

    def test_locked_server_rejects_new_attach_but_allows_exact_replay(self):
        self.instance.locked = True
        response = self.attach()
        self.assertEqual(409, response.status_int, response.text)
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology, self.admin, uuids.instance)
        operation = self.terminal(self.journal())
        response = self.attach()
        self.assertEqual(200, response.status_int, response.text)
        self.assertEqual(operation.id, response.headers[HEADER])
        self.execute.assert_not_called()

    def test_read_policy_roles(self):
        operation = self.terminal(self.journal())
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        for project, roles, expected in (
                ('project', ['reader'], 200),
                ('project', ['member', 'reader'], 200),
                ('other', ['reader'], 403),
                ('project', [], 403),
                ('other', ['admin', 'member', 'reader'], 200)):
            ctxt = context.RequestContext('user', project, roles=roles)
            response = self.http('GET', path=path, ctxt=ctxt)
            self.assertEqual(expected, response.status_int, response.text)

    def test_archived_mapping_uses_actual_scoped_cell_reader(self):
        self.managed()
        operation = self.terminal(self.journal('detach'))
        # There is deliberately no InstanceMapping in this real API DB.
        self.get_instance.side_effect = lambda ctxt, server_id, **kwargs: (
            self.real_get(compute.API(), ctxt, server_id, **kwargs))
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        with mock.patch('nova.context.scatter_gather_skip_cell0',
                        side_effect=lambda ctxt, fn, *args:
                        {'cell': fn(ctxt, *args)}) as scatter:
            response = self.http('GET', path=path, ctxt=self.admin)
            self.assertEqual(200, response.status_int, response.text)
            scatter.assert_called_once()
            response = self.http('GET', path=path.replace(
                uuids.instance, uuids.other_instance), ctxt=self.admin)
            self.assertEqual(404, response.status_int, response.text)

    def test_old_version_detach_replay_after_bdm_removal(self):
        self.managed()
        operation = self.terminal(self.journal('detach'))
        # History fixture after the BDM was removed; no physical detach here.
        objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.admin, uuids.volume, uuids.instance).destroy()
        self.assertEqual(0, len(
            objects.BlockDeviceMappingList.get_by_instance_uuid(
                self.admin, uuids.instance)))
        self.volume_get.side_effect = AssertionError('mutable read')
        response = self.http('DELETE', path=self.path + '/' + uuids.volume,
                             version='2.1')
        self.assertEqual(202, response.status_int, response.text)
        self.assertEqual(operation.id, response.headers[HEADER])
        self.legacy_detach.assert_not_called()
        self.execute.assert_not_called()

    def test_unadopted_lun_detach_and_swap_fail_before_effects(self):
        self.bdm()
        response = self.http('DELETE', path=self.path + '/' + uuids.volume,
                             version='2.1', key=None)
        self.assertEqual(409, response.status_int, response.text)
        for version in ('2.1', '2.85', '2.108'):
            response = self.http('PUT', path=self.path + '/' + uuids.volume,
                                 version=version, ctxt=self.admin,
                                 body={'volumeAttachment': {
                                     'volumeId': uuids.replacement}})
            self.assertEqual(409, response.status_int, response.text)
        self.legacy_detach.assert_not_called()
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.admin, uuids.volume, uuids.instance)
        self.assertEqual(uuids.volume, bdm.volume_id)

    def test_lun_update_preserves_delete_on_termination(self):
        self.bdm()
        for version in ('2.85', '2.108'):
            response = self.http('PUT', path=self.path + '/' + uuids.volume,
                                 version=version, body={'volumeAttachment': {
                                     'volumeId': uuids.volume,
                                     'delete_on_termination': 'true'}})
            self.assertEqual(400, response.status_int, response.text)
        self.assertFalse(objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.admin, uuids.volume, uuids.instance).delete_on_termination)

    def test_operation_get_whitelists_actual_protected_native_intents(self):
        operation = self.journal()
        operation.claim(operation.revision, 'compute1', 'executor')
        owner = dict(host='compute1', executor_id='executor', generation=1)
        operation.update(operation.revision, {'phases': {'read': 'NOT_SENT'}},
                         owner=owner)
        operation.seal_native_intent(operation.revision, 'read', {
            'connection_info': {'data': {'auth_password': 'protected-secret'}},
            'xml': '/dev/disk/by-id/protected-path'}, owner)
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        response = self.http('GET', path=path)
        self.assertEqual(200, response.status_int, response.text)
        self.assertEqual({'id', 'volume_id', 'kind', 'status', 'phase',
                          'reason_code', 'revision', 'created_at',
                          'updated_at'},
                         set(response.json['volumeHotplugOperation']))
        self.assertNotIn('protected', response.text)
        self.assertEqual(operation.revision,
                         objects.VolumeHotplugOperation.get_by_id(
                             self.admin, operation.id).revision)
        self.assertEqual(404, self.http('GET', path=path.replace(
            uuids.instance, uuids.other_instance)).status_int)
        other = context.RequestContext('other', 'other', roles=['reader'])
        self.assertEqual(403, self.http('GET', path=path,
                                      ctxt=other).status_int)
        self.assertEqual(404, self.http('GET', path=path,
                                      version='2.107').status_int)
        self.execute.assert_not_called()

    def test_orphan_history_admin_only_and_unavailable_cells_are_not_404(self):
        self.managed()
        operation = self.terminal(self.journal('detach'))
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        self.get_instance.side_effect = exception.InstanceNotFound(
            instance_id=uuids.instance)
        with mock.patch('nova.context.scatter_gather_skip_cell0') as scatter:
            scatter.return_value = {'cell': operation}
            self.assertEqual(403, self.http('GET', path=path).status_int)
            scatter.assert_not_called()
            response = self.http('GET', path=path, ctxt=self.admin)
            self.assertEqual(200, response.status_int, response.text)
            scatter.return_value = {'cell': None}
            self.assertEqual(404, self.http('GET', path=path,
                                          ctxt=self.admin).status_int)
            scatter.return_value = {
                'cell': None, 'down': context.did_not_respond_sentinel}
            self.assertEqual(503, self.http('GET', path=path,
                                          ctxt=self.admin).status_int)

    def test_deleted_states_require_admin_even_with_live_row_and_mapping(self):
        operation = self.terminal(self.journal())
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        for state in ('soft-delete', 'deleted'):
            self.instance.vm_state = state
            with mock.patch('nova.context.scatter_gather_skip_cell0',
                            return_value={'cell': operation}) as scatter:
                response = self.http('GET', path=path)
                self.assertEqual(403, response.status_int, response.text)
                scatter.assert_not_called()
                self.assertEqual(200, self.http('GET', path=path,
                                              ctxt=self.admin).status_int)

    def test_unavailable_instance_cell_is_503_without_mutation(self):
        operation = self.journal()
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        self.get_instance.side_effect = exception.NovaException(
            'private cell connection detail')
        response = self.http('GET', path=path)
        self.assertEqual(503, response.status_int, response.text)
        self.assertNotIn('private', response.text)
        self.assertEqual(operation.revision,
                         objects.VolumeHotplugOperation.get_by_id(
                             self.admin, operation.id).revision)

    def test_attachment_fields_are_gated_and_latest_lookup_is_scoped(self):
        self.bdm()
        operation = self.terminal(self.journal())
        for path in (self.path, self.path + '/' + uuids.volume):
            response = self.http('GET', path=path)
            self.assertEqual(200, response.status_int, response.text)
            result = (response.json['volumeAttachments'][0] if
                      path == self.path else response.json['volumeAttachment'])
            self.assertEqual('lun', result['device_type'])
            self.assertEqual('scsi', result['disk_bus'])
            self.assertEqual(operation.id, result['latest_operation']['id'])
            old = self.http('GET', path=path, version='2.107').json
            result = (old['volumeAttachments'][0] if path == self.path else
                      old['volumeAttachment'])
            self.assertEqual('lun', result['device_type'])
            self.assertNotIn('disk_bus', result)
            self.assertNotIn('latest_operation', result)

    def test_list_uses_one_scoped_latest_lookup_for_multiple_bdms(self):
        self.bdm()
        self.bdm(volume_id=uuids.volume2, bdm_uuid=uuids.bdm2,
                 device='/dev/sdc')
        self.terminal(self.journal())
        original = objects.VolumeHotplugOperation.get_latest_by_instance
        with mock.patch.object(objects.VolumeHotplugOperation,
                               'get_latest_by_instance',
                               wraps=original) as latest:
            response = self.http('GET')
            self.assertEqual(200, response.status_int, response.text)
            latest.assert_called_once()
            args = latest.call_args.args
            self.assertEqual((uuids.instance, 'project'), args[1:3])
            self.assertEqual({uuids.volume, uuids.volume2}, set(args[3]))
            self.assertEqual(2, len(response.json['volumeAttachments']))

    def test_deleted_attachment_history_requires_admin(self):
        self.bdm()
        operation = self.terminal(self.journal())
        self.get_instance.side_effect = lambda ctxt, server_id, **kw: (
            objects.Instance.get_by_uuid(ctxt, server_id))
        original = objects.VolumeHotplugOperation.get_latest_by_instance
        for state in ('soft-delete', 'deleted'):
            db.instance_update(self.admin, uuids.instance, {'vm_state': state})
            for path in (self.path, self.path + '/' + uuids.volume):
                with self.subTest(state=state, path=path):
                    with mock.patch.object(
                            objects.VolumeHotplugOperation,
                            'get_latest_by_instance', wraps=original) as read:
                        response = self.http('GET', path=path)
                        self.assertEqual(200, response.status_int,
                                         response.text)
                        attachment = (response.json['volumeAttachments'][0]
                                      if path == self.path else
                                      response.json['volumeAttachment'])
                        self.assertEqual(uuids.volume, attachment['volumeId'])
                        self.assertIsNone(attachment['latest_operation'])
                        read.assert_not_called()
                        response = self.http('GET', path=path, ctxt=self.admin)
                        self.assertEqual(200, response.status_int,
                                         response.text)
                        self.assertIn(operation.id, response.text)
                        args = read.call_args.args
                        self.assertEqual((uuids.instance, 'project',
                                          [uuids.volume]), args[1:])

    def test_row_deleted_attachment_suppresses_tenant_history(self):
        self.bdm()
        self.terminal(self.journal())
        # Guard a deleted row even if the ordinary lookup supplies it.
        self.instance.deleted = True
        for path in (self.path, self.path + '/' + uuids.volume):
            with mock.patch.object(objects.VolumeHotplugOperation,
                                   'get_latest_by_instance') as read:
                response = self.http('GET', path=path)
                self.assertEqual(200, response.status_int, response.text)
                self.assertIn('"latest_operation": null', response.text)
                read.assert_not_called()

    def test_custom_live_history_policy_preserves_attachment_visibility(self):
        self.bdm()
        operation = self.terminal(self.journal())
        self.policy.set_rules({history_policies.SHOW: '!'}, overwrite=False)
        for ctxt in (self.context, self.admin):
            for path in (self.path, self.path + '/' + uuids.volume):
                with mock.patch.object(objects.VolumeHotplugOperation,
                                       'get_latest_by_instance') as read:
                    response = self.http('GET', path=path, ctxt=ctxt)
                    self.assertEqual(200, response.status_int, response.text)
                    self.assertIn('"latest_operation": null', response.text)
                    read.assert_not_called()
            path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
                uuids.instance, operation.id)
            self.assertEqual(403, self.http('GET', path=path,
                                          ctxt=ctxt).status_int)

    def _assert_live_journal_unavailable(self, error):
        operation = self.terminal(self.journal())
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        with mock.patch.object(objects.VolumeHotplugOperation,
                               'get_by_id', side_effect=error):
            response = self.http('GET', path=path)
        self.assertEqual(503, response.status_int, response.text)
        self.assertNotIn('private', response.text)
        self.assertEqual(operation.revision,
                         objects.VolumeHotplugOperation.get_by_id(
                             self.admin, operation.id).revision)

    def test_live_journal_nova_failure_is_safe_503(self):
        self._assert_live_journal_unavailable(
            exception.NovaException('private cell detail'))

    def test_live_journal_db_connection_failure_is_safe_503(self):
        self._assert_live_journal_unavailable(
            db_exc.DBConnectionError(Exception('private DB detail')))

    def test_live_journal_rpc_timeout_is_safe_503(self):
        self._assert_live_journal_unavailable(
            oslo_messaging.MessagingTimeout('private RPC detail'))

    def test_live_journal_notfound_and_forbidden_are_not_availability(self):
        operation = self.terminal(self.journal())
        path = '/v2.1/servers/%s/os-volume_hotplug_operations/%s' % (
            uuids.instance, operation.id)
        for error, status in (
                (exception.LunHotplugNotFound(resource_id=operation.id), 404),
                (exception.Forbidden(), 403)):
            with mock.patch.object(objects.VolumeHotplugOperation,
                                   'get_by_id', side_effect=error):
                self.assertEqual(status,
                                 self.http('GET', path=path).status_int)
        other = context.RequestContext('other', 'other', roles=['reader'])
        with mock.patch.object(objects.VolumeHotplugOperation,
                               'get_by_id') as read:
            self.assertEqual(403, self.http('GET', path=path,
                                          ctxt=other).status_int)
            read.assert_not_called()
