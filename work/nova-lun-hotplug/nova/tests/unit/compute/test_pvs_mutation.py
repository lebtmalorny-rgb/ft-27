# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import contextlib
import copy
import webob
from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils
import fixtures

from nova.api.openstack.compute import server_shares
from nova.compute import api as compute_api
from nova.compute import device_mutation_repository as repository
from nova.compute import manager
from nova.compute import pvs_mutation
from nova.conductor import rpcapi as conductor_rpcapi
from nova import context
from nova.db.main import api as db
from nova.db.main import lun_hotplug
from nova.db.main import models
from nova import exception
from nova import objects
from nova.share import manila
from nova import test
from nova.tests.unit.api.openstack import fakes
from nova.tests.unit.compute.test_lun_hotplug_conductor import ConductorWire


class PvsMutationTest(test.TestCase):
    def setUp(self):
        super().setUp()
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='oslo_concurrency')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(self.context, dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', node='node1', vm_state='active', task_state=None,
            launched_at=timeutils.utcnow()))
        db.instance_info_cache_update(self.context, uuids.instance,
                                      {'network_info': '[]'})

        class CheckedWire(ConductorWire):
            def call(peer, *args, **kwargs):
                with mock.patch.object(db, 'DISABLE_DB_ACCESS', True):
                    return super().call(*args, **kwargs)

        self.wire = CheckedWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance)
        self.instance.flavor = objects.Flavor(name='test', memory_mb=512,
            vcpus=1, root_gb=1, ephemeral_gb=0, swap=0, extra_specs={})
        self.instance.old_flavor = self.instance.new_flavor = None
        self.instance.save()
        self.api = object.__new__(compute_api.API)
        self.api.compute_rpcapi = mock.Mock()
        self.api._pvs_mutation_transport = SimpleNamespace(
            require_pvs_contract=lambda context, host, version: version)

    def lun(self):
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            return lun_hotplug.admit(
                context.get_admin_context(),
                uuids.instance,
                'project',
                uuids.volume,
                'attach',
                {},
                uuids.key,
                'compute1',
                'volume_hotplug')

    def boot_rows(self):
        return db.instance_boot_device_get_by_instance_uuid(
            self.context, uuids.instance)

    def rows(self):
        with db.get_context_manager(self.context).reader.using(self.context):
            return self.context.session.query(models.InstanceDeviceMutation
                                              ).all()

    def test_boot_reset_has_atomic_receipt_and_excludes_first_lun(self):
        objects.InstanceBootDeviceList.replace(self.context, uuids.instance,
            [dict(device_type='network', device_id=uuids.port)])
        barriers = []

        def after(context_data, method, request, response):
            from oslo_serialization import jsonutils
            if jsonutils.loads(request).get('objmethod') == 'begin':
                self.assertRaises(exception.LunHotplugConflict, self.lun)
                barriers.append(True)

        self.wire.after = after
        result, pending = self.api.set_instance_boot_order(
            self.context, self.instance, [])
        self.assertEqual([], list(result))
        self.assertTrue(pending)
        self.assertEqual([True], barriers, 'boot writer bypassed admission')
        row = self.rows()[0]
        self.assertEqual('succeeded', row.status)
        record = repository.get(self.context, row.id,
            instance_uuid=uuids.instance, project_id='project')
        self.assertEqual([], record['phase_results'][
            'boot_order_replace']['output']['devices'])
        self.assertEqual([], self.boot_rows())
        self.lun()

    def test_actual_boot_api_loses_before_replacement(self):
        objects.InstanceBootDeviceList.replace(self.context, uuids.instance,
            [dict(device_type='network', device_id=uuids.port)])
        before = [r.uuid for r in self.boot_rows()]
        self.lun()
        self.assertRaises(exception.DeviceMutationConflict,
            self.api.set_instance_boot_order, self.context, self.instance, [])
        self.assertEqual(before, [r.uuid for r in self.boot_rows()])

    def test_old_boot_ovo_and_db_writes_cannot_bypass_lun(self):
        objects.InstanceBootDeviceList.replace(self.context, uuids.instance,
            [dict(device_type='network', device_id=uuids.port)])
        before = [r.uuid for r in self.boot_rows()]
        self.lun()
        for call, args in (
                (objects.InstanceBootDeviceList.replace, ([],)),
                (objects.InstanceBootDeviceList.destroy, ()),
                (db.instance_boot_device_set, ([],)),
                (db.instance_boot_device_delete_all, ())):
            self.assertRaises(exception.DeviceMutationConflict, call,
                self.context, uuids.instance, *args)
            self.assertEqual(before, [r.uuid for r in self.boot_rows()])

    def share_controller(self):
        controller = object.__new__(server_shares.ServerSharesController)
        controller.compute_api = self.api
        controller._view_builder = server_shares.server_shares.ViewBuilder()
        controller.manila = SimpleNamespace(get=lambda *args: SimpleNamespace(
            id=uuids.share, status='available', share_proto='NFS',
            export_location='192.0.2.20:/share'))
        # A pre-admission eligibility read can race with the first LUN.
        self.instance.vm_state = 'stopped'
        controller._check_instance_in_valid_state = lambda *a: self.instance
        controller._get_instance_from_server_uuid = lambda *a: self.instance
        self.stub_out(
            'nova.virt.hardware.check_shares_supported', lambda *a: None)
        self.stub_out('nova.api.openstack.compute.server_shares.'
            '_get_instance_mapping', lambda *a: SimpleNamespace(
                project_id='project', cell_mapping=None))
        self.stub_out('nova.context.target_cell',
                      lambda *a: contextlib.nullcontext(self.context))
        self.stub_out('nova.context.RequestContext.can', lambda *a, **kw: True)
        request = fakes.HTTPRequest.blank(
            '/servers/%s/shares' %
            uuids.instance, version='2.97')
        request.environ['nova.context'] = self.context
        return controller, request

    def test_share_controller_create_loses_before_mapping_write(self):
        controller, request = self.share_controller()
        self.lun()
        self.assertRaises(webob.exc.HTTPConflict, controller.create,
            request, uuids.instance, body={'share': {'share_id': uuids.share}})
        self.assertEqual([], db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance))

    def test_share_controller_delete_loses_before_detaching_write(self):
        mapping = objects.ShareMapping(
            self.context,
            uuid=uuids.mapping,
            instance_uuid=uuids.instance,
            share_id=uuids.share,
            status='inactive',
            tag='share',
            export_location='192.0.2.20:/share',
            share_proto='NFS')
        mapping.create()
        controller, request = self.share_controller()
        self.lun()
        self.assertRaises(webob.exc.HTTPConflict, controller.delete,
            request, uuids.instance, uuids.share)
        self.assertEqual('inactive', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)

    def test_share_producer_admission_spans_first_write_and_cast(self):
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        deliveries = []

        def send(context, instance, token_id, generation, step):
            record = repository.get(context, token_id,
                instance_uuid=instance.uuid, project_id=instance.project_id)
            rows = db.share_mapping_get_by_instance_uuid(
                context, instance.uuid)
            self.assertEqual(1, len(rows))
            self.assertEqual('attaching', rows[0].status)
            self.assertEqual('share_allow', record['kind'])
            self.assertIsNone(record['owner_id'])
            self.assertFalse(self.wire.active)
            deliveries.append(record)

        self.api._pvs_mutation_transport.execute_pvs_mutation = send
        controller.create(request, uuids.instance,
                          body={'share': {'share_id': uuids.share}})
        self.assertEqual(1, len(deliveries), 'untracked share cast')
        self.assertEqual(1, len(self.rows()))

    def test_boot_supported_disk_and_stopped_reset_keep_row_receipts(self):
        db.block_device_mapping_create(
            self.context,
            dict(
                uuid=uuids.bdm,
                instance_uuid=uuids.instance,
                volume_id=uuids.volume,
                source_type='volume',
                destination_type='volume',
                device_type='disk',
                boot_index=-1),
            legacy=False)
        result, pending = self.api.set_instance_boot_order(self.context,
            self.instance, [dict(device_type='disk', device_id=uuids.bdm)])
        self.assertEqual(uuids.bdm, result[0].device_id)
        self.assertEqual(result[0].uuid, self.boot_rows()[0].uuid)
        self.assertTrue(pending)
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        self.instance.vm_state = 'stopped'
        result, pending = self.api.set_instance_boot_order(
            self.context, self.instance, [])
        self.assertFalse(pending)
        self.assertEqual([], list(result))

    def share_http_peer(
            self,
            *,
            existing=False,
            pending=False,
            deny_pending=False,
            ceph=False):
        from keystoneauth1 import session as ks_session
        from openstack.shared_file_system.v2 import _proxy
        from oslo_serialization import jsonutils
        from requests import Response
        from nova.tests.unit.network.test_mutation_adapters import (
            assert_sdk_deprecation)
        self.flags(my_shared_fs_storage_ip='192.0.2.10')
        self.flags(share_apply_policy_timeout=2, group='manila')
        self.http_calls = []
        rule = dict(id=uuids.rule, share_id=uuids.share, access_type='ip',
            access_to='192.0.2.10', access_level='rw', state='active')
        if ceph:
            rule.update(access_type='cephx', access_to='nova')
        self.remote_rules = [rule] if existing else []
        self.denied = False
        session = ks_session.Session()
        session.get_project_id = lambda *a: 'project'

        def request(url, method, **kwargs):
            self.assertFalse(self.wire.active)
            self.http_calls.append((method, url, copy.deepcopy(kwargs)))
            url = '/' + url.lstrip('/')
            response = Response()
            response.status_code = 200
            if method == 'POST':
                self.assertEqual('/shares/%s/action' % uuids.share, url)
                if 'deny_access' in kwargs['json']:
                    self.assertEqual(uuids.rule,
                        kwargs['json']['deny_access']['access_id'])
                    self.assertEqual(0, kwargs['connect_retries'])
                    self.denied = True
                    response.status_code = 202
                    response._content = b'{}'
                    return response
                body = kwargs['json']['allow_access']
                self.assertEqual('Lock by nova', body['lock_reason'])
                self.assertTrue(body['lock_visibility'])
                self.assertTrue(body['lock_deletion'])
                self.assertEqual(0, kwargs['connect_retries'])
                self.assertEqual(0, kwargs['status_code_retries'])
                self.assertFalse(kwargs['allow_reauth'])
                self.assertFalse(kwargs['redirect'])
                self.remote_rules[:] = [dict(rule, state='queued_to_apply')]
                response.status_code = 200
                value = {'access': self.remote_rules[0]}
            elif url.rstrip('/') == '/share-access-rules':
                value = {'access_list': self.remote_rules}
            else:
                self.assertEqual('/share-access-rules/%s' % uuids.rule, url)
                value = {'access': dict(rule, state=(
                    'queued_to_apply' if pending else 'active'))}
                if self.denied:
                    if deny_pending:
                        value['access']['state'] = 'denying'
                    else:
                        response.status_code = 404
                        value = {'itemNotFound': {'message': 'removed'}}
            response._content = jsonutils.dumps(value).encode()
            return response

        session.request = request
        proxy = _proxy.Proxy(session=session,
            endpoint_override='http://manila.invalid', connect_retries=7,
            service_type='shared-file-system', default_microversion='2.82')
        assert_sdk_deprecation(self, proxy)
        proxy._connection = SimpleNamespace(
            cache_enabled=False,
            _global_request_id=None,
            _api_cache_keys=set(),
            current_location=None,
            _get_current_location=lambda **kw: None)
        self.stub_out('nova.share.manila._manilaclient',
                      lambda *a, **kw: proxy)
        self.compute = object.__new__(manager.ComputeManager)
        self.compute.host = 'compute1'
        self.compute.manila_api = manila.API()

        def send(context, instance, token_id, generation, step):
            return pvs_mutation.receive(self.compute, context, instance,
                                        token_id, generation, step)

        self.api._pvs_mutation_transport.execute_pvs_mutation = send
        return proxy

    def test_real_share_allow_pins_rule_and_commits_mapping_after_active(self):
        self.assertTrue(hasattr(pvs_mutation, 'receive'),
                        'missing retained share receiver')
        proxy = self.share_http_peer()
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        with mock.patch('time.sleep'):
            controller.create(request, uuids.instance,
                              body={'share': {'share_id': uuids.share}})
        self.assertEqual('inactive', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))
        self.assertEqual(7, proxy.connect_retries)

    def test_public_wire_share_allow_delays_native_and_finishes_once(self):
        from nova.tests.unit.compute.test_device_mutation_wire import (
            install_wire,
        )
        from nova.virt.libvirt import driver
        self.share_http_peer()
        self.compute.driver = object.__new__(driver.LibvirtDriver)
        wire = install_wire(self, self.api, self.compute,
                            '_pvs_mutation_transport')
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        with mock.patch('time.sleep'):
            controller.create(request, uuids.instance,
                              body={'share': {'share_id': uuids.share}})
            self.assertEqual([], self.http_calls)
            self.assertEqual(1, len(wire.queue))
            wire.deliver(wire.queue[0])
            before = list(self.http_calls)
            wire.deliver(wire.queue[0])
        self.assertEqual(before, self.http_calls)
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def test_pending_share_rule_retains_mapping_and_dispatch(self):
        self.assertTrue(hasattr(pvs_mutation, 'receive'),
                        'missing retained share receiver')
        self.share_http_peer(pending=True)
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        with mock.patch('time.sleep'):
            self.assertRaises(
                webob.exc.HTTPConflict,
                controller.create,
                request,
                uuids.instance,
                body={
                    'share': {
                        'share_id': uuids.share}})
        self.assertEqual('attaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertIsNone(self.rows()[0].closed_at)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def qualify_nfs_host(self):
        self.flags(share_access_nfs_scope='exclusive-host', group='manila')
        self.flags(host='compute1')
        cell = objects.CellMapping(
            self.context,
            uuid=uuids.cell,
            name='cell1',
            database_connection='sqlite://',
            transport_url='fake://')
        cell.create()
        objects.HostMapping(self.context, host='compute1', cell_mapping=cell
                            ).create()
        objects.InstanceMapping(self.context, instance_uuid=uuids.instance,
            project_id='project', user_id='user', cell_mapping=cell).create()
        node = db.compute_node_create(
            self.context,
            dict(
                uuid=uuids.compute,
                host='compute1',
                hypervisor_hostname='node1',
                vcpus=4,
                memory_mb=8192,
                local_gb=100,
                vcpus_used=0,
                memory_mb_used=0,
                local_gb_used=0,
                hypervisor_type='QEMU',
                hypervisor_version=9000000,
                cpu_info='{}'))
        db.instance_update(self.context, uuids.instance,
                           dict(compute_id=node.id))

    def deny_mapping(self):
        mapping = objects.ShareMapping(
            self.context,
            uuid=uuids.mapping,
            instance_uuid=uuids.instance,
            share_id=uuids.share,
            status='inactive',
            tag='share',
            export_location='192.0.2.20:/share',
            share_proto='NFS')
        mapping.create()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        return self.share_controller()

    def test_qualified_nfs_deny_waits_for_exact_rule_absence(self):
        from nova.share import mutation as shares
        self.assertTrue(hasattr(shares, 'qualify_final_deny'),
                        'missing production NFS qualification')
        self.share_http_peer(existing=True)
        controller, request = self.deny_mapping()
        self.qualify_nfs_host()
        with mock.patch('time.sleep'):
            controller.delete(request, uuids.instance, uuids.share)
        self.assertEqual([], db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance))
        self.assertTrue(self.denied)
        self.assertEqual('succeeded', self.rows()[0].status)

    def test_qualified_nfs_pending_202_never_removes_mapping(self):
        from nova.share import mutation as shares
        self.assertTrue(hasattr(shares, 'qualify_final_deny'),
                        'missing production NFS qualification')
        self.share_http_peer(existing=True, deny_pending=True)
        controller, request = self.deny_mapping()
        self.qualify_nfs_host()
        with mock.patch('time.sleep'):
            self.assertRaises(webob.exc.HTTPConflict, controller.delete,
                              request, uuids.instance, uuids.share)
        self.assertEqual('detaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertTrue(self.denied)
        self.assertIsNone(self.rows()[0].closed_at)

    def test_event_api_persists_while_lun_owns_before_wakeup(self):
        from nova.compute import pvs_events
        self.lun()
        event = objects.InstanceExternalEvent(self.context,
            instance_uuid=self.instance.uuid, name='network-vif-deleted',
            tag=uuids.port, status='completed')
        self.api._pvs_mutation_transport.wake_pvs_events = mock.Mock()
        with mock.patch.object(pvs_events, 'cell_identity',
                               return_value=uuids.cell):
            self.api.external_instance_event(self.context, [self.instance],
                                             [event])
        rows = self.rows()
        self.assertEqual(1, len(rows))
        self.assertEqual('waiting', rows[0].status)
        self.assertIsNone(rows[0].owner_id)
        self.assertEqual('{}', rows[0].phases)
        self.api._pvs_mutation_transport.wake_pvs_events.assert_called_once()
        self.api.compute_rpcapi.external_instance_event.assert_not_called()

    def test_waiting_event_excludes_later_first_lun(self):
        from nova.compute import pvs_events
        event = objects.InstanceExternalEvent(self.context,
            instance_uuid=self.instance.uuid, name='network-vif-deleted',
            tag=uuids.port, status='completed')
        with mock.patch.object(pvs_events, 'cell_identity',
                               return_value=uuids.cell):
            first = pvs_events.enqueue(self.api, self.context, self.instance,
                                       event)
            second = pvs_events.enqueue(self.api, self.context, self.instance,
                                        event)
        self.assertEqual(first['id'], second['id'])
        self.assertRaises(exception.LunHotplugConflict, self.lun)
        self.assertEqual(1, len(self.rows()))

    def test_direct_worker_event_is_durable_before_ack(self):
        from nova.compute import pvs_events
        compute = object.__new__(manager.ComputeManager)
        compute.host = self.instance.host
        compute._pvs_mutation_transport = self.api._pvs_mutation_transport
        compute._pvs_mutation_transport.wake_pvs_events = mock.Mock()
        compute.driver = mock.Mock()
        self.lun()
        with mock.patch.object(pvs_events, 'cell_identity',
                               return_value=uuids.cell):
            compute._process_instance_vif_deleted_event(self.context,
                self.instance, uuids.port)
        self.assertEqual('waiting', self.rows()[0].status)
        compute.driver.detach_interface.assert_not_called()

    def test_waiting_host_aba_stays_stale_and_later_event_is_new(self):
        from nova.compute import pvs_events
        event = objects.InstanceExternalEvent(self.context,
            instance_uuid=self.instance.uuid, name='network-vif-deleted',
            tag=uuids.port, status='completed')
        with mock.patch.object(pvs_events, 'cell_identity',
                               return_value=uuids.cell):
            first = pvs_events.enqueue(self.api, self.context, self.instance,
                                       event)
            db.instance_update(self.context, self.instance.uuid,
                               {'host': 'other-host'})
            db.instance_update(self.context, self.instance.uuid,
                               {'host': self.instance.host})
            second = pvs_events.enqueue(self.api, self.context, self.instance,
                                        event)
        self.assertNotEqual(first['id'], second['id'])
        saved = repository.get(
            self.context,
            first['id'],
            instance_uuid=self.instance.uuid,
            project_id=self.instance.project_id)
        self.assertEqual('stale', saved['status'])
        result, won = objects.InstanceDeviceMutation.admit_pvs_event(
            self.context, first['id'], saved['revision'],
            dict(id=uuids.receiver, host=self.instance.host), uuids.cell)
        self.assertFalse(won)
        self.assertIsNone(result['owner_id'])

    def extension_peer(self, stopped=False, lost=False, protocol='nfs',
                       enqueue=True, frontend_serial=None):
        from oslo_serialization import jsonutils
        from nova.compute import pvs_events
        from nova.compute import power_state
        from nova.virt.libvirt import driver
        from nova.virt.libvirt import guest
        from nova.tests.fixtures import libvirt as fakelibvirt
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        self.stub_out('nova.virt.libvirt.driver.libvirt', fakelibvirt)
        self.stub_out('nova.virt.libvirt.guest.libvirt', fakelibvirt)
        self.stub_out('nova.compute.pvs_events.cell_identity',
                      lambda *args: uuids.cell)
        ci = dict(driver_volume_type='nfs', serial=uuids.volume,
            data=dict(device_path='/mnt/volume', volume_id=uuids.volume,
                      export='server:/export', name=uuids.volume))
        if protocol in ('iscsi', 'fibre_channel'):
            ci.update(
                driver_volume_type=protocol,
                data=dict(
                    device_path='/dev/sda',
                    volume_id=uuids.volume,
                    target_portal='192.0.2.10:3260',
                    target_iqn='iqn.2026-01.test:volume',
                    target_lun=1,
                    target_wwn=['50060160c46036ec']))
        if protocol == 'rbd':
            ci = dict(
                driver_volume_type='rbd',
                serial=uuids.volume,
                data=dict(
                    volume_id=uuids.volume,
                    name='pool/volume',
                    hosts=['192.0.2.11'],
                    ports=['6789'],
                    auth_enabled=False))
        db.block_device_mapping_create(self.context, dict(uuid=uuids.bdm,
            instance_uuid=self.instance.uuid, volume_id=uuids.volume,
            attachment_id=uuids.attachment, device_name='/dev/sdb',
            disk_bus='scsi', device_type='disk', source_type='volume',
            destination_type='volume', connection_info=jsonutils.dumps(ci),
            volume_size=1, delete_on_termination=False))
        if stopped:
            db.instance_update(self.context, self.instance.uuid,
                               {'vm_state': 'stopped'})
        self.instance = objects.Instance.get_by_uuid(self.context,
                                                    self.instance.uuid)
        xml = fixture.XML.replace(fixture.UUID, self.instance.uuid)
        disk = (
            '<disk type="file" device="disk"><source file="/mnt/volume"/>'
            '<target dev="sdb" bus="scsi"/><serial>%s</serial>'
            '<address type="drive" controller="0" bus="0" '
            'target="0" unit="1"/></disk>'
            % (frontend_serial or uuids.volume)
        )
        if protocol in ('iscsi', 'fibre_channel'):
            disk = disk.replace('type="file"', 'type="block"').replace(
                '<source file="/mnt/volume"/>', '<source dev="/dev/sda"/>')
        if protocol == 'rbd':
            disk = disk.replace('type="file"', 'type="network"').replace(
                '<source file="/mnt/volume"/>',
                '<source protocol="rbd" name="pool/volume">'
                '<host name="192.0.2.11" port="6789"/></source>')
        self.extension_xml = xml.replace('</devices>', disk + '</devices>')
        self.resizes = []
        self.capacity = 2 * 1024 ** 3 if stopped else 1024 ** 3
        self.compute = object.__new__(manager.ComputeManager)
        self.compute.host = self.instance.host
        self.compute.volume_api = SimpleNamespace(
            get=lambda *args: {'size': 2})
        self.compute.driver = object.__new__(driver.LibvirtDriver)
        self.compute.driver._volume_api = self.compute.volume_api
        self.compute.driver.capabilities = {'supports_extend_volume': True}
        self.compute.driver.volume_drivers = {}
        self.compute._pvs_mutation_transport = SimpleNamespace(
            require_pvs_contract=lambda *args: 1,
            wake_pvs_events=lambda *args: None,
        )

        def resize(path, size, **kwargs):
            self.assertEqual(
                1,
                objects.BlockDeviceMapping.get_by_volume_and_instance(
                    self.context, uuids.volume, self.instance.uuid
                ).volume_size,
            )
            self.resizes.append((path, size))
            self.capacity = size
            if lost:
                raise TimeoutError('resize reply lost')
        domain = SimpleNamespace(blockResize=resize,
            blockInfo=lambda *args: (self.capacity, 0, 0))
        block = guest.BlockDevice(SimpleNamespace(_domain=domain), 'sdb')
        native = SimpleNamespace(
            get_power_state=lambda *args: power_state.SHUTDOWN
            if stopped
            else power_state.RUNNING,
            get_xml_desc=lambda **kwargs: self.extension_xml,
            get_block_device=lambda path: block,
            get_all_disks=lambda: [
                SimpleNamespace(serial=frontend_serial or uuids.volume, target_dev='sdb')
            ],
        )
        self.compute.driver._host = SimpleNamespace(
            get_guest=lambda *args: native)
        self.stub_out('os_brick.encryptors.get_encryption_metadata',
                      lambda *args: {})
        if enqueue:
            return pvs_events.enqueue_direct(self.compute, self.context,
                self.instance, 'volume-extended', uuids.volume)

    def test_extension_actual_driver_updates_size_only_after_verified_resize(
            self):
        from nova.compute import pvs_events
        queued = self.extension_peer()
        result = pvs_events.receive(self.compute, self.context,
                                    self.instance, queued['id'])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([('sdb', 2 * 1024 ** 3)], self.resizes)
        self.assertEqual(
            2,
            objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.volume, self.instance.uuid
            ).volume_size,
        )

    def test_extension_timeout_keeps_size_and_cannot_replay(self):
        from nova.compute import pvs_events
        queued = self.extension_peer(lost=True)
        self.assertRaises(TimeoutError, pvs_events.receive, self.compute,
            self.context, self.instance, queued['id'])
        self.assertEqual(
            1,
            objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.volume, self.instance.uuid
            ).volume_size,
        )
        record = pvs_events.receive(self.compute, self.context,
                                    self.instance, queued['id'])
        self.assertEqual(
            'UNKNOWN',
            record['phases']['compute_volume_extended']['state'])
        self.assertEqual(1, len(self.resizes))

    def test_lun_owner_can_finish_after_waiting_enqueue(self):
        from nova.compute import pvs_events
        op, unused = self.lun()
        op = lun_hotplug.claim(self.context, op['id'], op['revision'],
                               'compute1', 'executor1')
        owner = dict(host='compute1', executor_id='executor1', generation=1)
        event = objects.InstanceExternalEvent(self.context,
            instance_uuid=self.instance.uuid, name='network-vif-deleted',
            tag=uuids.port, status='completed')
        with mock.patch.object(
            pvs_events, 'cell_identity', return_value=uuids.cell
        ):
            queued = pvs_events.enqueue(
                self.api, self.context, self.instance, event)
        op = lun_hotplug.update(self.context, op['id'], op['revision'],
            {'observations': {'invariant_verified': True}}, owner=owner)
        finished = lun_hotplug.finish(self.context, op['id'], op['revision'],
                                      'succeeded', owner=owner)
        self.assertEqual('succeeded', finished['status'])
        self.assertIsNone(db.instance_get_by_uuid(self.context,
            self.instance.uuid).task_state)
        self.assertEqual('waiting', repository.get(self.context, queued['id'],
            instance_uuid=self.instance.uuid, project_id='project')['status'])

    def test_stopped_extension_has_no_native_resize(self):
        from nova.compute import pvs_events
        queued = self.extension_peer(stopped=True)
        result = pvs_events.receive(
            self.compute, self.context, self.instance, queued['id'])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([], self.resizes)

    def test_extension_size_successor_admits_after_frozen_first_finishes(self):
        from nova.compute import pvs_events
        queued = self.extension_peer()
        original = self.compute.driver._host.get_guest(
            self.instance).get_block_device('sdb')._guest._domain.blockResize
        successors = []

        def resize(*args, **kwargs):
            self.compute.volume_api.get = lambda *args: {'size': 3}
            successors.append(
                pvs_events.enqueue_direct(
                    self.compute,
                    self.context,
                    self.instance,
                    'volume-extended',
                    uuids.volume))
            original(*args, **kwargs)
        self.compute.driver._host.get_guest(self.instance).get_block_device(
            'sdb')._guest._domain.blockResize = resize
        first = pvs_events.receive(
            self.compute, self.context, self.instance, queued['id'])
        self.assertEqual(2, first['request']['target_size'])
        self.assertEqual('waiting', successors[0]['status'])
        self.compute.driver._host.get_guest(self.instance).get_block_device(
            'sdb')._guest._domain.blockResize = lambda path, size, **kwargs: (
            self.resizes.append((path, size)),
            setattr(self, 'capacity', size))
        result = pvs_events.receive(
            self.compute, self.context, self.instance, successors[0]['id'])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(
            3,
            objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.volume, self.instance.uuid
            ).volume_size,
        )
        self.lun()

    def test_periodic_observes_lost_extension_receipt_without_native_replay(
            self):
        from oslo_serialization import jsonutils
        from nova.compute import pvs_events
        queued = self.extension_peer()

        def lost(context_data, method, request, response):
            if jsonutils.loads(request).get(
                    'objmethod') == 'complete_pvs_extension':
                raise TimeoutError('committed receipt reply lost')
        self.wire.after = lost
        self.assertRaises(TimeoutError, pvs_events.receive, self.compute,
            self.context, self.instance, queued['id'])
        self.wire.after = None
        self.assertEqual(
            2,
            objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.volume, self.instance.uuid
            ).volume_size,
        )
        pvs_events.process_pending(self.compute, self.context)
        self.assertEqual(1, len(self.resizes))
        self.assertEqual('succeeded', self.rows()[0].status)

    def test_periodic_never_restarts_unknown_extension(self):
        from nova.compute import pvs_events
        queued = self.extension_peer(lost=True)
        self.assertRaises(TimeoutError, pvs_events.receive, self.compute,
            self.context, self.instance, queued['id'])
        pvs_events.process_pending(self.compute, self.context)
        self.assertEqual(1, len(self.resizes))
        self.assertEqual(
            1,
            objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.volume, self.instance.uuid
            ).volume_size,
        )

    def test_waiting_cancel_replays_committed_receipt_and_loses_to_admission(
            self):
        from oslo_serialization import jsonutils
        from nova.compute import pvs_events
        queued = self.extension_peer()
        ownerless = dict(role=None, id=None, generation=0, host=None)

        def lost(context_data, method, request, response):
            if jsonutils.loads(request).get(
                    'objmethod') == 'revoke_no_inflight':
                raise TimeoutError('cancel committed')
        self.wire.after = lost
        self.assertRaises(TimeoutError, repository.revoke_no_inflight,
            self.context, queued['id'], expected_revision=queued['revision'],
            expected_owner=ownerless, action_key=uuids.cancel)
        self.wire.after = None
        replay = repository.revoke_no_inflight(self.context, queued['id'],
            expected_revision=queued['revision'], expected_owner=ownerless,
            action_key=uuids.cancel)
        self.assertEqual('cancelled', replay['status'])
        self.assertEqual([], self.resizes)
        fresh = pvs_events.enqueue_direct(self.compute, self.context,
            self.instance, 'volume-extended', uuids.volume)
        admitted, won = objects.InstanceDeviceMutation.admit_pvs_event(
            self.context, fresh['id'], fresh['revision'],
            dict(id=uuids.receiver, host=self.instance.host), uuids.cell)
        self.assertTrue(won)
        self.assertRaises(exception.DeviceMutationConflict,
            repository.revoke_no_inflight, self.context, fresh['id'],
            expected_revision=fresh['revision'], expected_owner=ownerless,
            action_key=uuids.other_cancel)
        found = objects.InstanceDeviceMutation.list_pvs_event_history(
            self.context, self.instance.uuid, self.instance.project_id)
        self.assertEqual({queued['id'], fresh['id']}, {r['id'] for r in found})
        self.assertEqual(
            [fresh['id']],
            [r['id']
             for r in repository.list_open(
                 self.context, instance_uuid=self.instance.uuid,
                 project_id='project')])

    def test_mount_status_writer_requires_exact_old_mapping_and_rolls_back(
            self):
        from nova.db.main import pvs_mutation as pvs_db
        from nova.db.main import device_mutation as journal
        from nova.tests.unit.virt.libvirt.volume.test_owned_share_mount \
            import (
            Child,
        )
        from nova.virt.libvirt import share_mount
        intent = Child('mount', instance=self.instance.uuid).intent
        objects.ShareMapping(self.context, **intent['mapping_before']).create()
        result = share_mount.result(
            intent, 'mounted', share_mount.expected_mount(intent))
        with self.assertRaisesRegex(RuntimeError, 'parent receipt failed'):
            with db.get_context_manager(self.context).writer.using(
                self.context
            ):
                instance = journal.instance_barrier(
                    self.context, self.instance.uuid)
                pvs_db.write_lifecycle_mount_status(
                    self.context, instance, intent, result)
                raise RuntimeError('parent receipt failed')
        self.assertEqual(
            'inactive',
            objects.ShareMapping.get_by_instance_uuid_and_share_id(
                self.context,
                self.instance.uuid,
                intent['share_id']).status)
        with db.get_context_manager(self.context).writer.using(self.context):
            instance = journal.instance_barrier(
                self.context, self.instance.uuid)
            pvs_db.write_lifecycle_mount_status(
                self.context, instance, intent, result)
        saved = objects.ShareMapping.get_by_instance_uuid_and_share_id(
            self.context, self.instance.uuid, intent['share_id'])
        self.assertEqual('active', saved.status)
        with db.get_context_manager(self.context).writer.using(self.context):
            instance = journal.instance_barrier(
                self.context, self.instance.uuid)
            self.assertRaises(
                exception.DeviceMutationConflict,
                pvs_db.write_lifecycle_mount_status,
                self.context,
                instance,
                intent,
                result)

    def test_native_encrypted_extension_keeps_payload_offset(self):
        from nova.compute import pvs_events
        queued = self.extension_peer()
        self.stub_out(
            'os_brick.encryptors.get_encryption_metadata',
            lambda *args: {
                'provider': 'luks',
                'control_location': 'front-end',
            },
        )
        with mock.patch(
            'nova.virt.images.privileged_qemu_img_info',
            return_value=SimpleNamespace(
                format_specific={'data': {'payload-offset': 4096}}
            ),
        ):
            result = pvs_events.receive(self.compute, self.context,
                                        self.instance, queued['id'])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([('sdb', 2 * 1024 ** 3 - 4096)], self.resizes)
        self.assertEqual(
            4096,
            result['phase_results']['compute_volume_extended']['output'][
                'payload_offset'
            ],
        )

    def test_existing_active_rule_is_reused_without_remote_write(self):
        self.share_http_peer(existing=True)
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        controller.create(request, uuids.instance, body={
                          'share': {'share_id': uuids.share}})
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual(0, sum(c[0] == 'POST' for c in self.http_calls))

    def other_share_mapping(self, host):
        db.instance_create(self.context, dict(uuid=uuids.other_instance,
            project_id='project', user_id='user', host=host, node='other',
            vm_state='stopped', task_state=None))
        objects.ShareMapping(
            self.context,
            uuid=uuids.other_mapping,
            instance_uuid=uuids.other_instance,
            share_id=uuids.share,
            status='inactive',
            tag='share',
            export_location='192.0.2.20:/share',
            share_proto='NFS').create()

    def test_known_same_host_user_retains_rule_and_removes_only_mapping(self):
        self.share_http_peer(existing=True)
        controller, request = self.deny_mapping()
        self.other_share_mapping('compute1')
        controller.delete(request, uuids.instance, uuids.share)
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual([], db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance))
        self.assertEqual(0, sum(c[0] == 'POST' for c in self.http_calls))

    def test_other_host_nfs_user_cannot_qualify_retained_principal(self):
        self.share_http_peer(existing=True)
        controller, request = self.deny_mapping()
        self.other_share_mapping('other-host')
        self.assertRaises(webob.exc.HTTPConflict, controller.delete,
                          request, uuids.instance, uuids.share)
        self.assertEqual('detaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual(0, sum(c[0] == 'POST' for c in self.http_calls))

    def test_default_unqualified_final_deny_remains_held_without_send(self):
        self.share_http_peer(existing=True)
        controller, request = self.deny_mapping()
        self.assertRaises(webob.exc.HTTPConflict, controller.delete,
                          request, uuids.instance, uuids.share)
        self.assertEqual('detaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual(0, sum(c[0] == 'POST' for c in self.http_calls))

    def test_rbd_extension_uses_no_host_rescan(self):
        from nova.compute import pvs_events
        queued = self.extension_peer(protocol='rbd')
        with mock.patch('os_brick.privileged.rootwrap.execute') as execute:
            result = pvs_events.receive(
                self.compute, self.context, self.instance, queued['id'])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([('sdb', 2 * 1024 ** 3)], self.resizes)
        execute.assert_not_called()

    def test_stopped_native_encrypted_extension_observes_offset_without_resize(
            self):
        from nova.compute import pvs_events
        queued = self.extension_peer(stopped=True)
        self.capacity -= 4096
        self.stub_out(
            'os_brick.encryptors.get_encryption_metadata',
            lambda *args: {
                'provider': 'luks',
                'control_location': 'front-end',
            },
        )
        with mock.patch(
            'nova.virt.images.privileged_qemu_img_info',
            return_value=SimpleNamespace(
                format_specific={'data': {'payload-offset': 4096}}
            ),
        ):
            result = pvs_events.receive(
                self.compute, self.context, self.instance, queued['id'])
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([], self.resizes)

    def installed_extension(self, protocol, timeout=False, frontend_serial=None, direct=False):
        from oslo_concurrency import processutils
        from nova.compute import pvs_events
        from nova.virt.libvirt import storage_adapters
        self.flags(volume_use_multipath=True, group='libvirt')
        queued = self.extension_peer(protocol=protocol, enqueue=not direct, frontend_serial=frontend_serial)
        if direct:
            queued = self.compute.extend_volume(self.context, self.instance, uuids.volume)
            self.assertEqual('waiting', queued['status'])
            self.assertEqual([], self.resizes)
        before_xml = self.extension_xml
        original = storage_adapters.volume_driver
        calls = []

        def factory(host, scope, connection):
            result = original(host, scope, connection)
            # Deterministic discovery peers only; installed connector extend,
            # LinuxSCSI rescan/size/reconfigure/resize bodies remain real.
            result.connector.get_volume_paths = lambda props: ['/dev/sda']
            scsi = result.connector._linuxscsi._helper
            scsi.find_multipath_device_path = lambda wwn: '/dev/dm-1'
            return result

        def execute(*cmd, **kwargs):
            self.assertFalse(self.wire.active)
            calls.append(cmd)
            self.assertEqual(1, kwargs['attempts'])
            self.assertTrue(kwargs['raise_timeout'])
            if cmd[0] == 'lsscsi':
                return '[1:0:0:1] disk FAKE VOLUME 1 /dev/sda', ''
            if cmd[:2] == ('blockdev', '--getsize64'):
                return str(2 * 1024 ** 3), ''
            if cmd[0].endswith('scsi_id'):
                return 'wwid', ''
            if cmd[:3] == ('multipathd', 'resize', 'map'):
                return ('timeout' if timeout else 'ok'), ''
            if cmd[0] == 'tee' or cmd[:2] == ('multipathd', 'reconfigure'):
                return '', ''
            self.fail('Unexpected native command %r' % (cmd,))

        with (
            mock.patch.object(
                storage_adapters, 'volume_driver', side_effect=factory
            ),
            mock.patch.object(
                storage_adapters.rootwrap, 'execute', side_effect=execute
            ),
            mock.patch.object(
                storage_adapters.linuxscsi.utils,
                'check_valid_device',
                return_value=True,
            ),
        ):
            if timeout:
                self.assertRaises(
                    processutils.ProcessExecutionError,
                    pvs_events.receive,
                    self.compute,
                    self.context,
                    self.instance,
                    queued['id'])
            else:
                result = pvs_events.receive(
                    self.compute, self.context, self.instance, queued['id'])
                self.assertEqual('succeeded', result['status'])
        self.assertEqual(
            1, sum(cmd[:3] == ('multipathd', 'resize', 'map') for cmd in calls)
        )
        self.assertEqual(1, sum(cmd[0] == 'tee' for cmd in calls))
        if timeout:
            self.assertEqual([], self.resizes)
            self.assertEqual(
                1,
                objects.BlockDeviceMapping.get_by_volume_and_instance(
                    self.context, uuids.volume, self.instance.uuid
                ).volume_size,
            )
        else:
            self.assertEqual([('sdb', 2 * 1024 ** 3)], self.resizes)
        self.assertEqual(before_xml, self.extension_xml)

    def _preserved_serial_extension(self, protocol):
        from nova.compute import pvs_events
        from oslo_serialization import jsonutils
        if protocol in ('iscsi', 'fibre_channel'):
            self.installed_extension(protocol, frontend_serial=uuids.old_volume, direct=True)
        else:
            self.extension_peer(protocol=protocol, enqueue=False, frontend_serial=uuids.old_volume)
            before = self.extension_xml
            queued = self.compute.extend_volume(self.context, self.instance, uuids.volume)
            self.assertEqual('waiting', queued['status'])
            self.assertEqual([], self.resizes)
            result = pvs_events.receive(self.compute, self.context, self.instance, queued['id'])
            self.assertEqual('succeeded', result['status'])
            self.assertEqual([('sdb', 2 * 1024 ** 3)], self.resizes)
            self.assertEqual(before, self.extension_xml)
        self.assertIn('<serial>%s</serial>' % uuids.old_volume, self.extension_xml)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(self.context, uuids.volume, self.instance.uuid)
        self.assertEqual(2, bdm.volume_size)
        self.assertEqual(uuids.volume, jsonutils.loads(bdm.connection_info)['serial'])
        # This is actual direct-manager/event routing with a post-swap-shaped
        # frontend, not an executed predecessor swap or migration lineage proof.

    def test_direct_nfs_extension_preserves_old_frontend_serial(self):
        self._preserved_serial_extension('nfs')

    def test_direct_rbd_extension_preserves_old_frontend_serial(self):
        self._preserved_serial_extension('rbd')

    def test_direct_fc_extension_preserves_old_frontend_serial(self):
        self._preserved_serial_extension('fibre_channel')

    def test_direct_iscsi_extension_preserves_old_frontend_serial(self):
        self._preserved_serial_extension('iscsi')

    def test_installed_iscsi_extension_body_has_one_rescan_and_resize(self):
        self.installed_extension('iscsi')

    def test_installed_fc_extension_body_has_one_rescan_and_resize(self):
        self.installed_extension('fibre_channel')

    def test_multipath_timeout_never_repeats_outer_resize_loop(self):
        self.installed_extension('iscsi', timeout=True)

    def record(self, token_id):
        return repository.get(
            self.context,
            token_id,
            instance_uuid=self.instance.uuid,
            project_id=self.instance.project_id)

    def test_extension_skip_does_not_save_size_or_resize(self):
        from nova.compute import pvs_events
        from nova.virt.libvirt import driver
        queued = self.extension_peer()
        with mock.patch.object(
            driver.LibvirtDriver, '_extend_volume', return_value=-1
        ):
            self.assertRaises(
                exception.DeviceMutationConflict,
                pvs_events.receive,
                self.compute,
                self.context,
                self.instance,
                queued['id'])
        self.assertEqual([], self.resizes)
        self.assertEqual(
            1,
            objects.BlockDeviceMapping.get_by_volume_and_instance(
                self.context, uuids.volume, self.instance.uuid
            ).volume_size,
        )
        self.assertEqual('UNKNOWN', self.record(queued['id'])['phases'][
            'compute_volume_extended']['state'])

    def test_lun_extension_is_held_before_native_work(self):
        from oslo_serialization import jsonutils
        from nova.compute import pvs_events
        from nova.virt.libvirt import device_mutation as descriptors
        queued = self.extension_peer(protocol='iscsi')
        # A new notification pins the actual LUN binding; the original disk
        # event is stale and cannot acquire authority for the changed BDM.
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, uuids.volume, self.instance.uuid)
        bdm.device_type = 'lun'
        bdm.save()
        pvs_events.receive(self.compute, self.context,
                           self.instance, queued['id'])
        self.extension_xml = self.extension_xml.replace(
            '<disk type="block" device="disk">',
            '<disk type="block" device="lun">')
        snap = descriptors.snapshot(self.extension_xml)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(
                models.InstanceLunTopology(
                    instance_uuid=self.instance.uuid,
                    revision=7,
                    machine=jsonutils.dumps(
                        dict(
                            snap['machine'],
                            pci_controllers=snap['pci_controllers'],
                            usb_controllers=snap['usb_controllers'])),
                    controllers='[]',
                    allocations='{}',
                    active_operation_id=None,
                    preserved_devices=jsonutils.dumps(
                        list(
                            snap['devices'].values()))))
        queued = pvs_events.enqueue_direct(self.compute, self.context,
            self.instance, 'volume-extended', uuids.volume)
        with mock.patch.object(
            self.compute.driver._host, 'get_guest'
        ) as native:
            self.assertRaises(
                exception.DeviceMutationUnsupported,
                pvs_events.receive,
                self.compute,
                self.context,
                self.instance,
                queued['id'])
        native.assert_not_called()
        record = self.record(queued['id'])
        self.assertEqual('needs_reconciliation', record['status'])
        self.assertEqual('pvs_event_unsupported', record['reason_code'])
        self.assertEqual({}, record['phases'])

    def external_encrypted_extension(self, oversize=False):
        from nova.compute import pvs_events
        from nova.virt.libvirt import storage_adapters
        queued = self.extension_peer()
        self.stub_out('os_brick.encryptors.get_encryption_metadata',
                      lambda *args: {'provider': 'luks2',
                                     'control_location': 'front-end',
                                     'encryption_key_id': uuids.key})
        key = SimpleNamespace(managed_type=lambda: 'symmetric',
                              get_encoded=lambda: b'synthetic-key')
        self.stub_out('nova.virt.libvirt.driver.key_manager.API',
                      lambda *args: SimpleNamespace(get=lambda *args: key))
        proof = dict(version=1, kind='crypt',
                     device_id=dict(rdev=1, dev=2, ino=3))
        calls = []

        def execute(*cmd, **kwargs):
            self.assertFalse(self.wire.active)
            calls.append(cmd)
            self.assertEqual(1, kwargs['attempts'])
            if cmd[:2] == ('cryptsetup', 'resize'):
                return '', ''
            if cmd[:2] == ('blockdev', '--getsize64'):
                return str(
                    3 * 1024 ** 3 if oversize else 2 * 1024 ** 3 - 4096), ''
            self.fail('Unexpected command %r' % (cmd,))
        with (
            mock.patch.object(
                storage_adapters.privileged,
                'inspect_encryption_mapping',
                return_value=proof,
            ) as inspect,
            mock.patch.object(
                storage_adapters.rootwrap, 'execute', side_effect=execute
            ),
        ):
            if oversize:
                self.assertRaises(
                    exception.DeviceMutationConflict,
                    pvs_events.receive,
                    self.compute,
                    self.context,
                    self.instance,
                    queued['id'])
            else:
                result = pvs_events.receive(
                    self.compute, self.context, self.instance, queued['id'])
                self.assertEqual('succeeded', result['status'])
        # select, before and after resize
        self.assertEqual(3, inspect.call_count)
        self.assertEqual([] if oversize else [
                         ('sdb', 2 * 1024 ** 3 - 4096)], self.resizes)
        self.assertEqual(
            1, sum(c[:2] == ('cryptsetup', 'resize') for c in calls))

    def test_external_encrypted_extension_rechecks_exact_mapping(self):
        self.external_encrypted_extension()

    def test_external_encrypted_invalid_capacity_never_resizes_guest(self):
        self.external_encrypted_extension(oversize=True)

    def test_nonterminal_untagged_events_have_no_effect_outcome(
        self,
    ):
        from nova.compute import pvs_events
        self.extension_peer()
        for name, status, tag in [
            ('volume-extended', 'in-progress', uuids.volume),
                ('network-vif-deleted', 'completed', None)]:
            event = objects.InstanceExternalEvent(
                self.context,
                instance_uuid=self.instance.uuid,
                name=name,
                status=status,
                tag=tag)
            with mock.patch.object(self.compute.volume_api, 'get') as cinder:
                record = pvs_events.enqueue(
                    self.compute, self.context, self.instance, event)
                result = pvs_events.receive(
                    self.compute, self.context, self.instance, record['id'])
            cinder.assert_not_called()
            self.assertEqual('stale', result['status'])
            self.assertEqual({}, result['phases'])
        self.assertEqual([], self.resizes)

    def test_completed_topology_extension_preserves_revision_and_devices(self):
        from oslo_serialization import jsonutils
        from nova.compute import pvs_events
        from nova.virt.libvirt import device_mutation as descriptors
        queued = self.extension_peer()
        snap = descriptors.snapshot(self.extension_xml)
        machine = dict(
            snap['machine'],
            pci_controllers=snap['pci_controllers'],
            usb_controllers=snap['usb_controllers'])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(
                models.InstanceLunTopology(
                    instance_uuid=self.instance.uuid,
                    revision=7,
                    machine=jsonutils.dumps(machine),
                    controllers='[]',
                    allocations='{}',
                    active_operation_id=None,
                    preserved_devices=jsonutils.dumps(
                        list(
                            snap['devices'].values()))))
        before = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, self.instance.uuid)
        result = pvs_events.receive(
            self.compute, self.context, self.instance, queued['id'])
        after = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, self.instance.uuid)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(before.revision, after.revision)
        self.assertEqual(before.preserved_devices, after.preserved_devices)

    def test_unsupported_encryption_is_held_before_host_extension(self):
        from nova.compute import pvs_events
        from nova.virt.libvirt import driver
        queued = self.extension_peer()
        self.stub_out('os_brick.encryptors.get_encryption_metadata',
                      lambda *args: {'provider': 'plain',
                                     'control_location': 'front-end'})
        with mock.patch.object(driver.LibvirtDriver, '_extend_volume') as host:
            self.assertRaises(
                exception.DeviceMutationUnsupported,
                pvs_events.receive,
                self.compute,
                self.context,
                self.instance,
                queued['id'])
        host.assert_not_called()
        self.assertEqual({}, self.record(queued['id'])['phases'])

    def test_invalid_encrypted_payload_offset_never_reaches_resize(self):
        from nova.compute import pvs_events
        queued = self.extension_peer()
        self.stub_out(
            'os_brick.encryptors.get_encryption_metadata',
            lambda *args: {
                'provider': 'luks',
                'control_location': 'front-end',
            },
        )
        with mock.patch(
            'nova.virt.images.privileged_qemu_img_info',
            return_value=SimpleNamespace(
                format_specific={'data': {'payload-offset': -4096}}
            ),
        ):
            self.assertRaises(
                exception.DeviceMutationConflict,
                pvs_events.receive,
                self.compute,
                self.context,
                self.instance,
                queued['id'])
        self.assertEqual([], self.resizes)

    def test_lost_create_id_retains_mapping_without_compensating_deny(self):
        proxy = self.share_http_peer()
        original = proxy.session.request

        def lose(url, method, **kwargs):
            response = original(url, method, **kwargs)
            if method == 'POST':
                raise TimeoutError('allow committed; returned ID lost')
            return response
        proxy.session.request = lose
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        self.assertRaises(
            webob.exc.HTTPInternalServerError,
            controller.create,
            request,
            uuids.instance,
            body={
                'share': {
                    'share_id': uuids.share}})
        self.assertEqual('attaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))
        self.assertFalse(self.denied)
        self.assertEqual('UNKNOWN', self.record(self.rows()[0].id)['phases'][
            'compute_share_allow']['state'])

    def test_replacement_rule_id_cannot_complete_allow(self):
        from oslo_serialization import jsonutils
        proxy = self.share_http_peer()
        original = proxy.session.request

        def replace(url, method, **kwargs):
            response = original(url, method, **kwargs)
            if method == 'GET' and url.endswith(uuids.rule):
                value = response.json()
                value['access']['id'] = uuids.replacement_rule
                response._content = jsonutils.dumps(value).encode()
            return response
        proxy.session.request = replace
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        self.assertRaises(webob.exc.HTTPConflict, controller.create,
            request, uuids.instance, body={'share': {'share_id': uuids.share}})
        self.assertEqual('attaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def test_share_receipt_commit_reply_loss_never_reexecutes_allow(self):
        from oslo_serialization import jsonutils
        self.share_http_peer()
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})

        def lose(context_data, method, payload, response):
            if jsonutils.loads(payload).get(
                    'objmethod') == 'complete_pvs_share':
                raise TimeoutError('committed share receipt reply lost')
        self.wire.after = lose
        self.assertRaises(
            webob.exc.HTTPInternalServerError,
            controller.create,
            request,
            uuids.instance,
            body={
                'share': {
                    'share_id': uuids.share}})
        self.wire.after = None
        record = self.record(self.rows()[0].id)
        self.assertEqual(
            'CONFIRMED', record['phases']['compute_share_allow']['state'])
        self.assertEqual('inactive', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        observed = pvs_mutation.receive(
            self.compute,
            self.context,
            self.instance,
            record['id'],
            record['handoff']['generation'],
            'share_allow')
        self.assertEqual(record, observed)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def test_pending_other_mapping_blocks_qualified_deny_before_send(self):
        self.share_http_peer(existing=True)
        controller, request = self.deny_mapping()
        self.qualify_nfs_host()
        self.other_share_mapping('compute1')
        db.share_mapping_update(
            self.context,
            uuids.other_mapping,
            uuids.other_instance,
            uuids.share,
            'detaching',
            'share',
            '192.0.2.20:/share',
            'NFS')
        self.assertRaises(webob.exc.HTTPConflict, controller.delete,
                          request, uuids.instance, uuids.share)
        self.assertEqual(0, sum(c[0] == 'POST' for c in self.http_calls))
        self.assertEqual('detaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)

    def test_external_controller_persists_before_http_success(self):
        from nova.api.openstack.compute import server_external_events
        from nova.compute import pvs_events
        self.lun()
        controller = server_external_events.ServerExternalEventsController()
        controller.compute_api = self.api
        request = fakes.HTTPRequest.blank(
            '', use_admin_context=True, version='2.93')
        self.api._pvs_mutation_transport.wake_pvs_events = (
            lambda *args: self.assertEqual('waiting', self.rows()[0].status)
        )
        body = {'events': [dict(server_uuid=self.instance.uuid,
            name='network-vif-deleted', tag=uuids.port, status='completed')]}
        with (
            mock.patch.object(
                controller,
                '_get_instances_all_cells',
                return_value={self.instance.uuid: self.instance},
            ),
            mock.patch.object(
                objects.InstanceMappingList, 'get_by_instance_uuids'
            ),
            mock.patch.object(
                pvs_events, 'cell_identity', return_value=uuids.cell
            ),
        ):
            response = controller.create(request, body=body)
        self.assertEqual(200, response._code)
        self.assertEqual('waiting', self.rows()[0].status)
        self.assertIsNone(self.rows()[0].owner_id)

    def test_preflight_unsupported_event_has_idempotent_no_effect_disposition(
            self):
        from nova.compute import pvs_events
        from nova.compute import device_mutation
        queued = self.extension_peer()
        self.stub_out('os_brick.encryptors.get_encryption_metadata',
                      lambda *args: {'provider': 'plain',
                                     'control_location': 'front-end'})
        self.assertRaises(
            exception.DeviceMutationUnsupported,
            pvs_events.receive,
            self.compute,
            self.context,
            self.instance,
            queued['id'])
        held = self.record(queued['id'])
        cancelled = repository.revoke_no_inflight(
            self.context,
            held['id'],
            expected_revision=held['revision'],
            expected_owner=device_mutation.owner(held),
            action_key=uuids.cancel)
        self.assertEqual('cancelled', cancelled['status'])
        self.assertEqual([], self.resizes)

    def test_boot_replacement_and_receipt_rollback_together(self):
        from nova.db.main import device_mutation as journal
        objects.InstanceBootDeviceList.replace(self.context, uuids.instance,
            [dict(device_type='network', device_id=uuids.port)])
        before = [row.uuid for row in self.boot_rows()]
        with mock.patch.object(
            journal, '_result', side_effect=RuntimeError('receipt fault')
        ):
            self.assertRaises(RuntimeError, self.api.set_instance_boot_order,
                              self.context, self.instance, [])
        self.assertEqual(before, [row.uuid for row in self.boot_rows()])
        self.assertEqual('NOT_SENT', self.record(self.rows()[0].id)['phases'][
            'boot_order_replace']['state'])

    def test_boot_local_commit_reply_loss_is_observable_without_replacement(
            self):
        from oslo_serialization import jsonutils
        from nova.compute import device_mutation
        objects.InstanceBootDeviceList.replace(self.context, uuids.instance,
            [dict(device_type='network', device_id=uuids.port)])

        def lose(context_data, method, payload, response):
            if jsonutils.loads(payload).get('objmethod') == 'apply_local':
                raise TimeoutError('local receipt committed')
        self.wire.after = lose
        self.assertRaises(TimeoutError, self.api.set_instance_boot_order,
                          self.context, self.instance, [])
        self.wire.after = None
        record = self.record(self.rows()[0].id)
        self.assertEqual([], self.boot_rows())
        self.assertEqual(
            'CONFIRMED', record['phases']['boot_order_replace']['state'])
        result = repository.finish(
            self.context,
            record['id'],
            expected_revision=record['revision'],
            owner=device_mutation.owner(record),
            outcome='succeeded',
            completion=record['phase_results']['boot_order_replace']['output'],
        )
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([], self.boot_rows())

    def test_completed_topology_boot_reset_changes_only_future_policy(self):
        from oslo_serialization import jsonutils
        from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
        from nova.virt.libvirt import device_mutation as descriptors
        snap = descriptors.snapshot(
            fixture.XML.replace(fixture.UUID, self.instance.uuid))
        machine = dict(
            snap['machine'],
            pci_controllers=snap['pci_controllers'],
            usb_controllers=snap['usb_controllers'])
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(
                models.InstanceLunTopology(
                    instance_uuid=self.instance.uuid,
                    revision=7,
                    machine=jsonutils.dumps(machine),
                    controllers='[]',
                    allocations='{}',
                    active_operation_id=None,
                    preserved_devices=jsonutils.dumps(
                        list(
                            snap['devices'].values()))))
        result, pending = self.api.set_instance_boot_order(
            self.context, self.instance, [])
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, self.instance.uuid)
        self.assertTrue(pending)
        self.assertEqual([], list(result))
        self.assertEqual(7, topology.revision)
        self.assertEqual(list(snap['devices'].values()),
                         topology.preserved_devices)

    def test_cephfs_allow_preserves_existing_shared_principal(self):
        self.share_http_peer(ceph=True)
        controller, request = self.share_controller()
        controller.manila.get = lambda *args: SimpleNamespace(
            id=uuids.share,
            status='available',
            share_proto='CEPHFS',
            export_location='mon:/share')
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        controller.create(request, uuids.instance, body={
                          'share': {'share_id': uuids.share}})
        self.assertEqual('inactive', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def test_error_instance_qualified_share_delete_is_supported(self):
        self.share_http_peer(existing=True)
        controller, request = self.deny_mapping()
        self.qualify_nfs_host()
        db.instance_update(self.context, uuids.instance, {'vm_state': 'error'})
        controller.delete(request, uuids.instance, uuids.share)
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual([], db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance))

    def test_event_history_is_bounded_and_marker_stays_vm_project_bound(self):
        from nova.compute import pvs_events
        first = self.extension_peer()
        pvs_events.receive(self.compute, self.context,
                           self.instance, first['id'])
        second = pvs_events.enqueue_direct(self.compute, self.context,
            self.instance, 'volume-extended', uuids.volume)
        page = objects.InstanceDeviceMutation.list_pvs_event_history(
            self.context, self.instance.uuid, 'project', limit=1)
        self.assertEqual(1, len(page))
        tail = objects.InstanceDeviceMutation.list_pvs_event_history(
            self.context,
            self.instance.uuid,
            'project',
            limit=1,
            after_id=page[0]['id'],
        )
        self.assertEqual({first['id'], second['id']}, {
                         page[0]['id'], tail[0]['id']})
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.list_pvs_event_history,
            self.context, self.instance.uuid, 'project', limit=1001)
        self.assertRaises(exception.DeviceMutationConflict,
            objects.InstanceDeviceMutation.list_pvs_event_history,
            self.context, self.instance.uuid, 'project', after_id=uuids.absent)

    def test_storage_factory_does_not_require_ordinary_record(self):
        from nova.virt.libvirt import storage_adapters

        class NativeControl:
            @property
            def snapshot(self):
                raise AssertionError(
                    'native control must not fabricate a mutation record')

            def check_native(self):
                pass

            def native_call(self, *args, **kwargs):
                raise AssertionError('factory must not execute native work')
        for protocol in ('iscsi', 'fibre_channel'):
            helper = storage_adapters.volume_driver(
                SimpleNamespace(), NativeControl(), dict(
                    driver_volume_type=protocol))
            self.assertIsNotNone(helper.connector)

    def test_share_host_change_preserves_invalidated_dispatched_mapping(self):
        proxy = self.share_http_peer()
        original = proxy.session.request
        changed = []

        def drift(url, method, **kwargs):
            response = original(url, method, **kwargs)
            if method == 'GET' and url.endswith(uuids.rule) and not changed:
                db.instance_update(self.context, uuids.instance, {
                                   'host': 'replacement'})
                changed.append(True)
            return response
        proxy.session.request = drift
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        self.assertRaises(webob.exc.HTTPConflict, controller.create,
            request, uuids.instance, body={'share': {'share_id': uuids.share}})
        self.assertEqual('attaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        record = self.record(self.rows()[0].id)
        self.assertEqual('needs_reconciliation', record['status'])
        self.assertEqual('instance_state_changed', record['reason_code'])
        self.assertEqual(
            'DISPATCHED', record['phases']['compute_share_allow']['state'])
        # Invalidated authority cannot rewrite even the pending evidence.
        # DISPATCHED remains an unresolved effect, never a no-inflight proof.
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def test_share_mapping_and_receipt_rollback_together(self):
        from nova.db.main import device_mutation as journal
        self.share_http_peer()
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        original = journal._result

        def fail(record, phase, *args, **kwargs):
            if phase == 'compute_share_allow':
                raise RuntimeError('receipt transaction fault')
            return original(record, phase, *args, **kwargs)
        with mock.patch.object(journal, '_result', side_effect=fail):
            self.assertRaises(
                webob.exc.HTTPInternalServerError,
                controller.create,
                request,
                uuids.instance,
                body={
                    'share': {
                        'share_id': uuids.share}})
        self.assertEqual('attaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual('UNKNOWN', self.record(self.rows()[0].id)['phases'][
            'compute_share_allow']['state'])
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def test_ceph_shared_nova_final_deny_stays_unqualified(self):
        self.share_http_peer(ceph=True)
        controller, request = self.share_controller()
        controller.manila.get = lambda *args: SimpleNamespace(
            id=uuids.share,
            status='available',
            share_proto='CEPHFS',
            export_location='mon:/share')
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        controller.create(request, uuids.instance, body={
                          'share': {'share_id': uuids.share}})
        self.assertRaises(webob.exc.HTTPConflict, controller.delete,
                          request, uuids.instance, uuids.share)
        self.assertEqual('detaching', db.share_mapping_get_by_instance_uuid(
            self.context, uuids.instance)[0].status)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))
        self.assertFalse(self.denied)

    def test_direct_extension_creates_action_then_executes_original_event(
        self,
    ):
        from nova.compute import pvs_events
        self.extension_peer(enqueue=False)
        self.assertIsNone(objects.InstanceAction.get_by_request_id(
            self.context, self.instance.uuid, self.context.request_id))
        record = self.compute.extend_volume(
            self.context, self.instance, uuids.volume)
        self.assertEqual('waiting', self.record(record['id'])['status'])
        self.assertEqual([], self.resizes)
        self.assertIsNone(objects.InstanceAction.get_by_request_id(
            self.context, self.instance.uuid, self.context.request_id))
        result = pvs_events.receive(
            self.compute, self.context, self.instance, record['id'])
        self.assertEqual('succeeded', result['status'])
        action = objects.InstanceAction.get_by_request_id(
            self.context, self.instance.uuid, self.context.request_id)
        events = objects.InstanceActionEventList.get_by_action(
            self.context, action.id)
        self.assertEqual(['compute_extend_volume'], [e.event for e in events])
        self.assertEqual(['Success'], [e.result for e in events])
        self.assertEqual(1, len(self.resizes))

    def test_direct_extension_under_active_lun_defers_action_and_native(
        self,
    ):
        from nova.compute import pvs_events
        self.extension_peer(enqueue=False)
        self.lun()
        record = self.compute.extend_volume(
            self.context, self.instance, uuids.volume)
        result = pvs_events.receive(
            self.compute, self.context, self.instance, record['id'])
        self.assertEqual('waiting', result['status'])
        self.assertIsNone(result['owner_id'])
        self.assertEqual([], self.resizes)
        self.assertIsNone(objects.InstanceAction.get_by_request_id(
            self.context, self.instance.uuid, self.context.request_id))

    def test_direct_extension_redelivery_after_unknown_never_replays_action(
            self):
        from nova.compute import pvs_events
        self.extension_peer(lost=True, enqueue=False)
        record = self.compute.extend_volume(
            self.context, self.instance, uuids.volume)
        self.assertRaises(TimeoutError, pvs_events.receive,
            self.compute, self.context, self.instance, record['id'])
        action = objects.InstanceAction.get_by_request_id(
            self.context, self.instance.uuid, self.context.request_id)
        before = list(objects.InstanceActionEventList.get_by_action(
            self.context, action.id))
        duplicate = self.compute.extend_volume(
            self.context, self.instance, uuids.volume)
        self.assertEqual(record['id'], duplicate['id'])
        pvs_events.receive(self.compute, self.context,
                           self.instance, duplicate['id'])
        after = list(objects.InstanceActionEventList.get_by_action(
            self.context, action.id))
        self.assertEqual([dict(e) for e in before], [dict(e) for e in after])
        self.assertEqual(1, len(self.resizes))

    def test_multi_host_nfs_allow_ignores_settled_other_host_mapping(self):
        self.share_http_peer()
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        self.other_share_mapping('other-host')
        controller.create(request, uuids.instance,
                          body={'share': {'share_id': uuids.share}})
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual(1, sum(c[0] == 'POST' for c in self.http_calls))

    def test_multi_host_nfs_reuse_ignores_settled_other_host_mapping(self):
        self.share_http_peer(existing=True)
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        self.other_share_mapping('other-host')
        controller.create(request, uuids.instance,
                          body={'share': {'share_id': uuids.share}})
        self.assertEqual('succeeded', self.rows()[0].status)
        self.assertEqual(0, sum(c[0] == 'POST' for c in self.http_calls))

    def test_share_allow_still_excludes_pending_same_rule_mapping(self):
        self.share_http_peer(existing=True)
        controller, request = self.share_controller()
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        self.other_share_mapping('compute1')
        db.share_mapping_update(
            self.context,
            uuids.other_mapping,
            uuids.other_instance,
            uuids.share,
            'attaching',
            'share',
            '192.0.2.20:/share',
            'NFS',
        )
        self.assertRaises(
            webob.exc.HTTPConflict,
            controller.create,
            request,
            uuids.instance,
            body={'share': {'share_id': uuids.share}},
        )
        self.assertEqual(0, sum(c[0] == 'POST' for c in self.http_calls))

    def ordinary_volume(self, volume_id):
        from nova.tests.unit.db.main import test_device_mutation as fixture
        from oslo_utils import uuidutils
        return repository.begin(
            self.context,
            uuidutils.generate_uuid(),
            instance_uuid=self.instance.uuid,
            project_id='project',
            kind='volume_attach',
            request=dict(
                fixture.REQUEST,
                volume_id=volume_id),
            admitted_host=self.instance.host,
            initial_owner=fixture.API_OWNER)[0]

    def admit_extension(self, queued):
        return objects.InstanceDeviceMutation.admit_pvs_event(
            self.context, queued['id'], queued['revision'],
            dict(id=uuids.receiver, host=self.instance.host), uuids.cell)

    def test_extension_admits_with_independent_existing_volume_operation(self):
        queued = self.extension_peer()
        ordinary = self.ordinary_volume(uuids.other_volume)
        admitted, won = self.admit_extension(queued)
        self.assertTrue(won)
        self.assertEqual({ordinary['id'], admitted['id']},
                         {row.id for row in self.rows()})

    def test_independent_volume_admits_after_extension_admission(self):
        queued = self.extension_peer()
        admitted, won = self.admit_extension(queued)
        self.assertTrue(won)
        ordinary = self.ordinary_volume(uuids.other_volume)
        self.assertEqual({ordinary['id'], admitted['id']},
                         {row.id for row in self.rows()})

    def test_extension_and_ordinary_volume_keep_same_resource_exclusion(self):
        queued = self.extension_peer()
        self.ordinary_volume(uuids.volume)
        observed, won = self.admit_extension(queued)
        self.assertFalse(won)
        self.assertEqual('waiting', observed['status'])

    def test_extension_excludes_later_same_volume_operation(self):
        queued = self.extension_peer()
        self.assertTrue(self.admit_extension(queued)[1])
        self.assertRaises(exception.DeviceMutationConflict,
                          self.ordinary_volume, uuids.volume)

    def test_unknown_extension_excludes_same_but_not_other_volume(self):
        from nova.compute import pvs_events
        queued = self.extension_peer(lost=True)
        self.assertRaises(TimeoutError, pvs_events.receive, self.compute,
                          self.context, self.instance, queued['id'])
        self.assertRaises(exception.DeviceMutationConflict,
                          self.ordinary_volume, uuids.volume)
        self.ordinary_volume(uuids.other_volume)
        self.assertRaises(exception.LunHotplugConflict, self.lun)

    def test_historical_unknown_share_survives_current_host_move(self):
        from nova.compute import pvs_contract
        from nova.db.main import pvs_mutation as share_db
        from nova.tests.unit.db.main import test_device_mutation as fixture
        self.test_lost_create_id_retains_mapping_without_compensating_deny()
        unknown = self.rows()[0]
        self.other_share_mapping('compute1')
        # Simulate stale local status repair and later placement; neither
        # changes the retained immutable UNKNOWN native intent/principal.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.ShareMapping).filter_by(
                instance_uuid=uuids.instance).update({'status': 'inactive'})
        db.instance_update(self.context, uuids.instance,
                           {'host': 'other-host'})
        db.instance_update(self.context, uuids.other_instance,
                           {'vm_state': 'stopped'})
        mapping = db.share_mapping_get_by_instance_uuid(
            self.context, uuids.other_instance)[0]
        request = dict(version=1, mapping=dict(
            pvs_contract.mapping_value(mapping), status='attaching'))
        other, unused = repository.begin(
            self.context,
            uuids.other_token,
            instance_uuid=uuids.other_instance,
            project_id='project',
            kind='share_allow',
            request=request,
            admitted_host='compute1',
            initial_owner=fixture.API_OWNER,
        )
        references = share_db.share_references(self.context, uuids.share,
                                               other['id'], mapping.uuid)
        self.assertEqual([unknown.id], references['unsettled'])

    def test_share_claims_are_per_share_and_boot_is_instance_wide(self):
        from nova.tests.unit.db.main import test_device_mutation as fixture
        db.instance_update(self.context, uuids.instance,
                           {'vm_state': 'stopped'})
        mapping = dict(uuid=uuids.mapping, instance_uuid=uuids.instance,
                       share_id=uuids.share, status='attaching', tag='share',
                       export_location='192.0.2.20:/share', share_proto='NFS')

        def begin(token, kind, request):
            return repository.begin(
                self.context,
                token,
                instance_uuid=uuids.instance,
                project_id='project',
                kind=kind,
                request=request,
                admitted_host='compute1',
                initial_owner=fixture.API_OWNER,
            )
        begin(uuids.token, 'share_allow', dict(version=1, mapping=mapping))
        other = dict(mapping, uuid=uuids.other_mapping, share_id=uuids.share2)
        begin(uuids.other_token, 'share_allow', dict(version=1, mapping=other))
        self.assertRaises(
            exception.DeviceMutationConflict,
            begin,
            uuids.third_token,
            'share_deny',
            dict(version=1, mapping=mapping),
        )
        self.assertRaises(
            exception.DeviceMutationConflict,
            begin,
            uuids.boot_token,
            'boot_order_replace',
            dict(version=1, order=[]),
        )

    def test_admin_reconcile_all_confirmed_boot_and_action_replay(self):
        from nova.compute import device_mutation_repository as repository
        with mock.patch.object(repository, 'finish',
                               side_effect=TimeoutError('before finish')):
            self.assertRaises(TimeoutError,
                              self.api.set_instance_boot_order, self.context,
                              self.instance, [])
        row = repository.list_open(
            self.context,
            instance_uuid=self.instance.uuid,
            project_id='project',
        )[0]
        self.assertTrue(hasattr(objects.InstanceDeviceMutation,
                                'reconcile_confirmed'))
        owner = dict(
            role=row['owner_role'],
            id=row['owner_id'],
            generation=row['owner_generation'],
            host=row['owner_host'],
        )
        obj = objects.InstanceDeviceMutation(self.context, id=row['id'])
        args = dict(expected_revision=row['revision'], expected_owner=owner,
                    action_key=uuids.admin_action)
        obj.reconcile_confirmed(**args)
        self.assertEqual('succeeded', obj.status)
        revision = obj.revision
        obj.reconcile_confirmed(**args)
        self.assertEqual(revision, obj.revision)
        self.assertRaises(
            exception.DeviceMutationConflict,
            obj.reconcile_confirmed,
            **dict(args, expected_revision=0),
        )

    def test_bounded_open_discovery_and_typed_event_lookup(self):
        from nova.compute import device_mutation_repository as repository
        from nova.compute import pvs_events
        first = self.extension_peer()
        other = pvs_events.enqueue_direct(
            self.compute,
            self.context,
            self.instance,
            'network-vif-deleted',
            uuids.other_port,
        )
        page = repository.list_open(
            self.context,
            instance_uuid=self.instance.uuid,
            project_id='project',
            limit=1,
        )
        self.assertEqual(1, len(page))
        tail = repository.list_open(
            self.context,
            instance_uuid=self.instance.uuid,
            project_id='project',
            limit=1,
            after_id=page[0]['id'],
        )
        self.assertEqual({first['id'], other['id']},
                         {page[0]['id'], tail[0]['id']})
        record = objects.InstanceDeviceMutation.get_event(
            self.context, first['id'], 'compute1')
        self.assertEqual(first['id'], record['id'])
        self.assertRaises(exception.DeviceMutationConflict,
                          objects.InstanceDeviceMutation.get_event,
                          self.context, first['id'], 'wrong-host')

    def test_gate_off_direct_extension_refuses_retained_waiting(self):
        queued = self.extension_peer()
        del self.compute._pvs_mutation_transport
        self.flags(device_mutation_enabled=False, group='compute')
        self.assertRaises(
            exception.DeviceMutationConflict,
            self.compute.extend_volume,
            self.context,
            self.instance,
            uuids.volume,
        )
        self.assertEqual(
            'waiting',
            repository.get(
                self.context,
                queued['id'],
                instance_uuid=uuids.instance,
                project_id='project',
            )['status'],
        )
        self.assertEqual([], self.resizes)

    def test_public_event_wake_uses_saved_scope_without_handoff(self):
        from nova.compute import rpcapi
        from nova.tests.unit.compute.test_device_mutation_wire import (
            SerializedComputeWire)
        queued = self.extension_peer()
        wire = SerializedComputeWire(self.compute)
        self.patch(rpcapi.ComputeAPI, 'router', property(lambda rpc: wire))
        rpc = object.__new__(rpcapi.ComputeAPI)
        rpc.wake_device_mutation_event(self.context, 'compute1', queued['id'])
        self.assertEqual([], self.resizes)
        result = wire.deliver(wire.queue[0])
        self.assertEqual('succeeded', result['status'])
        wire.deliver(wire.queue[0])
        self.assertEqual(1, len(self.resizes))
