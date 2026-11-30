# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed process boundary with fake pipes/process only; no native Popen."""
import types
from unittest import mock

from nova import exception
from nova import test


class OrdinaryCryptProcessTest(test.NoDBTestCase):
    def mock_patch_object(self, target, name, *args, **kwargs):
        kwargs.setdefault('autospec', False)
        patch = mock.patch.object(target, name, *args, **kwargs)
        result = patch.start()
        self.addCleanup(patch.stop)
        return result

    def peer(self, output=b'public', stderr=b'', blocked=False, expired=False):
        from nova.privsep import ordinary_crypt_process as runner
        self.runner = runner
        self.addCleanup(runner._PENDING.clear)
        self.process = mock.Mock()
        for index, name in enumerate(('stdin', 'stdout', 'stderr'), 10):
            pipe = mock.Mock()
            pipe.fileno.return_value = index
            setattr(self.process, name, pipe)
        self.process.poll.return_value = None if blocked or expired else 0
        self.spawn = self.mock_patch_object(runner.subprocess, 'Popen',
                                           return_value=self.process)
        self.mock_patch_object(runner.os, 'set_blocking')
        self.written = bytearray()
        def write(fd, value):
            if blocked:
                raise BlockingIOError()
            count = min(2, len(value)); self.written.extend(value[:count]); return count
        self.mock_patch_object(runner.os, 'write', side_effect=write)
        chunks = {11: [output, b''], 12: [stderr, b'']}
        self.mock_patch_object(runner.os, 'read', side_effect=lambda fd, size:
            chunks[fd].pop(0) if chunks[fd] else b'')
        clock = iter([0, 0, 2, 2, 2] if expired or blocked else [0] * 100)
        self.mock_patch_object(runner.time, 'monotonic', side_effect=lambda: next(clock))
        self.threads = []
        def thread(**kwargs):
            value = mock.Mock(); self.threads.append(kwargs); return value
        self.mock_patch_object(runner.threading, 'Thread', side_effect=thread)
        class Selector:
            def __init__(self): self.entries = {}
            def register(self, pipe, event, data):
                self.entries[pipe.fileno()] = types.SimpleNamespace(fileobj=pipe, data=data)
            def unregister(self, pipe): self.entries.pop(pipe.fileno(), None)
            def select(self, timeout=None): return [(value, 0) for value in self.entries.values()]
            def get_map(self): return self.entries
            def close(self): pass
        self.mock_patch_object(runner.selectors, 'DefaultSelector', Selector)
        return runner

    def test_fixed_process_boundary_handles_partial_stdin_without_logging(self):
        runner = self.peer()
        value = runner.run(['/usr/sbin/cryptsetup', '--help'], b'CANARY',
                           timeout=1, limit=100)
        self.assertEqual(b'public', value)
        self.assertEqual(b'CANARY', self.written)
        self.assertEqual({}, runner._PENDING)
        self.assertEqual([], self.threads)
        self.process.kill.assert_not_called()
        self.process.terminate.assert_not_called()
        args, kwargs = self.spawn.call_args
        self.assertEqual((['/usr/sbin/cryptsetup', '--help'],), args)
        self.assertEqual('C', kwargs['env']['LC_ALL'])
        self.assertNotIn('CANARY', repr(kwargs))

    def test_fixed_kernel_module_query_environment_never_inherits_overrides(self):
        runner = self.peer(output=b'insmod /lib/modules/test/kernel/drivers/md/raid1.ko\n')
        runner.run(['/sbin/modprobe', '--show-depends', '--', 'md-level-1'],
                   timeout=1, limit=100, reject_stderr=True, environment='kernel-module')
        self.assertEqual(dict(HOME='/', TERM='linux', PATH='/sbin:/usr/sbin:/bin:/usr/bin'),
                         self.spawn.call_args.kwargs['env'])
        self.assertEqual({}, runner._PENDING)

    def test_fixed_kernel_module_version_uses_same_private_environment(self):
        runner = self.peer(output=b'kmod version 31\n+ZSTD\n')
        self.assertEqual(b'kmod version 31\n+ZSTD\n', runner.run(
            ['/sbin/modprobe', '--version'], limit=100, reject_stderr=True,
            environment='kernel-module'))
        self.assertEqual(dict(HOME='/', TERM='linux', PATH='/sbin:/usr/sbin:/bin:/usr/bin'),
                         self.spawn.call_args.kwargs['env'])

    def test_kernel_module_environment_is_not_an_arbitrary_command_option(self):
        runner = self.peer()
        self.assertRaises(exception.DeviceMutationConflict, runner.run,
            ['/usr/sbin/cryptsetup', '--help'], reject_stderr=True, environment='kernel-module')
        self.assertRaises(exception.DeviceMutationConflict, runner.run,
            ['/sbin/modprobe', '--show-depends', '--', 'md-level-1'],
            reject_stderr=True, environment={'LD_PRELOAD': 'untrusted'})
        self.spawn.assert_not_called()

    def test_deadline_wipes_unsent_key_and_retains_child_without_kill(self):
        runner = self.peer(blocked=True)
        error = self.assertRaises(exception.DeviceMutationConflict,
            runner.run, ['/usr/sbin/cryptsetup', 'open'], b'CANARY', timeout=1)
        self.assertNotIn('CANARY', str(error))
        self.assertEqual(b'', self.written)
        self.assertEqual(1, len(runner._PENDING))
        retained = next(iter(runner._PENDING.values()))
        self.assertEqual(bytearray(), retained['input'])
        self.process.stdin.close.assert_called()
        self.assertEqual(1, len(self.threads))
        self.process.kill.assert_not_called()
        self.process.terminate.assert_not_called()

    def test_output_overflow_and_child_error_are_fixed_unknown_failures(self):
        for output, stderr, code in ((b'CANARY', b'', None),
                                      (b'', b'CANARY', None), (b'', b'', 4)):
            with self.subTest(code=code, stream=bool(stderr)):
                runner = self.peer(output, stderr)
                self.process.poll.return_value = code
                error = self.assertRaises(exception.DeviceMutationConflict,
                    runner.run, ['/usr/sbin/cryptsetup', 'open'], b'',
                    timeout=1, limit=3)
                self.assertNotIn('CANARY', str(error))
                self.assertTrue(error.__suppress_context__)
                self.process.kill.assert_not_called()
                runner._PENDING.clear()

    def test_capacity_reservation_refuses_before_spawn(self):
        runner = self.peer()
        runner._PENDING.update({index: {} for index in range(runner.CAPACITY)})
        self.assertRaises(exception.DeviceMutationConflict,
                          runner.run, ['/usr/sbin/cryptsetup', '--help'])
        self.spawn.assert_not_called()

    def test_failed_attempt_drops_key_argument_and_late_exit_only_reaps(self):
        runner = self.peer(blocked=True)
        error = self.assertRaises(exception.DeviceMutationConflict,
            runner.run, ['/usr/sbin/cryptsetup', 'open'], b'CANARY', timeout=1)
        trace = error.__traceback__
        while trace:
            if trace.tb_frame.f_code is runner.run.__code__:
                self.assertNotEqual(b'CANARY', trace.tb_frame.f_locals.get('value'))
            trace = trace.tb_next
        token, entry = next(iter(runner._PENDING.items()))
        self.process.poll.return_value = 0
        runner._drain(token, entry)
        self.assertEqual({}, runner._PENDING)
        self.assertEqual(b'', self.written)
        self.process.kill.assert_not_called()

    def test_foreign_incarnation_cannot_reap_parent_handle(self):
        runner = self.peer(blocked=True)
        self.assertRaises(exception.DeviceMutationConflict,
            runner.run, ['/usr/sbin/cryptsetup', 'open'], b'CANARY', timeout=1)
        token, entry = next(iter(runner._PENDING.items()))
        entry['incarnation'] = (runner._INCARNATION[0], 'other')
        self.process.poll.reset_mock()
        runner._drain(token, entry)
        self.process.poll.assert_not_called()
        self.assertIn(token, runner._PENDING)

    def test_spawn_error_retains_slot_and_sanitizes_child_error(self):
        runner = self.peer()
        self.spawn.side_effect = RuntimeError('CANARY-SPAWN')
        error = self.assertRaises(exception.DeviceMutationConflict,
            runner.run, ['/usr/sbin/cryptsetup', 'open'], b'CANARY', timeout=1)
        self.assertNotIn('CANARY', str(error))
        self.assertEqual(1, len(runner._PENDING))
        entry = next(iter(runner._PENDING.values()))
        self.assertEqual(bytearray(), entry['input'])
        self.assertIsNone(entry['process'])

    def test_fork_handler_closes_only_inherited_transport_copies(self):
        runner = self.peer(blocked=True)
        self.assertRaises(exception.DeviceMutationConflict,
            runner.run, ['/usr/sbin/cryptsetup', 'open'], b'CANARY', timeout=1)
        token, entry = next(iter(runner._PENDING.items()))
        old = runner._INCARNATION
        self.addCleanup(setattr, runner, '_INCARNATION', old)
        for name in ('stdin', 'stdout', 'stderr'):
            getattr(self.process, name).close.reset_mock()
        self.process.poll.reset_mock()
        runner._after_fork()
        for name in ('stdin', 'stdout', 'stderr'):
            getattr(self.process, name).close.assert_called_once_with()
        self.process.poll.assert_not_called()
        self.process.wait.assert_not_called()
        self.process.kill.assert_not_called()
        self.process.terminate.assert_not_called()
        self.assertEqual({}, runner._PENDING)
        self.assertEqual(bytearray(), entry['input'])
        self.assertIn(self.process, runner._INHERITED)
        self.addCleanup(runner._INHERITED.clear)

    def test_fixed_reader_preserves_only_explicit_readonly_config_fd(self):
        import os
        import tempfile
        runner = self.peer(output=b'public-fsid')
        with tempfile.NamedTemporaryFile() as config:
            fd = os.open(config.name, os.O_RDONLY)
            try:
                result = runner.run(['/usr/bin/ceph-conf', '--conf', '/proc/self/fd/' + str(fd),
                    '--name', 'client.nova', '--show-config-value', 'fsid'], pass_fds=(fd,))
            finally:
                os.close(fd)
        self.assertEqual(b'public-fsid', result)
        self.assertEqual((fd,), self.spawn.call_args.kwargs['pass_fds'])
        self.assertTrue(self.spawn.call_args.kwargs['close_fds'])
        self.assertNotIn('CEPH_ARGS', self.spawn.call_args.kwargs['env'])

    def test_reader_rejects_writable_fd_or_secret_input_before_spawn(self):
        import tempfile
        runner = self.peer()
        with tempfile.TemporaryFile() as writable:
            self.assertRaises(exception.DeviceMutationConflict, runner.run,
                ['/usr/bin/ceph-conf', '--show-config-value', 'fsid'], pass_fds=(writable.fileno(),))
        self.spawn.assert_not_called()

    def test_reader_cannot_combine_inherited_fd_with_secret_stdin(self):
        import os
        import tempfile
        runner = self.peer()
        with tempfile.NamedTemporaryFile() as config:
            fd = os.open(config.name, os.O_RDONLY)
            try:
                self.assertRaises(exception.DeviceMutationConflict, runner.run,
                    ['/usr/bin/ceph-conf'], value=b'CANARY', pass_fds=(fd,))
            finally:
                os.close(fd)
        self.spawn.assert_not_called()

    def test_config_reader_rejects_private_diagnostics_even_with_zero_exit(self):
        runner = self.peer(output=b'public-fsid', stderr=b'CANARY-CONFIG')
        error = self.assertRaises(exception.DeviceMutationConflict, runner.run,
            ['/usr/bin/ceph-conf', '--show-config-value', 'fsid'], reject_stderr=True)
        self.assertNotIn('CANARY-CONFIG', str(error))
        self.assertEqual(1, len(runner._PENDING))
        self.process.kill.assert_not_called()

    def test_status_mode_returns_only_settled_finite_exit_without_private_output(self):
        for code in (0, 1, 2, 3, 4, 5):
            runner = self.peer(output=b'PRIVATE-STDOUT', stderr=b'PRIVATE-STDERR')
            self.process.poll.return_value = code
            result = runner.run(['/usr/sbin/cryptsetup', 'status', 'mapping'],
                timeout=1, limit=100, status_codes=(0, 1, 2, 3, 4, 5))
            self.assertEqual(dict(version=1, exit_code=code), result)
            self.assertNotIn('PRIVATE', repr(result))
            self.assertEqual({}, runner._PENDING)
            self.assertEqual([], self.threads)

    def test_status_mode_timeout_never_becomes_negative_probe_result(self):
        runner = self.peer(blocked=True)
        error = self.assertRaises(exception.DeviceMutationConflict, runner.run,
            ['/usr/sbin/cryptsetup', 'open'], b'PRIVATE-KEY', timeout=1,
            status_codes=(0, 1))
        self.assertNotIn('PRIVATE', str(error))
        self.assertEqual(1, len(runner._PENDING))
        self.assertEqual(bytearray(), next(iter(runner._PENDING.values()))['input'])
        self.assertEqual(1, len(self.threads))
        self.process.kill.assert_not_called()

    def test_status_mode_rejects_nonfinite_codes_before_spawn(self):
        runner = self.peer()
        for codes in ((), [0, 1], (False,), (1, 0), (0, 0), (-1,), (6,), ('0',)):
            self.assertRaises(exception.DeviceMutationConflict, runner.run,
                ['/usr/sbin/cryptsetup', 'status', 'mapping'], status_codes=codes)
        self.spawn.assert_not_called()

    def test_status_mode_rejects_signal_malformed_and_unselected_exit(self):
        for code in (-9, False, '0', 2):
            runner = self.peer(output=b'PRIVATE', stderr=b'PRIVATE')
            self.process.poll.return_value = code
            error = self.assertRaises(exception.DeviceMutationConflict, runner.run,
                ['/usr/sbin/cryptsetup', 'status', 'mapping'],
                status_codes=(0, 1), limit=100)
            self.assertNotIn('PRIVATE', str(error))
            self.assertEqual(1, len(runner._PENDING))
            entry = next(iter(runner._PENDING.values()))
            self.assertEqual(bytearray(), entry['output'])
            runner._PENDING.clear()

    def test_connector_query_returns_private_output_and_settled_nonzero(self):
        runner = self.peer(output=b'A1B2-C3D4\n', stderr=b'PRIVATE-DIAGNOSTIC')
        self.process.poll.return_value = 2
        result = runner.run(['/usr/sbin/blkid', '/dev/mapper/root', '-s', 'UUID', '-o', 'value'],
            timeout=1, limit=4096, connector_query=True)
        self.assertEqual(dict(version=1, exit_code=2, stdout=b'A1B2-C3D4\n'), result)
        self.assertEqual({}, runner._PENDING)
        self.assertEqual([], self.threads)
        self.assertEqual(1, self.spawn.call_count)
        self.assertEqual(b'', self.written)

    def test_connector_query_timeout_cannot_be_settled_nonzero(self):
        runner = self.peer(output=b'PRIVATE', expired=True)
        error = self.assertRaises(exception.DeviceMutationConflict, runner.run,
            ['/usr/sbin/nvme', 'version'], timeout=1, limit=4096, connector_query=True)
        self.assertNotIn('PRIVATE', str(error))
        self.assertEqual(1, len(runner._PENDING))
        self.assertEqual(bytearray(), next(iter(runner._PENDING.values()))['output'])
        self.process.kill.assert_not_called()
        self.assertEqual(1, self.spawn.call_count)

    def test_connector_query_rejects_unfixed_argv_or_mixed_transport_modes(self):
        runner = self.peer()
        argv = ['/usr/bin/findmnt', '-C', '-v', '/', '-n', '-o', 'SOURCE']
        for kwargs in (dict(value=b'KEY'), dict(status_codes=(0, 1)),
                       dict(environment='kernel-module'), dict(connector_query=1)):
            options = dict(connector_query=True, limit=4096, timeout=1); options.update(kwargs)
            self.assertRaises(exception.DeviceMutationConflict, runner.run, argv, **options)
        for command in (['/usr/sbin/blkid', '--help', '-s', 'UUID', '-o', 'value'],
                        ['/usr/sbin/nvme', 'connect'], ['/tmp/findmnt'] + argv[1:],
                        ['/usr/bin/findmnt', '-C', '-v', '/tmp/foreign', '-n', '-o', 'SOURCE'],
                        ['/usr/bin/findmnt', '-v', '/', '-n', '-o', 'SOURCE']):
            self.assertRaises(exception.DeviceMutationConflict, runner.run, command, connector_query=True, limit=4096, timeout=1)
        self.spawn.assert_not_called()

    def test_each_fixed_connector_query_reaches_one_private_spawn(self):
        for command in (['/usr/bin/findmnt', '-C', '-v', '/', '-n', '-o', 'SOURCE'],
                        ['/usr/sbin/blkid', '/dev/mapper/root', '-s', 'UUID', '-o', 'value'],
                        ['/usr/sbin/dmidecode', '-ssystem-uuid'], ['/usr/sbin/nvme', 'version']):
            runner = self.peer(output=b'PRIVATE')
            result = runner.run(command, connector_query=True, limit=4096, timeout=1)
            self.assertEqual(dict(version=1, exit_code=0, stdout=b'PRIVATE'), result)
            self.spawn.assert_called_once()
            self.assertEqual(command, self.spawn.call_args.args[0])
            self.assertEqual({}, runner._PENDING)
