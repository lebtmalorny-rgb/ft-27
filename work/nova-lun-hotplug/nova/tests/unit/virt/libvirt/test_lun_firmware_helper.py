# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import importlib
import importlib.util
import json
import subprocess
import unittest
from unittest import mock

from nova.virt.libvirt import firmware_protocol as wire


class HelperTest(unittest.TestCase):
    def module(self):
        name = 'nova.virt.libvirt.firmware_helper'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'fixed native helper consumer missing')
        return importlib.import_module(name)

    def result(self):
        return dict(version=1, uid=1001, gid=1002, groups=[1002, 1003],
            resources=[dict(role='loader', dev_major=8, dev_minor=1, ino=42,
                mount_id=4294967300, mount_id_old=1, mount_flags=0, uid=0,
                    gid=0, mode=33188,
                size=4194304, attributes=0, attributes_mask=2100)])

    def test_fixed_helper_abi_no_shell_or_arbitrary_argv(self):
        p = self.module()
        output = json.dumps(self.result()).encode()
        with mock.patch.object(p.subprocess, 'run', return_value=mock.Mock(
                returncode=0, stdout=output, stderr=b'')) as run:
            observed = p.probe(dict(uid=1001, gid=1002, groups=[1002, 1003]),
                               {'loader': '/usr/share/OVMF/CODE.fd'})
        self.assertEqual(self.result(), observed)
        args, kwargs = run.call_args
        self.assertEqual([p.HELPER], args[0])
        self.assertNotIn('shell', kwargs)
        self.assertEqual(b'NVFWP001', kwargs['input'][:8])
        self.assertEqual({}, kwargs['env'])
        self.assertTrue(kwargs['close_fds'])

    def test_helper_failure_timeout_or_bad_identity_refuses(self):
        p = self.module()
        principal = dict(uid=1001, gid=1002, groups=[1002, 1003])
        roles = {'loader': '/usr/share/OVMF/CODE.fd'}
        outcomes = [subprocess.TimeoutExpired(p.HELPER, 3),
            mock.Mock(returncode=1, stdout=b'', stderr=b'permission'),
            mock.Mock(returncode=0, stdout=b'{}', stderr=b''),
            mock.Mock(returncode=0, stdout=json.dumps(dict(
                self.result(), uid=0)).encode(), stderr=b'')]
        for outcome in outcomes:
            kwargs = {'side_effect': outcome} if isinstance(
                outcome, Exception) else {'return_value': outcome}
            with self.subTest(outcome=outcome), mock.patch.object(
                    p.subprocess, 'run', **kwargs), self.assertRaises(
                        wire.Refused):
                p.probe(principal, roles)

    def test_nvram_uid_append_immutable_and_empty_refuse(self):
        p = self.module()
        for change in ({'uid': 0}, {'attributes': 16}, {'attributes': 32},
                       {'size': 0}, {'attributes_mask': 0}):
            result = self.result()
            result['resources'] = [dict(result['resources'][0], role='nvram',
                uid=1001, gid=1002, attributes_mask=52, **{
                    k: v for k, v in change.items() if k not in ('uid', 'gid',
                    'attributes_mask')})]
            result['resources'][0].update(change)
            with self.subTest(change=change), mock.patch.object(
                    p.subprocess, 'run', return_value=mock.Mock(returncode=0,
                        stdout=json.dumps(result).encode(), stderr=b'')), \
                    self.assertRaises(wire.Refused):
                p.probe(dict(uid=1001, gid=1002, groups=[1002, 1003]),
                        {'nvram': '/var/lib/libvirt/nvram/guest.fd'})
