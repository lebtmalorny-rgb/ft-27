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

from nova.api.openstack.compute import server_keypairs
from nova.compute import vm_states
from nova import exception
from nova import test
from nova.tests.unit.api.openstack import fakes
from nova.tests.unit import fake_instance


PUBLIC_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFl6u75BTi8xGtSPm"
    "1yVJuLE/oMtCOuEMJJnBSuZEdXz runtime@example"
)


class ServerKeypairsControllerTest(test.NoDBTestCase):

    def setUp(self):
        super().setUp()
        self.controller = server_keypairs.ServerKeypairsController()
        self.controller.compute_api = mock.Mock()
        self.req = self._request("2.105")
        self.context = self.req.environ["nova.context"]
        self.instance = fake_instance.fake_instance_obj(
            self.context,
            uuid=uuids.instance,
            project_id=self.context.project_id,
            vm_state=vm_states.ACTIVE,
        )

        get_instance = mock.patch(
            "nova.api.openstack.common.get_instance",
            return_value=self.instance,
        )
        self.mock_get_instance = get_instance.start()
        self.addCleanup(get_instance.stop)

        can = mock.patch.object(self.context, "can")
        self.mock_can = can.start()
        self.addCleanup(can.stop)

    @staticmethod
    def _request(version):
        return fakes.HTTPRequest.blank(
            "/servers/%s/os-keypairs" % uuids.instance,
            version=version,
        )

    @staticmethod
    def _body(public_key=PUBLIC_KEY):
        return {"keypair": {"public_key": public_key}}

    def test_create(self):
        result = self.controller.create(
            self.req,
            uuids.instance,
            body=self._body(),
        )

        self.assertIsNone(result)
        self.mock_get_instance.assert_called_once_with(
            self.controller.compute_api,
            self.context,
            uuids.instance,
            expected_attrs=["keypairs"],
        )
        self.mock_can.assert_called_once_with(
            "os_compute_api:os-server-keypairs:create",
            target={"project_id": self.instance.project_id},
        )
        add_runtime_key = self.controller.compute_api.add_runtime_ssh_key
        add_runtime_key.assert_called_once_with(
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_create_rejects_unsupported_microversion(self):
        req = self._request("2.104")

        self.assertRaises(
            exception.VersionNotFoundForAPIMethod,
            self.controller.create,
            req,
            uuids.instance,
            body=self._body(),
        )

    def test_create_rejects_invalid_body(self):
        invalid_bodies = [
            {},
            {"keypair": {}},
            {"keypair": {"public_key": ""}},
            {"keypair": {"public_key": PUBLIC_KEY, "extra": True}},
            {"keypair": {"public_key": PUBLIC_KEY}, "extra": True},
        ]

        for body in invalid_bodies:
            with self.subTest(body=body):
                self.assertRaises(
                    exception.ValidationError,
                    self.controller.create,
                    self.req,
                    uuids.instance,
                    body=body,
                )

    def test_create_maps_invalid_keypair_to_bad_request(self):
        self.controller.compute_api.add_runtime_ssh_key.side_effect = (
            exception.InvalidKeypair(reason="invalid key")
        )

        error = self.assertRaises(
            exc.HTTPBadRequest,
            self.controller.create,
            self.req,
            uuids.instance,
            body=self._body(),
        )

        self.assertIn("invalid key", str(error))

    def test_create_maps_runtime_conflicts(self):
        conflicts = [
            exception.RuntimeSshKeyExists(
                instance_uuid=uuids.instance,
                fingerprint="aa:bb",
            ),
            exception.RuntimeSshKeyLimitExceeded(
                instance_uuid=uuids.instance,
                limit=10,
            ),
            exception.RuntimeSshKeysSizeExceeded(
                instance_uuid=uuids.instance,
                limit=32768,
            ),
            exception.RuntimeSshKeyConfigDriveUnsupported(
                instance_uuid=uuids.instance,
            ),
            exception.InstanceIsLocked(
                instance_uuid=uuids.instance
            ),
            exception.RuntimeSshKeyUpdateConflict(
                instance_uuid=uuids.instance,
            ),
        ]

        for conflict in conflicts:
            with self.subTest(conflict=type(conflict).__name__):
                self.controller.compute_api.add_runtime_ssh_key.side_effect = (
                    conflict
                )
                self.assertRaises(
                    exc.HTTPConflict,
                    self.controller.create,
                    self.req,
                    uuids.instance,
                    body=self._body(),
                )

    def test_create_maps_invalid_instance_state(self):
        self.controller.compute_api.add_runtime_ssh_key.side_effect = (
            exception.InstanceInvalidState(
                attr="vm_state",
                instance_uuid=uuids.instance,
                state=vm_states.STOPPED,
                method="add_runtime_ssh_key",
            )
        )

        self.assertRaises(
            exc.HTTPConflict,
            self.controller.create,
            self.req,
            uuids.instance,
            body=self._body(),
        )