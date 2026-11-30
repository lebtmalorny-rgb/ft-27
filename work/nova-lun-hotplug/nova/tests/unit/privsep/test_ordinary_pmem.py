# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite ndctl/static DAX evidence; no native processes or DAX data access."""
import copy
import json

import fixtures

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test


class StaticPmemPeer:
    """Named fake process/char-device leaves with real temporary sysfs reads."""
    def __init__(self, test):
        self.useFixture = test.useFixture
        self.assertEqual = test.assertEqual

    def metadata(self):
        return dict(label='large', name='customer_namespace', size=1073741824,
                    devpath='/dev/dax0.0', align=2097152)


    def inventory(self):
        return [dict(dev='namespace0.0', mode='devdax', map='dev', size=1073741824,
            uuid=uuids.personality, name='customer_namespace', align=2097152,
            daxregion=dict(id=0, size=1073741824, align=2097152,
                devices=[dict(chardev='dax0.0', size=1073741824,
                              align=2097152, mode='devdax')]))]


    def ranges(self):
        return [dict(id=2, start=0x100200000, end=0x1201fffff, page_offset=0),
                dict(id=9, start=0x120200000, end=0x1401fffff, page_offset=131072)]


    def sysfs_peer(self, legacy=False):
        import os
        import stat
        from pathlib import Path
        from types import SimpleNamespace
        from nova.privsep import ordinary_pmem
        directory = self.useFixture(fixtures.TempDir()).path
        root = Path(directory) / 'sys'
        region = root / 'devices' / 'platform' / 'nvdimm' / 'region0'
        ns, personality = region / 'namespace0.0', region / 'dax0.0'
        char = personality / ('dax/dax0.0' if legacy else 'dax0.0')
        ns.mkdir(parents=True)
        char.mkdir(parents=True)
        def fields(path, values):
            for name, value in values.items():
                (path / name).write_text(str(value) + '\n')
        fields(ns, dict(uuid=uuids.namespace, alt_name='customer_namespace',
            resource='0x100000000', size=1075838976, holder='dax0.0'))
        fields(personality, dict(uuid=uuids.personality, namespace='namespace0.0',
            resource='0x100200000', size=1073741824, mode='pmem', align=2097152))
        (personality / 'dax_region').mkdir()
        fields(personality / 'dax_region', dict(id=0, size=1073741824, align=2097152))
        fields(char, dict(dev='5:0', size=1073741824, align=2097152))
        for item in self.ranges():
            mapping = char / ('mapping%d' % item['id'])
            mapping.mkdir()
            fields(mapping, {key: hex(value) for key, value in item.items() if key != 'id'})
        for name, target in (('bus/nd/devices/namespace0.0', ns),
                             ('bus/nd/devices/dax0.0', personality),
                             ('dev/char/5:0', char),
                             (('class/dax/' if legacy else 'bus/dax/devices/') + 'dax0.0', char)):
            link = root / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
        subsystem = root / ('class/dax' if legacy else 'bus/dax')
        (char / 'subsystem').symlink_to(subsystem)
        if legacy:
            (char / 'device').symlink_to(personality)
        self.useFixture(fixtures.MockPatchObject(ordinary_pmem.os, 'sysconf', lambda key: 4096))
        actual_stat = os.stat
        dev = str(Path(directory) / 'dev')
        def observed(path, *args, **kwargs):
            if str(path) == dev + '/dax0.0':
                return SimpleNamespace(st_mode=stat.S_IFCHR | 0o600,
                    st_dev=7, st_ino=19, st_rdev=os.makedev(5, 0))
            return actual_stat(path, *args, **kwargs)
        self.useFixture(fixtures.MockPatchObject(ordinary_pmem.os, 'stat', observed))
        return str(root.resolve()), dev, ns, personality, char


    def native_peer(self, drift=False):
        from unittest import mock
        from nova.privsep import ordinary_pmem
        root, dev, ns, personality, char = self.sysfs_peer()
        binary = dict(path='/usr/bin/ndctl', dev=1, ino=2, size=4096,
                      mtime_ns=3, ctime_ns=4, sha256='a' * 64)
        calls = []
        def command(argv, **kwargs):
            calls.append(argv)
            self.assertEqual({}, {key: value for key, value in kwargs.items()
                                  if key not in ('limit', 'timeout')})
            if argv == ['/usr/bin/ndctl', '--version']:
                return b'71\n'
            self.assertEqual(['/usr/bin/ndctl', 'list', '-X'], argv)
            if drift and sum(call[-1] == '-X' for call in calls) == 2:
                (ns / 'uuid').write_text(uuids.changed_namespace + '\n')
            return json.dumps(self.inventory()).encode('ascii')
        self.useFixture(fixtures.MockPatchObject(ordinary_pmem, '_binary',
            lambda: binary, create=True))
        self.useFixture(fixtures.MockPatchObject(ordinary_pmem, 'process',
            mock.Mock(run=command), create=True))
        return root, dev, calls


class OrdinaryPmemObserverTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.peer = StaticPmemPeer(self)

    def test_alt_name_selection_preserves_distinct_kernel_namespace(self):
        from nova.privsep import ordinary_pmem
        result = ordinary_pmem.public_inventory(json.dumps(self.peer.inventory()), self.peer.metadata())
        self.assertEqual('namespace0.0', result['namespace'])
        self.assertEqual('customer_namespace', result['name'])
        self.assertEqual(uuids.personality, result['personality_uuid'])
        self.assertEqual('dax0.0', result['chardev'])


    def test_ambiguous_name_changed_capacity_and_system_ram_refuse(self):
        from nova.privsep import ordinary_pmem
        for change in ('duplicate', 'size', 'system-ram', 'character'):
            value = self.peer.inventory()
            if change == 'duplicate':
                value.append(copy.deepcopy(value[0]))
            elif change == 'size':
                value[0]['size'] += 4096
            elif change == 'system-ram':
                value[0]['daxregion']['devices'][0]['mode'] = 'system-ram'
            else:
                value[0]['daxregion']['devices'][0]['chardev'] = 'dax1.0'
            self.assertRaises(exception.DeviceMutationConflict,
                ordinary_pmem.public_inventory, json.dumps(value), self.peer.metadata())


    def test_noncontiguous_mapping_ids_have_exact_logical_page_coverage(self):
        from nova.privsep import ordinary_pmem
        self.assertEqual(self.peer.ranges(), ordinary_pmem.mapping_ranges(
            list(reversed(self.peer.ranges())), 4096, 0x100200000, 1073741824, 2097152))
        for field, value in (('page_offset', 131073), ('start', 0x100200000),
                             ('end', 0x140200000), ('id', 2)):
            ranges = self.peer.ranges()
            ranges[1][field] = value
            self.assertRaises(exception.DeviceMutationConflict,
                ordinary_pmem.mapping_ranges, ranges, 4096, 0x100200000, 1073741824, 2097152)


    def test_bus_and_legacy_class_observation_binds_both_uuids_and_ranges(self):
        from nova.privsep import ordinary_pmem
        for legacy in (False, True):
            root, dev, ns, personality, char = self.peer.sysfs_peer(legacy)
            item = ordinary_pmem.public_inventory(json.dumps(self.peer.inventory()), self.peer.metadata())
            proof = ordinary_pmem._snapshot(self.peer.metadata(), item, root, dev)
            self.assertEqual(uuids.namespace, proof['namespace']['uuid'])
            self.assertEqual(uuids.personality, proof['personality']['uuid'])
            self.assertEqual(2097152, proof['offset_from_namespace'])
            self.assertEqual(self.peer.ranges(), proof['mappings'])
            self.assertEqual('class' if legacy else 'bus', proof['device']['model'])


    def test_missing_mapping_and_wrong_namespace_holder_refuse(self):
        from nova.privsep import ordinary_pmem
        root, dev, ns, personality, char = self.peer.sysfs_peer()
        item = ordinary_pmem.public_inventory(json.dumps(self.peer.inventory()), self.peer.metadata())
        ordinary_pmem._snapshot(self.peer.metadata(), item, root, dev)
        (char / 'mapping9' / 'page_offset').write_text('0x20001\n')
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_pmem._snapshot, self.peer.metadata(), item, root, dev)
        (char / 'mapping9' / 'page_offset').write_text('0x20000\n')
        (ns / 'holder').write_text('dax1.0\n')
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_pmem._snapshot, self.peer.metadata(), item, root, dev)


    def test_fresh_ndctl_and_sysfs_snapshots_confirm_same_static_resource(self):
        from nova.privsep import ordinary_pmem
        root, dev, calls = self.peer.native_peer()
        value = ordinary_pmem._observe(self.peer.metadata(), root, dev)
        self.assertEqual(uuids.namespace, value['resource']['namespace']['uuid'])
        self.assertEqual('71', value['profile']['version'])
        self.assertEqual([['/usr/bin/ndctl', '--version'],
                          ['/usr/bin/ndctl', 'list', '-X'],
                          ['/usr/bin/ndctl', 'list', '-X']], calls)


    def test_namespace_uuid_drift_between_snapshots_refuses(self):
        from nova.privsep import ordinary_pmem
        root, dev, calls = self.peer.native_peer(drift=True)
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_pmem._observe, self.peer.metadata(), root, dev)



    def test_static_region_and_personality_map_must_match_fresh_inventory(self):
        from nova.privsep import ordinary_pmem
        root, dev, ns, personality, char = self.peer.sysfs_peer()
        item = ordinary_pmem.public_inventory(json.dumps(self.peer.inventory()), self.peer.metadata())
        ordinary_pmem._snapshot(self.peer.metadata(), item, root, dev)
        for path, bad, restored in ((personality / 'mode', 'ram', 'pmem'),
            (personality / 'align', '4096', '2097152'),
            (personality / 'dax_region' / 'id', '1', '0')):
            path.write_text(bad + '\n')
            self.assertRaises(exception.DeviceMutationConflict, ordinary_pmem._snapshot,
                              self.peer.metadata(), item, root, dev)
            path.write_text(restored + '\n')
        (personality / 'dax_region' / 'available_size').write_text('0\n')
        self.assertRaises(exception.DeviceMutationConflict, ordinary_pmem._snapshot,
                          self.peer.metadata(), item, root, dev)
