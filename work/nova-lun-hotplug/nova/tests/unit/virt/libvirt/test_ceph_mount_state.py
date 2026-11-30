# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Exact public mountinfo evidence for the finite Ceph child."""
from nova import exception
from nova import test


class CephMountStateTest(test.NoDBTestCase):
    def _line(self):
        return ('41 20 0:55 /root\\040dir /nova/share rw,nosuid,relatime '
                'shared:8 master:3 - ceph 192.0.2.1:/export '
                'rw,name=nova,secret=<hidden>,acl\n')

    def test_complete_record_preserves_distinct_flags_source_and_propagation(self):
        from nova.compute import ceph_mount_state as state
        result = state.parse(self._line(), '/nova/share')
        self.assertEqual([0, 55], result['device'])
        self.assertEqual('/root dir', result['root'])
        self.assertEqual(['rw', 'nosuid', 'relatime'], result['mount_options'])
        self.assertEqual(['rw', 'name=nova', 'secret=<hidden>', 'acl'], result['super_options'])
        self.assertEqual(['shared:8', 'master:3'], result['propagation'])
        self.assertEqual('192.0.2.1:/export', result['source'])
        self.assertEqual(41, result['id'])
        state.validate(result)

    def test_exact_absence_and_overlay_refusal(self):
        from nova.compute import ceph_mount_state as state
        self.assertIsNone(state.parse(self._line(), '/other'))
        self.assertRaises(exception.DeviceMutationConflict, state.parse,
                          self._line() + self._line().replace('41 20', '42 20'), '/nova/share')

    def test_malformed_record_unknown_propagation_and_option_duplicates_refuse(self):
        from nova.compute import ceph_mount_state as state
        for before, after in (('0:55', '4096:55'), ('shared:8', 'future:8'),
                              ('master:3', 'shared:3'), ('rw,nosuid', 'rw,rw,nosuid'),
                              ('41 20', '-1 20'), ('/root\\040dir', '/root\\xyzdir')):
            self.assertRaises(exception.DeviceMutationConflict, state.parse,
                              self._line().replace(before, after), '/nova/share')

    def test_source_and_option_escapes_are_not_globally_normalized(self):
        from nova.compute import ceph_mount_state as state
        line = self._line().replace('192.0.2.1:/export', '192.0.2.1:/dir\\043name')
        line = line.replace(',acl', ',snapdirname=a\\040b\\054c,acl')
        result = state.parse(line, '/nova/share')
        self.assertEqual('192.0.2.1:/dir#name', result['source'])
        self.assertIn(r'snapdirname=a\040b\054c', result['super_options'])

    def test_congestion_omission_tracks_effective_value_not_current_default(self):
        from nova.compute import ceph_mount_state as state
        from oslo_utils.fixture import uuidsentinel as uuids
        import copy
        mount = state.parse(self._line(), '/nova/share')
        raw = dict(version=1, boot_id=uuids.boot, namespace=dict(dev=4, ino=30),
            directory=dict(device=[0, 55], ino=5, mode=0o40755, uid=0, gid=0,
                           mount_unique_id=2**32 + 9), mount=mount)
        before = state.bind(raw, 8192)
        later = copy.deepcopy(raw)
        later['mount']['super_options'].append('write_congestion_kb=8192')
        after = state.bind(later, 16384)
        self.assertTrue(state.same(before, after))
        self.assertEqual(raw, before['witness'])
        self.assertEqual(later, after['witness'])
        later['mount']['super_options'][-1] = 'write_congestion_kb=0'
        self.assertFalse(state.same(before, state.bind(later, 16384)))
        later['mount']['super_options'][-1] = 'write_congestion_kb=8192'
        later['directory']['mount_unique_id'] += 1
        self.assertFalse(state.same(before, state.bind(later, 16384)))

    def test_congestion_binding_rejects_tampered_effective_or_impossible_show(self):
        from nova.compute import ceph_mount_state as state
        from oslo_utils.fixture import uuidsentinel as uuids
        raw = dict(version=1, boot_id=uuids.boot, namespace=dict(dev=4, ino=30),
            directory=dict(device=[0, 55], ino=5, mode=0o40755, uid=0, gid=0,
                           mount_unique_id=2**32 + 9),
            mount=state.parse(self._line(), '/nova/share'))
        bound = state.bind(raw, 8192)
        bound['effective_congestion_kb'] = 16384
        self.assertRaises(exception.DeviceMutationConflict, state.validate_binding, bound)
        raw['mount']['super_options'].append('write_congestion_kb=8192')
        self.assertRaises(exception.DeviceMutationConflict, state.bind, raw, 8192)
