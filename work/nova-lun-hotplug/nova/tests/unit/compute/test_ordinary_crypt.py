# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Public external-crypto grammar and installed custom-link round trips."""
from nova import exception
from nova import test


class OrdinaryCryptTest(test.NoDBTestCase):
    def test_plain_help_preserves_compiled_password_hash_with_overrides(self):
        from nova.compute import ordinary_crypt
        output = ('cryptsetup 2.7.0 flags: UDEV BLKID KEYRING\n'
                  'Default compiled-in device cipher parameters:\n'
                  '\tplain: aes-cbc-essiv:sha256, Key: 256 bits, '
                  'Password hashing: ripemd160\n')
        defaults = ordinary_crypt.plain_defaults(output)
        self.assertEqual(dict(cipher='aes-cbc-essiv:sha256', key_size=256,
                              hash='ripemd160'), defaults)
        self.assertEqual(dict(cipher='aes-xts-plain64', key_size=512,
                              hash='ripemd160'), ordinary_crypt.plain_policy(
                                  defaults, dict(cipher='aes-xts-plain64',
                                                 key_size=512)))

    def test_plain_defaults_unknown_duplicate_and_wrong_profile_refuse(self):
        from nova.compute import ordinary_crypt
        output = ('cryptsetup 2.7.0 flags: UDEV\n'
                  '\tplain: aes-cbc-essiv:sha256, Key: 256 bits, '
                  'Password hashing: ripemd160\n')
        for value in (output + output, output.replace('2.7.0', '2.6.0'),
                      output.replace('ripemd160', 'unknown'),
                      output.replace('256 bits', '0 bits')):
            with self.subTest(value=value):
                self.assertRaises(exception.DeviceMutationConflict,
                                  ordinary_crypt.plain_defaults, value)

    def test_custom_link_roundtrip_keeps_raw_path_and_one_mapper_name(self):
        from nova.compute import ordinary_crypt
        from os_brick import utils
        raw = '/dev/disk/by-path/pci-0000:00:01.0-fc-0x123-lun-0'
        value = ordinary_crypt.publication(raw)
        self.assertEqual(raw, value['raw'])
        self.assertEqual(utils._symlink_name_from_device_path(raw), value['link'])
        self.assertEqual(raw, utils._device_path_from_symlink(value['link']))
        self.assertEqual(value, ordinary_crypt.publication(value['link']))
        self.assertEqual('CRYPT-PLAIN-' + value['name'],
                         ordinary_crypt.mapping_uuid('plain', value['name']))

    def test_ambiguous_encoding_and_illegal_mapper_name_refuse(self):
        from nova.compute import ordinary_crypt
        for raw in ('/dev/a+b', '/dev/../tmp/device', '/dev//sda',
                    '/dev/disk/by-id/os-brick+dev+disk+by-id+os-brick+dev+sda',
                    '/dev/' + 'a' * 140, '/tmp/not-device'):
            with self.subTest(raw=raw):
                self.assertRaises(exception.DeviceMutationConflict,
                                  ordinary_crypt.publication, raw)
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_crypt.mapping_uuid, 'luks2', 'a' * 128,
            '11111111-1111-1111-1111-111111111111')

    def test_long_native_uuid_is_bounded_without_changing_full_name(self):
        from nova.compute import ordinary_crypt
        name = 'crypt-' + 'a' * 94
        identifier = '11111111-1111-1111-1111-111111111111'
        expected = ('CRYPT-LUKS2-' + identifier.replace('-', '') + '-' + name)[:128]
        self.assertEqual(expected, ordinary_crypt.mapping_uuid('luks2', name, identifier))
        self.assertEqual(128, len(expected))
