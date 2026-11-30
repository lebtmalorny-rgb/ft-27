# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private exact-Invocation consumer permits, no host-native effects."""
import copy
from types import SimpleNamespace

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test
from nova.compute import ordinary_md_reservations as reservations
from nova.tests.unit.virt.libvirt.test_ordinary_nvme_consumer import ConsumerKeysTest, ResumeProjectionTest


class PermitTest(test.NoDBTestCase):
    binding = ConsumerKeysTest.binding
    record = ResumeProjectionTest.record
    dispatched = ResumeProjectionTest.dispatched

    def fixture(self):
        from nova.compute import lun_startup
        from nova.compute import ordinary_md_runtime
        from nova.virt.libvirt import ordinary_nvme_guard
        from nova.virt.libvirt.host import Host
        self.stub_out('nova.compute.ordinary_md_runtime.STATE', ordinary_md_runtime.State())
        record = self.record()
        record['action_receipts'].update(md_consumers=dict(version=1,
            bindings=copy.deepcopy(record['request']['bindings'])), md_cell=uuids.cell)
        grant = self.dispatched(record)
        host = object.__new__(Host)
        from nova import context
        guard = ordinary_nvme_guard.Guard(host, context.get_admin_context(), 'compute1')
        self.stub_out('nova.objects.InstanceDeviceMutation.ordinary_md_reservations',
            lambda *a: dict(version=1, host='compute1', cell_uuid=uuids.cell, reservations=reservations.pending(record)))
        scope = lun_startup.Invocation(SimpleNamespace(record=record), grant, {})
        instance = SimpleNamespace(uuid=record['instance_uuid'])
        return guard, host, scope, instance, record['request']['bindings'][0]['connection_info']

    def test_permit_is_exact_host_grant_ci_and_live_invocation_without_worker_rpc(self):
        guard, host, scope, instance, ci = self.fixture()
        permit = guard.issue(scope)
        self.assertRaises(exception.DeviceMutationConflict, permit.check, host, instance, ci, 'connect')
        self.stub_out('nova.objects.InstanceDeviceMutation.ordinary_md_reservations',
                      lambda *a: self.fail('native consumer cannot call OVO'))
        def helper():
            permit.check(host, instance, ci, 'connect')
            self.assertRaises(exception.DeviceMutationConflict, permit.check, object(), instance, ci, 'connect')
            self.assertRaises(exception.DeviceMutationConflict, permit.check, host, instance, ci, 'extend')
            changed = copy.deepcopy(ci); changed['data']['nqn'] = 'nqn.foreign'
            self.assertRaises(exception.DeviceMutationConflict, permit.check, host, instance, changed, 'disconnect')
            scope.mark_incomplete()
            self.assertRaises(exception.DeviceMutationConflict, permit.check, host, instance, ci, 'disconnect')
        self.assertRaises(exception.DeviceMutationConflict, scope.run, helper)

    def test_unproven_connector_path_cannot_be_reused(self):
        guard, host, scope, instance, ci = self.fixture()
        permit = guard.issue(scope)
        def helper():
            changed = copy.deepcopy(ci); changed['data']['device_path'] = '/dev/md/new'
            self.assertRaises(exception.DeviceMutationConflict, permit.check, host, instance, changed, 'disconnect')
            self.assertRaises(exception.DeviceMutationConflict, permit.connected, host, instance, ci, changed)
            self.assertRaises(exception.DeviceMutationConflict, permit.check, host, instance, changed, 'disconnect')
            other = copy.deepcopy(changed); other['serial'] = uuids.foreign
            self.assertRaises(exception.DeviceMutationConflict, permit.connected, host, instance, ci, other)
            return dict(completed=True)
        scope.run(helper)
        self.assertRaises(exception.DeviceMutationConflict, permit.check, host, instance, ci, 'connect')
