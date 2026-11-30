# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

from nova.compute import device_mutation_contract as contract
from nova import exception
from nova import test
from nova.tests.unit.db.main import test_device_mutation as local


class DeviceMutationContractTest(test.NoDBTestCase):
    def test_no_user_flow_callable_or_nonfinite_json(self):
        for request in (dict(local.REQUEST, flow=['unplug']),
                        dict(local.REQUEST, callback='run'),
                        dict(local.REQUEST, device_type='lun'),
                        dict(local.REQUEST, version=True)):
            self.assertRaises(exception.DeviceMutationConflict,
                              contract.request, 'volume_attach', request)
        for value in (float('nan'), object(), {'call': lambda: None}):
            self.assertRaises(exception.DeviceMutationUnsupported,
                              contract.canonical, value)
        self.assertEqual('{"a":[true,null,1],"z":2}', contract.canonical(
            {'z': 2, 'a': [True, None, 1]}))

    def test_only_fixed_phases_and_kind_are_accepted(self):
        for phase in ('shell', 'cleanup_arbitrary', [], None):
            self.assertRaises(exception.DeviceMutationConflict,
                              contract.phase, 'volume_attach', phase)

    def test_native_stop_receipt_requires_boolean_not_numeric_success(self):
        record = {'kind': 'power_off',
                  'phases': {'power_off': {'intent': {'arguments': {}}}}}
        self.assertRaises(exception.DeviceMutationConflict,
                          contract.validate_result, record, 'power_off',
                          {'powered_off': 1, 'vm_state': 'stopped'})
