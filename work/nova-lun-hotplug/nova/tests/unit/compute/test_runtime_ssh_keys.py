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

import hashlib
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils
from oslo_serialization import jsonutils

from nova.compute import api as compute_api
from nova.compute import task_states
from nova.compute import vm_states
from nova import context
from nova import crypto
from nova import exception
from nova import objects
from nova.objects import keypair as keypair_obj
from nova import test
from nova.tests.unit import fake_instance
from nova.db.main import api as main_db_api


PUBLIC_KEY_DATA = (
    "AAAAC3NzaC1lZDI1NTE5AAAAIFl6u75BTi8xGtSPm"
    "1yVJuLE/oMtCOuEMJJnBSuZEdXz"
)
PUBLIC_KEY = "ssh-ed25519 %s runtime@example" % PUBLIC_KEY_DATA


class RuntimeSshKeysTest(test.NoDBTestCase):

    def setUp(self):
        super().setUp()
        self.context = context.RequestContext("instance-user", "project")
        self.compute_api = compute_api.API()
        self.instance = fake_instance.fake_instance_obj(
            self.context,
            uuid=uuids.instance,
            user_id=self.context.user_id,
            project_id=self.context.project_id,
            vm_state=vm_states.ACTIVE,
            task_state=None,
            launched_at=timeutils.utcnow(),
            locked=False,
            config_drive="",
        )
        self.instance.keypairs = objects.KeyPairList(objects=[])

        get_extra = mock.patch.object(
            main_db_api,
            "instance_extra_get_by_instance_uuid",
            side_effect=self._get_instance_extra,
        )
        self.mock_get_extra = get_extra.start()
        self.addCleanup(get_extra.stop)

        update_extra = mock.patch.object(
            main_db_api,
            "instance_extra_update_keypairs_if_current",
            return_value=1,
        )
        self.mock_update_extra = update_extra.start()
        self.addCleanup(update_extra.stop)

    def _get_instance_extra(
        self,
        context,
        instance_uuid,
        columns=None,
    ):
        return mock.Mock(
            keypairs=self._serialize_keypairs(self.instance.keypairs)
        )

    @staticmethod
    def _serialize_keypairs(keypairs):
        return jsonutils.dumps(keypairs.obj_to_primitive())

    @staticmethod
    def _keypair(name, public_key, key_type=keypair_obj.KEYPAIR_TYPE_SSH,
                 fingerprint=None, set_fingerprint=True):
        fields = {
            "name": name,
            "type": key_type,
            "public_key": public_key,
            "user_id": "instance-user",
        }
        if set_fingerprint:
            fields["fingerprint"] = fingerprint
        return objects.KeyPair(**fields)

    def test_add_runtime_ssh_key(self):
        supplied_key = (
            "  ssh-ed25519   %s   runtime@example  " % PUBLIC_KEY_DATA
        )

        keypair = self.compute_api.add_runtime_ssh_key(
            self.context,
            self.instance,
            supplied_key,
        )

        identity = "ssh-ed25519 %s" % PUBLIC_KEY_DATA
        digest = hashlib.sha256(identity.encode("ascii")).hexdigest()
        self.assertEqual("runtime-%s" % digest[:16], keypair.name)
        self.assertEqual(PUBLIC_KEY, keypair.public_key)
        self.assertEqual(keypair_obj.KEYPAIR_TYPE_SSH, keypair.type)
        self.assertEqual(self.context.user_id, keypair.user_id)
        self.assertEqual(
            crypto.generate_fingerprint(PUBLIC_KEY),
            keypair.fingerprint,
        )
        self.assertEqual(keypair, self.instance.keypairs[-1])
        self.mock_update_extra.assert_called_once()

    def test_add_runtime_ssh_key_rejects_config_drive(self):
        self.instance.config_drive = "True"

        self.assertRaises(
            exception.RuntimeSshKeyConfigDriveUnsupported,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_rejects_multiline_key(self):
        self.assertRaises(
            exception.InvalidKeypair,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY + "\nsecond line",
        )

    def test_add_runtime_ssh_key_rejects_empty_key(self):
        self.assertRaises(
            exception.InvalidKeypair,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            "   ",
        )

    def test_add_runtime_ssh_key_rejects_key_larger_than_8192_bytes(self):
        self.assertRaises(
            exception.InvalidKeypair,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            "ssh-rsa " + "A" * 8192,
        )

    def test_add_runtime_ssh_key_rejects_invalid_key_format(self):
        self.assertRaises(
            exception.InvalidKeypair,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            "not-an-ssh-key",
        )

    def test_add_runtime_ssh_key_rejects_duplicate_fingerprint(self):
        fingerprint = crypto.generate_fingerprint(PUBLIC_KEY)
        self.instance.keypairs = objects.KeyPairList(objects=[
            self._keypair(
                "boot-key",
                PUBLIC_KEY,
                fingerprint=fingerprint,
            ),
        ])

        self.assertRaises(
            exception.RuntimeSshKeyExists,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_recalculates_missing_fingerprint(self):
        self.instance.keypairs = objects.KeyPairList(objects=[
            self._keypair(
                "boot-key",
                "ssh-ed25519 %s old-comment" % PUBLIC_KEY_DATA,
                set_fingerprint=False,
            ),
        ])

        self.assertRaises(
            exception.RuntimeSshKeyExists,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_ignores_invalid_existing_key(self):
        self.instance.keypairs = objects.KeyPairList(objects=[
            self._keypair(
                "legacy-key",
                "invalid legacy key",
                set_fingerprint=False,
            ),
        ])

        result = self.compute_api.add_runtime_ssh_key(
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

        self.assertEqual(PUBLIC_KEY, result.public_key)
        self.mock_update_extra.assert_called_once()

    def test_add_runtime_ssh_key_rejects_count_limit(self):
        self.flags(
            max_runtime_ssh_keys_per_instance=1,
            group="api",
        )
        self.instance.keypairs = objects.KeyPairList(objects=[
            self._keypair(
                "runtime-existing",
                "existing",
                key_type=keypair_obj.KEYPAIR_TYPE_X509,
            ),
        ])

        self.assertRaises(
            exception.RuntimeSshKeyLimitExceeded,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_rejects_disabled_feature(self):
        self.flags(
            max_runtime_ssh_keys_per_instance=0,
            group="api",
        )

        self.assertRaises(
            exception.RuntimeSshKeyLimitExceeded,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_rejects_total_size_limit(self):
        self.flags(
            max_runtime_ssh_keys_bytes=len(PUBLIC_KEY.encode("utf-8")) - 1,
            group="api",
        )

        self.assertRaises(
            exception.RuntimeSshKeysSizeExceeded,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_uses_suffix_on_name_collision(self):
        identity = "ssh-ed25519 %s" % PUBLIC_KEY_DATA
        digest = hashlib.sha256(identity.encode("ascii")).hexdigest()
        base_name = "runtime-%s" % digest[:16]
        self.instance.keypairs = objects.KeyPairList(objects=[
            self._keypair(
                base_name,
                "certificate data",
                key_type=keypair_obj.KEYPAIR_TYPE_X509,
            ),
        ])

        result = self.compute_api.add_runtime_ssh_key(
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

        self.assertEqual(base_name + "-1", result.name)

    def test_add_runtime_ssh_key_rejects_locked_instance(self):
        self.instance.locked = True

        self.assertRaises(
            exception.InstanceIsLocked,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_rejects_invalid_vm_state(self):
        self.instance.vm_state = vm_states.STOPPED

        self.assertRaises(
            exception.InstanceInvalidState,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_rejects_active_task(self):
        self.instance.task_state = task_states.REBOOTING

        self.assertRaises(
            exception.InstanceInvalidState,
            self.compute_api.add_runtime_ssh_key,
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

    def test_add_runtime_ssh_key_retries_concurrent_update(self):
        empty_keypairs = objects.KeyPairList(objects=[])

        concurrent_keypair = self._keypair(
            "runtime-concurrent",
            "ssh-ed25519 concurrent-key",
            fingerprint="different-fingerprint",
        )
        concurrent_keypairs = objects.KeyPairList(
            objects=[concurrent_keypair],
        )

        self.mock_get_extra.side_effect = [
            mock.Mock(
                keypairs=self._serialize_keypairs(empty_keypairs)
            ),
            mock.Mock(
                keypairs=self._serialize_keypairs(concurrent_keypairs)
            ),
        ]
        self.mock_update_extra.side_effect = [0, 1]

        result = self.compute_api.add_runtime_ssh_key(
            self.context,
            self.instance,
            PUBLIC_KEY,
        )

        self.assertEqual(2, self.mock_get_extra.call_count)
        self.assertEqual(2, self.mock_update_extra.call_count)
        self.assertEqual(PUBLIC_KEY, result.public_key)
        self.assertIn(
            "runtime-concurrent",
            [keypair.name for keypair in self.instance.keypairs],
        )
        self.assertIn(
            result.name,
            [keypair.name for keypair in self.instance.keypairs],
        )
        