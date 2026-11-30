# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import rpcapi
from nova import objects
from nova.tests.unit.api.openstack.compute import test_lun_hotplug as local


class LunAdoptionHTTPTest(local.LunHotplugHTTPTest):
    def setUp(self):
        super().setUp()
        self.adoption_path = ('/v2.1/servers/%s/os-volume_lun_adoptions' %
                              uuids.instance)
        self.support = mock.patch.object(rpcapi.ComputeAPI,
            'require_lun_adoption', create=True, return_value=1)
        self.support.start()
        self.addCleanup(self.support.stop)
        self.request = dict(version=1, inventory_digest='sha256:' + 'a' * 64,
                            expected_revision=None)

    def test_administrator_preview_and_atomic_replay_identity(self):
        self.flags(enable_lun_hotplug=False, group='compute')
        with mock.patch.object(rpcapi.ComputeAPI, 'preview_lun_adoption',
                create=True, return_value=dict(version=1, eligible=True,
                    inventory_digest='sha256:' + 'a' * 64,
                        expected_revision=None,
                    volumes=[], controllers=[], reason_codes=[])), \
                mock.patch.object(rpcapi.ComputeAPI, 'execute_lun_adoption',
                                  create=True) as execute:
            preview = self.http('GET', path=self.adoption_path + '/preview',
                                ctxt=self.admin)
            self.assertEqual(200, preview.status_int, preview.text)
            response = self.http(body={'lunAdoption': self.request},
                path=self.adoption_path, ctxt=self.admin)
            self.assertEqual(202, response.status_int, response.text)
            self.assertEqual(uuids.key, response.headers['Idempotency-Key'])
            operation = objects.InstanceDeviceMutation.get(self.admin,
                uuids.key, instance_uuid=uuids.instance, project_id='project')
            self.assertEqual('lun_adopt', operation.kind)
            replay = self.http(body={'lunAdoption': self.request},
                path=self.adoption_path, ctxt=self.admin)
            self.assertEqual(202, replay.status_int)
            self.assertEqual(response.headers['Location'],
                             replay.headers['Location'])
            self.assertEqual(1, execute.call_count)
            status = self.http('GET', path=response.headers['Location'],
                               ctxt=self.admin)
            self.assertEqual(200, status.status_int, status.text)
            self.assertEqual('open', status.json['lunAdoption']['status'])
            self.assertNotIn('snapshot', status.text)

    def test_non_admin_refused_before_native_read_and_accept(self):
        with mock.patch.object(rpcapi.ComputeAPI, 'preview_lun_adoption',
                               create=True) as preview:
            response = self.http('GET', path=self.adoption_path + '/preview')
            self.assertEqual(403, response.status_int, response.text)
            response = self.http(body={'lunAdoption': self.request},
                                 path=self.adoption_path)
            self.assertEqual(403, response.status_int, response.text)
            preview.assert_not_called()

    def test_preview_projects_unknown_protected_fields_out(self):
        value = dict(version=1, eligible=True,
            inventory_digest='sha256:' + 'a' * 64, expected_revision=None,
            volumes=[dict(volume_id=uuids.volume, root=False, controller=0,
                bus=0, target=0, unit=1, connection_info='SECRET-nested')],
            controllers=[dict(index=0, model='virtio-scsi', occupant_count=1,
                source_path='SECRET-controller')], reason_codes=[],
            connection_info='SECRET')
        with mock.patch.object(rpcapi.ComputeAPI, 'preview_lun_adoption',
                               return_value=value):
            result = self.http('GET', path=self.adoption_path + '/preview',
                               ctxt=self.admin)
        self.assertEqual(200, result.status_int)
        self.assertNotIn('SECRET', result.text)
        projected = result.json['lunAdoptionPreview']
        self.assertEqual([dict(volume_id=uuids.volume, root=False,
            controller=0,
            bus=0, target=0, unit=1)], projected['volumes'])
        self.assertEqual([dict(index=0, model='virtio-scsi',
            occupant_count=1)],
                         projected['controllers'])
        self.assertEqual('SECRET-nested',
                         value['volumes'][0]['connection_info'])
        self.assertEqual('SECRET-controller',
                         value['controllers'][0]['source_path'])

    def test_accept_rejects_malformed_requests_and_conflicting_reuse(self):
        for change in (dict(version=True), dict(expected_revision=True),
                       dict(expected_revision=-1),
                           dict(inventory_digest='private'),
                       dict(xml='SECRET')):
            request = dict(self.request, **change)
            result = self.http(body={'lunAdoption': request},
                path=self.adoption_path, ctxt=self.admin)
            self.assertEqual(400, result.status_int, result.text)
        result = self.http(body={'lunAdoption': self.request},
            path=self.adoption_path, ctxt=self.admin, key=None)
        self.assertEqual(400, result.status_int)
        with mock.patch.object(rpcapi.ComputeAPI, 'execute_lun_adoption'):
            result = self.http(body={'lunAdoption': self.request},
                path=self.adoption_path, ctxt=self.admin)
            self.assertEqual(202, result.status_int, result.text)
            changed = dict(self.request, inventory_digest='sha256:' + 'b' * 64)
            result = self.http(body={'lunAdoption': changed},
                path=self.adoption_path, ctxt=self.admin)
            self.assertEqual(409, result.status_int)

    def test_status_for_different_journal_kind_is_not_found(self):
        with mock.patch.object(objects.InstanceDeviceMutation, 'get',
                               return_value=mock.Mock(kind='ordinary')):
            result = self.http('GET',
                path=self.adoption_path + '/' + uuids.key, ctxt=self.admin)
        self.assertEqual(404, result.status_int, result.text)

    def test_status_backend_unavailable_is_safe_503(self):
        with mock.patch.object(objects.InstanceDeviceMutation, 'get',
                               side_effect=RuntimeError('SECRET-backend')):
            result = self.http('GET',
                path=self.adoption_path + '/' + uuids.key, ctxt=self.admin)
        self.assertEqual(503, result.status_int, result.text)
        self.assertNotIn('SECRET', result.text)
