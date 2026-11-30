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

from nova.compute import manager
from nova.compute import task_states
import nova.conf
from nova import context
from nova.db.main import api as db
from nova.db.main import lun_hotplug as repository
from nova import exception
from nova import objects
from nova.objects import service
from nova import test
from nova.virt import driver


class LunPreflightContractTest(test.TestCase):
    """Real fresh cell instance/topology reads; no native mutation."""

    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        db.service_create(self.context, dict(host='compute1',
            binary='nova-compute', topic='compute', version=80))
        db.instance_create(self.context, dict(
            uuid=uuids.instance, project_id='project', user_id='user',
            host='compute1', vm_state='active', task_state=None))
        self.instance = objects.Instance.get_by_uuid(
            self.context, uuids.instance)
        self.manager = object.__new__(manager.ComputeManager)
        self.manager.host = 'compute1'
        self.manager.driver = mock.Mock()
        self.manager.driver.capabilities = {'supports_lun_hotplug': True}
        self.adapter = self.manager.driver.get_lun_hotplug_adapter.return_value
        self.adapter.readiness.return_value = {'version': 1, 'machine': {}}

    def test_defaults_and_service_contract(self):
        self.assertFalse(nova.conf.CONF.compute.enable_lun_hotplug)
        self.assertEqual([], nova.conf.CONF.compute.
                         lun_hotplug_allowed_volume_type_ids)
        self.assertEqual('volume_hotplug', task_states.VOLUME_HOTPLUG)
        self.assertEqual(80, service.SERVICE_VERSION)
        self.assertEqual('6.12', manager.ComputeManager.target.version)
        self.assertEqual('6.7', service.SERVICE_VERSION_HISTORY[71][
            'compute_rpc'])
        self.assertEqual('1.2', objects.VolumeHotplugOperation.VERSION)
        self.assertEqual('1.4', objects.InstanceLunTopology.VERSION)
        self.assertFalse(driver.ComputeDriver.capabilities[
            'supports_lun_hotplug'])
        base = object.__new__(driver.ComputeDriver)
        self.assertRaises(exception.LunHotplugUnsupported,
                          base.get_lun_hotplug_adapter, self.instance)

    def test_preflight_reports_capacity_without_reservation(self):
        self.flags(max_disk_devices_to_attach=1, group='compute')
        db.instance_update(self.context, uuids.instance,
                           {'root_device_name': '/dev/sda'})
        result = self.manager.preflight_lun_hotplug(
            self.context, self.instance)
        self.assertEqual(1, result['max_disk_devices'])
        self.assertIs(True, result['attach_capacity'])
        self.assertEqual([], list(objects.BlockDeviceMappingList.
                                 get_by_instance_uuid(self.context,
                                                      uuids.instance)))
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_preflight_capacity_uses_same_pure_driver_helper_as_executor(self):
        self.manager.driver.get_device_name_for_instance.side_effect = (
            exception.TooManyDiskDevices(maximum=1))
        result = self.manager.preflight_lun_hotplug(
            self.context, self.instance)
        self.assertIs(False, result['attach_capacity'])
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.instance).task_state)

    def test_disabled_preflight_reads_without_admitting_or_writing(self):
        result = self.manager.preflight_lun_hotplug(
            self.context, self.instance)
        self.assertEqual({'version': 1, 'machine': {},
                          'initial_source_version': 1,
                          'new_attach_enabled': False,
                          'max_disk_devices': -1, 'attach_capacity': True,
                          'allowed_volume_type_ids': []}, result)
        self.assertEqual([mock.call.get_lun_hotplug_adapter(mock.ANY),
                          mock.call.get_lun_hotplug_adapter().readiness(
                              mock.ANY),
                          mock.call.get_device_name_for_instance(
                              mock.ANY, mock.ANY, mock.ANY)],
                         self.manager.driver.mock_calls)
        self.assertIsNone(objects.Instance.get_by_uuid(
            self.context, uuids.instance).task_state)
        self.assertRaises(exception.LunHotplugNotFound,
                          repository.get_topology,
                          self.context, uuids.instance)

    def test_fresh_host_project_and_driver_checks(self):
        for change in ({'host': 'other'}, {'project_id': 'other'},
                       {'vm_state': 'stopped'}):
            db.instance_update(self.context, uuids.instance, change)
            self.assertRaises(exception.LunHotplugConflict,
                              self.manager.preflight_lun_hotplug,
                              self.context, self.instance)
            self.manager.driver.get_lun_hotplug_adapter.assert_not_called()
            db.instance_update(self.context, uuids.instance, dict(
                host='compute1', project_id='project', vm_state='active'))
        self.manager.driver.capabilities = {}
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.manager.preflight_lun_hotplug,
                          self.context, self.instance)
        self.manager.driver.get_lun_hotplug_adapter.assert_not_called()

    def test_database_failures_do_not_become_empty_topology(self):
        with mock.patch.object(repository, 'get_topology',
                               side_effect=RuntimeError('database failure')):
            self.assertRaises(RuntimeError,
                              self.manager.preflight_lun_hotplug,
                              self.context, self.instance)
        self.adapter.readiness.assert_not_called()

    def test_existing_guard_remains_readable_when_disabled(self):
        op, replay = repository.admit(
            self.context, uuids.instance, 'project', uuids.volume,
            'detach', {}, uuids.key, 'compute1', 'volume_hotplug')
        result = self.manager.preflight_lun_hotplug(
            self.context, self.instance)
        self.assertFalse(result['new_attach_enabled'])
        supplied = self.adapter.readiness.call_args.args[0]
        self.assertEqual(op['id'], supplied['active_operation_id'])
        self.assertEqual(op, repository.get_operation(self.context, op['id']))

    def test_uuid_allowlist_and_disabled_observation_are_independent(self):
        self.flags(enable_lun_hotplug=True, device_mutation_enabled=True,
                   lun_hotplug_allowed_volume_type_ids=[uuids.volume_type],
                   group='compute')
        self.manager.require_device_mutation_contract = mock.Mock(
            side_effect=lambda context, family, version: version)
        result = self.manager.preflight_lun_hotplug(
            self.context, self.instance)
        self.assertTrue(result['new_attach_enabled'])
        self.assertEqual(
            [
                mock.call(self.context, 'storage', 3),
                mock.call(self.context, 'network', 1),
                mock.call(self.context, 'pvs', 1),
            ],
            self.manager.require_device_mutation_contract.call_args_list,
        )
        self.assertEqual([uuids.volume_type],
                         result['allowed_volume_type_ids'])
        self.assertRaises(ValueError, nova.conf.CONF.set_override,
                          'lun_hotplug_allowed_volume_type_ids', ['type-name'],
                          group='compute')

    def test_unknown_adapter_contract_rejects(self):
        self.adapter.readiness.return_value = {'version': 2}
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.manager.preflight_lun_hotplug,
                          self.context, self.instance)

    def test_new_lun_requires_installed_complete_contract_not_service_only(
        self,
    ):
        self.flags(enable_lun_hotplug=True, device_mutation_enabled=True,
                   group='compute')
        result = self.manager.preflight_lun_hotplug(
            self.context, self.instance)
        self.assertFalse(result['new_attach_enabled'])
        self.assertEqual(80, service.SERVICE_VERSION)
