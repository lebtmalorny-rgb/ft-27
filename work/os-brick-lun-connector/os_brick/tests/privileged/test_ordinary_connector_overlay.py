# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
import copy
import errno
import unittest
from unittest import mock

from os_brick import privileged
from os_brick.privileged import ordinary_connector as origin
from os_brick.tests.privileged import test_ordinary_connector as peer


class OverlayTest(unittest.TestCase):
    def fixture(self):
        nodes, fds, calls = peer.OriginFDTest.peer(self)
        from os_brick.privileged import ordinary_connector_files as files
        from os_brick.privileged import ordinary_connector_search as paths
        private = origin.os
        opened, fstat = private.open, private.fstat
        def opening(path, flags, *, dir_fd=None):
            if dir_fd is not None:
                path = fds[dir_fd][0].rstrip('/') + '/' + path
            if path not in nodes and not path.startswith('/proc/thread-self/fd'):
                calls.append(('absent', path)); raise FileNotFoundError()
            return opened(path, flags)
        def stated(fd):
            result = fstat(fd)
            result.st_mtime_ns = result.st_ctime_ns = 1
            result.st_rdev = 0
            return result
        private.open, private.fstat = opening, stated
        private.readlink = lambda path, dir_fd: self.fail('unexpected link')
        self.enterContext(mock.patch.object(files, 'os', private))
        self.enterContext(mock.patch.object(paths, 'os', private))
        text = ('77 20 0:11 / / rw,relatime - overlay overlay rw,lowerdir=/lower\n'
                '78 77 0:12 / /proc rw,nosuid,nodev - proc proc rw\n')
        nodes['/proc/thread-self/mountinfo'] = dict(dev=5, ino=80, mode=0o100444,
                                                 magic=0x9fa0, data=text.encode())
        nodes['/proc/thread-self/status']['data'] = peer.STATUS.replace('1001', '0').encode()
        expected = origin._observe('osbrick')
        return nodes, fds, calls, expected

    def test_actual_worker_origin_overlay_without_any_executable(self):
        nodes, fds, calls, expected = self.fixture()
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual(dict(version=1, kind='overlay', origin=expected), result)
        self.assertEqual({}, fds)
        self.assertIn(('open', '/proc/thread-self/mountinfo'), calls)
        self.assertFalse(any('findmnt' in str(item) or 'blkid' in str(item) for item in calls))
        self.assertNotIn(expected['path'], repr(result))

    def test_wrong_origin_unsupported_table_or_wrong_root_never_optional_none(self):
        nodes, fds, calls, expected = self.fixture()
        bad = copy.deepcopy(expected); bad['origin'] = 'compute'
        with mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, bad)
            original = nodes['/proc/thread-self/mountinfo']['data']
            for text in (b'', original[:-1], original.replace(b'proc proc rw', b'ext4 /dev/sda1 rw'),
                         original.replace(b'0:11', b'0:12'), original.replace(b'77 20', b'79 20'),
                         original.replace(b'proc proc rw', b'proc / rw')):
                nodes['/proc/thread-self/mountinfo']['data'] = text
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
                self.assertEqual({}, fds)

    def test_table_or_context_change_after_first_complete_read_refuses(self):
        nodes, fds, calls, expected = self.fixture()
        original = nodes['/proc/thread-self/mountinfo']['data']
        read = origin.os.read
        changed = []
        def drift(fd, size):
            result = read(fd, size)
            if fds[fd][1] is nodes['/proc/thread-self/mountinfo'] and not result and not changed:
                changed.append(True)
                nodes['/proc/thread-self/mountinfo']['data'] = original.replace(b'nosuid,nodev', b'nodev,nosuid')
            return result
        with mock.patch.object(origin.os, 'read', drift), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)

    def test_worker_incarnation_or_actual_thread_namespace_drift_refuses(self):
        nodes, fds, calls, expected = self.fixture()
        read = origin.os.read
        changed = []
        def drift(fd, size):
            result = read(fd, size)
            if fds[fd][1] is nodes['/proc/thread-self/mountinfo'] and not result and not changed:
                changed.append(True)
                nodes['/proc/thread-self/ns/mnt'] = dict(nodes['/proc/thread-self/ns/mnt'], ino=999)
            return result
        with mock.patch.object(origin.os, 'read', drift), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertEqual([True], changed)
        self.assertEqual({}, fds)
        nodes['/proc/thread-self/ns/mnt']['ino'] = 51
        with mock.patch.object(origin, '_INCARNATION', (4242, peer.BOOT)), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertEqual({}, fds)

    def test_mountinfo_overflow_wrong_magic_private_read_and_close_errors(self):
        nodes, fds, calls, expected = self.fixture()
        node = nodes['/proc/thread-self/mountinfo']
        original = dict(node)
        with mock.patch.object(privileged.default, 'client_mode', False):
            for changes in (dict(data=b'x' * (8 * 1024 * 1024 + 1)), dict(data=b'\xff\n'),
                            dict(magic=1), dict(denied=True)):
                node.clear(); node.update(original, **changes)
                with self.assertRaises(origin.ObservationIncomplete) as caught:
                    origin.root_overlay(expected)
                self.assertEqual('Connector origin observation incomplete', str(caught.exception))
                self.assertEqual({}, fds)
            node.clear(); node.update(original)
            close = origin.os.close
            closed = []
            def lost(fd):
                selected = fds[fd][1] is node
                close(fd)
                if selected and not closed:
                    closed.append(True)
                    raise OSError('private table close sentinel')
            with mock.patch.object(origin.os, 'close', lost):
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertEqual([True], closed)
        self.assertEqual({}, fds)

    def test_input_is_frozen_before_origin_validation_and_wire_preserves_snapshot(self):
        from concurrent import futures
        from types import SimpleNamespace
        from oslo_privsep import comm
        from oslo_privsep import daemon
        nodes, fds, calls, expected = self.fixture()
        frozen = copy.deepcopy(expected)
        validate = origin.validate_origin
        changed = []
        def mutate(value):
            if not changed:
                changed.append(True)
                expected['path'] = '/private/changed-input'
                expected['origin'] = 'compute'
            return validate(value)
        with mock.patch.object(origin, 'validate_origin', mutate), mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual(frozen, result['origin'])
        self.assertEqual({}, fds)
        data, logs = bytearray(), []
        class Socket:
            def sendall(self, chunk):
                data.extend(chunk)
            def recv(self, size):
                chunk = bytes(data[:size]); del data[:size]
                return chunk
        socket = Socket()
        server = daemon.Daemon.__new__(daemon.Daemon)
        server.channel = SimpleNamespace(send=comm.Serializer(socket).send)
        future = futures.Future(); future.set_result((comm.Message.RET.value, result))
        with mock.patch.object(daemon.LOG, 'debug', side_effect=lambda fmt, args, **kw: logs.append(fmt % args)):
            server._create_done_callback(11)(future)
        msgid, (kind, received) = next(comm.Deserializer(socket))
        self.assertEqual((11, comm.Message.RET.value), (msgid, kind))
        self.assertEqual(dict(version=1, kind='overlay', origin=frozen), received)
        self.assertIs(type(received), dict)
        origin.require_origin(frozen, received['origin'])
        self.assertTrue(logs)
        self.assertTrue(all(frozen['path'] not in line for line in logs))

    def test_original_access_profile_requires_zero_real_effective_saved_fs_uids(self):
        import re
        nodes, fds, calls, expected = self.fixture()
        for uids in ('1001\t0\t0\t0', '0\t1001\t0\t0', '0\t0\t1001\t0', '0\t0\t0\t1001',
                     '1001\t1001\t1001\t1001'):
            status = re.sub(r'Uid:[^\n]*', 'Uid:\t' + uids, peer.STATUS)
            nodes['/proc/thread-self/status']['data'] = status.encode()
            current = origin._observe('osbrick')
            calls.clear()
            with mock.patch.object(privileged.default, 'client_mode', False):
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, current)
            self.assertNotIn(('open', '/proc/thread-self/mountinfo'), calls)
            self.assertEqual({}, fds)


