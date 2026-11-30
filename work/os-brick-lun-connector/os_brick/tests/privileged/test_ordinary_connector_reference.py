# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Small digest mechanics only. Actual reference positives are separate."""
import importlib
import unittest

from os_brick.privileged import ordinary_connector as origin


class ReferenceTest(unittest.TestCase):
    def test_small_known_digest_mechanics_and_equal_length_substitution(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_reference')
        # Published SHA256 test vector; NOT an accepted reference ELF.
        digest = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
        self.assertIsNone(native._check(b'abc', 3, digest))
        for changed in (b'ab', b'abcd', b'abd', bytearray(b'abc'), 'abc', None):
            self.assertRaises(origin.ObservationIncomplete, native._check, changed, 3, digest)
        self.assertRaises(origin.ObservationIncomplete, native.verify, 'nvme', b'abc')

    def test_closed_roles_reject_arbitrary_manifest_and_private_values(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_reference')
        class Text(str):
            pass
        for role in (None, {}, ['nvme'], 'PRIVATE-REFERENCE', 'nvme version',
                     '/usr/sbin/nvme', Text('nvme')):
            with self.subTest(kind=type(role).__name__):
                with self.assertRaises(origin.ObservationIncomplete) as error:
                    native.verify(role, b'PRIVATE-BYTES')
                self.assertNotIn('PRIVATE', str(error.exception))

    def test_all_closed_roles_reject_wrong_short_or_mutable_data(self):
        native = importlib.import_module('os_brick.privileged.ordinary_connector_reference')
        for role in ('nvme', 'libnvme.so.1', 'libnvme-mi.so.1', 'libjson-c.so.5',
                     'libcrypto.so.3', 'libkeyutils.so.1', 'libgcc_s.so.1',
                     'libc.so.6', 'ld-linux-x86-64.so.2', 'libz.so.1'):
            with self.subTest(role=role):
                for data in (b'', b'\x7fELF', None, bytearray(b'\x7fELF')):
                    self.assertRaises(origin.ObservationIncomplete, native.verify, role, data)
