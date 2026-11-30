# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Actual temporary NFS file graph; no mounts, QEMU or native storage."""
import json
import os
import struct
import copy
import fixtures
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test
from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
from nova.privsep import ordinary_nfs_graph as graph_native

_KERNEL_TEXT = graph_native._kernel_text


class NfsPinnedABI(fixtures.Fixture):
    """Linux O_PATH/proc/mount ABI fake; actual regular-file reads remain real."""
    def _setUp(self):
        from nova.privsep import ordinary_nfs_graph as graph
        self.mounts, self.fds, self.mount_ids, self.opens = {}, {}, {}, []
        self.policies = {}
        opened, stated, closed = os.open, os.stat, os.close
        def open_path(path, flags, *args, **kwargs):
            self.opens.append((path, flags))
            if isinstance(path, str) and path.startswith('/proc/self/fd/'):
                source = int(path.rsplit('/', 1)[1])
                result = os.dup(source)
                self.fds[result] = self.fds[source]
                return result
            result = opened(path, flags & ~graph._PATH, *args, **kwargs)
            directory = kwargs.get('dir_fd')
            self.fds[result] = os.path.join(self.fds[directory], path) if directory is not None else path
            return result
        def stat_path(path, *args, **kwargs):
            if isinstance(path, str) and path.startswith('/proc/self/fd/'):
                return os.fstat(int(path.rsplit('/', 1)[1]))
            return stated(path, *args, **kwargs)
        def close_path(fd):
            self.fds.pop(fd, None)
            return closed(fd)
        def kernel(path):
            if path.startswith('/proc/self/fdinfo/'):
                name = self.fds[int(path.rsplit('/', 1)[1])]
                parents = [p for p in self.mounts if name == p or name.startswith(p + '/')]
                parent = max(parents, key=len) if parents else ''
                return 'mnt_id:\t%d\n' % self.mount_ids.get(name, self.mount_ids.get(parent, 77))
            if path != '/proc/self/mountinfo':
                raise AssertionError(path)
            rows = []
            for parent, mount in self.mounts.items():
                dev = stated(parent).st_dev
                policy = self.policies.get(parent, dict(mount_options='rw', optional=[], super_options='rw'))
                rows.append('%d 1 %d:%d / %s %s%s - %s %s %s' % (
                    self.mount_ids.get(parent, 77), os.major(dev), os.minor(dev),
                    parent, policy['mount_options'],
                    (' ' + ' '.join(policy['optional'])) if policy['optional'] else '',
                    mount['fstype'], mount['export'], policy['super_options']))
            return '\n'.join(rows)
        self.useFixture(fixtures.MockPatchObject(os, 'open', open_path))
        self.useFixture(fixtures.MockPatchObject(os, 'stat', stat_path))
        self.useFixture(fixtures.MockPatchObject(os, 'close', close_path))
        self.useFixture(fixtures.MockPatchObject(graph, '_kernel_text', kernel))

    def mount(self, path, export='192.0.2.55:/test-export'):
        value = dict(mountpoint=path, fstype='nfs', export=export)
        self.mounts[path] = value
        return value

    def negotiated_policy(self, path, minor='4.2'):
        """Kernel-shaped observation, never mount argv or default selection."""
        self.mounts[path]['fstype'] = 'nfs4'
        server = self.mounts[path]['export'].split(':', 1)[0]
        policy = dict(mount_options='rw,relatime', optional=[],
            super_options='rw,vers=%s,rsize=1048576,wsize=1048576,namlen=255,hard,proto=tcp,'
                          'timeo=600,retrans=2,sec=sys,clientaddr=192.0.2.60,local_lock=none,addr=%s' % (minor, server))
        self.policies[path] = policy
        return policy

    def local_mount(self, path, fstype='xfs'):
        from nova.virt.libvirt import firmware_runtime
        path = os.path.realpath(path)
        self.mounts[path] = dict(mountpoint=path, fstype=fstype, export='/dev/local-root')
        self.mount_ids[path] = 91
        magic = firmware_runtime._magic
        def filesystem(fd):
            name = self.fds[fd]
            if name == path or name.startswith(path + '/'):
                return {'xfs': 0x58465342, 'ext4': 0xef53, 'nfs': 0x6969}[fstype]
            return magic(fd)
        self.useFixture(fixtures.MockPatchObject(firmware_runtime, '_magic', filesystem))


