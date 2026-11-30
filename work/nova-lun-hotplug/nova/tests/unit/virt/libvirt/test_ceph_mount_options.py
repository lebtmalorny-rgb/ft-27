# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite source-derived Ceph6.8 options; pure input/output only."""
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test


class CephMountOptionsTest(test.NoDBTestCase):
    def _kernel(self):
        return dict(page_size=4096, default_congestion_kb=92672,
                    configuration=dict(values=dict(CEPH_FS_POSIX_ACL='y',
                        CEPH_FSCACHE='y', FS_ENCRYPTION='y')))

    def test_defaults_are_linux68_with_async_dirops_and_64m_io(self):
        from nova.compute import ceph_mount_options as options
        value = options.prepare([], uuids.fsid, self._kernel())
        self.assertEqual(67108864, value['effective']['rsize'])
        self.assertEqual(67108864, value['effective']['wsize'])
        self.assertFalse(value['effective']['wsync'])
        self.assertEqual(['acl', 'fsid=' + uuids.fsid, 'name=nova', 'secret=<hidden>'], value['show'])
        self.assertEqual(['fsid=' + uuids.fsid], value['options'])
        self.assertEqual('legacy', value['mode'])

    def test_boolean_numeric_and_hidden_input_normalization(self):
        from nova.compute import ceph_mount_options as options
        value = options.prepare(['wsync,nopagecache,sparseread,rxbounce',
            'rsize=4097,wsize=0x2000,rasize=0,osdkeepalive=7',
            'norequire_active_mds,abort_on_full,ms_mode=prefer-crc'], uuids.fsid, self._kernel())
        self.assertEqual(8192, value['effective']['rsize'])
        self.assertIn('wsync', value['show'])
        self.assertIn('nopagecache', value['show'])
        self.assertIn('sparseread', value['show'])
        self.assertIn('osdkeepalivetimeout=7', value['show'])
        self.assertNotIn('abort_on_full', value['show'])
        self.assertFalse(value['effective']['require_active_mds'])
        self.assertTrue(value['effective']['abort_on_full'])
        self.assertEqual('prefer-crc', value['mode'])

    def test_namespace_conflict_and_precise_numeric_ranges_refuse(self):
        from nova.compute import ceph_mount_options as options
        for values in (['mds_namespace=a,mds_namespace=b'], ['rsize=4095'],
                       ['wsize=67108865'], ['osdkeepalive=0'], ['mount_timeout=2147484'],
                       ['caps_max=-1'], ['readdir_max_bytes=1'], ['unknown=1']):
            self.assertRaises(exception.DeviceMutationConflict, options.prepare,
                              values, uuids.fsid, self._kernel())
        value = options.prepare(['fs=a,mds_namespace=a'], uuids.fsid, self._kernel())
        self.assertIn('mds_namespace=a', value['show'])

    def test_old_source_helper_precedence_and_credential_confinement(self):
        from nova.compute import ceph_mount_options as options
        configured = ['mon_addr=unused.example:6789,fsid=' + uuids.other,
                      'conf=/etc/ceph/other.conf,nofallback,name=nova']
        value = options.prepare(configured, uuids.fsid, self._kernel())
        self.assertEqual(configured, value['configured'])
        self.assertEqual('/etc/ceph/other.conf', value['conf'])
        self.assertNotIn('mon_addr', ','.join(value['options']))
        self.assertEqual('fsid=' + uuids.fsid, value['options'][-1])
        self.assertNotIn('fsid=' + uuids.other, value['show'])
        for option in ('secret=CANARY', 'secretfile=/secret', 'key=foreign', 'name=other'):
            error = self.assertRaises(exception.DeviceMutationConflict, options.prepare,
                [option], uuids.fsid, self._kernel())
            self.assertNotIn('CANARY', str(error))

    def test_vfs_mount_and_superblock_flags_are_distinct_and_atime_additive(self):
        from nova.compute import ceph_mount_options as options
        value = options.prepare(['ro,nosuid,nodev,noexec,sync,mandlock',
                                 'noatime,strictatime,nodiratime'], uuids.fsid, self._kernel())
        self.assertEqual(['ro', 'nosuid', 'nodev', 'noexec', 'nodiratime'], value['mount_flags'])
        self.assertEqual(['ro', 'sync', 'mand'], value['super_flags'])
        value = options.prepare(['noatime,relatime'], uuids.fsid, self._kernel())
        self.assertEqual(['rw', 'noatime'], value['mount_flags'])
        value = options.prepare(['ro,rw,nosuid,suid'], uuids.fsid, self._kernel())
        self.assertEqual(['rw', 'relatime'], value['mount_flags'])

    def test_crush_tuple_order_replacement_and_duplicate_rules(self):
        from nova.compute import ceph_mount_options as options
        value = options.prepare(['crush_location=rack:z|host:b|host:a:1'], uuids.fsid, self._kernel())
        self.assertIn('crush_location=host:a:1|host:b|rack:z', value['show'])
        value = options.prepare(['crush_location=rack:z,crush_location=host:a'], uuids.fsid, self._kernel())
        self.assertIn('crush_location=host:a', value['show'])
        for setting in ('host:a|host:a', 'host:a|', ':a', 'host:'):
            self.assertRaises(exception.DeviceMutationConflict, options.prepare,
                              ['crush_location=' + setting], uuids.fsid, self._kernel())

    def test_dummy_policy_exact_version_and_caller_replacement(self):
        from nova.compute import ceph_mount_options as options
        value = options.prepare(['test_dummy_encryption=v1,test_dummy_encryption='], uuids.fsid, self._kernel())
        self.assertEqual('v2', value['dummy_encryption'])
        self.assertIn('test_dummy_encryption=v2', value['show'])
        for text in ('test_dummy_encryption=v3', 'test_dummy_encryption=garbage'):
            self.assertRaises(exception.DeviceMutationConflict, options.prepare,
                              [text], uuids.fsid, self._kernel())
        kernel = self._kernel()
        kernel['configuration']['values']['FS_ENCRYPTION'] = 'n'
        self.assertRaises(exception.DeviceMutationConflict, options.prepare,
                          ['test_dummy_encryption=v1'], uuids.fsid, kernel)

    def test_final_encoded_page_bound_and_escaped_public_string(self):
        from nova.compute import ceph_mount_options as options
        value = options.prepare(['snapdirname=a b\\c'], uuids.fsid, self._kernel())
        self.assertIn(r'snapdirname=a\040b\134c', value['show'])
        self.assertRaises(exception.DeviceMutationConflict, options.prepare,
            ['snapdirname=' + 'x' * 2000, 'mds_namespace=' + 'y' * 2000], uuids.fsid, self._kernel())
