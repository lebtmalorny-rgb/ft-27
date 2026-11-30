# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Topology-free fixtures: no managed topology or synthetic allocation."""
import tempfile

from oslo_utils.fixture import uuidsentinel as uuids

from nova import context
from nova import exception
from nova import objects
from nova import test
from nova.db.main import api as db
from nova.db.main import models


class OrdinaryInstanceFixture(test.TestCase):
    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        self.flags(host='compute1')
        self.flags(device_mutation_enabled=True, group='compute')
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.flags(lock_path=directory.name, group='oslo_concurrency')
        db.service_create(self.context, dict(host='compute1',
            binary='nova-compute', topic='compute',
            version=objects.service.SERVICE_VERSION))
        db.instance_create(self.context, dict(uuid=uuids.instance,
            project_id='project', user_id='user', host='compute1', node='node1',
            vm_state='stopped', power_state=4, task_state=None))

    def admit_start(self):
        return objects.InstanceDeviceMutation.local_power_admit(
            self.context, uuids.power, uuids.instance, 'project', 'compute1',
            dict(role='api', id='ordinary-api', host='api1', generation=0),
            'start', {})


class OrdinaryAdmissionTest(OrdinaryInstanceFixture):
    def test_legacy_boot_rows_without_policy_journal_are_ordinary_inputs(self):
        row = dict(uuid=uuids.boot, instance_uuid=uuids.instance,
                   device_type='disk', device_id='root', boot_index=1)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceBootDevice(**row))
        result = self.admit_start()
        snapshot = result['action_receipts']['local_power']
        self.assertIsNone(snapshot['topology'])
        self.assertIsNone(snapshot['policy'])
        self.assertIsNone(snapshot['boot_inputs']['anchor'])
        self.assertEqual([{k: v for k, v in row.items()
                           if k != 'instance_uuid'}], snapshot['policy_rows'])
        self.assertRaises(exception.LunHotplugNotFound,
            objects.InstanceLunTopology.get_by_instance_uuid,
            self.context, uuids.instance)


class OrdinaryInputTest(OrdinaryInstanceFixture):
    def session(self):
        from nova.compute import device_mutation as mutation
        from nova.compute import device_mutation_repository as repository
        from nova.compute import lun_local_power
        from nova.tests.unit.compute.test_lun_firmware_inputs import bind_test_cell
        bind_test_cell(self, uuids.instance)
        row = self.admit_start()
        row = repository.handoff(self.context, row['id'],
            expected_revision=row['revision'], owner=mutation.owner(row),
            next_role='compute', next_host='compute1', next_step=row['kind'])
        row = repository.claim(self.context, row['id'],
            expected_revision=row['revision'],
            handoff_generation=row['handoff']['generation'], step=row['kind'],
            receiver=dict(role='compute', id='ordinary-compute', host='compute1'))
        session = lun_local_power.LocalPowerSession(self.context, row)
        session.action('guest_inputs')
        return session

    def test_protected_ordinary_resources_and_tag_inputs(self):
        session = self.session()
        inputs = session.record['action_receipts'].get('ordinary_inputs')
        self.assertIsNotNone(inputs)
        self.assertEqual([], inputs['pci_devices'])
        self.assertEqual([], inputs['shares'])
        self.assertIn('resources', inputs['extra'])
        self.assertIn('ephemeral_key_uuid', inputs['instance'])
        self.assertIn('bdm_tags', inputs)
        self.assertIn('nic_tags', inputs)

    def test_resource_drift_refuses_original_owner(self):
        session = self.session()
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceExtra).filter_by(
                instance_uuid=uuids.instance).update({'resources': '[]'})
        self.assertRaises(exception.DeviceMutationConflict,
                          session.action, 'check')
