# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""The program wrapper requires a real owner, not a truthful origin DTO.

Actual held-search/child effects and status/loss are tested in process tests;
actual Owned and current DB rendezvous are tested in IncomingDBTest.
"""
from types import SimpleNamespace
from unittest import mock

from nova import exception, test
from nova.virt.libvirt import ordinary_connector_identity as identity
from nova.virt.libvirt import ordinary_connector_process as process
from nova.virt.libvirt import ordinary_connector_program as program
from os_brick.tests.privileged import test_ordinary_connector_search as peer


class ProgramTest(test.NoDBTestCase):
    fixture = peer.SearchTest.fixture

    def test_truthful_compute_origin_dto_has_no_execution_permission(self):
        nodes, fds, calls, expected = self.fixture()
        with mock.patch.object(process.subprocess, 'Popen') as spawn:
            for present in (True, False):
                if not present:
                    del nodes['/usr/bin/nvme']
                self.assertRaises(exception.DeviceMutationConflict, program.nvme_version, expected)
        spawn.assert_not_called()
        self.assertEqual({}, fds)

    def test_non_owner_values_refuse_before_registration(self):
        with mock.patch.object(process, '_register') as register:
            for value in (None, False, {}, SimpleNamespace()):
                self.assertRaises(exception.DeviceMutationConflict, program.nvme_version, value)
        register.assert_not_called()

    def test_forged_owned_with_foreign_call_never_invokes_its_methods(self):
        forged = object.__new__(identity.Owned)
        reached = []
        forged.call = SimpleNamespace(_owner=lambda: reached.append(True))
        self.assertRaises(exception.DeviceMutationConflict, program.nvme_version, forged)
        self.assertEqual([], reached)
