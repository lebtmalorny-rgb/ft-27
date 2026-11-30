# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private mount-table profile; fake/regular-file tests, no host table I/O."""
import importlib
import copy
import os
import stat
from types import SimpleNamespace
from unittest import mock

from testtools import ExpectedException

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception, test


class NfsTablesTest(test.NoDBTestCase):
    def parser(self):
        module = importlib.import_module('nova.privsep.ordinary_nfs_tables')
        return module._utab_clear

    def test_empty_and_other_target_writer_records_are_clear(self):
        parse = self.parser()
        self.assertTrue(parse(b'', '/mnt/selected'))
        self.assertTrue(parse(
            b'ID=123 SRC=server:/export TARGET=/mnt/other\\040name ROOT=/ '
            b'BINDSRC=/original ATTRS=private\\011attribute OPTS=rw,private\\134value\n'
            b'SRC=server:/other TARGET=/mnt/third ROOT=/ ATTRS=escaped\\012value \n',
            '/mnt/selected'))

    def test_exact_decoded_target_is_not_clear(self):
        parse = self.parser()
        for raw in (b'TARGET=/mnt/selected\n',
                    b'SRC=server:/x TARGET=/mnt/selected\\040name OPTS=rw\n'):
            self.assertRaises(exception.DeviceMutationConflict, parse, raw,
                '/mnt/selected name' if b'\\040' in raw else '/mnt/selected')

    def test_malformed_private_rows_never_prove_absence(self):
        parse = self.parser()
        canary = b'private-option-canary'
        invalid = (b'TARGET=/other', b'TARGET=/other\n\n',
            b'TARGET=/other TARGET=/mnt/selected\n', b'OPTS=rw\n',
            b'TARGET=relative\n', b'TARGET=/other/../selected\n',
            b'TARGET=/other UNKNOWN=value\n', b'TARGET=/other ID=0\n',
            b'TARGET=/other ID=2147483648\n', b'TARGET=/other OPTS=bad\\057escape\n',
            b'TARGET=/other OPTS=bad\\00\n', b'TARGET=/other OPTS=bad\tvalue\n',
            b'TARGET=/other OPTS=bad\0value\n', b'TARGET=/other OPTS=\xff\n',
            b'TARGET=/other OPTS=' + b'x' * 1048576 + b'\n',
            b'TARGET=/other\n' * 4097)
        for raw in invalid:
            with self.subTest(length=len(raw), prefix=raw[:12]):
                error = self.assertRaises(exception.DeviceMutationConflict,
                    parse, raw.replace(b'OPTS=', b'OPTS=' + canary), '/mnt/selected')
                self.assertNotIn(canary.decode(), str(error))

    def peer(self):
        tables = importlib.import_module('nova.privsep.ordinary_nfs_tables')
        from nova.privsep import ceph_mount_observation as observed
        from nova.virt.libvirt import firmware_runtime
        nodes, fds, offsets, calls = {}, {}, {}, []
        counter = [300]
        epoch = dict(boot_id=uuids.boot, namespace=dict(dev=4, ino=33))
        def add(path, mode, data=b'', link=None):
            nodes[path] = dict(identity=dict(mode=mode, uid=0, gid=0,
                device=[0, 3], ino=100 + len(nodes), mount_unique_id=2**32 + 3),
                data=data, link=link, proc=path.startswith('/proc'))
        for path in ('/', '/etc', '/run', '/run/mount', '/proc'):
            add(path, stat.S_IFDIR | 0o755)
        add('/etc/mtab', stat.S_IFLNK | 0o777, link='/proc/mounts')
        add('/proc/mounts', stat.S_IFLNK | 0o777, link='self/mounts')
        add('/proc/self/mounts', stat.S_IFREG | 0o444)
        add('/run/mount/utab', stat.S_IFREG | 0o600,
            data=b'TARGET=/other\\040target OPTS=private-canary\n')
        def opened(path, flags, dir_fd=None):
            calls.append((path, flags, dir_fd))
            if path.startswith('/proc/self/fd/'):
                node, actual = fds[int(path.rsplit('/', 1)[1])]
            else:
                actual = os.path.join(fds[dir_fd][1], path) if dir_fd is not None else path
                node = nodes[actual] if actual in nodes else None
                if node is None:
                    raise FileNotFoundError()
                if not flags & os.O_NOFOLLOW and node['link'] is not None:
                    actual = node['link'] if node['link'].startswith('/') else os.path.join(os.path.dirname(actual), node['link'])
                    node = nodes[actual]
                    if node['link'] is not None:
                        actual = os.path.join(os.path.dirname(actual), node['link'])
                        node = nodes[actual]
            counter[0] += 1
            fd = counter[0]
            fds[fd], offsets[fd] = (node, actual), 0
            return fd
        def read(fd, size):
            node = fds[fd][0]
            if node.get('read_error'):
                raise PermissionError('private-canary')
            offset = offsets[fd]; offsets[fd] += size
            return node['data'][offset:offset + size]
        def fstat(fd):
            value = fds[fd][0]['identity']
            return SimpleNamespace(st_mode=value['mode'], st_ino=value['ino'],
                st_dev=os.makedev(*value['device']), st_uid=0, st_gid=0,
                st_size=len(fds[fd][0]['data']))
        self.stub_out('nova.privsep.ceph_mount_observation.epoch', lambda: copy.deepcopy(epoch))
        self.stub_out('nova.privsep.ceph_mount_observation._statx', lambda fd: copy.deepcopy(fds[fd][0]['identity']))
        self.stub_out('nova.virt.libvirt.firmware_runtime._magic', lambda fd: 0x9fa0 if fds[fd][0]['proc'] else 0x1021994)
        self.stub_out('nova.virt.libvirt.firmware_runtime._object_path', lambda fd: '/proc/self/fd/' + str(fd))
        self.stub_out('os.open', opened)
        self.stub_out('os.close', lambda fd: fds.pop(fd))
        self.stub_out('os.read', read)
        self.stub_out('os.fstat', fstat)
        self.stub_out('os.readlink', lambda path, dir_fd: fds[dir_fd][0]['link'] if path == '' else self.fail('unbound readlink'))
        return tables, nodes, fds, epoch, calls

    def test_fixed_pinned_tables_preserve_other_targets_and_absent_parent(self):
        tables, nodes, fds, epoch, calls = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            with tables.checks('/mnt/selected', 2**32 + 77) as current:
                current.check()
                self.assertTrue(fds)
            self.assertFalse(fds)
            del nodes['/run/mount/utab'], nodes['/run/mount']
            with tables.checks('/mnt/selected', 2**32 + 77) as current:
                current.check()
            self.assertFalse(fds)
        self.assertTrue(calls)

    def test_table_identity_content_namespace_and_absence_drift_refuse(self):
        tables, nodes, fds, epoch, calls = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            original = copy.deepcopy(nodes)
            for drift in ('replacement', 'contents', 'mtab', 'namespace'):
                with self.subTest(drift=drift):
                    nodes.clear(); nodes.update(copy.deepcopy(original))
                    epoch['namespace']['ino'] = 33
                    with ExpectedException(exception.DeviceMutationConflict):
                        with tables.checks('/mnt/selected', 2**32 + 77) as current:
                            if drift == 'replacement':
                                nodes['/run/mount/utab'] = copy.deepcopy(nodes['/run/mount/utab'])
                                nodes['/run/mount/utab']['identity']['ino'] += 1
                            elif drift == 'contents':
                                nodes['/run/mount/utab']['data'] = b'TARGET=/another\n'
                            elif drift == 'mtab':
                                nodes['/etc/mtab']['link'] = '/foreign'
                            else:
                                epoch['namespace']['ino'] += 1
                            current.check()
                    self.assertFalse(fds)

    def test_unqualified_tables_refuse_before_yield_without_private_errors(self):
        tables, nodes, fds, epoch, calls = self.peer()
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            original = copy.deepcopy(nodes)
            for bad in ('target', 'symlink', 'readerror', 'regular-mtab', 'same-mount', 'environment'):
                with self.subTest(bad=bad):
                    nodes.clear(); nodes.update(copy.deepcopy(original))
                    os.environ.pop('LIBMOUNT_UTAB', None)
                    if bad == 'target': nodes['/run/mount/utab']['data'] = b'TARGET=/mnt/selected\n'
                    if bad == 'symlink': nodes['/run/mount/utab']['identity']['mode'] = stat.S_IFLNK | 0o777
                    if bad == 'readerror': nodes['/run/mount/utab']['read_error'] = True
                    if bad == 'regular-mtab': nodes['/etc/mtab']['identity']['mode'] = stat.S_IFREG | 0o600
                    if bad == 'environment': os.environ['LIBMOUNT_UTAB'] = 'private-canary'
                    def attempt():
                        with tables.checks('/mnt/selected', 2**32 + (3 if bad == 'same-mount' else 77)):
                            self.fail('unqualified table reached effect boundary')
                    error = self.assertRaises(exception.DeviceMutationConflict, attempt)
                    self.assertNotIn('private-canary', str(error))
                    self.assertFalse(fds)

    def test_absent_parent_or_table_cannot_be_adopted_after_appearance(self):
        tables, nodes, fds, epoch, calls = self.peer()
        original = copy.deepcopy(nodes)
        with mock.patch.object(os, 'O_PATH', 0x200000, create=True), mock.patch.dict(os.environ, {}, clear=True):
            for missing in ('/run/mount', '/run/mount/utab'):
                nodes.clear(); nodes.update(copy.deepcopy(original))
                del nodes[missing]
                if missing == '/run/mount':
                    del nodes['/run/mount/utab']
                with ExpectedException(exception.DeviceMutationConflict):
                    with tables.checks('/mnt/selected', 2**32 + 77) as current:
                        nodes[missing] = copy.deepcopy(original[missing])
                        current.check()
                self.assertFalse(fds)