class NfsGraphFiles:
    def __init__(self, directory, base='migrated-name-id'):
        self.directory, self.base = directory, base
        self.previous = base + '.' + uuids.snapshot_one
        self.active = base + '.' + uuids.snapshot_two

    def image(self, name, backing=None, encrypted=True, backing_format='qcow2'):
        header = OrdinaryLuksTest.qcow_header(self)
        if not encrypted:
            struct.pack_into('>I', header, 32, 0)
            header[104:136] = bytes(32)
        if backing:
            offset = 128 if encrypted else 104
            needed = offset + 24
            header.extend(bytes(max(0, needed - len(header))))
            fmt = backing_format.encode()
            struct.pack_into('>II', header, offset, 0xe2792aca, len(fmt))
            header[offset + 8:offset + 8 + len(fmt)] = fmt
            struct.pack_into('>QI', header, 8, 160, len(backing.encode()))
        with open(os.path.join(self.directory, name), 'wb') as stream:
            stream.write(header)
            if backing:
                stream.seek(160)
                stream.write(backing.encode())
            if encrypted:
                stream.seek(65536)
                stream.write(OrdinaryLuksTest.header(self))
            stream.truncate(35 * 65536)

    def chain(self, encrypted=True, include_base=True):
        if include_base:
            self.image(self.base, encrypted=encrypted)
        self.image(self.previous, self.base if include_base else None, encrypted)
        self.image(self.active, self.previous, encrypted)
        self.control = dict(active=self.active, **{uuids.snapshot_one: self.previous,
                                                   uuids.snapshot_two: self.active})
        self.write_control()
        return os.path.join(self.directory, self.active)

    def write_control(self):
        with open(os.path.join(self.directory, self.base + '.info'), 'w') as stream:
            json.dump(self.control, stream)


class OrdinaryNfsGraphTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.abi = self.useFixture(NfsPinnedABI())

    def observe(self, path, image_format, encrypted, encryption):
        from nova.privsep import ordinary_nfs_graph as graph
        # Each test reader is bound to one explicit synthetic mounted export.
        self.abi.mounts.clear()
        mounted = self.abi.mount(os.path.dirname(path))
        return graph._observe(path, image_format, encrypted, encryption, mounted)

    def test_exact_active_base_candidates_do_not_assume_public_volume_uuid(self):
        from nova.privsep import ordinary_nfs_graph
        active = 'custom.name-id.' + uuids.snapshot_one
        self.assertEqual([active, 'custom.name-id'], ordinary_nfs_graph.base_candidates(active))
        self.assertEqual(['custom.name-id'], ordinary_nfs_graph.base_candidates('custom.name-id'))

    def test_control_map_accepts_remapped_alias_but_rejects_foreign_names(self):
        from nova.privsep import ordinary_nfs_graph
        base, active = 'custom-name-id', 'custom-name-id.' + uuids.snapshot_one
        value = dict(active=active, **{uuids.snapshot_one: active, uuids.snapshot_two: active})
        self.assertEqual(value, ordinary_nfs_graph.control_map(json.dumps(value), base, active))
        value[uuids.snapshot_two] = 'foreign.' + uuids.snapshot_one
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_nfs_graph.control_map, json.dumps(value), base, active)
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_nfs_graph.control_map, '{"active":"x","active":"y"}', base, active)

    def test_plain_qcow_layout_has_no_synthetic_crypto_extent_or_private_reads(self):
        import fixtures
        from nova.privsep import ordinary_luks
        directory = self.useFixture(fixtures.TempDir()).path
        files = NfsGraphFiles(directory)
        path = files.chain(encrypted=False)
        reads = []
        with open(path, 'rb') as stream:
            def read(size, offset):
                reads.append((offset, size))
                stream.seek(offset)
                return stream.read(size)
            value = ordinary_luks.qcow_layout(read, os.path.getsize(path), encrypted=False)
        self.assertEqual('qcow2', value['backing_format'])
        self.assertIsNone(value['container']['crypto_offset'])
        self.assertIsNone(value['container']['crypto_length'])
        self.assertFalse(any(offset >= 65536 for offset, size in reads))

    def test_actual_sibling_fds_bind_encrypted_and_plain_chain(self):
        import fixtures
        for encrypted in (True, False):
            directory = self.useFixture(fixtures.TempDir()).path
            files = NfsGraphFiles(directory)
            path = files.chain(encrypted=encrypted)
            value = self.observe(path, 'qcow2', encrypted, {})
            self.assertEqual([files.active, files.previous, files.base],
                             [node['name'] for node in value['nodes']])
            self.assertEqual(files.base, value['control']['base'])
            self.assertIsNone(value['nodes'][-1]['backing'])
            self.assertEqual(encrypted, value['encrypted'])
            self.assertEqual(encrypted, value['nodes'][0]['header'] is not None)

    def test_unreached_canonical_base_need_not_exist(self):
        import fixtures
        directory = self.useFixture(fixtures.TempDir()).path
        files = NfsGraphFiles(directory)
        path = files.chain(include_base=False)
        value = self.observe(path, 'qcow2', True, {})
        self.assertEqual([files.active, files.previous], [node['name'] for node in value['nodes']])
        self.assertFalse(os.path.exists(os.path.join(directory, files.base)))

    def test_public_graph_validator_rejects_unbound_edges_and_crypto(self):
        import fixtures
        from nova.privsep import ordinary_nfs_graph as graph
        path = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path).chain()
        proof = self.observe(path, 'qcow2', True, {})
        graph.validate(proof, path, 'qcow2', True, {})
        for mutate in (lambda p: p['nodes'][1].update(name='foreign'),
                       lambda p: p['nodes'][1].update(file=p['nodes'][0]['file']),
                       lambda p: p['nodes'][-1].update(backing=dict(name=p['nodes'][0]['name'], format='qcow2')),
                       lambda p: p['nodes'][1]['header'].update(version=2),
                       lambda p: p['directory'].update(path='/foreign')):
            changed = copy.deepcopy(proof)
            mutate(changed)
            self.assertRaises(exception.DeviceMutationConflict, graph.validate,
                              changed, path, 'qcow2', True, {})

    def test_protocol_basename_is_not_a_relative_file_witness(self):
        from nova.privsep import ordinary_nfs_graph as graph
        for name in ('json:volume', 'file:volume', 'http:volume'):
            self.assertRaises(exception.DeviceMutationConflict, graph.filename, name)

    def test_actual_reader_refuses_unowned_links_cycles_and_control_ambiguity(self):
        import fixtures
        for change in ('symlink', 'hardlink', 'cycle', 'foreign', 'partial', 'ambiguous'):
            directory = self.useFixture(fixtures.TempDir()).path
            files = NfsGraphFiles(directory)
            path = files.chain()
            if change in ('symlink', 'hardlink'):
                os.unlink(os.path.join(directory, files.previous))
                function = os.symlink if change == 'symlink' else os.link
                function(os.path.join(directory, files.active), os.path.join(directory, files.previous))
            elif change == 'cycle':
                files.image(files.previous, files.active)
            elif change == 'foreign':
                files.image(files.active, 'unrelated-file')
            elif change == 'partial':
                with open(os.path.join(directory, files.base + '.info'), 'w') as stream:
                    stream.write('{"active":')
            else:
                with open(path + '.info', 'w') as stream:
                    json.dump(dict(active=files.active), stream)
            self.assertRaises(exception.DeviceMutationConflict, self.observe,
                              path, 'qcow2', True, {})

    def test_info_change_between_reads_refuses_instead_of_no_chain(self):
        import fixtures
        from unittest import mock
        from nova.privsep import ordinary_nfs_graph as graph
        files = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path)
        path = files.chain()
        member = graph._member
        def changed(*args):
            value = member(*args)
            if value['name'] == files.base:
                files.control['active'] = files.previous
                files.write_control()
            return value
        with mock.patch.object(graph, '_member', side_effect=changed):
            self.assertRaises(exception.DeviceMutationConflict, self.observe,
                              path, 'qcow2', True, {})

    def test_regular_fd_checks_opath_type_before_data_open(self):
        import stat
        from unittest import mock
        from nova.privsep import ordinary_nfs_graph as graph
        with mock.patch.object(graph.os, 'open', return_value=91) as opened, mock.patch.object(
                graph.os, 'fstat', return_value=mock.Mock(st_mode=stat.S_IFIFO)), mock.patch.object(graph.os, 'close') as close:
            def read():
                with graph._regular_fd(80, 'allowed-file'):
                    self.fail('special file yielded')
            self.assertRaises(exception.DeviceMutationConflict, read)
        self.assertEqual(1, opened.call_count)
        self.assertTrue(opened.call_args.args[1] & 0x200000)
        close.assert_called_once_with(91)

    def test_public_graph_rejects_cross_filesystem_member_or_control(self):
        import fixtures
        from nova.privsep import ordinary_nfs_graph as graph
        path = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path).chain()
        proof = self.observe(path, 'qcow2', True, {})
        for field in ('member', 'control'):
            value = copy.deepcopy(proof)
            identity = value['nodes'][1]['file'] if field == 'member' else value['control']['file']
            identity['dev'] += 1
            self.assertRaises(exception.DeviceMutationConflict, graph.validate,
                              value, path, 'qcow2', True, {})

    def test_same_device_different_mount_refuses_before_member_read_open(self):
        from nova.privsep import ordinary_nfs_graph as graph
        files = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path)
        path = files.chain()
        self.abi.mount_ids[os.path.realpath(os.path.join(files.directory, files.previous))] = 78
        self.assertRaises(exception.DeviceMutationConflict, self.observe, path, 'qcow2', True, {})
        self.assertTrue(any(name == files.previous and flags & graph._PATH for name, flags in self.abi.opens))

    def test_missing_fdinfo_is_not_absent_control_file(self):
        from nova.privsep import ordinary_nfs_graph as graph
        files = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path)
        files.image(files.base)
        files.control = dict(active=files.base)
        files.write_control()
        mounted = graph._mount_id
        def missing(fd):
            if self.abi.fds[fd].endswith('.info'):
                raise FileNotFoundError('synthetic missing kernel evidence')
            return mounted(fd)
        with mock.patch.object(graph, '_mount_id', side_effect=missing):
            self.assertRaises(exception.DeviceMutationConflict, self.observe,
                os.path.join(files.directory, files.base), 'qcow2', True, {})

    def test_kernel_reader_checks_proc_type_identity_and_bound(self):
        import stat
        from types import SimpleNamespace
        from nova.virt.libvirt import firmware_runtime
        identity = SimpleNamespace(st_mode=stat.S_IFREG | 0o444, st_dev=2, st_ino=3)
        for failure in (None, 'type', 'magic', 'inode', 'overflow'):
            def fstat(fd):
                return SimpleNamespace(st_mode=stat.S_IFIFO if failure == 'type' else identity.st_mode,
                    st_dev=2, st_ino=4 if failure == 'inode' and fd == 92 else 3)
            with mock.patch.object(os, 'open', side_effect=[91, 92]) as opened, mock.patch.object(
                    os, 'fstat', side_effect=fstat), mock.patch.object(os, 'close'), mock.patch.object(
                    os, 'read', side_effect=[b'12345' if failure == 'overflow' else b'1234', b'']) as read, mock.patch.object(
                    firmware_runtime, '_magic', return_value=0 if failure == 'magic' else 0x9fa0), mock.patch.object(
                    graph_native, '_KERNEL_LIMIT', 4):
                if failure is None:
                    self.assertEqual('1234', _KERNEL_TEXT('/proc/self/fdinfo/10'))
                else:
                    self.assertRaises(exception.DeviceMutationConflict, _KERNEL_TEXT, '/proc/self/fdinfo/10')
                if failure in ('type', 'magic'):
                    self.assertEqual(1, opened.call_count)
                if failure in ('type', 'magic', 'inode'):
                    read.assert_not_called()

    def test_fdinfo_and_current_mount_ambiguity_refuse(self):
        graph = graph_native
        files = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path)
        path = files.chain()
        kernel = graph._kernel_text
        for failure in ('fdinfo', 'duplicate', 'export'):
            def current(name):
                text = kernel(name)
                if failure == 'fdinfo' and name.startswith('/proc/self/fdinfo/'):
                    return text + text
                if name == '/proc/self/mountinfo':
                    return text + '\n' + text if failure == 'duplicate' else text.replace('/test-export', '/foreign')
                return text
            with mock.patch.object(graph, '_kernel_text', side_effect=current):
                self.assertRaises(exception.DeviceMutationConflict, self.observe, path, 'qcow2', True, {})

    def test_native_depth_200_can_roundtrip_explicit_source_and_201_refuses(self):
        import uuid
        from lxml import etree
        from nova.compute import ordinary_nfs_graph as contract
        files = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path)
        names = [files.base + '.' + str(uuid.uuid5(uuid.NAMESPACE_OID, str(i))) for i in range(200)]
        files.active = names[0]
        files.control = dict(active=names[0], **{name.rsplit('.', 1)[1]: name for name in names})
        files.write_control()
        for index, name in enumerate(names):
            files.image(name, names[index + 1] if index + 1 < len(names) else None, encrypted=False)
        path = os.path.join(files.directory, names[0])
        proof = self.observe(path, 'qcow2', False, {})
        self.assertEqual(200, len(proof['nodes']))
        volume = dict(crypto=None, connection_info=dict(data=dict(device_path=path, format='qcow2')),
                      xml='<disk><target dev="vdb"/></disk>')
        domain = etree.fromstring('<domain><devices><disk><target dev="vdb"/></disk></devices></domain>')
        domain.find('./devices/disk').append(contract.backing(volume, proof))
        xml = etree.tostring(domain, encoding='unicode')
        contract.source(volume, proof, dict(config_xml=xml, live_xml=xml))
        # One extra reached base is not covered by the 200-image bound.
        files.image(files.base, encrypted=False)
        files.image(names[-1], files.base, encrypted=False)
        self.assertRaises(exception.DeviceMutationConflict, self.observe, path, 'qcow2', False, {})

    def _swap_graph(self):
        from lxml import etree
        from nova.compute import ordinary_nfs_graph
        files = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path)
        path = files.chain(encrypted=False)
        graph = self.observe(path, 'qcow2', False, {})
        disk = ('<disk type="file" device="disk"><driver name="qemu" type="qcow2"/>'
                '<source file="' + path + '"/><target dev="vdb" bus="virtio"/></disk>')
        full = etree.fromstring(disk.encode())
        volume = dict(crypto=None, connection_info=dict(data=dict(device_path=path, format='qcow2')))
        full.append(ordinary_nfs_graph.backing(volume, graph))
        def domain(value):
            return '<domain><uuid>' + uuids.instance + '</uuid><devices>' + value + '</devices></domain>'
        return graph, disk, etree.tostring(full, encoding='unicode'), domain

    def test_swap_private_policy_preserves_quoted_values_and_rejects_drift(self):
        from nova.privsep import ordinary_nfs_graph as native
        graph, disk, full, domain = self._swap_graph()
        expected = {k: graph['mount'][k] for k in ('mountpoint', 'fstype', 'export')}
        kernel = native._kernel_text
        options = 'rw,vers=4.2,context="a,b",addr=192.0.2.55'
        def text(path):
            raw = kernel(path)
            return raw[:-2] + options if path == '/proc/self/mountinfo' else raw
        with mock.patch.object(native, '_kernel_text', side_effect=text):
            observed = native._observe_swap(graph['source'], 'qcow2', expected)
        self.assertEqual(graph, observed['graph'])
        self.assertEqual(options, observed['policy']['super_options'])
        self.assertEqual('rw', observed['policy']['mount_options'])
        self.assertEqual([], observed['policy']['optional'])
        self.assertEqual(graph['mount'], observed['policy']['mount'])
        count = [0]
        def changing(path):
            raw = text(path)
            if path == '/proc/self/mountinfo':
                count[0] += 1
                if count[0] > 3:
                    raw = raw.replace('vers=4.2', 'vers=4.1')
            return raw
        with mock.patch.object(native, '_kernel_text', side_effect=changing):
            self.assertRaises(exception.DeviceMutationConflict, native._observe_swap,
                              graph['source'], 'qcow2', expected)

    def test_swap_private_policy_validator_rejects_malformed_or_unbound_fields(self):
        from nova.privsep import ordinary_nfs_graph as native
        graph, disk, full, domain = self._swap_graph()
        expected = {k: graph['mount'][k] for k in ('mountpoint', 'fstype', 'export')}
        value = native._observe_swap(graph['source'], 'qcow2', expected)
        native.validate_swap(value, graph['source'], 'qcow2', expected)
        for change in ('foreign_mount', 'extra', 'whitespace', 'escape', 'empty', 'unknown_field', 'oversized'):
            bad = copy.deepcopy(value)
            if change == 'foreign_mount': bad['policy']['mount']['id'] += 1
            elif change == 'extra': bad['policy']['private'] = 'must-not-pass'
            elif change == 'whitespace': bad['policy']['super_options'] = 'rw,foo=bar baz'
            elif change == 'escape': bad['policy']['super_options'] = r'rw,foo=bar\x00'
            elif change == 'empty': bad['policy']['optional'] = ['']
            elif change == 'oversized': bad['policy']['super_options'] = 'rw,' + 'a' * 65536
            else: bad['extra'] = True
            self.assertRaises(exception.DeviceMutationConflict, native.validate_swap,
                              bad, graph['source'], 'qcow2', expected)

    def test_swap_reference_restore_binds_fresh_graph_and_original_guest_serial(self):
        from types import SimpleNamespace
        from nova.virt.libvirt.volume import mount
        from nova.tests.unit.virt.libvirt.test_ordinary_nvme_swap import SwapContractTest
        from nova.privsep import ordinary_nfs_graph as native
        graph, disk, full, domain = self._swap_graph()
        unused, output = SwapContractTest().nfs_output()
        slot = output['nfs']['new']
        ref = slot['reference']
        ref.update(source=graph['source'], export=graph['mount']['export'], format='qcow2')
        slot['resource'] = dict(mount=copy.deepcopy(graph['mount']), file=copy.deepcopy(graph['nodes'][0]['file']))
        slot['resource']['mount']['id'] = slot['resource']['file']['mount_id'] = 900
        xml = dict(config=domain(disk.replace('</disk>', '<serial>' + ref['serial'] + '</serial></disk>')),
                   live=domain(full.replace('</disk>', '<serial>' + ref['serial'] + '</serial></disk>')))
        guest = SimpleNamespace(uuid=uuids.instance,
            get_xml_desc=lambda dump_inactive=False: xml['config' if dump_inactive else 'live'])
        host = SimpleNamespace(list_guests=lambda only_running: [guest])
        singleton = mount._HostMountStateManager()
        with mock.patch.object(native, 'observe_swap', side_effect=native._observe_swap):
            singleton.restore_nfs_swaps([slot], 'compute1', host)
            point = singleton.owned_mounts[graph['directory']['path']]
            value = next(iter(point.references.values()))
            self.assertEqual('ordinary_nfs_swap', value['kind'])
            self.assertEqual(ref['serial'], value['binding']['serial'])
            self.assertNotEqual(ref['serial'], ref['volume_id'])
            self.assertEqual(77, next(iter(point.nfs_swaps.values()))['graph']['mount']['id'])
            observed = SimpleNamespace(source_path=ref['source'], target_dev='vdb', serial=ref['serial'],
                target_bus='virtio', source_device='disk', driver_format='qcow2')
            point.observe_disk(uuids.instance, observed)
            self.assertFalse(point.other_users(ref))
            observed.serial = ref['volume_id']
            point.observe_disk(uuids.instance, observed)
            self.assertTrue(point.other_users(ref))
            xml['live'] = xml['live'].replace(ref['serial'], ref['volume_id'])
            bad = mount._HostMountStateManager()
            self.assertRaises(exception.DeviceMutationConflict,
                              bad.restore_nfs_swaps, [slot], 'compute1', host)
            self.assertEqual({}, bad.owned_mounts)

    def _swap_detach_value(self):
        from nova.compute import storage_contract
        from nova.tests.unit.virt.libvirt.test_ordinary_nvme_swap import SwapContractTest
        graph, unused, full, domain = self._swap_graph()
        unused, output = SwapContractTest().nfs_output()
        selected = output['nfs']['new']['reference']
        selected.update(source=graph['source'], export=graph['mount']['export'], format='qcow2')
        binding = dict.fromkeys(storage_contract.BDM_FIELDS)
        binding.update(uuid=selected['bdm_uuid'], instance_uuid=selected['instance_uuid'],
            volume_id=selected['volume_id'], attachment_id=selected['attachment_id'],
            device_name=selected['target'], disk_bus='virtio', device_type='disk',
            source_type='volume', destination_type='volume', delete_on_termination=False,
            connection_info=dict(driver_volume_type='nfs', data=dict(name=os.path.basename(selected['source']),
                export=selected['export'], device_path=selected['source'], format='qcow2')))
        record = dict(id=uuids.detach, kind='volume_detach', admitted_host='compute1',
            instance_uuid=uuids.instance, request=dict(binding=binding))
        reference = dict(version=1, resource_kind='ordinary_nfs_bdm', action='umount',
            host='compute1', instance_uuid=uuids.instance, operation_id=uuids.detach,
            binding=binding, connection_info=copy.deepcopy(binding['connection_info']),
            mountpoint=graph['mount']['mountpoint'], options=[])
        value = dict(version=2, reference=reference, selected_swap=selected,
            mount_before={k: graph['mount'][k] for k in ('mountpoint', 'fstype', 'export')},
            graph_before=graph)
        return record, value

    def test_swap_detach_v2_preserves_original_reference_and_exact_current_graph(self):
        from nova.compute import ordinary_power_contract as contract
        record, value = self._swap_detach_value()
        contract.nfs_removal(record, value)
        self.assertEqual(1, value['reference']['version'])
        self.assertNotEqual(value['selected_swap']['serial'], value['reference']['binding']['volume_id'])
        for field in ('volume_id', 'attachment_id', 'target', 'source', 'export'):
            bad = copy.deepcopy(value)
            bad['selected_swap'][field] = (uuids.foreign if field.endswith('_id') else '/foreign')
            self.assertRaises(exception.DeviceMutationConflict, contract.nfs_removal, record, bad)
        bad = copy.deepcopy(value); bad['graph_before']['nodes'][0]['file']['mount_id'] += 1
        self.assertRaises(exception.DeviceMutationConflict, contract.nfs_removal, record, bad)

    def test_swap_detach_pending_restores_exact_selected_reference_without_bdm(self):
        from nova.virt.libvirt.volume import mount
        record, value = self._swap_detach_value()
        grant = dict(id=uuids.grant, token_id=record['id'], phase='compute_volume_detach',
            seal_hash='a' * 64, revision=1, owner_generation=1)
        pending = dict(version=2, reference=value['reference'], selected_swap=value['selected_swap'], grant=grant)
        mount.validate_pending(pending)
        manager = mount._HostMountStateManager()
        manager.restore_pending([pending], 'compute1')
        point = manager.owned_mounts[value['reference']['mountpoint']]
        self.assertEqual({('ordinary_nfs_swap', uuids.bdm, uuids.instance)}, set(point.references))
        self.assertEqual(value['selected_swap'], next(iter(point.references.values()))['binding'])
        self.assertEqual([pending], manager.pending_mounts[value['reference']['mountpoint']])

    def test_released_old_source_on_foreign_target_never_reopens_old_file(self):
        from types import SimpleNamespace
        from nova.virt.libvirt import ordinary_nfs_swap
        graph, disk, full, domain = self._swap_graph()
        xml = domain(full).replace(uuids.instance, uuids.foreign_instance).replace('dev="vdb"', 'dev="vdc"')
        guest = SimpleNamespace(uuid=uuids.foreign_instance, get_xml_desc=lambda **kw: xml)
        host = SimpleNamespace(list_guests=lambda **kw: [guest])
        slot = dict(path=graph['source'], mounted={k: graph['mount'][k] for k in ('mountpoint', 'fstype', 'export')},
            observed=dict(graph=graph, policy={}))
        with mock.patch.object(graph_native, 'observe_swap', side_effect=AssertionError('historical source reopened')) as observe:
            self.assertRaises(exception.DeviceMutationConflict, ordinary_nfs_swap.current_users,
                host, uuids.instance, '/dev/vdb', slot, True)
            observe.assert_not_called()

    def test_partial_swap_detach_ack_restores_only_logical_quarantine(self):
        from nova.virt.libvirt.volume import mount
        record, value = self._swap_detach_value()
        grant = dict(id=uuids.grant, token_id=record['id'], phase='compute_volume_detach',
            seal_hash='a' * 64, revision=1, owner_generation=1)
        pending = dict(version=2, reference=value['reference'], selected_swap=value['selected_swap'], grant=grant)
        manager = mount._HostMountStateManager()
        manager.restore_pending([pending], 'compute1')
        path = value['reference']['mountpoint']
        previous = manager.owned_mounts[path]
        peer = copy.deepcopy(value['selected_swap'])
        peer.update(instance_uuid=uuids.peer_instance, bdm_uuid=uuids.peer_bdm,
            volume_id=uuids.peer_volume, target='/dev/vdc')
        previous.add_reference(peer)
        previous.identity = copy.deepcopy(value['mount_before'])
        previous.remove_reference(value['selected_swap'])
        manager.restore_lifecycle([], [], 'compute1')
        current = manager.owned_mounts[path]
        current.require_reference(value['selected_swap'])
        current.require_reference(peer)
        self.assertIsNone(current.identity)
        self.assertFalse(current.nfs_swaps)
        self.assertEqual([pending], manager.pending_mounts[path])

    def test_partial_swap_detach_ack_cannot_replace_conflicting_local_reference(self):
        from nova.virt.libvirt.volume import mount
        record, value = self._swap_detach_value()
        grant = dict(id=uuids.grant, token_id=record['id'], phase='compute_volume_detach',
            seal_hash='a' * 64, revision=1, owner_generation=1)
        pending = dict(version=2, reference=value['reference'], selected_swap=value['selected_swap'], grant=grant)
        manager = mount._HostMountStateManager()
        manager.restore_pending([pending], 'compute1')
        path = value['reference']['mountpoint']
        previous = manager.owned_mounts[path]
        previous.remove_reference(value['selected_swap'])
        foreign = copy.deepcopy(value['selected_swap']); foreign['serial'] = uuids.foreign_volume
        previous.add_reference(foreign)
        self.assertRaises(exception.DeviceMutationConflict, manager.restore_lifecycle, [], [], 'compute1')
        previous.require_reference(foreign)
        self.assertEqual([pending], manager.pending_mounts[path])

    def test_swap_old_file_graph_fills_only_omitted_private_backing(self):
        from types import SimpleNamespace
        from nova.virt.libvirt import ordinary_swap_xml as swap
        graph, old, full, domain = self._swap_graph()
        observations = dict(live=domain(full), config=domain(old))
        before = copy.deepcopy(observations)
        new = ('<disk type="block" device="disk"><driver name="qemu" type="raw"/>'
               '<source dev="/dev/new"/><target dev="vdb" bus="virtio"/></disk>')
        proof = swap.Proof(uuids.instance, 'vdb', observations, old, new, old_nfs=graph)
        mirror = ('<mirror type="block" job="copy" ready="yes"><format type="raw"/>'
                  '<source dev="/dev/new" index="7"/></mirror>')
        self.assertTrue(proof.ready(domain(full.replace('</disk>', mirror + '</disk>')),
                                   SimpleNamespace(job=2, cur=4096, end=4096)))
        self.assertTrue(proof.verify(dict(live=domain(new.replace('dev="/dev/new"',
            'dev="/dev/new" index="7"')), config=domain(new))))
        self.assertEqual(before, observations)
        self.assertEqual(before, proof.raw_before)

    def test_swap_file_graph_refuses_explicit_terminal_or_foreign_prefix(self):
        from nova.virt.libvirt import ordinary_swap_xml as swap
        graph, old, full, domain = self._swap_graph()
        new = ('<disk type="block" device="disk"><driver name="qemu" type="raw"/>'
               '<source dev="/dev/new"/><target dev="vdb" bus="virtio"/></disk>')
        for changed in (old.replace('</disk>', '<backingStore/></disk>'),
                        full.replace(graph['nodes'][1]['name'], 'foreign'),
                        full.replace('type="qcow2"', 'type="raw"', 1)):
            self.assertRaises(exception.DeviceMutationConflict, swap.Proof,
                uuids.instance, 'vdb', dict(live=domain(changed), config=domain(old)),
                old, new, old_nfs=graph)

    def test_swap_full_copy_destination_rejects_nonempty_observed_backing(self):
        from nova.virt.libvirt import ordinary_swap_xml as swap
        graph, destination, unused, domain = self._swap_graph()
        old = ('<disk type="block" device="disk"><driver name="qemu" type="raw"/>'
               '<source dev="/dev/old"/><target dev="vdb" bus="virtio"/></disk>')
        self.assertRaises(exception.DeviceMutationUnsupported, swap.Proof,
            uuids.instance, 'vdb', dict(live=domain(old), config=domain(old)),
            old, destination, new_nfs=graph)

    def test_swap_file_graph_partial_prefix_preserves_observed_runtime_index(self):
        from lxml import etree
        from types import SimpleNamespace
        from nova.virt.libvirt import ordinary_swap_xml as swap
        graph, old, full, domain = self._swap_graph()
        partial = etree.fromstring(full.encode())
        partial.find('source').set('index', '2')
        first = partial.find('backingStore')
        first.set('index', '3')
        first.remove(first.find('backingStore'))
        partial = etree.tostring(partial, encoding='unicode')
        new = ('<disk type="block" device="disk"><driver name="qemu" type="raw"/>'
               '<source dev="/dev/new"/><target dev="vdb" bus="virtio"/></disk>')
        proof = swap.Proof(uuids.instance, 'vdb',
            dict(live=domain(partial), config=domain(old)), old, new, old_nfs=graph)
        mirror = ('<mirror type="block" job="copy" ready="yes"><format type="raw"/>'
                  '<source dev="/dev/new" index="7"/></mirror>')
        copying = domain(partial.replace('</disk>', mirror + '</disk>'))
        self.assertTrue(proof.ready(copying, SimpleNamespace(job=2, cur=4096, end=4096)))
        self.assertRaises(exception.DeviceMutationConflict, proof.ready,
            copying.replace('index="3"', 'index="4"'), SimpleNamespace(job=2, cur=4096, end=4096))
        for changed in (copying.replace('index="2"', 'index="5"'),
                        copying.replace('index="7"', 'index="3"')):
            self.assertRaises(exception.DeviceMutationConflict, proof.ready, changed,
                              SimpleNamespace(job=2, cur=4096, end=4096))
        # The same graph supports an unbacked destination only when its fixed
        # reader actually selected that single file, not by dropping nodes.
        files = NfsGraphFiles(self.useFixture(fixtures.TempDir()).path)
        files.image(files.base, encrypted=False)
        path = os.path.join(files.directory, files.base)
        destination_graph = self.observe(path, 'qcow2', False, {})
        destination = old.replace(graph['source'], path)
        swap.Proof(uuids.instance, 'vdb', dict(live=domain(new), config=domain(new)),
                   new, destination, new_nfs=destination_graph)
