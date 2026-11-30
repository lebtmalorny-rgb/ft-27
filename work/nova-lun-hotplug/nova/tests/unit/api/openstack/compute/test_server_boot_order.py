# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from webob import exc

from nova.api.openstack.compute import server_boot_order
from nova.compute import vm_states
from nova import exception
from nova import objects
from nova import test
from nova.tests.unit.api.openstack import fakes
from nova.tests.unit import fake_instance


class ServerBootOrderControllerTest(test.NoDBTestCase):

    def setUp(self):
        super().setUp()

        self.controller = (
            server_boot_order.ServerBootOrderController()
        )
        self.controller.compute_api = mock.Mock()

        self.req = self._request('2.106')
        self.context = self.req.environ['nova.context']

        self.instance = fake_instance.fake_instance_obj(
            self.context,
            uuid=uuids.instance,
            project_id=self.context.project_id,
            vm_state=vm_states.ACTIVE,
        )

        get_instance = mock.patch(
            'nova.api.openstack.common.get_instance',
            return_value=self.instance,
        )
        self.mock_get_instance = get_instance.start()
        self.addCleanup(get_instance.stop)

        can = mock.patch.object(self.context, 'can')
        self.mock_can = can.start()
        self.addCleanup(can.stop)

        self.saved_order = objects.InstanceBootDeviceList(
            objects=[
                objects.InstanceBootDevice(
                    device_type='network',
                    device_id=uuids.boot_port,
                    boot_index=0,
                ),
                objects.InstanceBootDevice(
                    device_type='disk',
                    device_id='root',
                    boot_index=1,
                ),
            ],
        )

    @staticmethod
    def _request(version):
        return fakes.HTTPRequest.blank(
            '/servers/%s/os-boot-order' % uuids.instance,
            version=version,
        )

    @staticmethod
    def _body():
        return {
            'boot_order': [
                {
                    'device_type': 'network',
                    'device_id': uuids.boot_port,
                },
                {
                    'device_type': 'disk',
                    'device_id': 'root',
                },
            ],
        }

    def test_index(self):
        available_devices = [
            {
                'device_type': 'disk',
                'device_id': 'root',
            },
            {
                'device_type': 'network',
                'device_id': uuids.boot_port,
            },
        ]

        self.controller.compute_api.get_instance_boot_order.return_value = (
            self.saved_order
        )
        get_devices = (
            self.controller.compute_api.get_instance_boot_devices
        )
        get_devices.return_value = available_devices

        result = self.controller.index(
            self.req,
            uuids.instance,
        )

        self.assertEqual(
            {
                'boot_order': self._body()['boot_order'],
                'available_devices': available_devices,
            },
            result,
        )

        self.mock_can.assert_called_once_with(
            'os_compute_api:os-server-boot-order:show',
            target={
                'project_id': self.instance.project_id,
            },
        )

    def test_update_active_instance(self):
        set_boot_order = (
            self.controller.compute_api.set_instance_boot_order
        )
        set_boot_order.return_value = (
            self.saved_order,
            True,
        )

        result = self.controller.update(
            self.req,
            uuids.instance,
            body=self._body(),
        )

        self.assertEqual(
            {
                'boot_order': self._body()['boot_order'],
                'pending_power_cycle': True,
            },
            result,
        )

        set_boot_order.assert_called_once_with(
            self.context,
            self.instance,
            self._body()['boot_order'],
        )

        self.mock_can.assert_called_once_with(
            'os_compute_api:os-server-boot-order:update',
            target={
                'project_id': self.instance.project_id,
            },
        )

    def test_update_stopped_instance(self):
        self.instance.vm_state = vm_states.STOPPED

        set_boot_order = (
            self.controller.compute_api.set_instance_boot_order
        )
        set_boot_order.return_value = (
            self.saved_order,
            False,
        )

        result = self.controller.update(
            self.req,
            uuids.instance,
            body=self._body(),
        )

        self.assertFalse(result['pending_power_cycle'])

    def test_rejects_unsupported_microversion(self):
        req = self._request('2.105')

        self.assertRaises(
            exception.VersionNotFoundForAPIMethod,
            self.controller.index,
            req,
            uuids.instance,
        )

        self.mock_get_instance.assert_not_called()

    def test_update_rejects_invalid_body(self):
        invalid_bodies = [
            {},
            {'boot_order': None},
            {'boot_order': 'disk'},
            {
                'boot_order': [{
                    'device_type': 'unknown',
                    'device_id': 'root',
                }],
            },
            {
                'boot_order': [{
                    'device_type': 'disk',
                }],
            },
            {
                'boot_order': [{
                    'device_type': 'disk',
                    'device_id': '',
                }],
            },
            {
                'boot_order': [],
                'extra': True,
            },
        ]

        for body in invalid_bodies:
            with self.subTest(body=body):
                self.assertRaises(
                    exception.ValidationError,
                    self.controller.update,
                    self.req,
                    uuids.instance,
                    body=body,
                )

    def test_update_maps_compute_errors(self):
        errors = [
            (
                exception.InvalidInput(reason='invalid boot device'),
                exc.HTTPBadRequest,
            ),
            (
                exception.InstanceIsLocked(
                    instance_uuid=uuids.instance,
                ),
                exc.HTTPConflict,
            ),
            (
                exception.InstanceInvalidState(
                    attr='vm_state',
                    instance_uuid=uuids.instance,
                    state=vm_states.PAUSED,
                    method='set_instance_boot_order',
                ),
                exc.HTTPConflict,
            ),
        ]

        set_boot_order = (
            self.controller.compute_api.set_instance_boot_order
        )

        for source_error, expected_error in errors:
            with self.subTest(error=type(source_error).__name__):
                set_boot_order.side_effect = source_error

                self.assertRaises(
                    expected_error,
                    self.controller.update,
                    self.req,
                    uuids.instance,
                    body=self._body(),
                )
