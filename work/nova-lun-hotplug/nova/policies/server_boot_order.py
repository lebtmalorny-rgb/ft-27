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

from oslo_policy import policy

from nova.policies import base


POLICY_ROOT = 'os_compute_api:os-server-boot-order'

SHOW = POLICY_ROOT + ':show'
UPDATE = POLICY_ROOT + ':update'


server_boot_order_policies = [
    policy.DocumentedRuleDefault(
        name=SHOW,
        check_str=base.PROJECT_READER_OR_ADMIN,
        description='Show the boot device order for a server.',
        operations=[
            {
                'method': 'GET',
                'path': '/servers/{server_id}/os-boot-order',
            },
        ],
        scope_types=['project'],
    ),
    policy.DocumentedRuleDefault(
        name=UPDATE,
        check_str=base.PROJECT_MEMBER_OR_ADMIN,
        description='Update the boot device order for a server.',
        operations=[
            {
                'method': 'PUT',
                'path': '/servers/{server_id}/os-boot-order',
            },
        ],
        scope_types=['project'],
    ),
]


def list_rules():
    return server_boot_order_policies