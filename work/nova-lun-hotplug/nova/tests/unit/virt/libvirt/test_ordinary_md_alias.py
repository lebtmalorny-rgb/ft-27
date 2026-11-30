# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Typed MD alias observations and one-component operations, fake ABI only."""
import copy
import stat

from nova import exception
from nova import test


def node(ino, mode=stat.S_IFDIR | 0o755):
    return dict(device=[0, 5], ino=ino, mode=mode, uid=0, gid=0, mount_unique_id=2 ** 32 + 5)


def observation(directory=True, link=False):
    return dict(version=1,
        context=dict(boot_id='11111111-1111-4111-8111-111111111111', namespace=dict(dev=4, ino=5)),
        base=node(1), directory=node(2) if directory else None,
        link=dict(identity=node(3, stat.S_IFLNK | 0o777), target='../md_owned') if link else None,
        credentials=None if directory else dict(uid=[0, 0, 0, 0], gid=[0, 0, 0, 0], umask=0o022))


class AliasContractTest(test.NoDBTestCase):
    def test_only_sealed_initial_or_own_started_alias_can_be_retained(self):
        from nova.compute import ordinary_md_alias as alias
        initial = dict(version=1, name='md_owned', alias='volume:0', before=observation(False))
        alias.validate(initial)
        ready = observation(True, True)
        alias.realization(initial, ready, started=True)
        self.assertRaises(exception.DeviceMutationConflict, alias.realization, initial, ready, started=False)
        changed = copy.deepcopy(ready); changed['link']['target'] = '../md_foreign'
        self.assertRaises(exception.DeviceMutationConflict, alias.realization, initial, changed, started=True)
        changed = copy.deepcopy(ready); changed['base']['mount_unique_id'] += 1
        self.assertRaises(exception.DeviceMutationConflict, alias.realization, initial, changed, started=True)

    def test_created_directory_and_alias_results_preserve_parent_and_other_objects(self):
        from nova.compute import ordinary_md_alias as alias
        initial = dict(version=1, name='md_owned', alias='volume:0', before=observation(False))
        ready = observation(True)
        alias.directory_result(initial, initial['before'], dict(outcome='created', observation=ready))
        linked = observation(True, True)
        alias.alias_result(initial, ready, dict(outcome='created', observation=linked))
        alias.alias_result(initial, linked, dict(outcome='retained', observation=linked))
        changed = copy.deepcopy(linked); changed['directory']['ino'] += 1
        self.assertRaises(exception.DeviceMutationConflict, alias.alias_result,
            initial, ready, dict(outcome='created', observation=changed))
        bad = copy.deepcopy(ready); bad['directory']['mode'] |= 0o020
        self.assertRaises(exception.DeviceMutationConflict, alias.directory_result,
            initial, initial['before'], dict(outcome='created', observation=bad))

    def test_target_grammar_has_no_intermediate_lookup_even_when_lexically_equal(self):
        from nova.compute import ordinary_md_alias as alias
        for target in ('../shadow/../md_owned', '/dev/shadow/../md_owned', '../../dev/md_owned'):
            value = observation(True, True)
            value['link']['target'] = target
            self.assertRaises(exception.DeviceMutationConflict, alias.observation, value, 'md_owned')
        for target in ('../md_owned', '/dev/md_owned'):
            value = observation(True, True); value['link']['target'] = target
            alias.observation(value, 'md_owned')

    def test_missing_parent_rejects_nonroot_filesystem_credentials_or_setgid(self):
        from nova.compute import ordinary_md_alias as alias
        for field in ('fsuid', 'fsgid', 'umask', 'setgid'):
            initial = dict(version=1, name='md_owned', alias='volume:0', before=observation(False))
            if field == 'fsuid': initial['before']['credentials']['uid'][3] = 1000
            elif field == 'fsgid': initial['before']['credentials']['gid'][3] = 1000
            elif field == 'umask': initial['before']['credentials']['umask'] = 0o077
            else: initial['before']['base']['mode'] |= stat.S_ISGID
            self.assertRaises(exception.DeviceMutationConflict, alias.validate, initial)


class AliasNativeTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.stub_out('nova.privsep.sys_admin_pctxt.client_mode', False)

    def test_capture_pins_parent_and_symlink_with_no_follow_and_public_identity(self):
        import contextlib
        import os
        from unittest import mock
        from nova.privsep import ordinary_md_alias as native
        from nova.privsep import ceph_mount_observation as observed
        expected = observation(True, True)
        @contextlib.contextmanager
        def namespace(): yield expected['context']['namespace']
        fake = mock.Mock(wraps=os)
        for key in ('O_PATH', 'O_CLOEXEC', 'O_NOFOLLOW'):
            setattr(fake, key, getattr(os, key, 0x200000))
        opened = []
        def open_(path, flags, dir_fd=None):
            self.assertEqual(fake.O_PATH | fake.O_CLOEXEC | fake.O_NOFOLLOW, flags)
            opened.append((path, dir_fd))
            return {'/dev': 20, 'md': 21, 'volume:0': 22}[path]
        fake.open.side_effect = open_
        fake.readlink.return_value = '../md_owned'
        fake.close.return_value = None
        with mock.patch.object(native, 'os', fake), \
                mock.patch.object(observed, '_namespace', side_effect=namespace), \
                mock.patch.object(observed, '_boot', return_value=expected['context']['boot_id']), \
                mock.patch.object(observed, '_statx', side_effect=lambda fd: {
                    20: expected['base'], 21: expected['directory'], 22: expected['link']['identity']}[fd]):
            self.assertEqual(expected, native.capture('volume:0', 'md_owned'))
            self.assertEqual([('/dev', None), ('md', 20), ('volume:0', 21)] * 2, opened)
            self.assertEqual([mock.call('', dir_fd=22)] * 2, fake.readlink.call_args_list)
            self.assertEqual(6, fake.close.call_count)
            fake.mkdir.assert_not_called(); fake.symlink.assert_not_called()

    def test_one_directory_send_retention_and_no_adoption_after_eexist(self):
        import contextlib
        from unittest import mock
        from nova.privsep import ordinary_md_alias as native
        plan = dict(version=1, name='md_owned', alias='volume:0', before=observation(False))
        @contextlib.contextmanager
        def opened(alias, name): yield dict(base=20, directory=None, link=None), plan['before']
        with mock.patch.object(native, '_opened', side_effect=opened), \
                mock.patch.object(native, '_capture', return_value=observation(True)), \
                mock.patch.object(native.os, 'mkdir') as mkdir:
            result = native.directory(plan, plan['before'])
            self.assertEqual(dict(outcome='created', observation=observation(True)), result)
            mkdir.assert_called_once_with('md', 0o755, dir_fd=20)
            mkdir.reset_mock(); mkdir.side_effect = FileExistsError('foreign appeared')
            self.assertRaises(exception.DeviceMutationConflict, native.directory, plan, plan['before'])
            mkdir.assert_called_once()

    def test_actual_thread_credentials_include_filesystem_ids_and_no_umask_mutation(self):
        from unittest import mock
        from nova.privsep import ordinary_md_alias as native
        with mock.patch.object(native.kernel, '_read', return_value=b'Name:\tworker\nUid:\t0\t0\t0\t0\nGid:\t0\t0\t0\t0\nUmask:\t0022\n'), \
                mock.patch.object(native.os, 'umask', side_effect=AssertionError('no umask mutation')):
            self.assertEqual(dict(uid=[0, 0, 0, 0], gid=[0, 0, 0, 0], umask=0o022), native.credentials())
            native.kernel._read.assert_called_once_with('/proc/thread-self/status', limit=65536)

    def test_alias_publication_is_one_no_clobber_symlink_bound_to_current_array(self):
        import contextlib
        from unittest import mock
        from nova.privsep import ordinary_md_alias as native
        from nova.tests.unit.virt.libvirt.test_ordinary_md import ArrayTest, ContractTest
        self.fixture = ArrayTest.fixture.__get__(self)
        self.observe = ArrayTest.observe.__get__(self)
        ci, evidence = ContractTest.proof(self)
        ci['data']['alias'] = 'volume:0'
        evidence['path'] = evidence['array']['path'] = '/dev/md_owned'
        plan = dict(version=1, name='md_owned', alias='volume:0', before=observation(True))
        ready = plan['before']
        @contextlib.contextmanager
        def opened(alias, name): yield dict(base=20, directory=21, link=None), ready
        with mock.patch.object(native, '_opened', side_effect=opened), \
                mock.patch.object(native, '_capture', return_value=observation(True, True)), \
                mock.patch.object(native.md_native, 'observe', return_value=evidence['array']) as array, \
                mock.patch.object(native, 'credentials', return_value=dict(uid=[0] * 4, gid=[0] * 4, umask=0o022)), \
                mock.patch.object(native.os, 'symlink') as symlink, \
                mock.patch.object(native.os, 'unlink', side_effect=AssertionError('no cleanup')):
            result = native.publish(ci, plan, ready, evidence)
            self.assertEqual(dict(outcome='created', observation=observation(True, True)), result)
            symlink.assert_called_once_with('../md_owned', 'volume:0', dir_fd=21)
            self.assertEqual([False, True], [call.kwargs.get('candidate_required') for call in array.call_args_list])
            self.assertEqual(2, array.call_count)
            symlink.reset_mock(); symlink.side_effect = TimeoutError('CANARY publication lost')
            error = self.assertRaises(exception.DeviceMutationConflict, native.publish, ci, plan, ready, evidence)
            self.assertNotIn('CANARY', str(error))
            symlink.assert_called_once()

    def test_retained_alias_must_resolve_to_current_array_not_only_normalized_text(self):
        import contextlib
        from unittest import mock
        from nova.privsep import ordinary_md_alias as native
        from nova.tests.unit.virt.libvirt.test_ordinary_md import ArrayTest, ContractTest
        self.fixture = ArrayTest.fixture.__get__(self)
        self.observe = ArrayTest.observe.__get__(self)
        ci, evidence = ContractTest.proof(self)
        ci['data']['alias'] = 'volume:0'
        evidence['path'] = evidence['array']['path'] = '/dev/md_owned'
        ready = observation(True, True)
        plan = dict(version=1, name='md_owned', alias='volume:0', before=ready)
        @contextlib.contextmanager
        def opened(alias, name): yield dict(base=20, directory=21, link=22), ready
        def array(selected, candidate, readonly, candidate_required=False):
            if candidate == '/dev/md/volume:0':
                raise exception.DeviceMutationConflict()
            return evidence['array']
        with mock.patch.object(native, '_opened', side_effect=opened), \
                mock.patch.object(native, '_capture', return_value=ready), \
                mock.patch.object(native.md_native, 'observe', side_effect=array), \
                mock.patch.object(native.os, 'symlink') as symlink:
            self.assertRaises(exception.DeviceMutationConflict, native.publish, ci, plan, ready, evidence)
            symlink.assert_not_called()

    def test_restore_name_comes_only_from_exact_pinned_alias_or_fixed_proposal(self):
        import contextlib
        import os
        from unittest import mock
        from nova.privsep import ordinary_md_alias as native
        expected = observation(True, True)
        link_identity = expected['link']['identity']
        @contextlib.contextmanager
        def namespace(): yield expected['context']['namespace']
        fake = mock.Mock(wraps=os)
        for key in ('O_PATH', 'O_CLOEXEC', 'O_NOFOLLOW'):
            setattr(fake, key, getattr(os, key, 0x200000))
        fake.open.side_effect = lambda path, flags, dir_fd=None: {'/dev': 20, 'md': 21, 'volume:0': 22}[path]
        fake.readlink.return_value = '../md_owned'
        fake.close.return_value = None
        with mock.patch.object(native, 'os', fake), \
                mock.patch.object(native.observed, '_namespace', side_effect=namespace), \
                mock.patch.object(native.observed, '_boot', return_value=expected['context']['boot_id']), \
                mock.patch.object(native.observed, '_statx', side_effect=lambda fd: {
                    20: expected['base'], 21: expected['directory'], 22: link_identity}[fd]):
            self.assertEqual(dict(name='md_owned', observation=expected), native.select('volume:0', 'md_new'))
            fake.readlink.return_value = '../shadow/../md_owned'
            self.assertRaises(exception.DeviceMutationConflict, native.select, 'volume:0', 'md_new')
            fake.readlink.return_value = '../md_owned'
            def open_(path, flags, dir_fd=None):
                if path == 'volume:0': raise FileNotFoundError()
                return {'/dev': 20, 'md': 21}[path]
            fake.open.side_effect = open_
            expected['link'] = None
            self.assertEqual(dict(name='md_new', observation=expected), native.select('volume:0', 'md_new'))
            fake.mkdir.assert_not_called(); fake.symlink.assert_not_called()
