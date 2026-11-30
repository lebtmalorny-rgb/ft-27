# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids

from nova import context
from nova.db.main import api as db
from nova.db.main import models
from nova import exception
from nova import objects
from nova import test
from nova.tests.unit.db.main import test_device_mutation as local
from nova.tests.unit.objects import test_objects


class DeviceMutationObjectTest(test.TestCase):
    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(
            host='compute1', binary='nova-compute', topic='compute'))
        db.instance_create(self.context, dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None))

    def test_lossless_nested_protected_fields_and_old_version_refusal(self):
        row, replay = objects.InstanceDeviceMutation.begin(
            self.context, uuids.token, instance_uuid=uuids.instance,
            project_id='project', kind='volume_attach', request=local.REQUEST,
            admitted_host='compute1', initial_owner=local.API_OWNER)
        self.assertFalse(replay)
        protected = {'fixture': [True, None, 1, 2.25,
            {'ci': {'secret': 'fake'}}]}
        # Transport fixture, not executable receipt authority: verify every
        # nested JSON type on a real persisted row and OVO round trip.
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(
                models.InstanceDeviceMutation).filter_by(
                id=row.id).update(
                    {'phase_results': jsonutils.dumps(protected)})
        row = objects.InstanceDeviceMutation.get(
            self.context, row.id, instance_uuid=uuids.instance,
            project_id='project')
        restored = row.obj_from_primitive(row.obj_to_primitive(), self.context)
        self.assertEqual(protected, restored.phase_results)
        self.assertIsNot(restored.phase_results, row.phase_results)
        for old_version in ('0.9', '1.6', '1.7'):
            self.assertRaises(exception.ObjectActionError,
                              row.obj_to_primitive, target_version=old_version)
        self.assertNotIn('device_admission_generation',
            objects.Instance.fields)


class RemoteDeviceMutationObjectTest(DeviceMutationObjectTest):
    def setUp(self):
        super().setUp()
        self.useFixture(test_objects.IndirectionFixture())
