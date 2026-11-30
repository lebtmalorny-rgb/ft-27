# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Linux6.8 candidate evidence, never real proc/sysfs/crypto operations."""

from nova import exception
from nova import test


def crypto_record(name, kind, driver, module, extra=''):
    return ('name : %s\ndriver : %s\nmodule : %s\npriority : 100\n'
            'refcnt : 7\nselftest : passed\ninternal : no\ntype : %s\n%s\n' %
            (name, driver, module, kind, extra))


class CephKernelTest(test.NoDBTestCase):
    def _crypto(self):
        return (crypto_record('cbc(aes)', 'skcipher', 'cbc-aes-aesni', 'aesni_intel',
                              'async : no\nblocksize : 16\nmin keysize : 16\nmax keysize : 32\nivsize : 16\n') +
                crypto_record('hmac(sha256)', 'shash', 'hmac-sha256-generic', 'kernel',
                              'blocksize : 64\ndigestsize : 32\n') +
                crypto_record('gcm(aes)', 'aead', 'generic-gcm-aesni', 'aesni_intel',
                              'async : no\nblocksize : 1\nivsize : 12\nmaxauthsize : 16\n'))

    def test_modes_bind_tested_typed_public_algorithm_evidence(self):
        from nova.privsep import ceph_kernel as kernel
        legacy = kernel.crypto(self._crypto(), 'legacy')
        self.assertEqual(['cbc(aes)'], [item['name'] for item in legacy])
        self.assertNotIn('refcnt', legacy[0])
        self.assertEqual('cbc-aes-aesni', legacy[0]['driver'])
        crc = kernel.crypto(self._crypto(), 'crc')
        self.assertEqual(['cbc(aes)', 'hmac(sha256)'], [item['name'] for item in crc])
        for mode in ('secure', 'prefer-crc', 'prefer-secure'):
            self.assertEqual(3, len(kernel.crypto(self._crypto(), mode)))

    def test_name_only_async_larval_private_untested_or_wrong_type_refuse(self):
        from nova.privsep import ceph_kernel as kernel
        text = self._crypto()
        for before, after in (('async : no', 'async : yes'),
                              ('type : skcipher', 'type : larval'),
                              ('internal : no', 'internal : yes'),
                              ('selftest : passed', 'selftest : unknown'),
                              ('type : skcipher', 'type : aead')):
            self.assertRaises(exception.DeviceMutationConflict, kernel.crypto,
                              text.replace(before, after, 1), 'legacy')
        self.assertRaises(exception.DeviceMutationConflict, kernel.crypto,
                          'name : cbc(aes)\n\n', 'legacy')

    def test_duplicate_fields_and_missing_negotiated_algorithm_refuse(self):
        from nova.privsep import ceph_kernel as kernel
        self.assertRaises(exception.DeviceMutationConflict, kernel.crypto,
                          self._crypto().replace('refcnt : 7', 'name : evil', 1), 'legacy')
        self.assertRaises(exception.DeviceMutationConflict, kernel.crypto,
                          self._crypto().split('name : gcm(aes)')[0], 'prefer-crc')
        self.assertRaises(exception.DeviceMutationConflict, kernel.crypto,
                          self._crypto(), 'future')

    def test_kernel_config_projection_requires_reached_facilities(self):
        from nova.privsep import ceph_kernel as kernel
        text = ('CONFIG_KEYS=y\nCONFIG_CRYPTO=y\nCONFIG_CEPH_LIB=m\n'
                'CONFIG_CEPH_FS=m\nCONFIG_CEPH_FS_POSIX_ACL=y\n'
                '# CONFIG_CEPH_FSCACHE is not set\nCONFIG_FS_ENCRYPTION=y\n')
        value = kernel.config(text)
        self.assertEqual('y', value['CEPH_FS_POSIX_ACL'])
        self.assertEqual('n', value['CEPH_FSCACHE'])
        self.assertRaises(exception.DeviceMutationConflict, kernel.config,
                          text.replace('CONFIG_KEYS=y', '# CONFIG_KEYS is not set'))
        self.assertRaises(exception.DeviceMutationConflict, kernel.config,
                          text + 'CONFIG_KEYS=y\n')

    def test_module_projection_drops_only_dynamic_refcount_and_address(self):
        from nova.privsep import ceph_kernel as kernel
        text = 'ceph 573440 3 - Live 0xffffffff1\nlibceph 491520 1 ceph, Live 0xffffffff2\n'
        value = kernel.modules(text)
        self.assertEqual(dict(size=573440, state='Live', taint=None), value['ceph'])
        self.assertEqual('Live', value['libceph']['state'])
        self.assertEqual(value, kernel.modules(text.replace('573440 3', '573440 99')))
        self.assertEqual('Loading', kernel.modules(text.replace('Live', 'Loading', 1))['ceph']['state'])

    def _candidate_peer(self):
        from types import SimpleNamespace
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.privsep import ceph_kernel as kernel
        uname = SimpleNamespace(sysname='Linux', release='6.8.0-qualified-test',
                                version='#1 test build', machine='x86_64')
        config_value = dict(path='/boot/config-6.8.0-qualified-test',
            sha256='a' * 64, values=dict(KEYS='y', CRYPTO='y', CEPH_LIB='m',
                CEPH_FS='m', CEPH_FS_POSIX_ACL='y', CEPH_FSCACHE='n',
                FS_ENCRYPTION='y', CRYPTO_FIPS='n', SYSFS='y', MODULES='y'))
        files = {'/proc/filesystems': b'nodev\tceph\n', '/proc/crypto': self._crypto().encode(),
                 '/proc/modules': b'ceph 573440 3 - Live 0x0\nlibceph 491520 1 ceph, Live 0x0\naesni_intel 81920 0 - Live 0x0\n',
                 '/proc/sys/kernel/random/boot_id': (uuids.boot + '\n').encode(),
                 '/proc/meminfo': b'MemTotal:        8388608 kB\nMemFree: 1000 kB\n'}
        self.stub_out('nova.privsep.ceph_kernel.os.uname', lambda: uname)
        self.stub_out('nova.privsep.ceph_kernel.os.sysconf', lambda key: 4096)
        self.stub_out('nova.privsep.ceph_kernel._read', lambda path, **kw: files[path])
        self.stub_out('nova.privsep.ceph_kernel._configuration', lambda release: config_value)
        module = dict(srcversion='A' * 24, version=None, taint='', initstate='live')
        self.stub_out('nova.privsep.ceph_kernel._module', lambda name, loaded: dict(module, name=name, loaded=loaded))
        return kernel, files, config_value, module

    def test_actual_capture_binds_candidate_and_revalidates_selected_evidence(self):
        kernel, files, configuration, module = self._candidate_peer()
        value = kernel.capture('secure')
        self.assertEqual('linux:v6.8', value['source'])
        self.assertEqual(92672, value['default_congestion_kb'])
        self.assertEqual(['aesni_intel', 'ceph', 'libceph'], [m['name'] for m in value['modules']])
        self.assertEqual(configuration, value['configuration'])
        self.assertNotIn('qualified', value)
        kernel.revalidate(value)
        module['srcversion'] = 'B' * 24
        self.assertRaises(exception.DeviceMutationConflict, kernel.revalidate, value)

    def test_current_wrong_profile_missing_or_unsettled_module_refuses(self):
        kernel, files, configuration, module = self._candidate_peer()
        files['/proc/modules'] = files['/proc/modules'].replace(b'ceph 573440 3 - Live', b'ceph 573440 3 - Loading')
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'legacy')
        files['/proc/modules'] = b''
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'legacy')

    def test_candidate_never_infers_crypto_capability_from_kernel_version(self):
        kernel, files, configuration, module = self._candidate_peer()
        files['/proc/crypto'] = files['/proc/crypto'].replace(b'selftest : passed', b'selftest : unknown')
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'legacy')
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'secure')

    def test_module_without_unload_and_signed_permanent_user_grammar(self):
        from nova.privsep import ceph_kernel as kernel
        text = ('ceph 573440 - - Live 0x0000000000000000\n'
                'libceph 491520 -1 ceph,[permanent], Live 0x0 (OE)\n')
        value = kernel.modules(text)
        self.assertEqual('Live', value['ceph']['state'])
        self.assertEqual('(OE)', value['libceph']['taint'])
        for bad in ('ceph 1 - ceph, Live 0x0',
                    'ceph 1 0 bad!name, Live 0x0',
                    'ceph 1 0 - Live 0x0 (EO)',
                    'ceph 1 0 - Live 0x0 extra'):
            self.assertRaises(exception.DeviceMutationConflict, kernel.modules, bad)

    def test_loaded_module_without_registered_ceph_filesystem_refuses(self):
        kernel, files, configuration, module = self._candidate_peer()
        files['/proc/filesystems'] = b'nodev\tsysfs\nnodev\tproc\n'
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'legacy')

    def test_nonbuiltin_crypto_requires_live_proc_module_despite_sysfs_remnant(self):
        kernel, files, configuration, module = self._candidate_peer()
        files['/proc/modules'] = b'\n'.join(line for line in files['/proc/modules'].splitlines()
                                         if not line.startswith(b'aesni_intel '))
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'legacy')

    def test_fips_enabled_requires_explicit_algorithm_fips_evidence(self):
        kernel, files, configuration, module = self._candidate_peer()
        configuration['values']['CRYPTO_FIPS'] = 'y'
        files['/proc/sys/crypto/fips_enabled'] = b'1\n'
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'legacy')
        files['/proc/crypto'] = files['/proc/crypto'].replace(b'internal : no', b'internal : no\nfips : yes')
        self.assertEqual(1, kernel.capture('legacy')['fips'])

    def test_embedded_kernel_config_has_bounded_single_gzip_and_exact_projection(self):
        import gzip
        from unittest import mock
        from nova.privsep import ceph_kernel as kernel
        raw = b'CONFIG_KEYS=y\nCONFIG_CRYPTO=y\nCONFIG_CEPH_LIB=y\nCONFIG_CEPH_FS=y\nCONFIG_SYSFS=y\n'
        packed = gzip.compress(raw)
        with mock.patch.object(kernel, '_read', return_value=packed):
            result = kernel._configuration('6.8.0-test')
        self.assertEqual('/proc/config.gz', result['path'])
        self.assertEqual('y', result['values']['CEPH_LIB'])
        for value in (packed + packed, packed[:-3], gzip.compress(b'x' * (2 * 1024 * 1024 + 1))):
            with mock.patch.object(kernel, '_read', return_value=value):
                self.assertRaises(exception.DeviceMutationConflict, kernel._configuration, '6.8.0-test')

    def test_actual_sysfs_module_allows_optional_absence_but_not_read_failure(self):
        from types import SimpleNamespace
        from unittest import mock
        from nova.privsep import ceph_kernel as kernel
        value = SimpleNamespace(st_dev=9, st_ino=2, st_mode=0o40755)
        def read(path, **kwargs):
            if path.endswith('/initstate'):
                return b'live\n'
            if path.endswith('/taint'):
                return b'\n'
            raise FileNotFoundError()
        loaded = dict(state='Live', size=1234, taint=None)
        real_stat = kernel.os.stat
        with mock.patch.object(kernel.os, 'open', return_value=217), \
                mock.patch.object(kernel.os, 'close'), \
                mock.patch.object(kernel.os, 'fstat', return_value=value), \
                mock.patch.object(kernel.os, 'stat', side_effect=lambda p, *a, **kw:
                    value if p == '/sys/module/ceph' else real_stat(p, *a, **kw)), \
                mock.patch.object(kernel.firmware_runtime, '_magic', return_value=0x62656572), \
                mock.patch.object(kernel, '_read', side_effect=read) as reader:
            result = kernel._module('ceph', loaded)
            self.assertIsNone(result['version'])
            self.assertIsNone(result['srcversion'])
            self.assertEqual('live', result['initstate'])
            reader.side_effect = PermissionError()
            self.assertRaises(PermissionError, kernel._module, 'ceph', loaded)

    def test_dummy_v2_requires_distinct_tested_hmac_sha512(self):
        from nova.privsep import ceph_kernel as kernel
        self.assertRaises(exception.DeviceMutationConflict, kernel.crypto,
                          self._crypto(), 'legacy', 'v2')
        text = self._crypto() + crypto_record('hmac(sha512)', 'shash', 'hmac-sha512-generic', 'kernel',
                                             'blocksize : 128\ndigestsize : 64\n')
        value = kernel.crypto(text, 'legacy', 'v2')
        self.assertEqual(['cbc(aes)', 'hmac(sha512)'], [item['name'] for item in value])
        self.assertEqual(['cbc(aes)'], [item['name'] for item in kernel.crypto(self._crypto(), 'legacy', 'v1')])

    def test_release_prefix_does_not_admit_linux680(self):
        kernel, files, configuration, module = self._candidate_peer()
        kernel.os.uname().release = '6.80.0'
        self.assertRaises(exception.DeviceMutationConflict, kernel.capture, 'legacy')

    def test_all_builtin_profile_does_not_invent_proc_module_records(self):
        kernel, files, configuration, module = self._candidate_peer()
        configuration['values'].update(MODULES='n', CEPH_FS='y', CEPH_LIB='y')
        files['/proc/crypto'] = files['/proc/crypto'].replace(b'module : aesni_intel', b'module : kernel')
        def read(path, **kw):
            if path == '/proc/modules':
                raise FileNotFoundError()
            return files[path]
        self.stub_out('nova.privsep.ceph_kernel._read', read)
        value = kernel.capture('legacy')
        self.assertEqual(['ceph', 'libceph'], [item['name'] for item in value['modules']])
        self.assertTrue(all(item['loaded'] is None for item in value['modules']))

    def test_kernel_observer_pins_type_before_any_data_open(self):
        from types import SimpleNamespace
        from unittest import mock
        from nova.privsep import ceph_kernel as kernel
        value = SimpleNamespace(st_dev=1, st_ino=2, st_mode=0o20666)
        with mock.patch.object(kernel.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(kernel.os, 'open', return_value=217) as opened, \
                mock.patch.object(kernel.os, 'close'), \
                mock.patch.object(kernel.os, 'fstat', return_value=value), \
                mock.patch.object(kernel.firmware_runtime, '_magic', return_value=0x9fa0), \
                mock.patch.object(kernel.os, 'read', side_effect=AssertionError('special data read')):
            self.assertRaises(exception.DeviceMutationConflict, kernel._read, '/proc/crypto')
        self.assertEqual(1, opened.call_count)
        self.assertTrue(opened.call_args.args[1] & 0x200000)

    def test_kernel_reader_reopens_only_proven_proc_inode(self):
        from types import SimpleNamespace
        from unittest import mock
        from nova.privsep import ceph_kernel as kernel
        value = SimpleNamespace(st_dev=1, st_ino=2, st_mode=0o100444)
        with mock.patch.object(kernel.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(kernel.os, 'open', side_effect=[217, 218]) as opened, \
                mock.patch.object(kernel.os, 'close') as closed, \
                mock.patch.object(kernel.os, 'fstat', return_value=value), \
                mock.patch.object(kernel.firmware_runtime, '_magic', return_value=0x9fa0), \
                mock.patch.object(kernel.firmware_runtime, '_object_path', return_value='/proc/self/fd/217'), \
                mock.patch.object(kernel.os, 'read', side_effect=[b'data', b'']) as read:
            self.assertEqual(b'data', kernel._read('/proc/crypto'))
        self.assertEqual(2, opened.call_count)
        self.assertEqual('/proc/self/fd/217', opened.call_args_list[1].args[0])
        self.assertEqual(218, read.call_args.args[0])
        self.assertEqual([mock.call(218), mock.call(217)], closed.call_args_list)
