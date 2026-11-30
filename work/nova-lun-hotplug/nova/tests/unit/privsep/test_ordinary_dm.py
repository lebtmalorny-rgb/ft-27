# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Synthetic DM ABI data only: never open a real mapper control device."""
import json
import struct
import traceback
from unittest import mock

from nova import exception
from nova import test


class OrdinaryDmTableTest(test.NoDBTestCase):
    UUID = 'CRYPT-LUKS2-test-owned-volume'
    CANARY = b':32:logon:synthetic-key-canary-DO-NOT-RETURN'

    def response(self, buffer, segments=None):
        segments = segments or [
            ('crypt', 0, 4096, b'aes-xts-plain64 ' + self.CANARY +
             b' 0 8:0 2048 1 allow_discards'),
            ('linear', 4096, 4096, b'8:16 1024')]
        offset = 312
        for kind, start, length, params in segments:
            end = offset + 40 + len(params) + 1
            following = (end + 7) & ~7
            struct.pack_into('=QQiI16s', buffer, offset, start, length, 0,
                             following - 312, kind.encode())
            buffer[offset + 40:end] = params + b'\0'
            offset = following
        struct.pack_into('=3I3IiI', buffer, 0, 4, 48, 0, end, 312,
                         len(segments), 0, (1 << 4) | (1 << 5) | (1 << 11))
        struct.pack_into('=I', buffer, 32, 71)
        struct.pack_into('=Q', buffer, 40, 253 << 8)
        buffer[176:176 + len(self.UUID)] = self.UUID.encode()

    def reader(self, mutate=None):
        from nova.privsep import ordinary_dm
        self.buffers = []

        def ioctl(fd, command, buffer, mutate_flag):
            self.assertEqual((91, 0xc138fd0c, True),
                             (fd, command, mutate_flag))
            self.assertEqual((4, 45, 0), struct.unpack_from('=3I', buffer))
            self.assertEqual((1 << 4) | (1 << 11) | (1 << 15),
                             struct.unpack_from('=I', buffer, 28)[0])
            self.buffers.append(buffer)
            self.response(buffer)
            if mutate:
                mutate(buffer)
        self.useFixture_mock = mock.patch.multiple(ordinary_dm.os,
            open=mock.Mock(return_value=91), close=mock.Mock())
        self.useFixture_mock.start()
        self.addCleanup(self.useFixture_mock.stop)
        patch = mock.patch.object(ordinary_dm.fcntl, 'ioctl', side_effect=ioctl)
        patch.start()
        self.addCleanup(patch.stop)
        return ordinary_dm

    def assert_wiped(self):
        self.assertTrue(self.buffers)
        for buffer in self.buffers:
            self.assertFalse(any(buffer))

    def test_multisegment_keyless_result_and_full_wipe(self):
        reader = self.reader()
        proof = reader.active_table(self.UUID, [253, 0])
        self.assertEqual(dict(version=1, uuid=self.UUID, number=[253, 0],
            event=71, readonly=False, segments=[
                dict(kind='crypt', start=0, sectors=4096, number=[8, 0],
                     offset=2048, cipher='aes-xts-plain64', key_size=256, iv_offset=0,
                     options=['allow_discards']),
                dict(kind='linear', start=4096, sectors=4096,
                     number=[8, 16], offset=1024)]), proof)
        self.assertNotIn(self.CANARY.decode(), json.dumps(proof))
        self.assert_wiped()

    def test_ioctl_exception_has_fixed_error_and_wipes_buffer(self):
        def fail(buffer):
            raise OSError(self.CANARY.decode())
        reader = self.reader(fail)
        error = self.assertRaises(exception.DeviceMutationUnsupported,
                                  reader.active_table, self.UUID, [253, 0])
        self.assertNotIn(self.CANARY.decode(), ''.join(
            traceback.format_exception(type(error), error, error.__traceback__)))
        self.assert_wiped()

    def test_unframed_target_never_reaches_payload_parser(self):
        reader = self.reader(lambda buffer: struct.pack_into(
            '=16s', buffer, 312 + 24, b'unrecognized'))
        with mock.patch.object(reader, '_segments',
                               side_effect=AssertionError('unsafe parser')):
            self.assertRaises(exception.DeviceMutationUnsupported,
                              reader.active_table, self.UUID, [253, 0])
        self.assert_wiped()

    def test_all_keys_are_wiped_before_first_payload_decode(self):
        reader = self.reader(lambda buffer: self.response(buffer, [
            ('crypt', 0, 4096, b'aes-xts-plain64 ' + self.CANARY +
             b' 0 8:0 2048'),
            ('crypt', 4096, 4096, b'aes-xts-plain64 ' + self.CANARY +
             b' 4096 8:16 1024')]))
        original = reader._segments

        def decode(buffer, framing):
            self.assertNotIn(self.CANARY, buffer)
            return original(buffer, framing)
        with mock.patch.object(reader, '_segments', side_effect=decode):
            self.assertEqual(2, len(reader.active_table(
                self.UUID, [253, 0])['segments']))
        self.assert_wiped()

    def test_malformed_truncated_and_changed_identity_wipe_without_decode(self):
        mutations = [
            lambda b: struct.pack_into('=I', b, 12, len(b) + 1),
            lambda b: struct.pack_into('=I', b, 12, 355),
            lambda b: struct.pack_into('=I', b, 20, 65),
            lambda b: struct.pack_into('=I', b, 28, (1 << 4) | (1 << 5) |
                                       (1 << 11) | (1 << 8)),
            lambda b: struct.pack_into('=I', b, 28, (1 << 4) | (1 << 5) |
                                       (1 << 11) | (1 << 12)),
            lambda b: struct.pack_into('=Q', b, 40, 253 << 8 | 1),
            lambda b: b.__setitem__(176, ord('X')),
            lambda b: struct.pack_into('=I', b, 312 + 20, 1),
            lambda b: b.__setitem__(slice(352, 360), b'        '),
        ]
        reader = self.reader()
        for mutate in mutations:
            with self.subTest(mutation=mutations.index(mutate)):
                def ioctl(fd, command, buffer, flag):
                    self.buffers.append(buffer)
                    self.response(buffer)
                    mutate(buffer)
                reader.fcntl.ioctl.side_effect = ioctl
                with mock.patch.object(reader, '_segments') as decode:
                    error = self.assertRaises(
                        exception.DeviceMutationUnsupported,
                        reader.active_table, self.UUID, [253, 0])
                    decode.assert_not_called()
                    self.assertIsNone(error.__context__)
                self.assert_wiped()

    def test_qualified_abi_floor_newer_and_incompatible(self):
        reader = self.reader()
        for version in ((4, 45, 0), (4, 48, 0), (4, 50, 1), (4, 44, 0), (5, 0, 0)):
            with self.subTest(version=version):
                def ioctl(fd, command, buffer, flag):
                    self.buffers.append(buffer)
                    self.response(buffer)
                    struct.pack_into('=3I', buffer, 0, *version)
                reader.fcntl.ioctl.side_effect = ioctl
                if version[0] == 4 and version[1] >= 45:
                    reader.active_table(self.UUID, [253, 0])
                else:
                    self.assertRaises(exception.DeviceMutationUnsupported,
                                      reader.active_table, self.UUID, [253, 0])
                self.assert_wiped()

    def test_multipath_groups_bind_each_device_and_policy(self):
        reader = self.reader(lambda buffer: self.response(buffer, [
            ('multipath', 0, 4096,
             b'3 queue_if_no_path pg_init_retries 5 1 alua '
             b'2 1 round-robin 0 1 1 8:0 1 service-time 0 1 2 8:16 1 100 ')]))
        proof = reader.active_table(self.UUID, [253, 0])
        self.assertEqual([dict(kind='multipath', start=0, sectors=4096,
            features=['queue_if_no_path', 'pg_init_retries', '5'],
            handler='alua', selected=1, groups=[
                dict(selector='round-robin', paths=[dict(number=[8, 0], args=[1])]),
                dict(selector='service-time', paths=[dict(number=[8, 16], args=[1, 100])])])],
            proof['segments'])
        self.assert_wiped()

    def test_existing_iscsi_crypt_uuid_preserves_colon_name(self):
        self.UUID = 'CRYPT-LUKS2-owned-crypt-ip-192.0.2.20:3260-iscsi-iqn.2000:volume-lun-7'
        reader = self.reader()
        proof = reader.active_table(self.UUID, [253, 0])
        self.assertEqual(self.UUID, proof['uuid'])
        self.assert_wiped()

    def test_multipath_selector_zero_and_range_contracts(self):
        values = [(b'round-robin 0 1 1 8:0 0 ', True),
                  (b'queue-length 0 1 1 8:0 1 ', True),
                  (b'service-time 0 1 2 8:0 0 0 ', True),
                  (b'service-time 0 1 2 8:0 1 100 ', True),
                  (b'round-robin 1 9 1 1 8:0 1 ', False),
                  (b'round-robin 0 1 2 8:0 1 1 ', False),
                  (b'queue-length 0 1 1 8:0 2 ', False),
                  (b'service-time 0 1 2 8:0 1 101 ', False),
                  (b'service-time 0 1 1 8:0 1 ', False),
                  (b'unknown-selector 0 1 1 8:0 1 ', False),
                  (b'queue-length 0 2 1 8:0 1 8:0 1 ', False)]
        reader = self.reader()
        for value, valid in values:
            with self.subTest(value=value):
                def ioctl(fd, command, buffer, mutate):
                    self.buffers.append(buffer)
                    self.response(buffer, [('multipath', 0, 4096,
                                            b'0 0 1 1 ' + value)])
                reader.fcntl.ioctl.side_effect = ioctl
                if valid:
                    proof = reader.active_table(self.UUID, [253, 0])
                    self.assertEqual('multipath', proof['segments'][0]['kind'])
                else:
                    self.assertRaises(exception.DeviceMutationUnsupported,
                        reader.active_table, self.UUID, [253, 0])
                self.assert_wiped()

    def test_multipath_before_crypt_still_scrubs_all_keys_before_decode(self):
        reader = self.reader(lambda buffer: self.response(buffer, [
            ('multipath', 0, 4096, b'0 0 1 1 round-robin 0 1 1 8:0 1 '),
            ('crypt', 4096, 4096,
             b'aes-xts-plain64 ' + self.CANARY + b' 0 8:16 2048')]))
        segments = reader._segments

        def scrubbed(buffer, frames):
            self.assertNotIn(self.CANARY, buffer)
            return segments(buffer, frames)
        with mock.patch.object(reader, '_segments', side_effect=scrubbed):
            proof = reader.active_table(self.UUID, [253, 0])
        self.assertNotIn(self.CANARY.decode(), json.dumps(proof))
        self.assert_wiped()
