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

from webob import exc

from nova.api.openstack import common
from nova.api.openstack.compute.schemas import server_boot_order as schema
from nova.api.openstack import wsgi
from nova.api import validation
from nova.compute import api as compute
from nova import exception
from nova.policies import server_boot_order as boot_order_policies


MIN_VERSION = '2.106'


def _format_boot_order(boot_order):
    return [
        {
            'device_type': device.device_type,
            'device_id': device.device_id,
        }
        for device in boot_order
    ]


class ServerBootOrderController(wsgi.Controller):

    def __init__(self):
        super().__init__()
        self.compute_api = compute.API()

    @wsgi.Controller.api_version(MIN_VERSION)
    @wsgi.expected_errors((403, 404))
    @validation.query_schema(schema.index_query, MIN_VERSION)
    @validation.response_body_schema(schema.index_response, MIN_VERSION)
    def index(self, req, server_id):
        """Show the boot order and available boot devices."""
        context = req.environ['nova.context']

        instance = common.get_instance(
            self.compute_api,
            context,
            server_id,
        )

        context.can(
            boot_order_policies.SHOW,
            target={
                'project_id': instance.project_id,
            },
        )

        boot_order = self.compute_api.get_instance_boot_order(
            context,
            instance,
        )
        available_devices = self.compute_api.get_instance_boot_devices(
            context,
            instance,
        )

        return {
            'boot_order': _format_boot_order(boot_order),
            'available_devices': available_devices,
        }

    @wsgi.Controller.api_version(MIN_VERSION)
    @wsgi.expected_errors((400, 403, 404, 409))
    @validation.schema(schema.update, MIN_VERSION)
    @validation.response_body_schema(schema.update_response, MIN_VERSION)
    def update(self, req, server_id, body):
        """Replace the boot device order for a server."""
        context = req.environ['nova.context']

        instance = common.get_instance(
            self.compute_api,
            context,
            server_id,
        )

        context.can(
            boot_order_policies.UPDATE,
            target={
                'project_id': instance.project_id,
            },
        )

        try:
            boot_order, pending_power_cycle = (
                self.compute_api.set_instance_boot_order(
                    context,
                    instance,
                    body['boot_order'],
                )
            )
        except exception.InvalidInput as error:
            raise exc.HTTPBadRequest(
                explanation=error.format_message(),
            )
        except exception.InstanceIsLocked as error:
            raise exc.HTTPConflict(
                explanation=error.format_message(),
            )
        except exception.InstanceInvalidState as error:
            common.raise_http_conflict_for_instance_invalid_state(
                error,
                'update boot order',
                server_id,
            )

        return {
            'boot_order': _format_boot_order(boot_order),
            'pending_power_cycle': pending_power_cycle,
        }