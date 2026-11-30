# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private caller provenance, not a public format capability."""
import copy
from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from nova import exception, test


class InitializationTest(test.NoDBTestCase):
    def fixture(self):
        from nova.virt.libvirt import driver, host
        native = object.__new__(driver.LibvirtDriver)
        native._host = object.__new__(host.Host)
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume,
                  data=dict(encrypted=True, target_nqn='nqn.test:volume'))
        return native, instance, ci

    def test_private_context_exact_once_live_claim_and_scope_binding(self):
        from nova.virt.libvirt import ordinary_nvme_initialization as origin
        driver, instance, ci = self.fixture()
        context = origin.Initialization(driver, instance, [ci], 'initial_build')
        self.assertRaises(exception.DeviceMutationConflict, context.claim, driver, instance, ci)
        with context:
            claim = context.claim(driver, instance, ci)
            self.assertEqual(dict(version=1, origin='initial_build', volume_id=uuids.volume), claim.audit())
            self.assertRaises(exception.DeviceMutationConflict, context.claim, driver, instance, ci)
            scope = object()
            claim.bind(driver, instance, ci, scope)
            claim.check(driver, instance, scope)
            self.assertRaises(exception.DeviceMutationConflict, claim.check, driver, instance, object())
        self.assertRaises(exception.DeviceMutationConflict, claim.check, driver, instance, scope)
        self.assertRaises(exception.DeviceMutationConflict, context.__enter__)

    def test_private_context_rejects_foreign_inputs_host_thread_and_process(self):
        from nova.virt.libvirt import ordinary_nvme_initialization as origin
        driver, instance, ci = self.fixture()
        with origin.Initialization(driver, instance, [ci], 'attach') as context:
            changed = copy.deepcopy(ci); changed['data']['target_nqn'] = 'nqn.foreign'
            self.assertRaises(exception.DeviceMutationConflict, context.claim, driver, instance, changed)
            self.assertRaises(exception.DeviceMutationConflict, context.claim, object(), instance, ci)
            with mock.patch.object(origin.THREAD, 'get_ident', return_value=-1):
                self.assertRaises(exception.DeviceMutationConflict, context.claim, driver, instance, ci)
            with mock.patch.object(origin.os, 'getpid', return_value=-1):
                self.assertRaises(exception.DeviceMutationConflict, context.claim, driver, instance, ci)
            claim = context.claim(driver, instance, ci)
            self.assertEqual('attach', claim.audit()['origin'])

    def test_spawn_rejects_foreign_or_expired_context_before_image_preparation(self):
        from nova.virt.libvirt import ordinary_nvme_initialization as origin
        driver, instance, ci = self.fixture()
        context = origin.Initialization(driver, instance, [ci], 'initial_build')
        with context:
            pass
        with mock.patch.object(driver, '_add_ephemeral_encryption_driver_bdm_attrs',
                               side_effect=AssertionError('preparation before invalid origin refusal')) as prepare:
            for invalid in (object(), context):
                self.assertRaises(exception.DeviceMutationConflict, driver.spawn,
                    None, instance, {}, [], None, {}, nvme_initialization=invalid)
            prepare.assert_not_called()

    def test_live_claim_allows_only_one_matching_initialization_send(self):
        from nova.virt.libvirt import ordinary_nvme_initialization as origin
        driver, instance, ci = self.fixture()
        with origin.Initialization(driver, instance, [ci], 'initial_build') as context:
            claim = context.claim(driver, instance, ci)
            scope = object(); claim.bind(driver, instance, ci, scope)
            self.assertRaises(exception.DeviceMutationConflict, claim.consume_format,
                driver, instance, scope, uuids.other)
            claim.consume_format(driver, instance, scope, uuids.volume)
            self.assertRaises(exception.DeviceMutationConflict, claim.consume_format,
                driver, instance, scope, uuids.volume)
