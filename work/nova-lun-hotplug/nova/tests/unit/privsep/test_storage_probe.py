# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
from unittest import mock

from nova import exception
from nova.privsep import libvirt
from nova import test
from nova.tests import fixtures


OFFSETS = (0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000,
           0x80000, 0x100000, 0x200000, 0x400000)


class HeaderProbeTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.useFixture(fixtures.PrivsepFixture())

    def probe(self, read=None, drift=False):
        identity = SimpleNamespace(st_mode=stat.S_IFBLK | 0o600,
                                    st_rdev=2049, st_dev=5, st_ino=17)
        changed = SimpleNamespace(st_mode=stat.S_IFBLK | 0o600,
                                   st_rdev=2050, st_dev=5, st_ino=18)
        reads = []

        def pread(fd, size, offset):
            self.assertEqual((7, 4096), (fd, size))
            reads.append(offset)
            return read(offset) if read else bytes(4096)
        with mock.patch.object(libvirt.os.path, 'realpath',
                return_value='/dev/dm-1'), mock.patch.object(
                libvirt.os, 'stat', return_value=identity), mock.patch.object(
                libvirt.os, 'open', return_value=7), mock.patch.object(
                libvirt.os, 'fstat', side_effect=[identity,
                    changed if drift else identity]), mock.patch.object(
                libvirt.os, 'pread', side_effect=pread), mock.patch.object(
                libvirt.os, 'close'):
            result = libvirt.probe_luks_header_regions('/dev/mapper/volume')
        return result, reads

    def test_complete_zero_regions_are_limited_negative_header_evidence(self):
        result, reads = self.probe()
        self.assertEqual('zero_regions', result['result'])
        self.assertEqual(list(OFFSETS), reads)
        self.assertEqual(2049, result['device_id']['rdev'])

    def test_primary_and_each_backup_signature_block_format_classification(
        self):
        for offset in OFFSETS:
            magic = b'LUKS\xba\xbe' if offset == 0 else b'SKUL\xba\xbe'
            # Unknown/corrupt version still counts as a signature: no repair
            # or fallback to formatting may follow this observation.
            result, reads = self.probe(lambda pos: (
                magic + b'\xff\xff' + bytes(4088)
                if pos == offset else bytes(4096)))
            self.assertEqual('header_present', result['result'])
            self.assertIn(offset, reads)

    def test_unrecognized_short_io_and_identity_drift_are_not_negative(self):
        self.assertRaises(exception.DeviceMutationUnsupported, self.probe,
                          lambda offset: b'x' + bytes(4095))
        self.assertRaises(exception.DeviceMutationUnsupported, self.probe,
                          lambda offset: bytes(4095))
        self.assertRaises(exception.DeviceMutationConflict, self.probe,
                          drift=True)

        def read_error(offset):
            raise OSError('device I/O failure')
        self.assertRaises(OSError, self.probe, read_error)


class MappingProbeTest(test.NoDBTestCase):
    def test_exact_inventory_and_binding_not_status_exit_classify_mapping(
        self):
        from nova.privsep import lun_hotplug
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'class/block').mkdir(parents=True)
            identity = SimpleNamespace(st_mode=stat.S_IFBLK, st_dev=5,
                st_ino=17, st_rdev=os.makedev(8, 1))
            original = os.stat

            def block_stat(path, *args, **kwargs):
                if str(path) == '/dev/selected':
                    return identity
                return original(path, *args, **kwargs)
            with mock.patch.object(libvirt.os, 'stat', side_effect=block_stat):
                self.assertEqual('absent', libvirt._encryption_mapping(
                    '/dev/selected', 'old-name', root)['kind'])
                node = root / 'class/block/dm-1'
                (node / 'dm').mkdir(parents=True)
                (node / 'slaves').mkdir()
                (node / 'dm/name').write_text('old-name')
                (node / 'dm/uuid').write_text('CRYPT-LUKS2-test-old-name')
                (node / 'dev').write_text('253:1')
                slave = root / 'class/block/sda'
                slave.mkdir()
                (slave / 'dev').write_text('8:1')
                (node / 'slaves/sda').symlink_to(slave)
                with mock.patch.object(lun_hotplug, '_dm_target_type',
                                       return_value='crypt'):
                    result = libvirt._encryption_mapping(
                        '/dev/selected', 'old-name', root)
                    self.assertEqual('crypt', result['kind'])
                    (slave / 'dev').write_text('8:2')
                    self.assertRaises(exception.DeviceMutationConflict,
                        libvirt._encryption_mapping, '/dev/selected',
                        'old-name', root)

    def test_unreadable_inventory_is_not_absence(self):
        with mock.patch.object(libvirt.os, 'stat',
            return_value=SimpleNamespace(
                st_mode=stat.S_IFBLK, st_dev=5, st_ino=17, st_rdev=2049)):
            self.assertRaises(OSError, libvirt._encryption_mapping,
                '/dev/selected', 'old-name', '/unavailable-synthetic-sysfs')


