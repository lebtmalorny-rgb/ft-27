# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

import copy
from unittest import mock

from lxml import etree
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
import webob

from nova.compute import lun_adoption
from nova.compute import lun_hotplug
from nova.db.main import api as db
from nova import objects
from nova import test
from nova.tests import fixtures
from nova.tests.unit.api.openstack import fakes
from nova.tests.unit.compute import test_lun_hotplug as local
from nova.tests.unit.compute import test_lun_hotplug_conductor as remote


class LunAdoptionIntegrationTest(local.LunExecutorFixture, test.TestCase):
    NUMBER_OF_CELLS = 2

    def setUp(self):
        super().setUp()
        self.useFixture(fixtures.RealPolicyFixture())
        self.context.roles = ['admin', 'member', 'reader']
        service = objects.Service.get_by_host_and_binary(
            self.context, 'compute1', 'nova-compute')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        self.flags(enable_lun_hotplug=False, group='compute')
        self.connected = True
        self.connector = dict(host='compute1', ip='192.0.2.11',
            wwpns=['5006016843e00abc'], wwnns=['5006016843e00abd'])
        self.driver.get_lun_connector.return_value = self.connector
        self.ci = dict(driver_volume_type='fibre_channel', serial=local.VOLUME,
            data=dict(target_wwn=['5006016843e00abc'], target_lun=7,
                      device_path='/dev/mapper/test-lun'))
        self.volume_api.volume.update(status='in-use', attachments=[dict(
            attachment_id=uuids.attachment, server_id=local.UUID)])
        self.volume_api.records[uuids.attachment] = dict(id=uuids.attachment,
            volume_id=local.VOLUME, instance=local.UUID, status='attached',
            attach_mode='rw', connector=self.connector,
            connection_info=copy.deepcopy(self.volume_api.connection))
        self.bdm = objects.BlockDeviceMapping(self.context,
            uuid=uuids.bdm, instance_uuid=local.UUID, volume_id=local.VOLUME,
            attachment_id=uuids.attachment, device_name='/dev/sdb',
            device_type='lun', disk_bus='scsi', source_type='volume',
            destination_type='volume', delete_on_termination=False,
            boot_index=-1, connection_info=jsonutils.dumps(self.ci))
        self.bdm.create()
        config = self.driver._get_volume_config(self.instance, self.ci, dict(
            type='lun', bus='scsi', dev='sdb', scsi_address=dict(
                controller=0, bus=0, target=0, unit=7)))
        node = config.format_dom()
        node.find('alias').set('name', 'generated-config')
        for scope in (0, 2):
            node.find('alias').set('name', 'generated-%s' % scope)
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '</devices>',
                etree.tostring(node, encoding='unicode') + '</devices>')

        def detach(xml, flags):
            target = etree.fromstring(xml.encode()).find('target').get('dev')
            key = 0 if flags == 1 else 2
            root = etree.fromstring(self.domain.xml[key].encode())
            for disk in root.findall('devices/disk'):
                if disk.find('target').get('dev') == target:
                    root.find('devices').remove(disk)
            self.domain.xml[key] = etree.tostring(root, encoding='unicode')
            self.events.append('detach_disk_' + ('live'
                if key == 0 else 'config'))
        self.domain.detachDeviceFlags = detach
        self.path = '/v2.1/servers/' + local.UUID + '/os-volume_lun_adoptions'
        self.stub_out('nova.compute.api.API.get', lambda *a,
            **k: self.instance)
        self.stub_out('nova.compute.rpcapi.ComputeAPI.require_lun_adoption',
            lambda api, context,
                instance: self.manager.require_lun_adoption(context))
        self.stub_out('nova.compute.rpcapi.ComputeAPI.preview_lun_adoption',
            lambda api, context, instance: self.manager.preview_lun_adoption(
                context, instance))
        self.stub_out('nova.compute.rpcapi.ComputeAPI.execute_lun_adoption',
            lambda api, context, token_id,
                instance: self.manager.execute_lun_adoption(
                context, token_id, instance))

    def http(self, method='GET', suffix='/preview', body=None,
        key=uuids.adopt):
        req = webob.Request.blank(self.path + suffix)
        req.method = method
        req.headers['OpenStack-API-Version'] = 'compute 2.108'
        req.headers['Idempotency-Key'] = key
        if body is not None:
            req.content_type = 'application/json'
            req.body = jsonutils.dump_as_bytes(body)
        return req.get_response(fakes.wsgi_app_v21(
            fake_auth_context=self.context))

    def test_actual_uefi_adoption_provider_and_detach(self):
        from nova.tests.unit.virt.libvirt import lun_initial_firmware_peer
        from nova.tests.unit.virt.libvirt import test_lun_firmware_observer
        from nova.virt.libvirt import lun_boot
        from nova.conductor import rpcapi
        self.fixture_instance_values({'node': 'node1', 'compute_id': None})
        self.instance.node = 'node1'
        self.instance.obj_reset_changes()
        self.flags(lun_firmware_observer_enabled=True, group='libvirt')
        sample, unused = test_lun_firmware_observer.ObserverTest.fixture(self)
        for scope, xml in self.domain.xml.items():
            root = etree.fromstring(xml.encode())
            boot = lun_boot.observe(root)
            boot['os'].update(sample['topology']['machine']['boot']['os'])
            lun_boot.apply(root, boot)
            features = etree.SubElement(root, 'features')
            etree.SubElement(features, 'smm', state='on')
            etree.SubElement(root.find('devices'), 'emulator').text = (
                '/usr/bin/qemu-system-x86_64')
            self.domain.xml[scope] = etree.tostring(root).decode()
        wire = remote.ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=wire):
            indirection = rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
                      indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        with lun_initial_firmware_peer.peer(self, self.instance, self.domain,
                'pc-i440fx-8.2') as (state, files):
            before = files['/var/lib/libvirt/nvram/guest.fd']
            self.test_http_adopt_receipt_and_first_normal_detach()
            self.assertEqual(['lun_adoption'], state['purposes'])
            self.assertEqual(before, files['/var/lib/libvirt/nvram/guest.fd'])

    def test_initial_adoption_rejects_unqualified_restore_flavor(self):
        instance = objects.Instance.get_by_uuid(
            self.context, local.UUID, expected_attrs=['flavor'])
        flavor = instance.flavor.obj_clone()
        flavor.extra_specs = dict(flavor.extra_specs, **{'resources:VGPU': '1'})
        instance.flavor = flavor
        instance.save()
        response = self.http()
        self.assertEqual(200, response.status_int)
        preview = response.json['lunAdoptionPreview']
        body = {'lunAdoption': {k: preview[k] for k in
                ('version', 'inventory_digest', 'expected_revision')}}
        self.assertEqual(202, self.http('POST', '', body).status_int)
        status = self.http(suffix='/' + uuids.adopt)
        self.assertEqual('cancelled', status.json['lunAdoption']['status'])
        self.assertEqual([], self.events)

    def test_old_service_cannot_bypass_adoption_capability(self):
        from nova import exception
        service = objects.Service.get_by_host_and_binary(self.context,
            'compute1', 'nova-compute')
        # Seed an externally old service, not a compute-side operation. OVO
        # save correctly refuses this downgrade; restore the DB ban before
        # the adoption qualifier runs in the conductor-bound variant.
        with mock.patch.object(db, 'DISABLE_DB_ACCESS', False):
            db.service_update(self.context, service.id, {'version': 80})
        self.assertRaises(exception.LunHotplugUnsupported,
            lun_adoption.qualify, self.manager, self.context)
        self.assertEqual([], self.events)

    def test_missing_firmware_provider_cannot_publish_adoption(self):
        from nova import exception
        for scope, xml in self.domain.xml.items():
            self.domain.xml[scope] = xml.replace('</os>',
                '<loader readonly="yes" type="pflash">'
                '/usr/share/OVMF/CODE.fd</loader></os>')
        preview = self.http().json['lunAdoptionPreview']
        self.assertTrue(preview['eligible'])
        response = self.http('POST', '', {'lunAdoption': {k: preview[k]
            for k in ('version', 'inventory_digest', 'expected_revision')}})
        self.assertEqual(202, response.status_int, response.text)
        self.assertEqual('cancelled', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        self.assertRaises(exception.LunHotplugNotFound,
            objects.InstanceLunTopology.get_by_instance_uuid,
            self.context, local.UUID)
        self.assertEqual([], self.events)

    def test_http_adopt_receipt_and_first_normal_detach(self):
        before = dict(self.bdm)
        response = self.http()
        self.assertEqual(200, response.status_int, response.text)
        preview = response.json['lunAdoptionPreview']
        self.assertTrue(preview['eligible'], preview)
        self.assertIsNone(preview['expected_revision'])
        body = {'lunAdoption': {k: preview[k] for k in
                               ('version', 'inventory_digest',
                                   'expected_revision')}}

        def unexpected_disposal(*args, **kwargs):
            import traceback
            traceback.print_exc()
            raise AssertionError(traceback.format_exc())
        with mock.patch.object(objects.InstanceDeviceMutation,
                'adoption_dispose', side_effect=unexpected_disposal):
            response = self.http('POST', '', body)
        self.assertEqual(202, response.status_int, response.text)
        status = self.http(suffix='/' + uuids.adopt)
        self.assertEqual('succeeded',
            status.json['lunAdoption']['status'], status.text)
        self.assertEqual([], self.events)
        current = objects.BlockDeviceMapping.get_by_volume_and_instance(
            self.context, local.VOLUME, local.UUID)
        self.assertEqual(before['connection_info'], current.connection_info)
        self.assertEqual(before['device_name'], current.device_name)
        self.assertEqual(before['device_type'], current.device_type)
        self.assertNotIn('/dev/', response.text + status.text)
        self.assertNotIn('wwid', response.text + status.text)
        self.assertNotIn('adoption_source', response.text + status.text)
        self.assertNotIn('candidate', response.text + status.text)
        operation, unused = objects.VolumeHotplugOperation.admit(self.context,
            local.UUID, 'project', local.VOLUME, 'detach', {'version': 1},
            uuids.detach, 'compute1', 'volume_hotplug')
        self.flags(lun_hotplug_allowed_volume_type_ids=[], group='compute')
        lun_hotplug.Executor(self.manager).execute(self.context, operation.id,
                                                  self.instance)
        result = objects.VolumeHotplugOperation.get_by_id(self.context,
            operation.id)
        self.assertEqual('succeeded', result.status)
        self.assertEqual(['detach_disk_live', 'detach_disk_config',
                          'disconnect', 'attachment_delete'], self.events)
        replay = self.http('POST', '', body)
        self.assertEqual(202, replay.status_int, replay.text)
        self.assertEqual(1, self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['topology_revision'])

    def test_root_adoption_succeeds_but_journal_detach_refuses(self):
        # This source boots its LUN; it has no second unbound local root.
        self.fixture_instance_values({'root_device_name': '/dev/sdb'})
        self.instance.root_device_name = '/dev/sdb'
        for scope, xml in self.domain.xml.items():
            root = etree.fromstring(xml.encode())
            for disk in root.findall('./devices/disk'):
                if disk.find('target').get('dev') == 'sda':
                    root.find('devices').remove(disk)
            self.domain.xml[scope] = etree.tostring(root).decode()
        self.bdm.boot_index = 0
        self.bdm.save()
        preview = self.http().json['lunAdoptionPreview']
        self.assertTrue(preview['eligible'])
        response = self.http('POST', '', {'lunAdoption': {k: preview[k]
            for k in ('version', 'inventory_digest', 'expected_revision')}})
        self.assertEqual(202, response.status_int, response.text)
        self.assertEqual('succeeded', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        from nova import exception
        self.assertRaises(exception.LunHotplugConflict,
            objects.VolumeHotplugOperation.admit, self.context,
            local.UUID, 'project', local.VOLUME, 'detach', {'version': 1},
            uuids.detach, 'compute1', 'volume_hotplug')
        self.assertEqual([], self.events)

    def test_root_rebind_after_admission_refused_at_executor(self):
        preview = self.http().json['lunAdoptionPreview']
        self.http('POST', '', {'lunAdoption': {k: preview[k]
            for k in ('version', 'inventory_digest', 'expected_revision')}})
        operation, unused = objects.VolumeHotplugOperation.admit(self.context,
            local.UUID, 'project', local.VOLUME, 'detach', {'version': 1},
            uuids.detach, 'compute1', 'volume_hotplug')
        self.bdm.boot_index = 0
        self.bdm.save()
        lun_hotplug.Executor(self.manager).execute(self.context, operation.id,
                                                  self.instance)
        result = objects.VolumeHotplugOperation.get_by_id(self.context,
            operation.id)
        self.assertEqual('failed', result.status)
        self.assertEqual([], self.events)

    def test_adopted_existing_startup_and_connected_sources(self):
        from types import SimpleNamespace
        from nova.compute import lun_startup
        candidate = lun_adoption.inventory(self.manager, self.context,
            self.instance)
        topology = candidate['topology']
        bindings = candidate['snapshot']['bindings']
        session = SimpleNamespace(context=self.context, topology=topology,
            bindings=bindings, record=dict(request=dict(topology=topology,
            bindings=bindings), phase_results={
                'connect:' + b['uuid']: {'output': {'connection_info': b[
                    'connection_info']}}
                for b in bindings}))
        guest = lun_startup.validate_existing(self.driver, self.instance,
            session)
        self.assertIsNotNone(guest)
        lun_startup.validate_connected_sources(guest, session)
        self.assertEqual([], self.events)

    def test_preview_digest_ignores_generated_alias_and_numeric_xml_spelling(
        self):
        first = self.http().json['lunAdoptionPreview']
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                'generated-', 'other-runtime-').replace('slot="0x05"',
                    'slot="5"')
        second = self.http().json['lunAdoptionPreview']
        self.assertEqual(first['inventory_digest'], second['inventory_digest'])
        self.assertEqual([], self.events)

    def test_post_commit_response_loss_replays_without_new_inventory(self):
        import oslo_messaging
        preview = self.http().json['lunAdoptionPreview']
        body = {'lunAdoption': {k: preview[k] for k in
                               ('version', 'inventory_digest',
                                   'expected_revision')}}
        original = objects.InstanceDeviceMutation.adoption_commit

        def committed(*args):
            original(*args)
            raise oslo_messaging.MessagingTimeout()
        with mock.patch.object(objects.InstanceDeviceMutation,
            'adoption_commit',
                               side_effect=committed):
            response = self.http('POST', '', body)
        self.assertEqual(202, response.status_int, response.text)
        with mock.patch.object(self.volume_api, 'get_lun_volume',
                               side_effect=AssertionError(
                                   'replay recollected inventory')):
            self.assertEqual(202, self.http('POST', '', body).status_int)
            self.assertEqual('succeeded',
                self.http(suffix='/' + uuids.adopt).json[
                'lunAdoption']['status'])
        self.assertEqual([], self.events)

    def test_changed_digest_refuses_complete_inventory_without_publication(
        self):
        preview = self.http().json['lunAdoptionPreview']
        preview['inventory_digest'] = 'sha256:' + '0' * 64
        response = self.http('POST', '',
            {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}})
        self.assertEqual(202, response.status_int, response.text)
        self.assertEqual('cancelled', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        from nova import exception
        self.assertRaises(exception.LunHotplugNotFound,
            objects.InstanceLunTopology.get_by_instance_uuid,
                self.context, local.UUID)
        self.assertEqual([], self.events)

    def test_missing_attachment_retention_and_stale_binding_are_ineligible(
        self):
        for values in (dict(attachment_id=None),
            dict(delete_on_termination=True),
                       dict(disk_bus='virtio')):
            original = {key: getattr(self.bdm, key) for key in values}
            for key, value in values.items():
                setattr(self.bdm, key, value)
            self.bdm.save()
            result = self.http()
            self.assertEqual(200, result.status_int, result.text)
            self.assertFalse(result.json['lunAdoptionPreview']['eligible'])
            self.assertIsNone(result.json['lunAdoptionPreview'][
                'inventory_digest'])
            for key, value in original.items():
                setattr(self.bdm, key, value)
            self.bdm.save()
        self.assertEqual([], self.events)

    def test_contradictory_protected_wwid_is_ineligible(self):
        ci = copy.deepcopy(self.ci)
        ci['data']['multipath_id'] = '3' + '9' * 32
        self.bdm.connection_info = jsonutils.dumps(ci)
        self.bdm.save()
        result = self.http()
        self.assertEqual(200, result.status_int, result.text)
        self.assertFalse(result.json['lunAdoptionPreview']['eligible'])
        self.assertEqual([], self.events)

    def test_transient_inventory_error_returns_safe_unavailable(self):
        with mock.patch.object(self.volume_api, 'get_lun_volume',
                               side_effect=RuntimeError('SECRET-path')):
            result = self.http()
        self.assertEqual(503, result.status_int, result.text)
        self.assertNotIn('SECRET', result.text)
        self.assertEqual([], self.events)

    def test_wrong_owner_and_duplicate_attachment_are_ineligible(self):
        original = copy.deepcopy(self.volume_api.records[uuids.attachment])
        for key, value in (('instance', uuids.other),
                           ('status', 'attaching'), ('volume_id',
                               uuids.other)):
            self.volume_api.records[uuids.attachment][key] = value
            result = self.http()
            self.assertEqual(200, result.status_int, result.text)
            self.assertFalse(result.json['lunAdoptionPreview']['eligible'])
            self.volume_api.records[uuids.attachment] = copy.deepcopy(original)
        self.volume_api.records[uuids.duplicate] = dict(original,
            id=uuids.duplicate)
        self.assertFalse(self.http().json['lunAdoptionPreview']['eligible'])
        self.assertEqual([], self.events)

    def test_type_policy_returns_explicit_ineligibility_without_accept_digest(
        self):
        self.flags(lun_hotplug_allowed_volume_type_ids=[], group='compute')
        result = self.http().json['lunAdoptionPreview']
        self.assertFalse(result['eligible'])
        self.assertIsNone(result['inventory_digest'])
        self.assertEqual(['volume_type_ineligible'], result['reason_codes'])

    def test_iscsi_adoption_uses_protected_mapping_and_readonly_connector(
        self):
        from nova.virt.libvirt import lun_hotplug as native
        ci = dict(driver_volume_type='iscsi', serial=local.VOLUME, data=dict(
            target_iqn='iqn.2026-01.example:target', target_lun=7,
            target_portal='192.0.2.20:3260',
            device_path='/dev/mapper/test-lun'))
        connector = dict(host='compute1', ip='192.0.2.11',
                         initiator='iqn.2026-01.example:initiator')
        self.driver.get_lun_connector.return_value = connector
        self.bdm.connection_info = jsonutils.dumps(ci)
        self.bdm.save()
        record = self.volume_api.records[uuids.attachment]
        record['connector'] = connector
        record['connection_info'] = dict(ci['data'],
            driver_volume_type='iscsi')
        expected = native.connection_identity(ci)

        def inspect(path, authorization, saved_wwid=None):
            self.assertEqual('/dev/mapper/test-lun', path)
            self.assertEqual(expected, authorization)
            return dict(expected, wwid=local.native_test.WWID, multipath=True)
        self.stub_out(
            'nova.virt.libvirt.lun_hotplug.identity.inspect_device', inspect)
        preview = self.http().json['lunAdoptionPreview']
        self.assertTrue(preview['eligible'], preview)
        body = {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}}
        self.assertEqual(202, self.http('POST', '', body).status_int)
        self.assertEqual('succeeded', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        self.driver.get_volume_connector.assert_not_called()
        self.assertEqual([], self.events)

    def test_paused_inventory_excludes_ordinary_lun_and_startup_writers(self):
        from nova import exception
        from nova.tests.unit.db.main import test_device_mutation
        original = self.volume_api.get_lun_volume
        preview = self.http().json['lunAdoptionPreview']
        body = {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}}
        attempts = []

        def read(context, volume_id):
            from oslo_db import exception as db_exception
            self.assertRaises(db_exception.NoEngineContextEstablished,
                              lambda: context.session)
            self.assertRaises(exception.DeviceMutationConflict,
                objects.InstanceDeviceMutation.begin, context, uuids.race,
                instance_uuid=local.UUID, project_id='project',
                kind='volume_attach', request=test_device_mutation.REQUEST,
                admitted_host='compute1',
                initial_owner=test_device_mutation.API_OWNER)
            self.assertRaises(exception.LunHotplugConflict,
                objects.VolumeHotplugOperation.admit, context, local.UUID,
                'project', uuids.other, 'attach', {}, uuids.race,
                'compute1', 'volume_hotplug')
            self.assertRaises(exception.DeviceMutationConflict,
                objects.InstanceDeviceMutation.startup_admit, context,
                uuids.startup, local.UUID, 'project', 'compute1',
                'startup-worker', 'startup', True)
            attempts.append(True)
            return original(context, volume_id)
        with mock.patch.object(self.volume_api, 'get_lun_volume',
            side_effect=read):
            self.assertEqual(202, self.http('POST', '', body).status_int)
        self.assertTrue(attempts)
        self.assertEqual('succeeded', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        self.assertEqual([], self.events)

    def test_lost_initial_rpc_remains_pending_and_disposal_blocks_late_worker(
        self):
        import oslo_messaging
        from nova.compute import rpcapi
        preview = self.http().json['lunAdoptionPreview']
        body = {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}}
        with mock.patch.object(rpcapi.ComputeAPI, 'execute_lun_adoption',
                               side_effect=oslo_messaging.MessagingTimeout()):
            response = self.http('POST', '', body)
        self.assertEqual(202, response.status_int, response.text)
        with mock.patch.object(self.volume_api, 'get_lun_volume',
                               side_effect=AssertionError(
                                   'status is read-only')):
            self.assertEqual('open', self.http(suffix='/' + uuids.adopt).json[
                'lunAdoption']['status'])
        row = objects.InstanceDeviceMutation.get(self.context, uuids.adopt,
            instance_uuid=local.UUID, project_id='project')
        owner = dict(role=row.owner_role, id=row.owner_id,
                     generation=row.owner_generation, host=row.owner_host)
        objects.InstanceDeviceMutation.adoption_dispose(self.context, row.id,
            row.revision, owner, uuids.dispose)
        self.manager.execute_lun_adoption(self.context, row.id, self.instance)
        self.assertEqual([], self.events)

    def test_cinder_declared_wwid_cannot_contradict_whole_device(self):
        self.volume_api.records[uuids.attachment]['connection_info'][
            'multipath_id'] = '3' + '9' * 32
        preview = self.http().json['lunAdoptionPreview']
        self.assertFalse(preview['eligible'])
        self.assertEqual([], self.events)

    def test_same_wwid_authorized_alternate_path_is_accepted(self):
        from nova.virt.libvirt import lun_hotplug as native
        ci = copy.deepcopy(self.ci)
        ci['data'].update(device_path='/dev/disk/by-id/accepted-lun',
                          multipath_id=local.native_test.WWID)
        self.bdm.connection_info = jsonutils.dumps(ci)
        self.bdm.save()
        self.volume_api.records[uuids.attachment]['connection_info'][
            'multipath_id'] = local.native_test.WWID
        seen = []

        def inspect(path, authorization, saved_wwid=None):
            seen.append((path, saved_wwid))
            self.assertIn(path, ('/dev/disk/by-id/accepted-lun',
                                 '/dev/mapper/test-lun'))
            return self.inspect('/dev/mapper/test-lun', authorization,
                                saved_wwid)
        with mock.patch.object(native.identity, 'inspect_device', inspect):
            preview = self.http().json['lunAdoptionPreview']
            self.assertTrue(preview['eligible'])
            body = {'lunAdoption': {k: preview[k] for k in
                ('version', 'inventory_digest', 'expected_revision')}}
            self.assertEqual(202, self.http('POST', '', body).status_int)
        self.assertIn(('/dev/disk/by-id/accepted-lun', local.native_test.WWID),
                      seen)
        self.assertEqual('succeeded', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        self.assertEqual([], self.events)

    def test_boot_publication_roundtrip_and_readiness_rejects_drift(self):
        from nova import exception
        from nova.virt.libvirt import lun_topology
        firmware = '<boot dev="network"/>'
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '</os>', firmware + '</os>')
        preview = self.http().json['lunAdoptionPreview']
        self.assertTrue(preview['eligible'])
        self.assertNotIn('/private', str(preview))
        body = {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}}
        self.assertEqual(202, self.http('POST', '', body).status_int)
        self.assertNotIn('/private',
                         self.http(suffix='/' + uuids.adopt).text)
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, local.UUID)
        restored = objects.InstanceLunTopology.obj_from_primitive(
            topology.obj_to_primitive(), self.context)
        self.assertEqual(['network'],
                         restored.machine['boot']['os']['boot'])
        xml = lun_topology.saved_frontend(dict(restored), [dict(self.bdm)])
        self.assertIn('dev="network"', xml)
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                'dev="network"', 'dev="hd"')
        self.assertRaises(exception.LunHotplugConflict,
            self.driver.get_lun_hotplug_adapter(self.instance).readiness,
            dict(restored))
        self.assertEqual([], self.events)

    def test_current_device_boot_order_digest_is_semantic_and_bound_to_bdm(
            self):
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '<target dev="sdb"', '<boot order="2"/><target dev="sdb"')
        first = lun_adoption.inventory(self.manager, self.context,
                                       self.instance)
        self.assertEqual({'uuid': self.bdm.uuid, 'volume_id': local.VOLUME},
                         first['topology']['machine']['boot']['bindings'][
                             'disk:sdb'])
        from nova.compute import lun_adoption_contract as contract
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                'order="2"', 'order="02"')
        second = lun_adoption.inventory(self.manager, self.context,
                                       self.instance)
        self.assertEqual(contract.digest(first), contract.digest(second))
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                'order="02"', 'order="3"')
        third = lun_adoption.inventory(self.manager, self.context,
                                       self.instance)
        self.assertNotEqual(contract.digest(first), contract.digest(third))
        self.assertEqual([], self.events)

    def test_boot_ordered_detach_atomically_preserves_remaining_boot(self):
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '<target dev="sdb"', '<boot order="2"/><target dev="sdb"'
            ).replace('<target dev="sda"',
                '<boot order="1"/><target dev="sda"').replace(
                '<mac address=', '<boot order="3"/><mac address=')
        candidate = lun_adoption.inventory(self.manager, self.context,
                                           self.instance)
        before = copy.deepcopy(candidate['topology']['machine'])
        self.test_http_adopt_receipt_and_first_normal_detach()
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, local.UUID)
        before['boot']['devices'] = [d for d in before['boot']['devices']
                                     if d['identity'] != 'disk:sdb']
        del before['boot']['bindings']['disk:sdb']
        self.assertEqual(before, topology.machine)
        self.assertEqual({}, topology.allocations)
        self.assertEqual(candidate['topology']['controllers'],
                         topology.controllers)
        result = objects.VolumeHotplugOperation.get_replay(
            self.context, local.UUID, 'project', local.VOLUME, 'detach',
            {'version': 1}, uuids.detach)
        self.assertEqual('CONFIRMED', result.phases['allocation_release'])
        self.assertIsNone(topology.active_operation_id)

    def fixture_instance_values(self, values):
        # Keep normal object indirection active in the conductor-bound tests.
        instance = objects.Instance.get_by_uuid(self.context, local.UUID)
        for name, value in values.items():
            setattr(instance, name, value)
        instance.save()

    def local_boot_root(self):
        self.fixture_instance_values({'image_ref': uuids.root_image})
        self.instance.image_ref = uuids.root_image
        root = objects.BlockDeviceMapping(self.context,
            uuid=uuids.root_bdm, instance_uuid=local.UUID,
            image_id=uuids.root_image, volume_id=None, attachment_id=None,
            device_name='/dev/sda', device_type='disk', disk_bus='scsi',
            source_type='image', destination_type='local', boot_index=0,
            delete_on_termination=True, connection_info=None)
        root.create()
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '<target dev="sda"', '<boot order="1"/><target dev="sda"')
        return root

    def test_local_image_root_boot_publishes_and_restores(self):
        from nova.virt.libvirt import lun_topology
        root_bdm = self.local_boot_root()
        preview = self.http().json['lunAdoptionPreview']
        self.assertTrue(preview['eligible'])
        body = {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}}
        self.assertEqual(202, self.http('POST', '', body).status_int)
        self.assertEqual('succeeded', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        saved = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, local.UUID)
        saved = objects.InstanceLunTopology.obj_from_primitive(
            saved.obj_to_primitive(), self.context)
        association = saved.machine['boot']['bindings']['disk:sda']
        self.assertEqual(root_bdm.uuid, association['uuid'])
        self.assertIsNone(association['volume_id'])
        self.assertEqual('image', association['source_type'])
        self.assertEqual('local', association['destination_type'])
        from nova.compute import lun_startup
        from nova.compute import storage_contract
        all_bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, local.UUID)
        synthetic = lun_topology.saved_frontend(dict(saved),
            [storage_contract.bdm_binding(b) for b in all_bdms])
        self.assertIn('order="1"', synthetic)
        session = lun_startup.Session(self.context, self.instance,
                                      'compute1', 'startup')
        owned = session.instance()
        self.assertIsNotNone(lun_startup.validate_existing(
            self.driver, owned, session))
        restored = lun_topology.restore_xml(self.domain.xml[2], dict(saved))
        self.assertEqual('1', etree.fromstring(restored.encode()).find(
            './devices/disk/target[@dev="sda"]/../boot').get('order'))
        self.assertEqual([], self.events)

    def test_supported_nvram_and_timeout_spellings_have_same_digest(self):
        firmware = ('<loader readonly="yes" type="pflash">/fw/OVMF</loader>'
                    '<nvram template="/fw/VARS">/instance/vars</nvram>'
                    '<bios rebootTimeout="12"/><bootmenu enable="yes" '
                    'timeout="3"/>')
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '</os>', firmware + '</os>')
        first = self.http().json['lunAdoptionPreview']['inventory_digest']
        self.assertIsNotNone(first)
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '<nvram ', '<nvram type="file" ').replace(
                'rebootTimeout="12"', 'rebootTimeout="012"').replace(
                'timeout="3"', 'timeout="03"')
        second = self.http().json['lunAdoptionPreview']['inventory_digest']
        self.assertEqual(first, second)
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                'timeout="03"', 'timeout="4"')
        third = self.http().json['lunAdoptionPreview']['inventory_digest']
        self.assertNotEqual(second, third)
        self.assertIsNotNone(third)
        self.assertEqual([], self.events)

    def test_sealed_release_cannot_edit_remaining_boot_order(self):
        self.reject_release_edit('order')

    def test_sealed_release_cannot_edit_firmware(self):
        self.reject_release_edit('firmware')

    def reject_release_edit(self, change):
        from nova.compute import lun_hotplug_repository as repository
        from nova import exception
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '<target dev="sdb"', '<boot order="2"/><target dev="sdb"'
            ).replace('<target dev="sda"',
                      '<boot order="1"/><target dev="sda"')
        preview = self.http().json['lunAdoptionPreview']
        self.http('POST', '', {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}})
        operation, unused = objects.VolumeHotplugOperation.admit(self.context,
            local.UUID, 'project', local.VOLUME, 'detach', {'version': 1},
            uuids.detach, 'compute1', 'volume_hotplug')
        seal, write = repository.seal_native_intent, repository.write_detach
        rejected = []

        def altered(context, operation_id, revision, phase, payload, owner):
            if phase == 'allocation_release':
                payload = copy.deepcopy(payload)
                boot = payload['arguments']['after']['machine']['boot']
                if change == 'order':
                    boot['devices'][0]['order'] = 4
                else:
                    boot['os']['bios'] = {'useserial': 'yes'}
            return seal(context, operation_id, revision, phase, payload, owner)

        def guarded(context, operation_id, revision, phase, owner):
            if phase != 'allocation_release':
                return write(context, operation_id, revision, phase, owner)
            before = repository.get_topology(context, local.UUID)
            self.assertRaises(exception.LunHotplugConflict, write, context,
                operation_id, revision, phase, owner)
            self.assertEqual(before, repository.get_topology(context,
                                                             local.UUID))
            self.assertEqual(revision,
                repository.get_operation(context, operation_id)['revision'])
            rejected.append(phase)
            raise exception.LunHotplugConflict()
        with mock.patch.object(repository, 'seal_native_intent', altered), \
                mock.patch.object(repository, 'write_detach', guarded):
            lun_hotplug.Executor(self.manager).execute(self.context,
                operation.id, self.instance)
        self.assertEqual(['allocation_release'], rejected)
        result = objects.VolumeHotplugOperation.get_by_id(self.context,
                                                          operation.id)
        self.assertEqual('needs_reconciliation', result.status)
        self.assertEqual('CONFIRMED', result.phases['bdm_destroy'])
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, local.UUID)
        self.assertIn(local.VOLUME, topology.allocations)
        self.assertEqual([1, 2], [d['order'] for d in
                                 topology.machine['boot']['devices']])
        self.assertIsNone(topology.machine['boot']['os']['bios'])

    def test_local_boot_association_refuses_ambiguity_and_missing_volume_id(
            self):
        root = self.local_boot_root()
        root.source_type = 'volume'
        root.save()
        self.assertFalse(self.http().json['lunAdoptionPreview']['eligible'])
        root.source_type = 'image'
        root.save()
        duplicate = objects.BlockDeviceMapping(self.context,
            uuid=uuids.duplicate_root, instance_uuid=local.UUID,
            device_name='/dev/sda', device_type='disk', disk_bus='scsi',
            source_type='blank', destination_type='local', boot_index=-1,
            delete_on_termination=True, volume_id=None, connection_info=None)
        duplicate.create()
        self.assertFalse(self.http().json['lunAdoptionPreview']['eligible'])
        self.assertEqual([], self.events)

    def test_local_boot_rebound_after_preview_refuses_publication(self):
        from nova import exception
        root = self.local_boot_root()
        preview = self.http().json['lunAdoptionPreview']
        self.assertTrue(preview['eligible'])
        root.uuid = uuids.rebound_root
        root.save()
        result = self.http('POST', '', {'lunAdoption': {k: preview[k] for k in
            ('version', 'inventory_digest', 'expected_revision')}})
        self.assertEqual(202, result.status_int)
        self.assertEqual('cancelled', self.http(suffix='/' + uuids.adopt).json[
            'lunAdoption']['status'])
        self.assertRaises(exception.LunHotplugNotFound,
            objects.InstanceLunTopology.get_by_instance_uuid,
            self.context, local.UUID)
        self.assertEqual([], self.events)


