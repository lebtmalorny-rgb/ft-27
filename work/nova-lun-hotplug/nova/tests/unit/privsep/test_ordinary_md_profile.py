# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed loader candidate parsing with private fake output; no subprocess."""
from unittest import mock

from nova import exception
from nova import test


class LoaderProfileTest(test.NoDBTestCase):
    def mock_patch_object(self, target, name, *args, **kwargs):
        patch = mock.patch.object(target, name, *args, **kwargs)
        self.addCleanup(patch.stop)
        return patch.start()

    def test_fixed_positive_dependency_graph_has_only_public_paths(self):
        from nova.privsep import ordinary_md_profile as profile
        raw = (b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/md-mod.ko.zst \n'
               b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/raid1.ko.zst \n')
        value = profile.graph(raw, '6.8.0-test')
        self.assertEqual([
            dict(name='md_mod', path='/lib/modules/6.8.0-test/kernel/drivers/md/md-mod.ko.zst'),
            dict(name='raid1', path='/lib/modules/6.8.0-test/kernel/drivers/md/raid1.ko.zst')], value)

    def test_private_install_options_unknown_modules_never_escape(self):
        from nova.privsep import ordinary_md_profile as profile
        prefix = b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/md-mod.ko\n'
        for raw in (b'install /bin/echo CANARY\n', b'',
                    prefix + b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/raid1.ko password=CANARY\n',
                    prefix + b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/evil.ko\n',
                    prefix + prefix,
                    prefix + b'insmod /lib/modules/foreign/kernel/drivers/md/raid1.ko\n',
                    b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/raid1.ko\n' + prefix):
            error = self.assertRaises(exception.DeviceMutationConflict, profile.graph, raw, '6.8.0-test')
            self.assertNotIn('CANARY', str(error))

    def test_candidate_queries_use_logical_modprobe_argv0_and_fixed_environment(self):
        import contextlib
        from unittest import mock
        from nova.privsep import ordinary_md_profile as profile
        candidate = dict(version=1, uname=dict(release='6.8.0-test'), page_size=4096,
                         boot_id='11111111-1111-4111-8111-111111111111',
                         namespace=dict(dev=1, ino=2), root=dict(dev=3, ino=4))
        loader = dict(call_path='/sbin/modprobe', binary=dict(path='/usr/bin/kmod', sha256='a' * 64))
        @contextlib.contextmanager
        def opened():
            yield loader
        self.mock_patch_object(profile, '_context', return_value=candidate)
        self.mock_patch_object(profile, '_loader', side_effect=opened)
        self.mock_patch_object(profile, '_modules', return_value=[dict(name='md_mod'), dict(name='raid1')])
        query = self.mock_patch_object(profile.process, 'run', side_effect=[
            b'kmod version 31\n+ZSTD +XZ +ZLIB +LIBCRYPTO -EXPERIMENTAL\n',
            b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/md-mod.ko \n'
            b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/raid1.ko \n'])
        value = profile.capture()
        self.assertEqual(candidate, value['context'])
        self.assertEqual(loader, value['loader'])
        self.assertEqual('31', value['native_version'])
        self.assertEqual(['md_mod', 'raid1'], [item['name'] for item in value['graph']])
        self.assertEqual([
            mock.call(['/sbin/modprobe', '--version'], limit=65536, reject_stderr=True,
                      environment='kernel-module'),
            mock.call(['/sbin/modprobe', '--show-depends', '--', 'md-level-1'],
                      limit=65536, reject_stderr=True, environment='kernel-module')], query.call_args_list)
        self.assertNotIn('qualified', value)

    def test_version_and_context_change_refuse_without_public_private_output(self):
        import contextlib
        from nova.privsep import ordinary_md_profile as profile
        @contextlib.contextmanager
        def opened():
            yield dict(call_path='/sbin/modprobe')
        context = self.mock_patch_object(profile, '_context', return_value={'boot_id': 'one'})
        self.mock_patch_object(profile, '_loader', side_effect=opened)
        self.mock_patch_object(profile, '_modules', return_value=[])
        query = self.mock_patch_object(profile.process, 'run')
        for output in (b'kmod version 30\n+ZSTD\n', b'kmod version 31\nCANARY\n',
                       b'kmod version 31\n+ZSTD +ZSTD\n'):
            query.return_value = output
            error = self.assertRaises(exception.DeviceMutationConflict, profile.capture)
            self.assertNotIn('CANARY', str(error))
        query.side_effect = [b'kmod version 31\n+ZSTD +XZ +ZLIB +LIBCRYPTO -EXPERIMENTAL\n',
            b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/md-mod.ko\n'
            b'insmod /lib/modules/6.8.0-test/kernel/drivers/md/raid1.ko\n']
        context.side_effect = [dict(uname=dict(release='6.8.0-test'), boot_id='one'),
                               dict(uname=dict(release='6.8.0-test'), boot_id='two')]
        self.assertRaises(exception.DeviceMutationConflict, profile.capture)

    def test_context_and_loaded_modules_are_current_public_evidence(self):
        import contextlib
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_md_profile as profile
        @contextlib.contextmanager
        def namespace():
            yield dict(dev=10, ino=20)
        self.mock_patch_object(profile.observed, '_namespace', side_effect=namespace)
        self.mock_patch_object(profile.observed, '_boot', return_value='11111111-1111-4111-8111-111111111111')
        self.mock_patch_object(profile.kernel, '_uname', return_value=dict(release='6.8.0-test'))
        actual_os = profile.os
        self.mock_patch_object(profile, 'os', wraps=actual_os)
        for name in ('O_PATH', 'O_CLOEXEC', 'O_NOFOLLOW'):
            setattr(profile.os, name, getattr(actual_os, name, 0x200000))
        profile.os.sysconf.return_value = 4096
        profile.os.open.return_value = 44
        profile.os.close.return_value = None
        profile.os.fstat.return_value = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFDIR | 0o755)
        profile.os.stat.return_value = profile.os.fstat.return_value
        context = profile._context()
        self.assertEqual(dict(dev=1, ino=2), context['root'])
        self.assertEqual(dict(dev=10, ino=20), context['namespace'])
        profile.os.open.assert_called_once_with('/', profile.os.O_PATH | profile.os.O_CLOEXEC | profile.os.O_NOFOLLOW)
        self.mock_patch_object(profile.kernel, '_read', return_value=b'md_mod 100 3 - Live 0x0\nraid1 50 2 - Live 0x0\n')
        module = self.mock_patch_object(profile.kernel, '_module', side_effect=lambda name, loaded: dict(name=name, loaded=loaded))
        self.assertEqual(['md_mod', 'raid1'], [v['name'] for v in profile._modules()])
        profile.kernel._read.return_value = b'md_mod 100 3 - Live 0x0\nraid1 50 2 - Loading 0x0\n'
        self.assertRaises(exception.DeviceMutationConflict, profile._modules)
        profile.kernel._read.return_value = b'md_mod 100 3 - Live 0x0\n'
        self.assertRaises(exception.DeviceMutationConflict, profile._modules)

    def loader_peer(self):
        import hashlib
        import os
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_md_profile as profile
        self.mock_patch_object(profile.kernel, '_read', return_value=b'/sbin/modprobe\n')
        fake = self.mock_patch_object(profile, 'os', wraps=os)
        for name in ('O_PATH', 'O_CLOEXEC', 'O_NOFOLLOW', 'O_RDONLY', 'O_NONBLOCK'):
            setattr(fake, name, getattr(os, name, 0x200000))
        fake.path = mock.Mock(wraps=os.path)
        fake.path.realpath.return_value = '/usr/bin/kmod'
        content = b'fake executable never run'
        def info(mode, ino, size=0):
            return SimpleNamespace(st_dev=1, st_ino=ino, st_uid=0, st_gid=0,
                st_mode=mode, st_size=size, st_mtime_ns=10, st_ctime_ns=11)
        directory = info(stat.S_IFDIR | 0o755, 1)
        link = info(stat.S_IFLNK | 0o777, 2)
        binary = info(stat.S_IFREG | 0o755, 3, len(content))
        fake.lstat.side_effect = lambda path: link if path == '/sbin/modprobe' else binary if path == '/usr/bin/kmod' else directory
        fake.readlink.return_value = '../usr/bin/kmod'
        fake.open.return_value = 44
        fake.fstat.return_value = binary
        fake.read.side_effect = [content, b'']
        fake.close.return_value = None
        return fake, content, directory, link, binary

    def test_loader_holds_binary_and_preserves_logical_alias_relation(self):
        import hashlib
        from nova.privsep import ordinary_md_profile as profile
        fake, content, directory, link, binary = self.loader_peer()
        with profile._loader() as value:
            self.assertEqual('/sbin/modprobe', value['call_path'])
            self.assertEqual('/usr/bin/kmod', value['binary']['path'])
            self.assertEqual(hashlib.sha256(content).hexdigest(), value['binary']['sha256'])
            self.assertTrue(any(node.get('target') == '../usr/bin/kmod' for node in value['paths']))
            fake.close.assert_not_called()
        fake.close.assert_called_once_with(44)

    def test_loader_rejects_binary_replacement_after_private_query(self):
        from types import SimpleNamespace
        from nova.privsep import ordinary_md_profile as profile
        fake, content, directory, link, binary = self.loader_peer()
        changed = SimpleNamespace(**vars(binary)); changed.st_ino += 1
        def query():
            with profile._loader():
                fake.lstat.side_effect = lambda path: link if path == '/sbin/modprobe' else changed if path == '/usr/bin/kmod' else directory
        self.assertRaises(exception.DeviceMutationConflict, query)
        fake.close.assert_called_once_with(44)

    def test_loader_rejects_alias_replacement_after_private_query(self):
        from types import SimpleNamespace
        from nova.privsep import ordinary_md_profile as profile
        fake, content, directory, link, binary = self.loader_peer()
        changed = SimpleNamespace(**vars(link)); changed.st_ino += 1
        def query():
            with profile._loader():
                fake.lstat.side_effect = lambda path: changed if path == '/sbin/modprobe' else binary if path == '/usr/bin/kmod' else directory
        self.assertRaises(exception.DeviceMutationConflict, query)
        fake.close.assert_called_once_with(44)

    def test_unsafe_binary_refuses_before_readable_open(self):
        import contextlib
        import os
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_md_profile as profile
        self.mock_patch_object(profile.kernel, '_read', return_value=b'/sbin/modprobe\n')
        fake = self.mock_patch_object(profile, 'os', wraps=os)
        for name in ('O_PATH', 'O_CLOEXEC', 'O_NOFOLLOW', 'O_RDONLY', 'O_NONBLOCK'):
            setattr(fake, name, getattr(os, name, 0x200000))
        fake.path = mock.Mock(wraps=os.path)
        fake.path.realpath.return_value = '/usr/bin/kmod'
        directory = SimpleNamespace(st_dev=1, st_ino=1, st_uid=0, st_gid=0,
            st_mode=stat.S_IFDIR | 0o755, st_size=0, st_mtime_ns=1, st_ctime_ns=1)
        binary = SimpleNamespace(**vars(directory)); binary.st_mode = stat.S_IFREG | 0o777; binary.st_size = 4
        fake.lstat.side_effect = lambda path: binary if path in ('/sbin/modprobe', '/usr/bin/kmod') else directory
        fake.open.side_effect = AssertionError('must refuse before readable binary open')
        def invoke():
            with profile._loader(): pass
        self.assertRaises(exception.DeviceMutationConflict, invoke)

    def test_public_candidate_schema_rejects_injected_fields_and_foreign_dispatcher(self):
        import copy
        from nova.privsep import ordinary_md_profile as profile
        value = candidate_fixture()
        profile.validate(value)
        for mutation in ('private', 'dispatcher', 'ready', 'module'):
            altered = copy.deepcopy(value)
            if mutation == 'private': altered['loader']['private_options'] = 'CANARY'
            elif mutation == 'dispatcher': altered['loader']['call_path'] = '/usr/bin/kmod'
            elif mutation == 'ready': altered['qualified'] = True
            else: altered['modules'][1]['loaded']['state'] = 'Loading'
            error = self.assertRaises(exception.DeviceMutationConflict, profile.validate, altered)
            self.assertNotIn('CANARY', str(error))


def candidate_fixture():
    """Finite fake public producer output, never a host qualification flag."""
    import stat
    modules = [dict(name=name, loaded=dict(size=100, state='Live', taint=None),
        identity=dict(dev=7, ino=index + 50), srcversion=None, version=None,
        taint='', initstate='live') for index, name in enumerate(('md_mod', 'raid1'))]
    return dict(version=1, source='linux:v6.8/kmod:v31', native_version='31',
        context=dict(version=1, uname=dict(sysname='Linux', release='6.8.0-test',
            version='#1 fake build', machine='x86_64'), page_size=4096,
            boot_id='11111111-1111-4111-8111-111111111111',
            namespace=dict(dev=1, ino=2), root=dict(dev=3, ino=4)), modules=modules,
        loader=dict(call_path='/sbin/modprobe', binary=dict(path='/sbin/modprobe',
            dev=3, ino=10, size=10, mtime_ns=1, ctime_ns=1, sha256='a' * 64),
            paths=[dict(path='/', dev=3, ino=4, mode=stat.S_IFDIR | 0o755, uid=0, gid=0),
                dict(path='/sbin', dev=3, ino=5, mode=stat.S_IFDIR | 0o755, uid=0, gid=0),
                dict(path='/sbin/modprobe', dev=3, ino=10, mode=stat.S_IFREG | 0o755, uid=0, gid=0)]),
        features=['+ZSTD', '+XZ', '+ZLIB', '+LIBCRYPTO', '-EXPERIMENTAL'],
        graph=[dict(name='md_mod', path='/lib/modules/6.8.0-test/kernel/drivers/md/md-mod.ko'),
               dict(name='raid1', path='/lib/modules/6.8.0-test/kernel/drivers/md/raid1.ko')])
