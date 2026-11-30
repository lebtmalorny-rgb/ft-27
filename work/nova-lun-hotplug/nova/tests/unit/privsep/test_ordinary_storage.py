# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Ordinary transport identity, without managed whole-LUN eligibility."""
import os
import copy
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
from unittest import mock

from nova import exception
from nova import test
from nova.privsep import lun_hotplug
from nova.tests.unit.privsep import test_lun_hotplug as scsi_inputs


class OrdinaryScsiIdentityTest(test.NoDBTestCase):
    write = scsi_inputs.IdentityTest.write
    link = scsi_inputs.IdentityTest.link
    scsi = scsi_inputs.IdentityTest.scsi

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / 'bus/scsi').mkdir(parents=True)
        self.devices = {}
        actual_stat = os.stat
        patch = mock.patch('os.stat', lambda path, *a, **kw:
            self.devices[str(path)] if str(path) in self.devices else
            actual_stat(path, *a, **kw))
        patch.start()
        self.addCleanup(patch.stop)
        self.expected = dict(protocol='fibre_channel', paths=[dict(
            target=scsi_inputs.WWPN, lun=7)])
        self.path, self.node = self.scsi()
        self.write(self.node / 'size', '8192')
        self.write(self.node / 'device/wwid', 'vendor-serial-ordinary-42')

    def test_owned_scsi_crypto_readiness_binds_current_graph_without_open(self):
        from nova.privsep import ordinary_nvme_header as header
        from nova.privsep import ordinary_nvme_crypto as crypto
        selected = SimpleNamespace(st_dev=2, st_ino=3, st_mode=stat.S_IFBLK | 0o600,
                                   st_rdev=os.makedev(8, 0))
        self.devices[self.path] = selected
        original_lstat, original_realpath = os.lstat, os.path.realpath
        with mock.patch.object(os, 'lstat', side_effect=lambda path, *a, **kw:
                selected if path == self.path else original_lstat(path, *a, **kw)), \
                mock.patch.object(os.path, 'realpath', side_effect=lambda path, **kw:
                    self.path if path == self.path else original_realpath(path, **kw)), \
                mock.patch.object(os, 'open', side_effect=AssertionError('readiness must not open block')):
            observed = header._ready_scsi(self.path, self.expected, self.root)
            self.assertEqual(2, observed['version'])
            self.assertEqual(self.expected, observed['mapping'])
            self.assertEqual([8, 0], observed['source']['device']['number'])
            self.assertEqual('vendor-serial-ordinary-42', observed['evidence']['graph']['identifier'])
            self.assertEqual(str(self.node), observed['node']['path'])
            self.assertRaises(exception.DeviceMutationConflict, crypto._path, self.path)
            self.assertRaises(exception.DeviceMutationConflict, header._ready, self.path, self.root)
            self.write(self.root / 'class/fc_transport/target3:0:2/port_name', '0x5006016843e00def')
            self.assertRaises(exception.DeviceMutationConflict, header._ready_scsi,
                              self.path, self.expected, self.root)

    def observe(self, path=None):
        from nova.privsep import ordinary_storage
        return ordinary_storage._inspect_scsi(path or self.path, self.expected,
                                              self.root)

    def test_scsi_header_reads_one_owned_fd_with_current_graph_at_each_boundary(self):
        from nova.privsep import ordinary_nvme_header as header
        import nova.privsep
        self.assertTrue(callable(getattr(header, 'inspect_scsi', None)))
        selected = SimpleNamespace(st_dev=2, st_ino=3, st_mode=stat.S_IFBLK | 0o600,
                                   st_rdev=os.makedev(8, 0))
        self.devices[self.path] = selected
        original_lstat, original_realpath = os.lstat, os.path.realpath
        actual_ready = header._ready_scsi
        with mock.patch.object(os, 'lstat', side_effect=lambda path, *a, **kw:
                selected if path == self.path else original_lstat(path, *a, **kw)), \
                mock.patch.object(os.path, 'realpath', side_effect=lambda path, **kw:
                    self.path if path == self.path else original_realpath(path, **kw)), \
                mock.patch.object(header, '_ready_scsi', side_effect=lambda path, mapping:
                    actual_ready(path, mapping, self.root)) as ready, \
                mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(header.crypto.ordinary_crypt, '_supported'), \
                mock.patch.object(os, 'open', return_value=71) as opened, \
                mock.patch.object(os, 'fstat', return_value=selected), \
                mock.patch.object(os, 'pread', return_value=b'LUKS\xba\xbe\x00\x02') as read, \
                mock.patch.object(os, 'close') as close, \
                mock.patch.object(header.luks, '_capacity', return_value=8192 * 512):
            expected = actual_ready(self.path, self.expected, self.root)
            proof = header.inspect_scsi(self.path, expected, {})
            self.assertEqual(2, proof['version'])
            self.assertEqual(expected, proof['ready'])
            self.assertEqual('luks2', proof['signature'])
            self.assertEqual(4, ready.call_count)
            opened.assert_called_once_with(self.path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
            self.assertEqual([mock.call(71, 8, 0)] * 2, read.call_args_list)
            close.assert_called_once_with(71)
            header.validate_scsi(proof, {})
            self.assertRaises(exception.DeviceMutationConflict, header.validate, proof, {})

    def test_scsi_header_after_open_transport_drift_refuses_before_read_and_closes(self):
        from nova.privsep import ordinary_nvme_header as header
        import nova.privsep
        self.assertTrue(callable(getattr(header, 'inspect_scsi', None)))
        selected = SimpleNamespace(st_dev=2, st_ino=3, st_mode=stat.S_IFBLK | 0o600,
                                   st_rdev=os.makedev(8, 0))
        self.devices[self.path] = selected
        original_lstat, original_realpath = os.lstat, os.path.realpath
        actual_ready = header._ready_scsi
        def opened(*args):
            self.write(self.root / 'class/fc_transport/target3:0:2/port_name', '0x5006016843e00def')
            return 71
        with mock.patch.object(os, 'lstat', side_effect=lambda path, *a, **kw:
                selected if path == self.path else original_lstat(path, *a, **kw)), \
                mock.patch.object(os.path, 'realpath', side_effect=lambda path, **kw:
                    self.path if path == self.path else original_realpath(path, **kw)), \
                mock.patch.object(header, '_ready_scsi', side_effect=lambda path, mapping:
                    actual_ready(path, mapping, self.root)), \
                mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(header.crypto.ordinary_crypt, '_supported'), \
                mock.patch.object(os, 'open', side_effect=opened), \
                mock.patch.object(os, 'fstat', return_value=selected), \
                mock.patch.object(os, 'pread') as read, mock.patch.object(os, 'close') as close:
            expected = actual_ready(self.path, self.expected, self.root)
            self.assertRaises(exception.DeviceMutationConflict, header.inspect_scsi, self.path, expected, {})
            read.assert_not_called(); close.assert_called_once_with(71)

    def test_scsi_ready_validator_rejects_boolean_device_numbers_and_null_sysfs_path(self):
        from nova.privsep import ordinary_nvme_header as header
        ready = dict(version=2, mapping=self.expected, evidence=self.observe(),
            source=dict(path=self.path, resolved=self.path,
                source=dict(dev=2, ino=3, mode=stat.S_IFBLK | 0o600, target=None),
                device=dict(dev=2, ino=3, mode=stat.S_IFBLK | 0o600, number=[8, 0])),
            node=dict(path=str(self.node), dev=4, ino=5))
        header.validate_scsi_ready(ready)
        for variant in ('number', 'path'):
            changed = copy.deepcopy(ready)
            if variant == 'number': changed['source']['device']['number'][1] = False
            else: changed['node']['path'] += '\x00private'
            self.assertRaises(exception.DeviceMutationConflict, header.validate_scsi_ready, changed)

    def test_non_naa_identifier_is_bound_to_actual_transport(self):
        proof = self.observe()
        self.assertEqual('vendor-serial-ordinary-42',
                         proof['graph']['identifier'])
        self.assertEqual(dict(target=scsi_inputs.WWPN, lun=7),
                         proof['graph']['transport'])
        self.assertRaises(exception.LunHotplugUnsupported,
            lun_hotplug._inspect, self.path, self.expected, None, self.root)

    def test_partition_preserves_parent_offset_and_size(self):
        partition = self.node / 'sda1'
        self.write(partition / 'dev', '8:1')
        self.write(partition / 'partition', '1')
        self.write(partition / 'start', '2048')
        self.write(partition / 'size', '4096')
        self.link(self.root / 'dev/block/8:1', partition)
        self.devices['/dev/sda1'] = SimpleNamespace(st_mode=stat.S_IFBLK,
                                                  st_rdev=os.makedev(8, 1))
        proof = self.observe('/dev/sda1')
        self.assertEqual(('partition', 2048, 4096),
            (proof['graph']['kind'], proof['graph']['start'],
             proof['graph']['sectors']))
        self.assertEqual('vendor-serial-ordinary-42',
                         proof['graph']['parent']['identifier'])
        self.assertRaises(exception.LunHotplugUnsupported,
            lun_hotplug._inspect, '/dev/sda1', self.expected, None, self.root)

    def test_wrong_target_is_not_an_ordinary_shape_exception(self):
        self.write(self.root / 'class/fc_transport/target3:0:2/port_name',
                   '0x5006016843e00def')
        self.assertRaises(exception.DeviceMutationConflict, self.observe)

    def dm_mapping(self):
        node = self.root / 'devices/virtual/block/dm-0'
        self.write(node / 'dev', '5:0')
        self.write(node / 'size', '4096')
        self.write(node / 'dm/uuid', 'CRYPT-LUKS2-owned-volume')
        self.link(node / 'slaves/sda', self.node)
        self.link(self.root / 'dev/block/5:0', node)
        self.devices['/dev/dm-0'] = SimpleNamespace(st_mode=stat.S_IFBLK,
                                                   st_rdev=os.makedev(5, 0))
        return node

    def dm_table(self):
        return dict(version=1, uuid='CRYPT-LUKS2-owned-volume',
                    number=[5, 0], event=42, readonly=False, segments=[dict(
                        kind='crypt', start=0, sectors=4096, number=[8, 0],
                        offset=2048, cipher='aes-xts-plain64', key_size=256, iv_offset=0,
                        options=[])])

    def test_crypt_mapping_binds_exact_backing_range_and_transport(self):
        from nova.compute import ordinary_power_contract
        from nova.privsep import ordinary_dm
        self.dm_mapping()
        with mock.patch.object(ordinary_dm, 'active_table',
                               return_value=self.dm_table()) as table:
            proof = self.observe('/dev/dm-0')
        self.assertEqual(2, table.call_count)
        self.assertEqual(self.dm_table(), proof['graph']['table'])
        self.assertEqual('vendor-serial-ordinary-42',
                         proof['graph']['slaves'][0]['identifier'])
        ci = dict(driver_volume_type='fibre_channel', data=dict(
            target_wwn=[scsi_inputs.WWPN], target_lun=7))
        ordinary_power_contract.scsi_evidence(ci, proof)

    def test_crypt_range_and_table_change_are_refused(self):
        from nova.privsep import ordinary_dm
        self.dm_mapping()
        bad = self.dm_table()
        bad['segments'][0]['offset'] = 5000
        with mock.patch.object(ordinary_dm, 'active_table', return_value=bad):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.observe, '/dev/dm-0')
        changed = self.dm_table()
        changed['event'] += 1
        with mock.patch.object(ordinary_dm, 'active_table',
                               side_effect=[self.dm_table(), changed]):
            self.assertRaises(exception.DeviceMutationConflict,
                              self.observe, '/dev/dm-0')

    def test_actual_multipath_table_binds_all_slaves(self):
        from nova.compute import ordinary_power_contract
        from nova.tests.unit.privsep.test_ordinary_dm import OrdinaryDmTableTest
        from nova.privsep import ordinary_dm
        node = self.dm_mapping()
        self.write(node / 'dm/uuid', 'mpath-vendor-ordinary-42')
        unused, second = self.scsi(name='sdb', minor=16, host=4)
        self.write(second / 'size', '8192')
        self.write(second / 'device/wwid', 'vendor-serial-ordinary-42')
        self.link(node / 'slaves/sdb', second)

        def response(fd, command, buffer, mutate):
            # The concrete ioctl reader parses the real TABLE-shaped payload.
            OrdinaryDmTableTest.response(SimpleNamespace(
                UUID='mpath-vendor-ordinary-42'), buffer, [('multipath', 0, 4096,
                b'0 1 alua 1 1 service-time 0 2 2 8:0 1 100 8:16 1 50 ')])
            import struct
            struct.pack_into('=Q', buffer, 40, 5 << 8)
        with mock.patch.object(ordinary_dm.os, 'open', return_value=17), \
                mock.patch.object(ordinary_dm.os, 'close'), \
                mock.patch.object(ordinary_dm.fcntl, 'ioctl', side_effect=response):
            proof = self.observe('/dev/dm-0')
        ci = dict(driver_volume_type='fibre_channel', data=dict(
            target_wwn=[scsi_inputs.WWPN], target_lun=7))
        ordinary_power_contract.scsi_evidence(ci, proof)
        self.assertEqual(2, len(proof['graph']['slaves']))
        import copy
        for change in ('identifier', 'number', 'sectors', 'throughput', 'selector'):
            with self.subTest(change=change):
                bad = copy.deepcopy(proof)
                if change in ('identifier', 'number', 'sectors'):
                    bad['graph']['slaves'][1][change] = {
                        'identifier': 'foreign-resource', 'number': [8, 32],
                        'sectors': 2048}[change]
                else:
                    group = bad['graph']['table']['segments'][0]['groups'][0]
                    if change == 'throughput':
                        group['paths'][1]['args'][1] = 101
                    else:
                        group['selector'] = 'unknown'
                self.assertRaises(exception.DeviceMutationConflict,
                                  ordinary_power_contract.scsi_evidence, ci, bad)