class BlockOverlayTest(unittest.TestCase):
    def fixture(self, source='/dev/dm-0', fstype='xfs'):
        from os_brick.privileged import ordinary_connector_files as files
        from os_brick.tests.privileged import test_ordinary_connector_search as search_tests
        nodes, fds, calls, unused = search_tests.SearchTest.fixture(self)
        nodes['/proc/thread-self/status']['data'] = peer.STATUS.replace('1001', '0').encode()
        text = ('77 20 0:11 / / rw,relatime - overlay overlay rw,lowerdir=/lower\n'
                '78 77 0:12 / /proc rw,nosuid,nodev - proc proc rw\n'
                '79 77 8:17 /container/hosts /etc/hosts rw - ' + fstype + ' ' + source + ' rw\n')
        nodes['/proc/thread-self/mountinfo'] = dict(dev=5, ino=80, mode=0o100444,
                                                 magic=0x9fa0, data=text.encode())
        nodes['/dev'] = dict(dev=12, ino=81, mode=0o40755, magic=0x1021994)
        nodes['/dev/mapper'] = dict(dev=12, ino=82, mode=0o40755, magic=0x1021994)
        nodes['/dev/dm-0'] = dict(dev=12, ino=83, mode=0o060660, magic=0x1021994, rdev=253)
        nodes['/dev/mapper/volume'] = dict(dev=12, ino=84, mode=0o120777,
                                         magic=0x1021994, target='../dm-0')
        stat = origin.os.fstat
        def stated(fd):
            value = stat(fd); value.st_rdev = fds[fd][1].get('rdev', 0)
            return value
        origin.os.fstat = stated
        opening = origin.os.open
        def opened(path, flags, **kwargs):
            try:
                return opening(path, flags, **kwargs)
            except FileNotFoundError:
                raise FileNotFoundError(errno.ENOENT, 'fake missing component') from None
        origin.os.open = opened
        self.enterContext(mock.patch.object(files, 'os', origin.os))
        expected = origin._observe('osbrick')
        return nodes, fds, calls, expected

    def test_overlay_with_current_block_bind_source_is_not_a_root_source_alias(self):
        nodes, fds, calls, expected = self.fixture()
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual(dict(version=1, kind='overlay', origin=expected), result)
        self.assertEqual({}, fds)
        self.assertIn(('open', '/dev/dm-0'), calls)

    def test_overlay_with_exact_mapper_alias_and_distinct_mount_device(self):
        nodes, fds, calls, expected = self.fixture('/dev/mapper/volume', 'btrfs')
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual('overlay', result['kind'])
        self.assertEqual({}, fds)
        self.assertIn(('open', '/dev/mapper/volume'), calls)
        self.assertIn(('open', '/dev/dm-0'), calls)

    def test_pure_parser_never_admits_block_source_without_held_observer(self):
        from os_brick.privileged import ordinary_connector_overlay as overlay
        nodes, fds, calls, expected = self.fixture()
        text = nodes['/proc/thread-self/mountinfo']['data'].decode()
        self.assertRaises(origin.ObservationIncomplete, overlay.overlay_table, text)
        self.assertEqual({}, fds)
        self.assertNotIn(('open', '/dev/dm-0'), calls)

    def test_block_sources_never_data_open_and_modes_missing_aliases_refuse(self):
        nodes, fds, calls, expected = self.fixture('/dev/mapper/volume')
        link, block = nodes['/dev/mapper/volume'], nodes['/dev/dm-0']
        opening = origin.os.open
        data_open = []
        def opened(path, flags, **kwargs):
            fd = opening(path, flags, **kwargs)
            if fds[fd][1] in (link, block) and not flags & 0x200000:
                data_open.append(path)
                raise AssertionError('device data opened')
            return fd
        with mock.patch.object(origin.os, 'open', opened), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertEqual('overlay', origin.root_overlay(expected)['kind'])
            for target in ('/', '../../', '../..', '../dm-0/..', '../dm-00', '/dev/dm-0', '../missing'):
                link['target'] = target
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
                self.assertEqual({}, fds)
            link['target'] = '../dm-0'
            for mode in (0o40755, 0o100644, 0o020660, 0o010600, 0o120777):
                block['mode'] = mode
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
                self.assertEqual({}, fds)
            del nodes['/dev/dm-0']
            self.assertEqual('overlay', origin.root_overlay(expected)['kind'])
        self.assertEqual([], data_open)
        self.assertIn(('absent', '/dev/dm-0'), calls)
        self.assertEqual({}, fds)

    def test_each_parent_autofs_is_rejected_before_next_child_lookup(self):
        nodes, fds, calls, expected = self.fixture('/dev/mapper/volume')
        with mock.patch.object(privileged.default, 'client_mode', False):
            for parent, child in (('/', '/dev'), ('/dev', '/dev/mapper'), ('/dev/mapper', '/dev/mapper/volume')):
                before = nodes[parent]['magic']; nodes[parent]['magic'] = 0x187
                calls.clear()
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
                self.assertNotIn(('open', child), calls)
                self.assertEqual({}, fds)
                nodes[parent]['magic'] = before

    def test_source_link_parent_table_or_origin_drift_after_resolution_refuses(self):
        from os_brick.privileged import ordinary_connector_overlay as overlay
        nodes, fds, calls, expected = self.fixture('/dev/mapper/volume')
        original = copy.deepcopy(nodes)
        check = overlay._BlockSources.check
        for kind in ('block', 'rdev', 'link', 'parent', 'table', 'origin'):
            nodes.clear(); nodes.update(copy.deepcopy(original))
            reached = []
            def checked(held):
                result = check(held)
                if held.blocks and not reached:
                    reached.append(kind)
                    if kind == 'block': nodes['/dev/dm-0'] = dict(nodes['/dev/dm-0'], ino=999)
                    if kind == 'rdev': nodes['/dev/dm-0']['rdev'] = 999
                    if kind == 'link': nodes['/dev/mapper/volume']['target'] = '../dm-1'
                    if kind == 'parent': nodes['/dev/mapper'] = dict(nodes['/dev/mapper'], ino=999)
                    if kind == 'table': nodes['/proc/thread-self/mountinfo']['data'] += b'80 77 0:9 / /extra rw - tmpfs tmpfs rw\n'
                    if kind == 'origin': nodes['/proc/thread-self/ns/mnt'] = dict(nodes['/proc/thread-self/ns/mnt'], ino=999)
                return result
            with mock.patch.object(overlay._BlockSources, 'check', checked), mock.patch.object(privileged.default, 'client_mode', False):
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
            self.assertEqual([kind], reached)
            self.assertEqual({}, fds)

    def test_close_loss_after_completed_observation_is_not_success(self):
        from os_brick.privileged import ordinary_connector_overlay as overlay
        nodes, fds, calls, expected = self.fixture()
        close = origin.os.close
        check = overlay._BlockSources.check
        original_fd, checks = [], []
        def checked(held):
            result = check(held)
            if held.blocks:
                original_fd[:] = [held.blocks[0][0]]
                checks.append(True)
            return result
        closed = []
        def lost(fd):
            selected = original_fd == [fd]
            close(fd)
            if selected and not closed:
                closed.append(True)
                raise OSError('private close sentinel')
        with mock.patch.object(origin.os, 'close', lost), mock.patch.object(overlay._BlockSources, 'check', checked), mock.patch.object(privileged.default, 'client_mode', False):
            with self.assertRaises(origin.ObservationIncomplete) as caught:
                origin.root_overlay(expected)
        self.assertGreaterEqual(len(checks), 2)
        self.assertEqual([True], closed)
        self.assertEqual('Connector origin observation incomplete', str(caught.exception))
        self.assertEqual({}, fds)

    def test_sources_remain_current_through_outer_namespace_exit(self):
        import contextlib
        nodes, fds, calls, expected = self.fixture('/dev/mapper/volume')
        namespaces = origin._namespaces
        reached, held_at_exit, entered = [], [], []
        @contextlib.contextmanager
        def late_exit():
            entered.append(True)
            outer = len(entered) == 2  # First is preflight _observe; second is the retained outer scope.
            with namespaces() as value:
                yield value
                if outer:
                    reached.append(True)
                    held_at_exit.extend(fd for fd, row in fds.items() if row[1] is nodes['/dev/dm-0'])
                    nodes['/dev/dm-0'] = dict(nodes['/dev/dm-0'], ino=999)
        failure = None
        with mock.patch.object(origin, '_namespaces', late_exit), mock.patch.object(privileged.default, 'client_mode', False):
            try:
                origin.root_overlay(expected)
            except origin.ObservationIncomplete as exc:
                failure = exc
        self.assertEqual([True], reached)
        self.assertIsInstance(failure, origin.ObservationIncomplete)
        self.assertTrue(held_at_exit)
        self.assertEqual({}, fds)

    def test_framed_source_and_component_bounds_refuse_before_path_lookup(self):
        nodes, fds, calls, expected = self.fixture()
        original = nodes['/proc/thread-self/mountinfo']['data']
        for source in ('/', 'UUID=private', 'dev/dm-0', '/dev//dm-0', '/dev/../dm-0', '/' + '/'.join(['x'] * 65)):
            nodes['/proc/thread-self/mountinfo']['data'] = original.replace(b'/dev/dm-0', source.encode())
            calls.clear()
            with mock.patch.object(privileged.default, 'client_mode', False):
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
            self.assertNotIn(('open', '/dev'), calls)
            self.assertEqual({}, fds)
        rows = original.decode().splitlines()[0] + '\n'
        rows += ''.join(f'{80+i} 77 8:17 / /bind{i} rw - ext4 /dev/block{i} rw\n' for i in range(129))
        nodes['/proc/thread-self/mountinfo']['data'] = rows.encode()
        calls.clear()
        with mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertNotIn(('open', '/dev'), calls)
        self.assertEqual({}, fds)

    def descriptor_bounds(self, missing=False):
        from os_brick.privileged import ordinary_connector_overlay as overlay
        nodes, fds, calls, expected = self.fixture()
        rows = nodes['/proc/thread-self/mountinfo']['data'].decode().splitlines()[0] + '\n'
        for index in range(9):
            parts = ['dev', 'branch' + str(index)] + ['level' + str(n) for n in range(59)]
            for length in range(2, len(parts) + 1):
                path = '/' + '/'.join(parts[:length])
                nodes[path] = dict(dev=12, ino=1000+len(nodes), mode=0o40755, magic=0x1021994)
            source = '/' + '/'.join(parts) + '/block'
            if not missing:
                nodes[source] = dict(dev=12, ino=2000+index, mode=0o060660, magic=0x1021994, rdev=253)
            rows += f'{80+index} 77 8:17 / /bind{index} rw - ext4 {source} rw\n'
        nodes['/proc/thread-self/mountinfo']['data'] = rows.encode()
        opening = overlay._BlockSources.open
        bounded, peaks = [], []
        def opened(held, path, flags, **kwargs):
            peaks.append(len(fds))
            if len(held.held) + len(held.missing) >= 512:
                bounded.append(True)
            return opening(held, path, flags, **kwargs)
        with mock.patch.object(overlay._BlockSources, 'open', opened), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertEqual([True], bounded)
        self.assertLess(max(peaks), 530)
        self.assertEqual({}, fds)

    def test_repeated_sources_use_one_held_proof_without_changing_complete_table(self):
        nodes, fds, calls, expected = self.fixture()
        nodes['/proc/thread-self/mountinfo']['data'] += b'80 77 8:17 /other /etc/hostname rw - xfs /dev/dm-0 rw\n'
        from os_brick.privileged import ordinary_connector_overlay as overlay
        block = overlay._BlockSources.block
        reached = []
        def selected(held, source):
            reached.append(source)
            return block(held, source)
        with mock.patch.object(overlay._BlockSources, 'block', selected), mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual('overlay', result['kind'])
        self.assertEqual(['/dev/dm-0'], reached)
        self.assertEqual({}, fds)

    def test_missing_block_leaf_retains_literal_nonroot_source_projection(self):
        nodes, fds, calls, expected = self.fixture()
        del nodes['/dev/dm-0']
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual(dict(version=1, kind='overlay', origin=expected), result)
        self.assertGreaterEqual(calls.count(('absent', '/dev/dm-0')), 3)
        self.assertEqual({}, fds)

    def test_missing_intermediate_source_never_descends_nonexistent_remainder(self):
        nodes, fds, calls, expected = self.fixture('/dev/unexposed/dm-0')
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual('overlay', result['kind'])
        self.assertGreaterEqual(calls.count(('absent', '/dev/unexposed')), 3)
        self.assertFalse(any('/unexposed/' in item[1] for item in calls if item[0] in ('open', 'absent')))
        self.assertEqual({}, fds)

    def test_exact_mapper_link_with_missing_canonical_target_is_nonroot(self):
        nodes, fds, calls, expected = self.fixture('/dev/mapper/volume')
        del nodes['/dev/dm-0']
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual('overlay', result['kind'])
        self.assertIn(('open', '/dev/mapper/volume'), calls)
        self.assertGreaterEqual(calls.count(('absent', '/dev/dm-0')), 3)
        self.assertEqual({}, fds)

    def test_complete_table_cannot_exhaust_unbounded_held_component_descriptors(self):
        self.descriptor_bounds()

    def test_absent_components_count_towards_same_retained_bound(self):
        self.descriptor_bounds(missing=True)

    def test_initial_or_recheck_errors_are_never_qualified_absence(self):
        nodes, fds, calls, expected = self.fixture()
        del nodes['/dev/dm-0']
        opening = origin.os.open
        for at in (1, 2):
            for error in (FileNotFoundError(), NotADirectoryError(errno.ENOTDIR, 'private'),
                          PermissionError(errno.EACCES, 'private'), OSError(errno.EIO, 'private')):
                seen = []
                def opened(path, flags, **kwargs):
                    if path == 'dm-0':
                        seen.append(True)
                        if len(seen) == at:
                            raise error
                    return opening(path, flags, **kwargs)
                with mock.patch.object(origin.os, 'open', opened), mock.patch.object(privileged.default, 'client_mode', False):
                    with self.assertRaises(origin.ObservationIncomplete) as caught:
                        origin.root_overlay(expected)
                self.assertEqual(at, len(seen))
                self.assertEqual('Connector origin observation incomplete', str(caught.exception))
                self.assertEqual({}, fds)

    def test_appearing_child_or_parent_drift_after_absence_refuses(self):
        from os_brick.privileged import ordinary_connector_overlay as overlay
        nodes, fds, calls, expected = self.fixture()
        block = nodes.pop('/dev/dm-0')
        parent = nodes['/dev']
        check = overlay._BlockSources.check
        for kind in ('block', 'directory', 'link', 'parent'):
            nodes.pop('/dev/dm-0', None); nodes['/dev'] = parent
            reached = []
            def checked(held):
                result = check(held)
                if held.missing and not reached:
                    reached.append(kind)
                    if kind == 'parent':
                        nodes['/dev'] = dict(parent, ino=999)
                    else:
                        nodes['/dev/dm-0'] = dict(block, mode=dict(block=0o060660, directory=0o40755, link=0o120777)[kind], target='/')
                return result
            with mock.patch.object(overlay._BlockSources, 'check', checked), mock.patch.object(privileged.default, 'client_mode', False):
                self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
            self.assertEqual([kind], reached)
            self.assertEqual({}, fds)

    def test_missing_child_is_rechecked_after_outer_namespace_exit(self):
        import contextlib
        nodes, fds, calls, expected = self.fixture('/dev/mapper/volume')
        block = nodes.pop('/dev/dm-0')
        namespaces = origin._namespaces
        entered, reached, held = [], [], []
        @contextlib.contextmanager
        def late():
            entered.append(True)
            outer = len(entered) == 2
            with namespaces() as value:
                yield value
                if outer:
                    reached.append(True)
                    held.extend(fd for fd, row in fds.items() if row[1] is nodes['/dev'])
                    nodes['/dev/dm-0'] = block
        with mock.patch.object(origin, '_namespaces', late), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertEqual([True], reached)
        self.assertTrue(held)
        self.assertEqual({}, fds)

    def test_missing_source_parent_close_loss_does_not_return_success(self):
        from os_brick.privileged import ordinary_connector_overlay as overlay
        nodes, fds, calls, expected = self.fixture()
        del nodes['/dev/dm-0']
        check, close = overlay._BlockSources.check, origin.os.close
        parent, reached, closed = [], [], []
        def checked(held):
            result = check(held)
            if held.missing:
                parent[:] = [held.missing[0][0]]
                reached.append(True)
            return result
        def lost(fd):
            chosen = parent == [fd]
            close(fd)
            if chosen:
                closed.append(True)
                raise OSError('private close')
        with mock.patch.object(origin.os, 'close', lost), mock.patch.object(overlay._BlockSources, 'check', checked), mock.patch.object(privileged.default, 'client_mode', False):
            self.assertRaises(origin.ObservationIncomplete, origin.root_overlay, expected)
        self.assertGreaterEqual(len(reached), 2)
        self.assertEqual([True], closed)
        self.assertEqual({}, fds)

    def test_mixed_present_and_absent_sources_preserve_full_table(self):
        nodes, fds, calls, expected = self.fixture()
        nodes['/proc/thread-self/mountinfo']['data'] += b'80 77 8:17 /other /etc/hostname rw - ext4 /dev/unexposed rw\n'
        with mock.patch.object(privileged.default, 'client_mode', False):
            result = origin.root_overlay(expected)
        self.assertEqual('overlay', result['kind'])
        self.assertIn(('open', '/dev/dm-0'), calls)
        self.assertGreaterEqual(calls.count(('absent', '/dev/unexposed')), 3)
        self.assertEqual({}, fds)
