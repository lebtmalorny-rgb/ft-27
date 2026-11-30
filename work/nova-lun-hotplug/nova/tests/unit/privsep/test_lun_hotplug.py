# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

import contextlib
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
from unittest import mock

from nova import exception
from nova.privsep import lun_hotplug
from nova import test

WWID = '6006016094602800a4ba5c89b8c3e011'
WWPN = '5006016843e00abc'
IQN = 'iqn.2000-01.com.example:array'


class IdentityTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / 'bus/scsi').mkdir(parents=True)
        self.devices = {}
        original = os.stat

        def block_stat(path, *args, **kwargs):
            if str(path) in self.devices:
                return self.devices[str(path)]
            return original(path, *args, **kwargs)
        patcher = mock.patch('nova.privsep.lun_hotplug.os.stat', block_stat)
        patcher.start()
        self.addCleanup(patcher.stop)
        dm_check = mock.patch.object(lun_hotplug, '_multipath_target')
        self.dm_check = dm_check.start()
        self.addCleanup(dm_check.stop)
        self.expected = {'protocol': 'fibre_channel',
                         'paths': [{'target': WWPN, 'lun': 7}]}

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    def link(self, path, target):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

    def scsi(self, name='sda', minor=0, target=WWPN, lun=7,
             wwid=WWID, protocol='fibre_channel', host=3):
        prefix = self.root / 'devices' / ('host%s' % host)
        if protocol == 'iscsi':
            prefix /= 'session5'
            self.write(self.root / 'class/iscsi_session/session5/targetname',
                       target)
        address = '%s:0:2:%s' % (host, lun)
        device = prefix / ('target%s:0:2' % host) / address
        block = device / 'block' / name
        self.write(block / 'dev', '8:%s' % minor)
        (block / 'slaves').mkdir()
        self.write(device / 'type', '0')
        self.write(device / 'wwid', 'naa.' + wwid)
        (device / 'subsystem').symlink_to(self.root / 'bus/scsi')
        self.link(block / 'device', device)
        self.link(self.root / ('dev/block/8:%s' % minor), block)
        self.link(self.root / 'class/block' / name, block)
        if protocol == 'fibre_channel':
            self.write(self.root / ('class/fc_transport/target%s:0:2/'
                                    'port_name' % host), '0x' + target)
        path = '/dev/' + name
        self.devices[path] = SimpleNamespace(st_mode=stat.S_IFBLK,
                                            st_rdev=os.makedev(8, minor))
        return path, block

    def inspect(self, path, saved=None):
        return lun_hotplug._inspect(path, self.expected, saved, self.root)

    def backing(self, path, kind='block'):
        return lun_hotplug._inspect_backing(path, kind, self.root)

    def test_backing_alias_and_multipath_slave_have_same_identity(self):
        self.multipath()
        self.devices['/dev/by-id/alias'] = self.devices['/dev/sda']
        for path in ('/dev/dm-0', '/dev/sda', '/dev/by-id/alias'):
            self.assertEqual({'wwids': ['3' + WWID]}, self.backing(path))

    def test_backing_partition_and_filesystem_are_not_independent(self):
        _, whole = self.scsi()
        partition = whole / 'sda1'
        self.write(partition / 'dev', '8:1')
        self.write(partition / 'partition', '1')
        self.link(self.root / 'dev/block/8:1', partition)
        self.devices['/dev/sda1'] = SimpleNamespace(
            st_mode=stat.S_IFBLK, st_rdev=os.makedev(8, 1))
        self.devices['/root.raw'] = SimpleNamespace(
            st_mode=stat.S_IFREG, st_dev=os.makedev(8, 1), st_ino=5)
        self.assertEqual({'wwids': ['3' + WWID]},
                         self.backing('/dev/sda1'))
        self.assertEqual({'wwids': ['3' + WWID]},
                         self.backing('/root.raw', 'file'))

    def test_backing_unrelated_scsi_and_raw_file_are_identified(self):
        self.scsi(wwid='1' * len(WWID))
        self.devices['/root.raw'] = SimpleNamespace(
            st_mode=stat.S_IFREG, st_dev=os.makedev(8, 0), st_ino=5)
        for path, kind in (('/dev/sda', 'block'), ('/root.raw', 'file')):
            self.assertEqual({'wwids': ['3' + '1' * len(WWID)]},
                             self.backing(path, kind))

    def test_backing_unknown_or_unreadable_is_not_disjoint(self):
        path, node = self.scsi()
        (node / 'device/wwid').unlink()
        for source, kind in ((path, 'block'), ('/missing', 'file')):
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.backing, source, kind)

    def test_backing_dependency_cycle_and_orphan_map_rejected(self):
        dm, _ = self.multipath()
        for child in (dm / 'slaves').iterdir():
            child.unlink()
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.backing, '/dev/dm-0')
        self.link(dm / 'slaves/dm-0', dm)
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.backing, '/dev/dm-0')

    def test_backing_changed_between_snapshots_is_unknown(self):
        self.scsi()
        original = lun_hotplug._backing_snapshot
        calls = [0]

        def snapshot(*args):
            result = original(*args)
            calls[0] += 1
            if calls[0] == 1:
                self.write((self.root / 'dev/block/8:0').resolve() /
                           'device/wwid', 'naa.' + '1' * len(WWID))
            return result

        with mock.patch.object(lun_hotplug, '_backing_snapshot', snapshot):
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.backing, '/dev/sda')

    def test_backing_dm_and_md_follow_all_dependencies(self):
        _, first = self.scsi()
        _, second = self.scsi(name='sdb', minor=16, host=4,
                              wwid='1' * len(WWID))
        for name, major, metadata in (('dm-5', 253, 'dm'), ('md0', 9, 'md')):
            node = self.root / 'devices/virtual/block' / name
            self.write(node / 'dev', '%s:5' % major)
            (node / metadata).mkdir()
            if metadata == 'dm':
                self.write(node / 'dm/uuid', 'LVM-example')
            self.link(node / 'slaves/sda', first)
            self.link(node / 'slaves/sdb', second)
            self.link(self.root / ('dev/block/%s:5' % major), node)
            self.devices['/dev/' + name] = SimpleNamespace(
                st_mode=stat.S_IFBLK,
                st_rdev=os.makedev(major, 5) & 0xffffffff)
            self.assertEqual({'wwids': sorted(
                ['3' + WWID, '3' + '1' * len(WWID)])},
                self.backing('/dev/' + name))

    def test_backing_no_fallback_for_non_scsi_or_excessive_graph(self):
        path, node = self.scsi()
        with mock.patch.object(lun_hotplug, '_BACKING_LIMIT', 0):
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.backing, path)
        (node / 'device/subsystem').unlink()
        (self.root / 'bus/unknown').mkdir()
        (node / 'device/subsystem').symlink_to(self.root / 'bus/unknown')
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.backing, path)

    def inventory_layout(self):
        (self.root / 'bus/scsi').mkdir(parents=True, exist_ok=True)
        for name in ('scsi_device', 'block', 'fc_transport', 'iscsi_session'):
            (self.root / 'class' / name).mkdir(parents=True, exist_ok=True)

    def expose_scsi(self, block):
        device = (block / 'device').resolve()
        self.link(self.root / 'class/scsi_device' / device.name / 'device',
                  device)

    def inventory(self):
        return lun_hotplug._observe_connection(
            self.expected, '3' + WWID, self.root)

    def test_inventory_absence_requires_complete_readable_scans(self):
        self.inventory_layout()
        self.assertEqual({'state': 'ABSENT'}, self.inventory())
        (self.root / 'class/scsi_device').rmdir()
        self.assertEqual({'state': 'UNKNOWN'}, self.inventory())

    def test_inventory_finds_path_independent_of_saved_device_name(self):
        self.inventory_layout()
        _, block = self.scsi(name='sdz')
        self.expose_scsi(block)
        self.assertEqual('CONNECTED', self.inventory()['state'])
        self.assertNotIn('sdz', str(self.inventory()))

    def test_inventory_iscsi_and_fc_matching(self):
        self.inventory_layout()
        self.expected = {'protocol': 'iscsi',
                         'paths': [{'target': IQN, 'lun': 7}]}
        _, block = self.scsi(protocol='iscsi', target=IQN)
        self.expose_scsi(block)
        self.assertEqual('CONNECTED', self.inventory()['state'])
        self.write(self.root / 'class/iscsi_session/session5/targetname',
                   IQN + '-other')
        self.assertEqual({'state': 'MISMATCH'}, self.inventory())

    def test_inventory_wrong_wwid_or_unauthorized_path_is_mismatch(self):
        self.inventory_layout()
        _, block = self.scsi()
        self.expose_scsi(block)
        device = (block / 'device').resolve()
        self.write(device / 'wwid', 'naa.' + '1' * len(WWID))
        self.assertEqual({'state': 'MISMATCH'}, self.inventory())
        self.write(device / 'wwid', 'naa.' + WWID)
        self.write(self.root / 'class/fc_transport/target3:0:2/port_name',
                   '5006016843e00fff')
        self.assertEqual({'state': 'MISMATCH'}, self.inventory())

    def test_inventory_incomplete_relevant_metadata_is_unknown(self):
        self.inventory_layout()
        _, block = self.scsi()
        self.expose_scsi(block)
        ((block / 'device').resolve() / 'wwid').unlink()
        self.assertEqual({'state': 'UNKNOWN'}, self.inventory())

    def test_inventory_orphan_multipath_map_is_not_absent(self):
        self.inventory_layout()
        node = self.root / 'devices/virtual/block/dm-9'
        self.write(node / 'dm/uuid', 'mpath-3' + WWID)
        self.write(node / 'dev', '253:9')
        (node / 'slaves').mkdir()
        self.link(self.root / 'class/block/dm-9', node)
        self.link(self.root / 'dev/block/253:9', node)
        self.assertEqual('CONNECTED', self.inventory()['state'])

    def test_inventory_missing_transport_interface_is_unknown(self):
        self.inventory_layout()
        (self.root / 'class/fc_transport').rmdir()
        self.assertEqual({'state': 'UNKNOWN'}, self.inventory())

    def test_inventory_unknown_scsi_transport_is_not_absence(self):
        self.inventory_layout()
        _, block = self.scsi()
        self.expose_scsi(block)
        transport = self.root / 'class/fc_transport/target3:0:2'
        (transport / 'port_name').unlink()
        transport.rmdir()
        self.assertEqual({'state': 'UNKNOWN'}, self.inventory())

    def test_inventory_local_sata_and_non_scsi_block_are_unrelated(self):
        self.inventory_layout()
        device = self.root / 'devices/pci/ata1/host4/target4:0:0/4:0:0:0'
        device.mkdir(parents=True)
        self.link(self.root / 'class/scsi_device/4:0:0:0/device', device)
        local = self.root / 'devices/virtual/block/loop0'
        local.mkdir(parents=True)
        self.link(self.root / 'class/block/loop0', local)
        self.assertEqual({'state': 'ABSENT'}, self.inventory())

    def test_inventory_block_without_scsi_inventory_entry_is_unknown(self):
        self.inventory_layout()
        self.scsi()
        self.assertEqual({'state': 'UNKNOWN'}, self.inventory())

    def test_inventory_mapper_with_missing_metadata_is_unknown(self):
        self.inventory_layout()
        node = self.root / 'devices/virtual/block/dm-9'
        node.mkdir(parents=True)
        self.link(self.root / 'class/block/dm-9', node)
        self.assertEqual({'state': 'UNKNOWN'}, self.inventory())

    def test_inventory_bound_stops_consuming_directory_entries(self):
        def entries():
            for i in range(3):
                yield SimpleNamespace(name=str(i))
            self.fail('inventory consumed beyond bound plus one')

        with mock.patch.object(lun_hotplug, '_INVENTORY_LIMIT', 2), \
                mock.patch.object(lun_hotplug.os, 'scandir') as scan:
            scan.return_value.__enter__.return_value = entries()
            self.assertRaises(exception.LunHotplugUnsupported,
                              lun_hotplug._inventory_names, self.root)
        scan.return_value.__exit__.assert_called_once()

    def test_inventory_and_inspector_never_use_eager_listdir(self):
        self.inventory_layout()
        path, block = self.scsi()
        self.expose_scsi(block)
        with mock.patch.object(lun_hotplug.os, 'listdir',
                               side_effect=AssertionError('eager listdir')):
            self.assertEqual('CONNECTED', self.inventory()['state'])
            self.assertEqual('3' + WWID, self.inspect(path)['wwid'])

    def scandir_from(self, iterator):
        @contextlib.contextmanager
        def scan(path):
            yield iterator(Path(path))
        return scan

    def bounded_chain_iterator(self, watched, overflow_on_call=1):
        original = Path.iterdir
        visits, consumed = [], []

        def iterdir(path):
            if path != watched:
                yield from original(path)
                return
            visits.append(path)
            if len(visits) < overflow_on_call:
                yield from original(path)
                return
            for i in range(9):
                consumed.append(i)
                yield path / ('entry%s' % i)
            self.fail('helper consumed more than limit plus one entries')

        return iterdir, visits, consumed

    def test_inventory_scsi_whole_helper_respects_bound(self):
        self.inventory_layout()
        _, block = self.scsi()
        self.expose_scsi(block)
        iterdir, visits, consumed = self.bounded_chain_iterator(block)
        with mock.patch.object(lun_hotplug, '_INVENTORY_LIMIT', 8), \
                mock.patch.object(lun_hotplug.os, 'scandir',
                                  self.scandir_from(iterdir)):
            self.assertEqual({'state': 'UNKNOWN'}, self.inventory())
        self.assertEqual(1, len(visits))
        self.assertEqual(9, len(consumed))

    def test_inventory_mapper_whole_reread_respects_bound(self):
        self.inventory_layout()
        node = self.root / 'devices/virtual/block/dm-9'
        self.write(node / 'dm/uuid', 'mpath-3' + WWID)
        self.write(node / 'dev', '253:9')
        (node / 'slaves').mkdir()
        self.link(self.root / 'class/block/dm-9', node)
        self.link(self.root / 'dev/block/253:9', node)
        iterdir, visits, consumed = self.bounded_chain_iterator(node, 2)
        with mock.patch.object(lun_hotplug, '_INVENTORY_LIMIT', 8), \
                mock.patch.object(lun_hotplug.os, 'scandir',
                                  self.scandir_from(iterdir)):
            self.assertEqual({'state': 'UNKNOWN'}, self.inventory())
        self.assertEqual(2, len(visits))
        self.assertEqual(9, len(consumed))

    def test_inventory_direct_scsi_slave_check_reads_only_one_entry(self):
        self.inventory_layout()
        _, block = self.scsi()
        self.expose_scsi(block)
        original = Path.iterdir
        consumed = []

        def iterdir(path):
            if path != block / 'slaves':
                yield from original(path)
                return
            consumed.append('first')
            yield path / 'first'
            self.fail('direct SCSI slave check must stop at the first entry')

        with mock.patch.object(lun_hotplug.os, 'scandir',
                                  self.scandir_from(iterdir)):
            self.assertEqual({'state': 'UNKNOWN'}, self.inventory())
        self.assertEqual(['first'], consumed)

    def test_inspector_multipath_slave_scans_both_obey_bound(self):
        dm, other = self.multipath()
        for overflow_on in (1, 2):
            iterdir, visits, consumed = self.bounded_chain_iterator(
                dm / 'slaves', overflow_on)
            with mock.patch.object(lun_hotplug, '_INVENTORY_LIMIT', 8), \
                    mock.patch.object(lun_hotplug.os, 'scandir',
                                  self.scandir_from(iterdir)):
                self.assertRaises(exception.LunHotplugUnsupported,
                                  self.inspect, '/dev/dm-0')
            self.assertEqual(overflow_on, len(visits))
            self.assertEqual(9, len(consumed))

    def test_inventory_scan_bound_is_unknown(self):
        self.inventory_layout()
        with mock.patch.object(lun_hotplug, '_INVENTORY_LIMIT', 1):
            self.assertEqual({'state': 'UNKNOWN'}, self.inventory())

    def test_inventory_change_between_scans_is_unknown(self):
        self.inventory_layout()
        original = lun_hotplug._connection_snapshot
        count = [0]

        def changing(*args):
            result = original(*args)
            count[0] += 1
            if count[0] == 1:
                _, block = self.scsi()
                self.expose_scsi(block)
            return result

        with mock.patch.object(lun_hotplug, '_connection_snapshot', changing):
            self.assertEqual({'state': 'UNKNOWN'}, self.inventory())
        self.assertEqual(2, count[0])

    def test_fc_whole_lun_derives_wwid_without_declared_identifier(self):
        path, _ = self.scsi()
        result = self.inspect(path)
        self.assertEqual('3' + WWID, result['wwid'])
        self.assertEqual([{'target': WWPN, 'lun': 7}], result['paths'])
        self.assertNotIn('/dev', str(result))

    def test_iscsi_whole_lun(self):
        self.expected = {'protocol': 'iscsi',
                         'paths': [{'target': IQN, 'lun': 7}]}
        path, _ = self.scsi(protocol='iscsi', target=IQN)
        self.assertEqual('3' + WWID, self.inspect(path)['wwid'])

    def test_wrong_target_lun_and_saved_wwid_fail_closed(self):
        path, _ = self.scsi()
        for expected in [dict(target='5006016843e00def', lun=7),
                         dict(target=WWPN, lun=8)]:
            self.expected['paths'] = [expected]
            self.assertRaises(exception.LunHotplugConflict,
                              self.inspect, path)
        self.expected['paths'] = [{'target': WWPN, 'lun': 7}]
        self.assertRaises(exception.LunHotplugConflict,
                          self.inspect, path, '3' + 'a' * 32)

    def test_partition_nonblock_dev_number_and_non_scsi_rejected(self):
        path, block = self.scsi()
        self.write(block / 'partition', '1')
        self.assertRaises(exception.LunHotplugUnsupported, self.inspect, path)
        (block / 'partition').unlink()
        self.devices[path].st_mode = stat.S_IFREG
        self.assertRaises(exception.LunHotplugUnsupported, self.inspect, path)
        self.devices[path].st_mode = stat.S_IFBLK
        self.write(block / 'dev', '8:1')
        self.assertRaises(exception.LunHotplugUnsupported, self.inspect, path)
        self.write(block / 'dev', '8:0')
        (block / 'device/subsystem').unlink()
        self.assertRaises(exception.LunHotplugUnsupported, self.inspect, path)

    def multipath(self):
        _, a = self.scsi()
        _, b = self.scsi(name='sdb', minor=16, host=4)
        dm = self.root / 'devices/virtual/block/dm-0'
        self.write(dm / 'dev', '253:0')
        self.write(dm / 'dm/uuid', 'mpath-3' + WWID)
        self.link(dm / 'slaves/sda', a)
        self.link(dm / 'slaves/sdb', b)
        self.link(self.root / 'dev/block/253:0', dm)
        self.devices['/dev/dm-0'] = SimpleNamespace(
            st_mode=stat.S_IFBLK, st_rdev=os.makedev(253, 0) & 0xffffffff)
        return dm, b

    def test_multipath_normalizes_wwid_and_verifies_every_slave(self):
        self.multipath()
        self.assertEqual('3' + WWID, self.inspect('/dev/dm-0')['wwid'])
        self.assertEqual('3' + WWID,
                         self.inspect('/dev/dm-0', 'naa.' + WWID)['wwid'])

    def test_other_dm_targets_empty_or_mixed_slaves_rejected(self):
        dm, b = self.multipath()
        for uuid in ['LVM-' + WWID, 'CRYPT-' + WWID, 'part1-mpath-3' + WWID]:
            self.write(dm / 'dm/uuid', uuid)
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.inspect, '/dev/dm-0')
        self.write(dm / 'dm/uuid', 'mpath-3' + WWID)
        self.write(b / 'device/wwid', 'naa.' + 'a' * 32)
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.inspect, '/dev/dm-0')
        for slave in (dm / 'slaves').iterdir():
            slave.unlink()
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.inspect, '/dev/dm-0')

    def test_missing_unreadable_or_disappearing_identity_is_unknown(self):
        path, block = self.scsi()
        with mock.patch.object(Path, 'read_text', side_effect=PermissionError):
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.inspect, path)
        (block / 'device/wwid').unlink()
        self.assertRaises(exception.LunHotplugUnsupported, self.inspect, path)

    def test_unknown_wwid_representation_is_not_guessed(self):
        for value in ['volume-uuid', '', 'naa.nothex', 'mpath-xxx']:
            self.assertRaises(exception.LunHotplugUnsupported,
                              lun_hotplug.normalize_wwid, value)

    def test_dm_target_type_is_verified_not_inferred_from_uuid(self):
        self.multipath()
        self.dm_check.side_effect = exception.LunHotplugUnsupported
        self.assertRaises(exception.LunHotplugUnsupported,
                          self.inspect, '/dev/dm-0')

    def test_identity_disappearing_during_validation_is_unknown(self):
        path, block = self.scsi()
        original = os.stat
        count = 0

        def disappearing(name, *args, **kwargs):
            nonlocal count
            if str(name) == path:
                count += 1
                if count == 2:
                    (block / 'device/wwid').unlink()
            return original(name, *args, **kwargs)
        with mock.patch.object(lun_hotplug.os, 'stat', disappearing):
            self.assertRaises(exception.LunHotplugUnsupported,
                              self.inspect, path)

    def test_late_authorized_slave_matches_allowlist_and_saved_wwid(self):
        dm, second = self.multipath()
        other = '5006016843e00def'
        self.write(self.root / 'class/fc_transport/target4:0:2/port_name',
                   '0x' + other)
        self.expected['paths'].append({'target': other, 'lun': 7})
        (dm / 'slaves/sdb').unlink()
        first = self.inspect('/dev/dm-0')
        self.assertEqual([{'target': WWPN, 'lun': 7}], first['paths'])
        self.link(dm / 'slaves/sdb', second)
        recovered = self.inspect('/dev/dm-0', first['wwid'])
        self.assertEqual(self.expected['paths'], recovered['paths'])
        self.write(self.root / 'class/fc_transport/target4:0:2/port_name',
                   '0x5006016843e00eee')
        self.assertRaises(exception.LunHotplugConflict,
                          self.inspect, '/dev/dm-0', first['wwid'])


