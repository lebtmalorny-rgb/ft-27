# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Original-domain observations for actual local-power owners."""
from oslo_utils import uuidutils

from nova import exception
from nova import objects
from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_repository as repository
from nova.db.main import api as db
from nova.tests.unit.compute import test_lun_stop
from nova.compute import lun_local_power
from nova.virt.libvirt import local_power


class LocalStartSourceTest(test_lun_stop.StopTest):
    def setUp(self):
        super().setUp()
        service = objects.Service.get_by_compute_host(self.context, 'compute1')
        service.version = objects.service.SERVICE_VERSION
        service.save()
        # First-attach fixture already has authoritative mappings.
        self.cell = objects.InstanceMapping.get_by_instance_uuid(
            self.context, self.instance.uuid).cell_mapping

    def power_session(self, action='reboot'):
        if action == 'start':
            db.instance_update(self.context, self.instance.uuid,
                               dict(vm_state='stopped', power_state=4))
            self.domain.raw = 5
        row = objects.InstanceDeviceMutation.local_power_admit(self.context,
            uuidutils.generate_uuid(), self.instance.uuid,
            self.instance.project_id, 'compute1',
            dict(role='api', id=uuidutils.generate_uuid(), host='api1',
                 generation=0), action,
            {} if action == 'start' else {'reboot_type': 'HARD'})
        row = repository.handoff(self.context, row['id'],
            expected_revision=row['revision'], owner=mutation.owner(row),
            next_role='compute', next_host='compute1', next_step=row['kind'])
        row = repository.claim(self.context, row['id'],
            expected_revision=row['revision'],
            handoff_generation=row['handoff']['generation'], step=row['kind'],
            receiver=dict(role='compute', id=uuidutils.generate_uuid(),
                          host='compute1'))
        session = lun_local_power.LocalPowerSession(self.context, row)
        owned = session.instance()
        session.action('guest_inputs')
        return session, owned

    def test_hard_original_running_source_is_prepared_before_any_effect(self):
        session, owned = self.power_session()
        self.assertTrue(hasattr(local_power, 'StartSource'))
        source = local_power.StartSource(self.driver, owned, session)
        source.prepare()
        self.assertEqual([], self.events)
        receipt = session.record['action_receipts']['local_power_source']
        self.assertEqual('present', receipt['mode'])
        self.assertEqual(41, receipt['before']['live_id'])
        self.assertEqual(1, receipt['before']['raw'])
        self.assertEqual(session.topology, receipt['view'])
        self.assertEqual({}, session.record['phases'])
        self.assertNotIn('action', session.record['request'])

    def test_stopped_original_source_is_not_fabricated_absence(self):
        session, owned = self.power_session('start')
        self.assertTrue(hasattr(local_power, 'StartSource'))
        source = local_power.StartSource(self.driver, owned, session)
        source.prepare()
        receipt = session.record['action_receipts']['local_power_source']
        self.assertEqual('present', receipt['mode'])
        self.assertEqual(5, receipt['before']['raw'])
        self.assertIsNone(receipt['before']['live_id'])
        self.assertEqual([], self.events)

    def test_changed_original_run_refuses_after_capture_before_effect(self):
        session, owned = self.power_session()
        self.assertTrue(hasattr(local_power, 'StartSource'))
        source = local_power.StartSource(self.driver, owned, session)
        source.prepare()
        self.domain.live_id += 1
        self.assertRaises(exception.DeviceMutationConflict,
                          source.check_original)
        self.assertEqual([], self.events)

    def test_absent_complete_source_has_own_mode_without_destroy_authority(
        self):
        session, owned = self.power_session('start')
        from unittest import mock
        self.driver._host.get_guest = mock.Mock(
            side_effect=exception.InstanceNotFound(instance_id=owned.uuid))
        source = local_power.StartSource(self.driver, owned, session)
        source.prepare()
        self.assertEqual('absent', session.record['action_receipts'][
            'local_power_source']['mode'])
        self.assertIsNone(session.record['action_receipts'][
            'local_power_source']['before'])
        self.assertEqual([], self.events)
        self.assertEqual({}, session.record['phases'])

    def test_schema1_source_view_never_promotes_during_preparation(self):
        import json
        from nova.db.main import models
        topology = objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, self.instance.uuid)
        machine = dict(topology.machine)
        machine.pop('boot')
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=self.instance.uuid).update(
                    dict(schema_version=1, machine=json.dumps(machine)))
        session, owned = self.power_session()
        source = local_power.StartSource(self.driver, owned, session)
        source.prepare()
        self.assertEqual(1, session.topology['schema_version'])
        self.assertEqual(2, session.record['action_receipts'][
            'local_power_source']['view']['schema_version'])
        self.assertEqual(1, objects.InstanceLunTopology.get_by_instance_uuid(
            self.context, self.instance.uuid).schema_version)
        self.assertEqual([], self.events)