class ConnectionProbeTest(test.NoDBTestCase):
    def test_selected_identity_and_all_paths_are_required_before_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            blocks = root / 'class/block'
            blocks.mkdir(parents=True)
            for name, number in [('sda', '8:1'), ('sdb', '8:2')]:
                node = blocks / name
                node.mkdir()
                (node / 'dev').write_text(number)
            identity = SimpleNamespace(st_mode=stat.S_IFBLK, st_dev=5,
                st_ino=17, st_rdev=os.makedev(8, 1))
            original = os.stat

            def selected_stat(path, *args, **kwargs):
                if str(path) == '/dev/selected':
                    return identity
                return original(path, *args, **kwargs)
            with mock.patch.object(libvirt.os, 'stat',
                side_effect=selected_stat):
                proof = libvirt._connection_devices(
                    '/dev/selected', ['sda'], root)
                self.assertEqual(['sda'], proof['names'])
                self.assertRaises(exception.DeviceMutationConflict,
                    libvirt._connection_devices, '/dev/selected', ['sdb'],
                        root)
                self.assertRaises(exception.DeviceMutationConflict,
                    libvirt._connection_devices, '/dev/selected', [], root)
                self.assertRaises(exception.DeviceMutationConflict,
                    libvirt._connection_devices, '/dev/selected',
                    ['sda', 'sdb'], root)
                self.assertRaises(exception.DeviceMutationConflict,
                    libvirt._connection_devices_absent, proof, root)
                (blocks / 'sda/dev').unlink()
                (blocks / 'sda').rmdir()
                self.assertTrue(
                    libvirt._connection_devices_absent(proof, root))

    def test_absence_requires_complete_readable_inventory(self):
        self.assertRaises(OSError, libvirt._connection_devices_absent,
            dict(version=1, names=['sda']), '/unavailable-synthetic-sysfs')

    def test_multipath_requires_exact_complete_slaves_and_active_target(self):
        from nova.privsep import lun_hotplug
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            blocks = root / 'class/block'
            blocks.mkdir(parents=True)
            for name, number in [
                ('sda', '8:1'), ('sdb', '8:2'), ('dm-1', '7:1')]:
                node = blocks / name
                node.mkdir()
                (node / 'dev').write_text(number)
            mapping = blocks / 'dm-1'
            (mapping / 'dm').mkdir()
            (mapping / 'dm/uuid').write_text(
                'mpath-unrestricted-ordinary-wwid')
            (mapping / 'slaves').mkdir()
            for name in ('sda', 'sdb'):
                (mapping / 'slaves' / name).symlink_to(blocks / name)
            identity = SimpleNamespace(st_mode=stat.S_IFBLK, st_dev=5,
                st_ino=17, st_rdev=os.makedev(7, 1))
            original = os.stat

            def selected_stat(path, *args, **kwargs):
                if str(path) == '/dev/selected':
                    return identity
                return original(path, *args, **kwargs)
            with mock.patch.object(libvirt.os, 'stat',
                side_effect=selected_stat), \
                    mock.patch.object(lun_hotplug, '_dm_target_type',
                                      return_value='multipath') as target:
                proof = libvirt._connection_devices('/dev/selected',
                    ['sda', 'sdb'], root)
                self.assertEqual(['dm-1', 'sda', 'sdb'], proof['names'])
                self.assertRaises(exception.DeviceMutationConflict,
                    libvirt._connection_devices, '/dev/selected', ['sda'],
                        root)
                target.return_value = 'crypt'
                self.assertRaises(exception.DeviceMutationUnsupported,
                    libvirt._connection_devices, '/dev/selected',
                    ['sda', 'sdb'], root)

    def test_named_mapping_absence_requires_readable_stable_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'class/block').mkdir(parents=True)
            self.assertTrue(
                libvirt._encryption_mapping_absent('crypt-name', root))
            node = root / 'class/block/dm-1/dm'
            node.mkdir(parents=True)
            (node / 'name').write_text('crypt-name')
            self.assertRaises(exception.DeviceMutationConflict,
                libvirt._encryption_mapping_absent, 'crypt-name', root)
            (node / 'name').unlink()
            self.assertRaises(OSError, libvirt._encryption_mapping_absent,
                              'crypt-name', root)
