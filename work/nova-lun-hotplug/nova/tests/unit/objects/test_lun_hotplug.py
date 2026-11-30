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

import importlib

from oslo_utils.fixture import uuidsentinel as uuids

from nova import context
from nova.db.main import api as db
from nova import exception
from nova import test
from nova.tests.unit.objects import test_objects


class LunHotplugObjectTest(test.TestCase):
    """Round-trip versioned intent against a real migrated SQLite cell."""

    def setUp(self):
        super().setUp()
        self.module = importlib.import_module('nova.objects.lun_hotplug')
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1',
            binary='nova-compute', topic='compute'))
        db.instance_create(
            self.context,
            dict(
                uuid=uuids.instance,
                project_id='project',
                user_id='user',
                host='compute1',
                vm_state='active',
                task_state=None,
            ),
        )

    def admit(self):
        return self.module.VolumeHotplugOperation.admit(
            self.context,
            uuids.instance,
            'project',
            uuids.volume,
            'attach',
            {'device_type': 'lun', 'nested': {'value': [1, True, None]}},
            uuids.key,
            'compute1',
            'volume_hotplug',
        )

    def test_intent_serialization_preserves_every_persisted_field(self):
        operation, replay = self.admit()
        self.assertFalse(replay)
        restored = operation.obj_from_primitive(
            operation.obj_to_primitive(), context=self.context
        )
        reread = self.module.VolumeHotplugOperation.get_by_id(
            self.context, operation.id
        )
        self.assertEqual(
            reread.obj_to_primitive(), restored.obj_to_primitive()
        )
        self.assertEqual(
            {'device_type': 'lun', 'nested': {'value': [1, True, None]}},
            restored.request,
        )
        self.assertEqual('pending', restored.status)
        self.assertEqual(0, restored.generation)

    def test_topology_serialization_and_mutation_encapsulate_repository(self):
        operation, unused = self.admit()
        operation.claim(operation.revision, 'compute1', 'executor1')
        owner = dict(host='compute1', executor_id='executor1', generation=1)
        topology = self.module.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance
        )
        topology.machine = {'type': 'q35'}
        topology.preserved_devices = [{'alias': 'root', 'unit': 0}]
        operation.update(
            operation.revision,
            {'phases': {'live': 'NOT_SENT'}},
            topology=dict(topology),
            owner=owner,
        )
        operation.seal_native_intent(
            operation.revision, 'live',
            {'alias': 'ua-lun', 'nested': [True, None, {'unit': 0}]}, owner)
        restored_operation = operation.obj_from_primitive(
            operation.obj_to_primitive(), context=self.context)
        self.assertEqual(operation.native_intents,
                         restored_operation.native_intents)
        self.assertEqual(
            {'alias': 'ua-lun', 'nested': [True, None, {'unit': 0}]},
            restored_operation.native_intents['live']['payload'])
        # A locally changed/serialized object cannot rebind the repository.
        restored_operation.native_intents['live']['payload']['alias'] = 'other'
        restored_operation.dispatch(restored_operation.revision, 'live', owner)
        self.assertEqual('ua-lun', restored_operation.native_intents[
            'live']['payload']['alias'])
        operation = restored_operation
        self.assertEqual('DISPATCHED', operation.phases['live'])
        operation.confirm(
            operation.revision,
            'live',
            owner,
            observations={'invariant_verified': True},
        )
        operation.finish(operation.revision, 'succeeded', owner=owner)
        reread = self.module.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance
        )
        restored = reread.obj_from_primitive(
            reread.obj_to_primitive(), context=self.context
        )
        self.assertEqual(
            reread.obj_to_primitive(), restored.obj_to_primitive()
        )
        self.assertEqual({'type': 'q35'}, restored.machine)
        self.assertEqual(
            [{'alias': 'root', 'unit': 0}], restored.preserved_devices
        )
        self.assertIsNone(restored.active_operation_id)

    def test_old_object_version_cannot_drop_journal_or_topology(self):
        operation, unused = self.admit()
        topology = self.module.InstanceLunTopology.get_by_instance_uuid(
            self.context, uuids.instance
        )
        for obj in (operation, topology):
            self.assertRaises(
                exception.ObjectActionError,
                obj.obj_to_primitive,
                target_version='0.9',
            )
        self.assertEqual('1.2', operation.VERSION)
        self.assertRaises(exception.ObjectActionError,
                          operation.obj_to_primitive, target_version='1.1')


class RemoteLunHotplugObjectTest(LunHotplugObjectTest):
    def setUp(self):
        super().setUp()
        self.useFixture(test_objects.IndirectionFixture())
