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

import datetime
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova.objects import instance_boot_device
from nova.tests.unit.objects import test_objects


fake_boot_devices = [
    {
        'created_at': datetime.datetime(2026, 9, 3, 10, 0, 0),
        'updated_at': None,
        'id': 1,
        'uuid': uuids.boot_device_root,
        'instance_uuid': uuids.instance,
        'device_type': 'disk',
        'device_id': 'root',
        'boot_index': 0,
    },
    {
        'created_at': datetime.datetime(2026, 9, 3, 10, 0, 1),
        'updated_at': None,
        'id': 2,
        'uuid': uuids.boot_device_network,
        'instance_uuid': uuids.instance,
        'device_type': 'network',
        'device_id': uuids.port,
        'boot_index': 1,
    },
]


class _TestInstanceBootDeviceList:

    def _compare_list(self, result):
        self.assertEqual(len(fake_boot_devices), len(result))

        for expected, actual in zip(fake_boot_devices, result):
            self.compare_obj(actual, expected)

    @mock.patch(
        'nova.db.main.api.instance_boot_device_get_by_instance_uuid',
        return_value=fake_boot_devices,
    )
    def test_get_by_instance_uuid(self, mock_get):
        result = instance_boot_device.InstanceBootDeviceList.\
            get_by_instance_uuid(self.context, uuids.instance)

        mock_get.assert_called_once_with(self.context, uuids.instance)
        self._compare_list(result)

    @mock.patch(
        'nova.objects.instance_boot_device.uuidutils.generate_uuid',
        side_effect=[
            uuids.boot_device_root,
            uuids.boot_device_network,
        ],
    )
    @mock.patch(
        'nova.db.main.api.instance_boot_device_set',
        return_value=fake_boot_devices,
    )
    def test_replace(self, mock_set, mock_generate_uuid):
        devices = [
            {
                'device_type': 'disk',
                'device_id': 'root',
            },
            {
                'device_type': 'network',
                'device_id': uuids.port,
            },
        ]

        result = instance_boot_device.InstanceBootDeviceList.replace(
            self.context,
            uuids.instance,
            devices,
        )

        mock_set.assert_called_once_with(
            self.context,
            uuids.instance,
            [
                {
                    'uuid': uuids.boot_device_root,
                    'instance_uuid': uuids.instance,
                    'device_type': 'disk',
                    'device_id': 'root',
                    'boot_index': 0,
                },
                {
                    'uuid': uuids.boot_device_network,
                    'instance_uuid': uuids.instance,
                    'device_type': 'network',
                    'device_id': uuids.port,
                    'boot_index': 1,
                },
            ],
        )
        self.assertEqual(2, mock_generate_uuid.call_count)
        self._compare_list(result)

    @mock.patch(
        'nova.db.main.api.instance_boot_device_delete_all',
    )
    def test_destroy(self, mock_delete):
        instance_boot_device.InstanceBootDeviceList.destroy(
            self.context,
            uuids.instance,
        )

        mock_delete.assert_called_once_with(
            self.context,
            uuids.instance,
        )


class TestInstanceBootDeviceList(
    test_objects._LocalTest,
    _TestInstanceBootDeviceList,
):
    pass


class TestRemoteInstanceBootDeviceList(
    test_objects._RemoteTest,
    _TestInstanceBootDeviceList,
):
    pass