class DmStatusTest(test.NoDBTestCase):
    def test_only_active_multipath_status_query_without_table_or_flush(self):
        import struct

        def status(fd, command, buffer, mutate):
            self.assertEqual(0xc138fd0c, command)
            self.assertEqual(1 << 11, struct.unpack_from('=I', buffer, 28)[0])
            self.assertEqual(b'mpath-3' + WWID.encode(),
                             bytes(buffer[176:305]).split(b'\0')[0])
            struct.pack_into('=I', buffer, 12, 353)
            struct.pack_into('=I', buffer, 20, 1)
            struct.pack_into('=I', buffer, 28, (1 << 5) | (1 << 11))
            struct.pack_into('=Q', buffer, 40, (253 << 8))
            struct.pack_into('=QQiI16s', buffer, 312,
                             0, 1024, 0, 48, b'multipath')
        with mock.patch.object(lun_hotplug.os, 'open', return_value=5) as op:
            with mock.patch.object(lun_hotplug.os, 'close'):
                with mock.patch.object(lun_hotplug.fcntl, 'ioctl', status):
                    lun_hotplug._multipath_target('mpath-3' + WWID, (253, 0))
            self.assertEqual('/dev/mapper/control', op.call_args.args[0])
            self.assertEqual(os.O_RDONLY | os.O_CLOEXEC, op.call_args.args[1])

    def test_wrong_target_truncated_or_inactive_status_rejected(self):
        import struct

        for mode in ('crypt', 'mixed', 'truncated', 'inactive', 'wrong_dev'):
            def status(fd, command, buffer, mutate):
                struct.pack_into('=I', buffer, 12, 360)
                struct.pack_into('=I', buffer, 20, 2 if mode == 'mixed' else 1)
                flags = 0 if mode == 'inactive' else 1 << 5
                if mode == 'truncated':
                    flags |= 1 << 8
                struct.pack_into('=I', buffer, 28, flags)
                struct.pack_into('=Q', buffer, 40,
                                 (252 if mode == 'wrong_dev' else 253) << 8)
                struct.pack_into('=QQiI16s', buffer, 312, 0, 1024, 0, 48,
                                 b'crypt' if mode == 'crypt' else b'multipath')
            with mock.patch.object(lun_hotplug.os, 'open', return_value=5):
                with mock.patch.object(lun_hotplug.os, 'close'):
                    with mock.patch.object(lun_hotplug.fcntl, 'ioctl', status):
                        self.assertRaises(exception.LunHotplugUnsupported,
                                          lun_hotplug._multipath_target,
                                          'mpath-3' + WWID, (253, 0))
