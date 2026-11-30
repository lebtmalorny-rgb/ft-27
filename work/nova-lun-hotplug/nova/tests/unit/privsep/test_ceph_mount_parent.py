# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Restricted containing mount projection, no foreign filesystem options."""
from nova import exception
from nova import test


class CephMountParentTest(test.NoDBTestCase):
    def test_projection_selects_exact_id_without_returning_foreign_source_options(self):
        from nova.compute import ceph_mount_parent as parent
        text = ('1 1 0:1 / / rw,relatime - tmpfs none rw\n'
                '33 1 0:40 / /nova rw,nosuid,relatime shared:9 master:2 - '
                'fuse.example SECRET-SOURCE rw,password=SECRET-PASSWORD\n')
        value = parent.parse(text, 33)
        self.assertEqual(dict(version=1, id=33, parent=1, device=[0, 40], root='/',
            mountpoint='/nova', mount_options=['rw', 'nosuid', 'relatime'],
            propagation=['shared:9', 'master:2'], fstype='fuse.example'), value)
        self.assertNotIn('SECRET', str(value))
        self.assertRaises(exception.DeviceMutationConflict, parent.parse, text, 34)
        self.assertRaises(exception.DeviceMutationConflict, parent.parse, text + text, 33)

    def test_projection_refuses_unknown_flags_tags_or_non_normal_path(self):
        from nova.compute import ceph_mount_parent as parent
        for line in (
                '33 1 0:40 / /nova rw,key=CANARY - ext4 none rw',
                '33 1 0:40 / /nova rw shared:0 - ext4 none rw',
                '33 1 0:40 / /nova/../other rw - ext4 none rw',
                '33 1 0:40 / /nova rw shared:2 shared:3 - ext4 none rw'):
            self.assertRaises(exception.DeviceMutationConflict, parent.parse, line, 33)

    def test_observer_binds_exact_fd_generation_context_and_current_parent(self):
        from unittest import mock
        from nova.tests.unit.privsep.test_ceph_mount_observation import CephMountObservationTest
        self._stat = lambda: CephMountObservationTest._stat(self)
        observed, files, identity = CephMountObservationTest._peer(self)
        files['/proc/self/mountinfo'] = (
            b'41 20 0:55 / /nova rw,relatime shared:9 - ext4 '
            b'PRIVATE-SOURCE rw,private=CANARY\n')
        with mock.patch.object(observed.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(observed.kernel.firmware_runtime, '_object_path', return_value='/proc/self/fd/217'):
            result = observed.parent(217)
        self.assertEqual(identity['mount_unique_id'], result['mount_unique_id'])
        self.assertEqual(41, result['mount']['id'])
        self.assertEqual(['shared:9'], result['mount']['propagation'])
        self.assertNotIn('PRIVATE', str(result))
        self.assertNotIn('CANARY', str(result))

    def test_removal_requires_exact_target_without_known_children(self):
        from nova.compute import ceph_mount_parent as parent
        text = ('33 1 0:40 / /nova rw - ext4 private rw\n'
                '41 33 0:55 / /nova/share rw - ceph public rw\n')
        parent.require_leaf(text, 41)
        self.assertRaises(exception.DeviceMutationConflict, parent.require_leaf,
            text + '42 41 0:56 / /nova/share/child rw - tmpfs private rw\n', 41)
        self.assertRaises(exception.DeviceMutationConflict, parent.require_leaf, text, 43)