class LunAdoptionConductorTest(LunAdoptionIntegrationTest):
    def setUp(self):
        super().setUp()
        from nova.conductor import rpcapi as conductor_rpcapi
        self.wire = remote.ConductorWire(self)
        with mock.patch('nova.rpc.get_client', return_value=self.wire):
            self.indirection = conductor_rpcapi.ConductorAPI()
        self.stub_out('nova.objects.base.NovaObject.indirection_api',
            self.indirection)
        self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        original = self.volume_api.get_lun_volume

        def volume(context, volume_id):
            from oslo_db import exception as db_exception
            self.assertTrue(db.DISABLE_DB_ACCESS)
            self.assertFalse(self.wire.active)
            self.assertRaises(db_exception.NoEngineContextEstablished,
                              lambda: context.session)
            return original(context, volume_id)
        self.volume_api.get_lun_volume = volume


class AdoptionRPCContractTest(test.NoDBTestCase):
    def test_old_compute_refused_before_every_adoption_send(self):
        from nova.compute import rpcapi
        from nova import exception
        api = object.__new__(rpcapi.ComputeAPI)
        self.stub_out('nova.compute.rpcapi._ROUTER', mock.Mock())
        client = api.router.client.return_value
        client.can_send_version.return_value = False
        for method, args in ((api.require_lun_adoption, (None, None)),
                             (api.preview_lun_adoption, (None, None)),
                             (api.execute_lun_adoption, (None, uuids.id,
                                 None))):
            self.assertRaises(exception.LunHotplugUnsupported, method, *args)
        self.assertEqual([mock.call('6.10')] * 3,
                         client.can_send_version.call_args_list)
        client.prepare.assert_not_called()
