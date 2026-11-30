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


boot_device = {
    'type': 'object',
    'properties': {
        'device_type': {
            'type': 'string',
            'enum': [
                'disk',
                'cdrom',
                'network',
            ],
        },
        'device_id': {
            'type': 'string',
            'minLength': 1,
            'maxLength': 255,
        },
    },
    'required': [
        'device_type',
        'device_id',
    ],
    'additionalProperties': False,
}


boot_device_list = {
    'type': 'array',
    'items': boot_device,
    'uniqueItems': True,
}


update = {
    'type': 'object',
    'properties': {
        'boot_order': boot_device_list,
    },
    'required': ['boot_order'],
    'additionalProperties': False,
}


index_query = {
    'type': 'object',
    'properties': {},
    'additionalProperties': False,
}


index_response = {
    'type': 'object',
    'properties': {
        'boot_order': boot_device_list,
        'available_devices': boot_device_list,
    },
    'required': [
        'boot_order',
        'available_devices',
    ],
    'additionalProperties': False,
}


update_response = {
    'type': 'object',
    'properties': {
        'boot_order': boot_device_list,
        'pending_power_cycle': {
            'type': 'boolean',
        },
    },
    'required': [
        'boot_order',
        'pending_power_cycle',
    ],
    'additionalProperties': False,
}