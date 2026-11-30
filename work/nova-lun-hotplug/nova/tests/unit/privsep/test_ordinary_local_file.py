# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Real regular files with simulated Linux mount/fstatfs ABI only."""
import copy
import os
import struct
from unittest import mock

import fixtures

from nova import exception
from nova import test
from nova.privsep import ordinary_local_file as local
from nova.tests.unit.privsep import test_ordinary_luks as luks_fixture
from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsGraphFiles, NfsPinnedABI


class OrdinaryLocalFileTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.directory = os.path.realpath(self.useFixture(fixtures.TempDir()).path)
        self.path = os.path.join(self.directory, 'disk')
        self.abi = self.useFixture(NfsPinnedABI())
        self.abi.local_mount(self.directory)
        with open(self.path, 'wb') as stream:
            stream.write(b'root-data')
            stream.truncate(1024 ** 2)

    def test_raw_xfs_identity_and_mount_are_fresh(self):
        proof = local._observe(self.path, 'raw')
        local.validate(proof, self.path, 'raw')
        self.assertEqual(os.stat(self.path).st_ino, proof['nodes'][0]['node']['file']['ino'])
        self.assertEqual(91, proof['nodes'][0]['node']['file']['mount_id'])
        self.assertEqual('xfs', proof['nodes'][0]['policy']['fstype'])
        self.assertEqual({}, self.abi.fds)

    def test_ext4_is_positively_identified(self):
        self.abi.local_mount(self.directory, 'ext4')
        self.assertEqual('ext4', local._observe(self.path, 'raw')['nodes'][0]['policy']['fstype'])

    def test_standalone_plain_qcow2_is_checked_from_actual_header(self):
        NfsGraphFiles(self.directory).image('disk', encrypted=False)
        proof = local._observe(self.path, 'qcow2')
        self.assertIsNone(proof['nodes'][0]['node']['backing'])
        self.assertIsNone(proof['nodes'][0]['node']['header'])
        self.assertEqual('qcow2', proof['nodes'][0]['node']['format'])

    def test_missing_backing_is_a_conflict(self):
        NfsGraphFiles(self.directory).image('disk', backing='base', encrypted=False)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')
        self.assertEqual({}, self.abi.fds)

    def test_encrypted_qcow2_is_not_plain_local_evidence(self):
        NfsGraphFiles(self.directory).image('disk', encrypted=True)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')

    def test_foreign_nfs_mount_is_not_local_even_at_another_path(self):
        self.abi.local_mount(self.directory, 'nfs')
        self.assertRaises(exception.DeviceMutationUnsupported, local._observe, self.path, 'raw')
        self.assertFalse(any(path == 'disk' for path, flags in self.abi.opens))

    def test_filesystem_magic_must_agree_with_mountinfo(self):
        from nova.virt.libvirt import firmware_runtime
        with mock.patch.object(firmware_runtime, '_magic', return_value=0x6969):
            self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw')
        self.assertFalse(any(path == 'disk' for path, flags in self.abi.opens))

    def test_file_bind_mount_is_refused_before_data_open(self):
        self.abi.mount_ids[self.path] = 92
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw')
        self.assertFalse(any(path.startswith('/proc/self/fd/') for path, flags in self.abi.opens))

    def test_final_symlink_is_not_followed(self):
        os.rename(self.path, self.path + '.actual')
        os.symlink(self.path + '.actual', self.path)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw')
        self.assertFalse(any(path.startswith('/proc/self/fd/') for path, flags in self.abi.opens))

    def test_replacement_between_observations_is_refused(self):
        member, calls = local._member, []
        def replaced(*args):
            if calls:
                with open(self.path + '.new', 'wb') as stream:
                    stream.truncate(1024 ** 2)
                os.replace(self.path + '.new', self.path)
            calls.append(True)
            return member(*args)
        with mock.patch.object(local, '_member', side_effect=replaced):
            self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw')
        self.assertEqual(2, len(calls))
        self.assertEqual({}, self.abi.fds)

    def test_transport_cannot_substitute_file_mount_or_format(self):
        proof = local._observe(self.path, 'raw')
        for field in ('mount_id', 'dev'):
            changed = copy.deepcopy(proof)
            changed['nodes'][0]['node']['file'][field] += 1
            self.assertRaises(exception.DeviceMutationConflict, local.validate, changed, self.path, 'raw')
        self.assertRaises(exception.DeviceMutationConflict, local.validate, proof, self.path, 'qcow2')

    def chain(self, edge='_base/base', backing_format='raw'):
        base_dir = os.path.join(self.directory, '_base')
        os.makedirs(base_dir, exist_ok=True)
        base = os.path.join(base_dir, 'base')
        with open(base, 'wb') as stream:
            stream.write(b'base-data')
            stream.truncate(1024 ** 2)
        NfsGraphFiles(self.directory).image('disk', backing=edge, encrypted=False,
                                           backing_format=backing_format)
        return base

    def test_relative_cache_chain_is_pinned_and_bounded(self):
        base = self.chain()
        proof = local._observe(self.path, 'qcow2')
        local.validate(proof, self.path, 'qcow2')
        self.assertEqual(3, proof['version'])
        self.assertEqual(['qcow2', 'raw'], [n['format'] for n in proof['nodes']])
        self.assertEqual(os.stat(base).st_ino, proof['nodes'][1]['node']['file']['ino'])
        self.assertEqual({}, self.abi.fds)

    def test_absolute_cache_chain_is_pinned(self):
        self.chain(os.path.join(self.directory, '_base/base'))
        self.assertEqual(2, len(local._observe(self.path, 'qcow2')['nodes']))

    def test_nested_qcow_chain_has_explicit_formats(self):
        self.chain(backing_format='qcow2')
        NfsGraphFiles(os.path.join(self.directory, '_base')).image('base', encrypted=False)
        self.assertEqual(['qcow2', 'qcow2'],
            [n['format'] for n in local._observe(self.path, 'qcow2')['nodes']])

    def test_parent_segments_follow_filesystem_not_lexical_normalization(self):
        # link/.. reaches real/, not the lexical directory containing link.
        os.makedirs(os.path.join(self.directory, 'real/sub'))
        os.symlink(os.path.join(self.directory, 'real/sub'), os.path.join(self.directory, 'link'))
        with open(os.path.join(self.directory, 'real/base'), 'wb') as stream:
            stream.write(b'actual-base')
        self.chain('link/../base')
        proof = local._observe(self.path, 'qcow2')
        self.assertEqual(os.path.join(self.directory, 'link/../base'), proof['nodes'][1]['source'])
        self.assertEqual(os.path.join(self.directory, 'real'), proof['nodes'][1]['directory']['resolved'])

    def test_missing_explicit_format_is_refused_before_backing_open(self):
        self.chain()
        with open(self.path, 'r+b') as stream:
            stream.seek(104)
            stream.write(struct.pack('>II', 0, 0))
        self.assertRaises(exception.DeviceMutationUnsupported, local._observe, self.path, 'qcow2')
        self.assertFalse(any(path == 'base' for path, flags in self.abi.opens))

    def test_protocol_backing_is_refused_before_open(self):
        self.chain('nbd:server:10809')
        self.assertRaises(exception.DeviceMutationUnsupported, local._observe, self.path, 'qcow2')
        self.assertFalse(any('nbd:' in path for path, flags in self.abi.opens))

    def test_final_backing_symlink_is_refused(self):
        base = self.chain()
        os.rename(base, base + '.actual')
        os.symlink(base + '.actual', base)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')
        self.assertEqual({}, self.abi.fds)

    def test_hardlink_cycle_is_refused(self):
        base = self.chain(backing_format='qcow2')
        os.unlink(base)
        os.link(self.path, base)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')

    def test_backing_on_foreign_mount_is_refused(self):
        base = self.chain()
        self.abi.mount_ids[base] = 92
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')

    def test_backing_inode_replacement_is_refused(self):
        base = self.chain()
        member, calls = local._member, []
        def replaced(directory, name, image_format, encrypted=False):
            if name == 'base':
                if calls:
                    with open(base + '.new', 'wb') as stream:
                        stream.truncate(1024 ** 2)
                    os.replace(base + '.new', base)
                calls.append(True)
            return member(directory, name, image_format, encrypted)
        with mock.patch.object(local, '_member', side_effect=replaced):
            self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')
        self.assertEqual(2, len(calls))
        self.assertEqual({}, self.abi.fds)

    def test_transport_cannot_truncate_reorder_or_redirect_chain(self):
        self.chain()
        proof = local._observe(self.path, 'qcow2')
        changed = copy.deepcopy(proof)
        changed['nodes'].pop()
        self.assertRaises(exception.DeviceMutationConflict, local.validate, changed, self.path, 'qcow2')
        changed = copy.deepcopy(proof)
        changed['nodes'].reverse()
        self.assertRaises(exception.DeviceMutationConflict, local.validate, changed, self.path, 'qcow2')
        changed = copy.deepcopy(proof)
        changed['nodes'][1]['source'] += '.other'
        self.assertRaises(exception.DeviceMutationConflict, local.validate, changed, self.path, 'qcow2')
        for version in (1, 2):
            changed = dict(proof, version=version)
            self.assertRaises(exception.DeviceMutationConflict, local.validate, changed, self.path, 'qcow2')

    def test_graph_depth_limit_is_enforced_on_actual_files(self):
        images = NfsGraphFiles(self.directory)
        for number in range(200):
            images.image('disk' if number == 0 else 'base%d' % number,
                         backing='base%d' % (number + 1) if number < 199 else None,
                         encrypted=False)
        self.assertEqual(200, len(local._observe(self.path, 'qcow2')['nodes']))
        images.image('base199', backing='base200', encrypted=False)
        images.image('base200', encrypted=False)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')
        self.assertFalse(any(path == 'base200' for path, flags in self.abi.opens))
        self.assertEqual({}, self.abi.fds)

    def test_parent_symlink_retarget_between_walks_is_refused(self):
        self.chain('link/base')
        other = os.path.join(self.directory, 'other')
        os.mkdir(other)
        with open(os.path.join(other, 'base'), 'wb') as stream:
            stream.write(b'other-data')
        link = os.path.join(self.directory, 'link')
        os.symlink(os.path.join(self.directory, '_base'), link)
        member, calls = local._member, []
        def replaced(directory, name, image_format, encrypted=False):
            if name == 'disk':
                if calls:
                    os.unlink(link)
                    os.symlink(other, link)
                calls.append(True)
            return member(directory, name, image_format, encrypted)
        with mock.patch.object(local, '_member', side_effect=replaced):
            self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')
        self.assertEqual({}, self.abi.fds)

    def encrypted_image(self, fmt):
        if fmt == 'qcow2':
            NfsGraphFiles(self.directory).image('disk', encrypted=True)
        else:
            with open(self.path, 'wb') as stream:
                stream.write(luks_fixture.OrdinaryLuksTest.header(self))
                stream.truncate(8 * 1024 ** 2)

    def public_reads_only(self, fmt):
        self.encrypted_image(fmt)
        original, reads = os.pread, []
        base = 65536 if fmt == 'qcow2' else 0
        allowed = [(0, 112), (164, 4)] + [entry for index in range(8)
            for entry in ((208 + 48 * index, 8), (248 + 48 * index, 8))]
        def checked(fd, length, offset):
            if offset >= base:
                self.assertIn((offset - base, length), allowed)
                reads.append((offset - base, length))
            return original(fd, length, offset)
        with mock.patch.object(os, 'pread', side_effect=checked):
            proof = local._observe(self.path, fmt, [0])
        self.assertEqual(allowed * 2, reads)
        self.assertEqual([0], proof['encrypted'])
        self.assertTrue(proof['nodes'][0]['encrypted'])
        self.assertEqual('aes', proof['nodes'][0]['node']['header']['cipher'])
        local.validate(proof, self.path, fmt, [0])
        self.assertEqual({}, self.abi.fds)

    def test_raw_luks_reads_public_header_without_key_material(self):
        self.public_reads_only('raw')

    def test_qcow_luks_reads_public_header_without_key_material(self):
        self.public_reads_only('qcow2')

    def test_encrypted_backing_requires_explicit_layer_hint(self):
        self.chain(backing_format='qcow2')
        NfsGraphFiles(os.path.join(self.directory, '_base')).image('base', encrypted=True)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2')
        proof = local._observe(self.path, 'qcow2', [1])
        self.assertEqual([False, True], [node['encrypted'] for node in proof['nodes']])
        self.assertEqual('aes', proof['nodes'][1]['node']['header']['cipher'])

    def test_luks2_is_not_luks1_evidence(self):
        self.encrypted_image('raw')
        with open(self.path, 'r+b') as stream:
            stream.seek(6)
            stream.write(b'\x00\x02')
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw', [0])

    def test_plain_qcow_cannot_satisfy_encrypted_xml(self):
        NfsGraphFiles(self.directory).image('disk', encrypted=False)
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2', [0])

    def test_plain_raw_cannot_satisfy_encrypted_xml(self):
        self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw', [0])

    def test_crypto_pointer_outside_file_is_rejected_before_following(self):
        self.encrypted_image('qcow2')
        with open(self.path, 'r+b') as stream:
            stream.seek(112)
            stream.write(struct.pack('>Q', 100 * 65536))
        original, reads = os.pread, []
        def checked(fd, length, offset):
            reads.append(offset)
            return original(fd, length, offset)
        with mock.patch.object(os, 'pread', side_effect=checked):
            self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'qcow2', [0])
        self.assertTrue(all(offset < 65536 for offset in reads))

    def test_public_crypto_header_drift_between_walks_is_refused(self):
        self.encrypted_image('raw')
        member, calls = local._member, []
        def changed(*args):
            if calls:
                with open(self.path, 'r+b') as stream:
                    stream.seek(164)
                    stream.write(struct.pack('>I', 2))
            calls.append(True)
            return member(*args)
        with mock.patch.object(local, '_member', side_effect=changed):
            self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw', [0])

    def test_transport_cannot_drop_encryption_or_public_header(self):
        self.encrypted_image('raw')
        proof = local._observe(self.path, 'raw', [0])
        for change in ('mask', 'node', 'header'):
            changed = copy.deepcopy(proof)
            if change == 'mask':
                changed['encrypted'] = []
            elif change == 'node':
                changed['nodes'][0]['encrypted'] = False
            else:
                changed['nodes'][0]['node']['header'] = None
            self.assertRaises(exception.DeviceMutationConflict, local.validate, changed, self.path, 'raw', [0])

    def test_encrypted_layer_hints_are_bounded_exact_positions(self):
        for encrypted in ([True], [0, 0], [1, 0], [-1], [200], {'0': True}, [1]):
            self.assertRaises(exception.DeviceMutationConflict, local._observe, self.path, 'raw', encrypted)

    def test_external_data_refused_before_encrypted_payload_read(self):
        self.encrypted_image('qcow2')
        with open(self.path, 'r+b') as stream:
            stream.seek(72)
            stream.write(struct.pack('>Q', 4))
        original, reads = os.pread, []
        def checked(fd, length, offset):
            reads.append(offset)
            return original(fd, length, offset)
        with mock.patch.object(os, 'pread', side_effect=checked):
            self.assertRaises(exception.DeviceMutationUnsupported, local._observe, self.path, 'qcow2', [0])
        self.assertTrue(all(offset < 65536 for offset in reads))
