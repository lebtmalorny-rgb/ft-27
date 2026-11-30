# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Public fixed Ceph config selection and FSID read, fake process only."""
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test


class CephConfigTest(test.NoDBTestCase):
    def test_default_and_environment_selection_cluster_semantics(self):
        from nova.privsep import ceph_config as config
        selected = config.selection(None, None, dict(HOME='/root'), '/run/ceph')
        self.assertEqual(['/etc/ceph/ceph.conf', '/root/.ceph/ceph.conf',
                          '/run/ceph/ceph.conf'], selected['candidates'])
        self.assertEqual('ceph', config.cluster_for(selected, '/etc/ceph/ceph.conf'))
        selected = config.selection(None, None, dict(CEPH_CONF='/etc/ceph/foo.conf'), '/run/ceph')
        self.assertEqual('ceph', config.cluster_for(selected, '/etc/ceph/foo.conf'))
        self.assertEqual(['/.ceph/ceph.conf'], config.selection(
            '$home/.ceph/ceph.conf', 'ceph', {}, '/run/ceph')['candidates'])
        self.assertEqual([], config.selection(None, None, dict(CEPH_CONF=''), '/run/ceph')['candidates'])

    def test_explicit_config_and_cluster_take_precedence(self):
        from nova.privsep import ceph_config as config
        selected = config.selection('/etc/ceph/foo.conf;relative.conf', None,
            dict(CEPH_CONF='/other.conf', HOME='/root'), '/run/ceph')
        self.assertEqual(['/etc/ceph/foo.conf', '/run/ceph/relative.conf'], selected['candidates'])
        self.assertEqual('foo', config.cluster_for(selected, '/etc/ceph/foo.conf'))
        self.assertEqual('relative', config.cluster_for(selected, '/run/ceph/relative.conf'))
        selected = config.selection('/etc/ceph/foo.conf', 'bar', {}, '/run/ceph')
        self.assertEqual('bar', config.cluster_for(selected, '/etc/ceph/foo.conf'))

    def test_fixed_fsid_command_returns_only_exact_uuid(self):
        from nova.privsep import ceph_config as config
        binary = dict(path='/usr/bin/ceph-conf')
        with mock.patch.object(config.process, 'run', return_value=(uuids.fsid + '\n').encode()) as run:
            value = config.read_fsid(binary, 17, 'foo')
        self.assertEqual(uuids.fsid, value)
        self.assertEqual((['/usr/bin/ceph-conf', '--conf', '/proc/self/fd/17',
            '--cluster', 'foo', '--name', 'client.nova', '--show-config-value', 'fsid'],), run.call_args.args)
        self.assertEqual((17,), run.call_args.kwargs['pass_fds'])
        self.assertTrue(run.call_args.kwargs['reject_stderr'])

    def test_fsid_error_or_extra_output_cannot_be_public_default(self):
        from nova.privsep import ceph_config as config
        for output in (b'00000000-0000-0000-0000-000000000000\n',
                       (uuids.fsid + '\nCANARY-CONFIG').encode(), b''):
            with mock.patch.object(config.process, 'run', return_value=output):
                self.assertRaises(exception.DeviceMutationConflict, config.read_fsid,
                    dict(path='/usr/bin/ceph-conf'), 17, 'ceph')
        with mock.patch.object(config.process, 'run', side_effect=RuntimeError('CANARY-CONFIG')):
            error = self.assertRaises(exception.DeviceMutationConflict, config.read_fsid,
                dict(path='/usr/bin/ceph-conf'), 17, 'ceph')
        self.assertNotIn('CANARY-CONFIG', str(error))

    def test_ambient_argument_injection_refuses_before_selection(self):
        from nova.privsep import ceph_config as config
        self.assertRaises(exception.DeviceMutationConflict, config.selection,
            None, None, dict(CEPH_ARGS='--show-conf --key=CANARY'), '/run/ceph')

    def test_actual_capture_uses_first_available_original_cluster_and_revalidates(self):
        import contextlib
        from nova.privsep import ceph_config as config
        opened, checked, commands = [], [], []
        identity = dict(dev=1, ino=2, mode=0o100640, uid=0, gid=0,
                        size=91, mtime_ns=4, ctime_ns=5)
        @contextlib.contextmanager
        def pin(path):
            opened.append(path)
            if path.endswith('missing.conf'):
                raise config.MissingConfig()
            yield 17, dict(identity), lambda: checked.append(path)
        binary = dict(path='/usr/bin/ceph-conf', sha256='a' * 64)
        def run(argv, **kwargs):
            commands.append(argv)
            if argv[-1] == '--version':
                return b'ceph version 19.2.0 (' + b'a' * 40 + b') squid (stable)\n'
            return (uuids.fsid + '\n').encode()
        self.stub_out('nova.privsep.ceph_config._environment', lambda: {'HOME': '/root'})
        with mock.patch.object(config, '_config_fd', pin), \
                mock.patch.object(config.binary, 'observe', return_value=binary), \
                mock.patch.object(config.process, 'run', side_effect=run):
            value = config.capture('/etc/ceph/missing.conf,/etc/ceph/custom.conf')
            self.assertEqual('custom', value['cluster'])
            self.assertEqual('/etc/ceph/custom.conf', value['path'])
            self.assertEqual(['/etc/ceph/missing.conf'], value['absent'])
            self.assertEqual(uuids.fsid, value['fsid'])
            self.assertEqual(identity, value['identity'])
            self.assertEqual(2, len(checked))
            config.revalidate(value)
        self.assertEqual(4, len(commands))
        self.assertNotIn('key', value)

    def test_unreadable_earlier_config_is_not_missing_or_fallback(self):
        from nova.privsep import ceph_config as config
        self.stub_out('nova.privsep.ceph_config._environment', lambda: {})
        with mock.patch.object(config, '_profile', return_value={}), \
                mock.patch.object(config, '_config_fd', side_effect=PermissionError()) as pin:
            self.assertRaises(exception.DeviceMutationConflict, config.capture,
                              '/etc/ceph/private.conf,/etc/ceph/other.conf')
        self.assertEqual(1, pin.call_count)

    def _pin_peer(self, mode=0o100640):
        from types import SimpleNamespace
        from nova.privsep import ceph_config as config
        opened, closed = [], []
        original_open, original_close, original_stat = config.os.open, config.os.close, config.os.stat
        identities = {fd: dict(dev=1, ino=fd, mode=(mode if fd >= 13 else 0o40755),
            uid=0, gid=0, size=100, mtime_ns=1, ctime_ns=1) for fd in range(10, 15)}
        identities[14] = dict(identities[13])
        def opened_fd(path, flags, **kwargs):
            if path not in ('/', 'etc', 'ceph', 'a.conf', '/proc/self/fd/13'):
                return original_open(path, flags, **kwargs)
            fd = 10 + len(opened)
            opened.append((path, flags, kwargs))
            return fd
        self.stub_out('nova.privsep.ceph_config.os.open', opened_fd)
        self.stub_out('nova.privsep.ceph_config.os.close', lambda fd: closed.append(fd) if fd in identities else original_close(fd))
        self.stub_out('nova.privsep.ceph_config.os.stat', lambda path, *a, **kw:
            SimpleNamespace(st_dev=1, st_ino=13) if path == '/etc/ceph/a.conf'
            else original_stat(path, *a, **kw))
        self.stub_out('nova.privsep.ceph_config._identity', lambda fd: dict(identities[fd]))
        self.stub_out('nova.privsep.ceph_config.firmware_runtime._object_path',
                      lambda fd: '/proc/self/fd/' + str(fd))
        with mock.patch.object(config.os, 'O_PATH', 0x200000, create=True), \
                mock.patch.object(config.os, 'O_NOATIME', 0x40000, create=True):
            yield config, identities, opened, closed

    def test_config_pins_regular_inode_without_reading_or_hashing_contents(self):
        for config, identities, opened, closed in self._pin_peer():
            with mock.patch.object(config.os, 'read', side_effect=AssertionError('raw config read')):
                with config._config_fd('/etc/ceph/a.conf') as (fd, value, check):
                    self.assertEqual(14, fd)
                    self.assertEqual(identities[13], value)
                    self.assertEqual('/proc/self/fd/13', opened[-1][0])
                    check()
            self.assertEqual([14, 13, 12, 11, 10], closed)

    def test_special_config_never_opens_data_descriptor(self):
        for config, identities, opened, closed in self._pin_peer(mode=0o10640):
            def pin_special():
                with config._config_fd('/etc/ceph/a.conf'):
                    self.fail('FIFO must be rejected at O_PATH observation')
            self.assertRaises(exception.DeviceMutationConflict, pin_special)
            self.assertEqual(4, len(opened))
            self.assertEqual([13, 12, 11, 10], closed)

    def test_pinned_config_mutation_is_not_silently_reparsed(self):
        for config, identities, opened, closed in self._pin_peer():
            def mutate_pinned():
                with config._config_fd('/etc/ceph/a.conf') as (fd, value, check):
                    identities[13]['mtime_ns'] = 2
                    check()
            self.assertRaises(exception.DeviceMutationConflict, mutate_pinned)
            self.assertEqual([14, 13, 12, 11, 10], closed)
