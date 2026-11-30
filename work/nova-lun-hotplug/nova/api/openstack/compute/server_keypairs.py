from webob import exc

from nova.api.openstack import common
from nova.api.openstack.compute.schemas import server_keypairs as schema
from nova.api.openstack import wsgi
from nova.api import validation
from nova.compute import api as compute
from nova import exception
from nova.policies import server_keypairs as server_keypairs_policies


class ServerKeypairsController(wsgi.Controller):

    def __init__(self):
        super().__init__()
        self.compute_api = compute.API()

    @wsgi.Controller.api_version("2.105")
    @wsgi.response(204)
    @wsgi.expected_errors((400, 403, 404, 409))
    @validation.schema(schema.create, "2.105")
    @validation.response_body_schema(
        schema.create_response,
        "2.105",
    )
    def create(self, req, server_id, body):
        """Add an SSH public key to an existing server."""

        context = req.environ["nova.context"]

        instance = common.get_instance(
            self.compute_api,
            context,
            server_id,
            expected_attrs=["keypairs"],
        )

        context.can(
            server_keypairs_policies.CREATE,
            target={
                "project_id": instance.project_id,
            },
        )

        public_key = body["keypair"]["public_key"]

        try:
            self.compute_api.add_runtime_ssh_key(
                context,
                instance,
                public_key,
            )
        except exception.InvalidKeypair as error:
            raise exc.HTTPBadRequest(
                explanation=error.format_message(),
            )
        except (
            exception.RuntimeSshKeyExists,
            exception.RuntimeSshKeyLimitExceeded,
            exception.RuntimeSshKeysSizeExceeded,
            exception.RuntimeSshKeyConfigDriveUnsupported,
            exception.RuntimeSshKeyUpdateConflict,
            exception.InstanceIsLocked,
        ) as error:
            raise exc.HTTPConflict(
                explanation=error.format_message(),
            )
        except exception.InstanceInvalidState as state_error:
            common.raise_http_conflict_for_instance_invalid_state(
                state_error,
                "add runtime SSH key",
                server_id,
            )