# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite public candidate profile, with source observations never attestation."""
import copy
from oslo_utils.fixture import uuidsentinel as uuids
from nova import exception
from nova import test


def native_profile():
    from nova.compute import ceph_mount_options
    from nova.privsep import ceph_config
    kernel = dict(version=1, source='linux:v6.8', mode='legacy', dummy_encryption=None,
        uname=dict(sysname='Linux', machine='x86_64', release='6.8.0-test', version='#1 test'),
        boot_id=uuids.boot, filesystem=['nodev', 'ceph'], fips=None,
        page_size=4096, memtotal_kb=8388608, default_congestion_kb=92672,
        configuration=dict(path='/proc/config.gz', identity=None, sha256='a'*64,
            values=dict(KEYS='y', CRYPTO='y', CEPH_LIB='y', CEPH_FS='y', CEPH_FS_POSIX_ACL='y',
                        CEPH_FSCACHE='n', FS_ENCRYPTION='n', CRYPTO_FIPS='n', SYSFS='y', MODULES='n')),
        modules=[dict(name=name, loaded=None, identity=dict(dev=3, ino=number),
                      srcversion=None, version=None, taint=None, initstate=None)
                 for name, number in [('ceph', 10), ('libceph', 11)]],
        algorithms=[{'name': 'cbc(aes)', 'driver': 'cbc-aes-generic', 'module': 'kernel',
            'priority': '100', 'selftest': 'passed', 'internal': 'no', 'type': 'skcipher',
            'async': 'no', 'blocksize': '16', 'min keysize': '16', 'max keysize': '32', 'ivsize': '16',
            'chunksize': '16', 'walksize': '16', 'statesize': '0'}])
    config = dict(version=1, explicit=None, requested_cluster=None,
        selection=ceph_config.selection(None, None, dict(HOME='/root'), '/run/nova'),
        profile=dict(version='19.2.0', git='a'*40, release='squid', release_type='stable',
            binary=dict(path='/usr/bin/ceph-conf', dev=3, ino=4, size=4096,
                        mtime_ns=5, ctime_ns=6, sha256='b'*64)),
        absent=[], path='/etc/ceph/ceph.conf', cluster='ceph', fsid=uuids.fsid,
        identity=dict(dev=3, ino=5, mode=0o100640, uid=0, gid=0,
                      size=100, mtime_ns=6, ctime_ns=7))
    return dict(version=1, configuration=config, kernel=kernel,
                namespace=dict(dev=4, ino=30), lsm=['capability', 'yama'],
                options=ceph_mount_options.prepare([], uuids.fsid, kernel))


class CephMountProfileTest(test.NoDBTestCase):
    def test_exact_public_profile_has_no_runtime_ready_or_secret_field(self):
        from nova.compute import ceph_mount_profile as profile
        value = native_profile()
        profile.validate(value)
        for branch, key, content in [(value, 'qualified', True),
                (value['configuration'], 'key', 'CANARY'),
                (value['kernel'], 'ready', True)]:
            branch[key] = content
            self.assertRaises(exception.DeviceMutationConflict, profile.validate, value)
            del branch[key]

    def test_profile_relations_reject_wrong_fsid_module_crypto_and_option_projection(self):
        from nova.compute import ceph_mount_profile as profile
        values = []
        bad = native_profile(); bad['configuration']['fsid'] = uuids.other_fsid; values.append(bad)
        bad = native_profile(); bad['kernel']['algorithms'][0]['module'] = 'missing'; values.append(bad)
        bad = native_profile(); bad['kernel']['algorithms'][0]['selftest'] = 'unknown'; values.append(bad)
        bad = native_profile(); bad['options']['flags'] = 32; values.append(bad)
        bad = native_profile(); bad['kernel']['default_congestion_kb'] = 1; values.append(bad)
        bad = native_profile(); bad['configuration']['identity']['mode'] |= 0o002; values.append(bad)
        for value in values:
            self.assertRaises(exception.DeviceMutationConflict, profile.validate, value)

    def test_crypto_record_rejects_nonproducer_field_before_persistence(self):
        from nova.compute import ceph_mount_profile as profile
        value = native_profile()
        value['kernel']['algorithms'][0]['key'] = 'CANARY-NOT-A-PROC-FIELD'
        self.assertRaises(exception.DeviceMutationConflict, profile.validate, value)
