# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import contextlib
import importlib
import importlib.util
import unittest
from unittest import mock

from nova.virt.libvirt import firmware_protocol as wire


class HostTest(unittest.TestCase):
    def module(self):
        name = 'nova.virt.libvirt.firmware_host'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'qualified host producer missing')
        return importlib.import_module(name)

    def test_config_and_nss_actual_parsers_refuse_unknown_or_dynamic_inputs(
        self):
        p = self.module()
        data = (b'user="nova"\ngroup="nova"\nsecurity_driver="none"\n'
                b'remember_owner=1\nnamespaces=["mount"]\n')
        parsed = p.parse_qemu(data)
        self.assertEqual('nova', parsed['user'])
        self.assertEqual(['mount'], parsed['namespaces'])
        self.assertEqual(1, parsed['dynamic_ownership'])
        for extra in (b'user="other"\n', b'namespaces=[]\n',
                      b'security_require_confined=1\n', b'unknown="x"\n'):
            with self.subTest(extra=extra), self.assertRaises(wire.Refused):
                p.parse_qemu(data + extra)
        p.local_nss(b'passwd: files\ngroup: files\nhosts: files dns\n')
        for data in (b'passwd: files sss\ngroup: files\n',
                     b'passwd: files\ngroup: compat\n', b''):
            with self.subTest(data=data), self.assertRaises(wire.Refused):
                p.local_nss(data)

    def test_exact_libvirt_group_algorithm_adds_configured_gid(self):
        p = self.module()
        user = mock.Mock(pw_name='nova', pw_uid=1001, pw_gid=1002)
        group = mock.Mock(gr_gid=1004)
        with mock.patch.object(p.pwd, 'getpwnam', return_value=user), \
                mock.patch.object(p.pwd, 'getpwuid', return_value=user), \
                mock.patch.object(p.grp, 'getgrnam', return_value=group), \
                mock.patch.object(p.os, 'getgrouplist',
                    return_value=[1002, 1003]) as groups:
            actual = p.principal(dict(user='nova', group='qemu'))
        self.assertEqual(dict(uid=1001, gid=1004,
                              groups=[1002, 1003, 1004]), actual)
        groups.assert_called_once_with('nova', 1002)

    def test_stateless_descriptor_does_not_require_template(self):
        p = self.module()
        descriptor = dict(**{'interface-types': ['uefi'],
            'mapping': dict(device='flash', executable=dict(
                filename='/usr/share/CODE.fd', format='raw')),
            'targets': [dict(architecture='x86_64', machines=['pc-q35-*'])],
            'features': ['requires-smm']})
        boot = dict(loader=dict(path='/usr/share/CODE.fd', attributes=dict(
            stateless='yes', readonly='yes', type='pflash')), nvram=None,
            features=[])
        self.assertTrue(p.descriptor_matches(descriptor, boot,
            dict(arch='x86_64', type='pc-q35-8.2')))
        self.assertFalse(p.descriptor_matches(descriptor, dict(boot,
            loader=dict(path='/other', attributes=boot['loader'][
                'attributes'])),
            dict(arch='x86_64', type='pc-q35-8.2')))

    def test_mutable_nvram_identity_excludes_content_and_normal_timestamps(
        self):
        p = self.module()
        before = dict(role='nvram', ino=1, size=2, mtime_ns=3, ctime_ns=4,
                      mode=33152, uid=1001, gid=1002, acl_sha256='a' * 64)
        after = dict(before, size=4, mtime_ns=99, ctime_ns=100)
        self.assertEqual(p.resource_projection(before),
                         p.resource_projection(after))
        self.assertNotEqual(p.resource_projection(before),
                           p.resource_projection(dict(after, ino=2)))

    def test_runtime_security_checks_actual_lsm_seccomp_namespace_identity(
        self):
        name = 'nova.virt.libvirt.firmware_runtime'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'pre-start runtime producer missing')
        p = importlib.import_module(name)
        observed = dict(uid=[0, 0, 0, 0], gid=[0, 0, 0, 0], seccomp=0,
            uid_map=[[0, 0, 4294967295]], gid_map=[[0, 0, 4294967295]],
            namespaces=dict(mnt=[1, 2], user=[1, 3]), root=[8, 1],
            boot_id='boot', starttime=123, exe='/usr/sbin/virtqemud',
            exe_identity=[8, 7], maps=['/lib/libvirt.so'])
        own = dict(observed, starttime=122, exe='/usr/bin/python3')
        p.security(observed, own, 'capability,yama\n')
        for lsm in ('', 'capability,apparmor', 'capability,landlock',
                    'capability,bpf', 'capability,selinux', 'capability,ima'):
            with self.subTest(lsm=lsm), self.assertRaises(wire.Refused):
                p.security(observed, own, lsm)
        for change in ({'seccomp': 2}, {'uid': [0, 1, 0, 0]},
                       {'root': [8, 2]}, {'namespaces': {'mnt': [1, 4]}},
                       {'uid_map': [[0, 100000, 65536]]},
                       {'gid_map': [[0, 100000, 65536]]}):
            with self.subTest(change=change), self.assertRaises(wire.Refused):
                p.security(dict(observed, **change), own, 'capability,yama')

    @contextlib.contextmanager
    def runtime_peer(self, node='node1',
            cell_uuid='33333333-3333-4333-8333-333333333333',
            machine_pattern='pc-q35-*', load_library=False, observed_node=None,
            faults=None, profile_changes=None, map_ino_delta=0,
            map_dev="00:08",
            omit_provider=False):
        name = 'nova.virt.libvirt.firmware_runtime'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'pre-start runtime producer missing')
        p = importlib.import_module(name)
        self.assertTrue(hasattr(p, 'Runtime'), 'pre-start runtime missing')
        # Raw filesystem/process/libvirt peers only. No ready result injected.
        import json
        files = {
            '/etc/libvirt/qemu.conf': b'user="nova"\ngroup="nova"\n'
                b'security_driver="none"\nremember_owner=1\n'
                b'namespaces=["mount"]\n',
            '/etc/libvirt/virtqemud.conf': b'# pinned defaults\n',
            '/etc/passwd': b'nova:x:1001:1002:nova:/:/bin/false\n',
            '/etc/group': b'nova:x:1002:\n',
            '/etc/nsswitch.conf': b'passwd: files\ngroup: files\n',
            p.DAEMON: b'qualified daemon binary', p.QEMU: b'qualified qemu',
            p.HELPER: b'qualified helper binary',
            '/usr/bin/python3': b'qualified interpreter',
            '/lib/libvirt.so': b'qualified library',
            '/boot/config-test': b'CONFIG_SECURITY=y\n'}
        descriptor_path = '/usr/share/qemu/firmware/10-test.json'
        descriptor = {'interface-types': ['uefi'], 'mapping': {
            'device': 'flash', 'executable': {'filename':
                '/usr/share/OVMF/CODE.fd', 'format': 'raw'},
            'nvram-template': {'filename': '/usr/share/OVMF/VARS.fd',
                               'format': 'raw'}},
            'targets': [{'architecture': 'x86_64', 'machines': [
                machine_pattern]}],
            'features': ['requires-smm']}
        files.update({descriptor_path: json.dumps(descriptor).encode(),
            '/usr/share/OVMF/CODE.fd': b'qualified loader',
            '/usr/share/OVMF/VARS.fd': b'qualified template'})
        from nova.tests.unit.virt.libvirt.test_lun_firmware_code import (
            source_peer)
        with contextlib.ExitStack() as code_stack:
            code_files, code_main, code_process = code_stack.enter_context(
                source_peer())
            # Keep process/module association peers active through observation.
            yield from HostTest._runtime_with_code(
                self, p, files, descriptor_path, node, cell_uuid,
                profile_changes,
                faults, load_library, observed_node, map_dev, map_ino_delta,
                omit_provider, code_files)

    def _runtime_with_code(self, p, files, descriptor_path, node, cell_uuid,
            profile_changes, faults, load_library, observed_node, map_dev,
            map_ino_delta, omit_provider, code_files):
        import hashlib
        import json
        from nova.virt.libvirt import firmware_code
        files[firmware_code.INTERPRETER] = b'qualified interpreter'
        files.update(code_files)
        if omit_provider:
            name = 'nova.virt.libvirt.' + omit_provider
            del files[importlib.import_module(name).__file__]
        profile = dict(version=1, profile='local_file_dac_v1', host='compute1',
            node=node, cell_uuid=cell_uuid,
            client_uid=1001, client_gid=1002, kernel_release='test',
            kernel_config='/boot/config-test', descriptors=[descriptor_path],
            sources=dict(libvirt='v10.0.0', qemu='v8.2.0', linux='v6.8'),
            artifacts={path: hashlib.sha256(data).hexdigest()
                       for path, data in files.items()})
        profile.update(profile_changes or {})
        files[p.PROFILE] = json.dumps(profile).encode()
        files['/var/lib/libvirt/nvram/guest.fd'] = (b'\x00' * 32 +
            (64).to_bytes(8, 'little') + b'_FVH' + b'\x00' * 20)

        def file_peer(path, **kwargs):
            if path not in files:
                raise FileNotFoundError(path)
            data = files[path]
            mutable = path == '/var/lib/libvirt/nvram/guest.fd'
            meta = dict(dev=8, ino=abs(hash(path)), uid=1001 if mutable else 0,
                gid=1002 if mutable else 0, mode=33188, size=len(data),
                readonly=not mutable, file_caps=None, ancestors=[],
                acl_sha256='a' * 64, mtime_ns=1, ctime_ns=1, mount_id=1)
            if not mutable:
                meta['sha256'] = hashlib.sha256(data).hexdigest()
            meta.update((faults or {}).get(path, {}))
            return data, meta
        process_reads = []

        def process_peer(pid):
            process_reads.append(pid)
            return dict(uid=[0] * 4, gid=[0] * 4, seccomp=0,
            uid_map=[[0, 0, 4294967295]], gid_map=[[0, 0, 4294967295]],
                namespaces=dict(mnt=[1, 2], user=[1, 3]), root=[8, 1],
                boot_id='boot', starttime=pid, exe=p.DAEMON if pid == 77 else
                firmware_code.INTERPRETER, exe_identity=[8, abs(hash(
                    p.DAEMON if pid == 77 else
                    firmware_code.INTERPRETER))],
                maps=[] if load_library and len(process_reads) == 1 else
                    p.mapped_files('1000-2000 r-xp 0 %s %s /lib/libvirt.so' %
                        (map_dev, abs(hash('/lib/libvirt.so')) +
                         map_ino_delta)),
                mounts_sha256='a' * 64)
        proc = mock.Mock(pid=77, poll=lambda: None)
        conn = mock.Mock(getLibVersion=lambda: 10000000,
                         getVersion=lambda: 8002000,
                         getHostname=lambda: observed_node or node)

        def capabilities(emulator, arch, machine, *_):
            return (
            '<domainCapabilities><path>' + emulator + '</path><arch>' + arch +
            '</arch><machine>' + machine + '</machine><os supported="yes">'
            '<loader supported="yes"><value>/usr/share/OVMF/CODE.fd</value>'
            '<enum name="type"><value>pflash</value></enum>'
            '<enum name="readonly"><value>yes</value></enum></loader></os>'
            '</domainCapabilities>')
        conn.getDomainCapabilities.side_effect = capabilities
        original_exists = p.os.path.exists
        with mock.patch.object(p, 'file_snapshot', side_effect=file_peer), \
                mock.patch.object(p, 'directory_snapshot',
                    side_effect=lambda path:
                    (['10-test.json'] if path == '/usr/share/qemu/firmware'
                     else [],
                     dict(uid=0, mode=16877, readonly=True))), \
                mock.patch.object(p, 'process', side_effect=process_peer), \
                mock.patch.object(p, 'lsm_inventory',
                    return_value='capability,yama'), \
                mock.patch.object(p.os, 'uname', new=lambda: p.os.uname_result(
                    ('Linux', 'testhost', 'test', '1', 'x86_64'))), \
                mock.patch.object(p.os.path, 'exists', new=lambda path:
                    False if path in (p.DAEMON_SOCKET,
                    '/etc/libvirt/hooks/qemu', '/etc/libvirt/hooks/qemu.d')
                    else original_exists(path)), \
                mock.patch.object(p.os, 'listdir', new=lambda *a: []), \
                mock.patch.object(p.subprocess, 'Popen',
                    return_value=proc) as launch, \
                mock.patch.object(p, 'connect_daemon', return_value=conn), \
                mock.patch.object(p.firmware_host.pwd, 'getpwnam',
                    return_value=mock.Mock(pw_uid=1001, pw_gid=1002,
                                          pw_name='nova')), \
                mock.patch.object(p.firmware_host.pwd, 'getpwuid',
                    return_value=mock.Mock(pw_uid=1001, pw_gid=1002,
                                          pw_name='nova')), \
                mock.patch.object(p.firmware_host.grp, 'getgrnam',
                    return_value=mock.Mock(gr_gid=1002)), \
                mock.patch.object(p.os, 'getgrouplist', return_value=[1002]):
            runtime = p.Runtime.start()
            yield runtime, files, launch

    def test_provider_code_is_mandatory_before_daemon_start(self):
        for name in ('firmware_host', 'firmware_protocol', 'firmware_code',
                     'lun_boot', 'config'):
            with self.subTest(module=name), self.assertRaises(wire.Refused):
                with self.runtime_peer(omit_provider=name):
                    pass

    def test_provider_source_replacement_and_loaded_form_invalidate_runtime(
            self):
        from nova.virt.libvirt import firmware_host
        for mismatch in ('source', 'loader', 'code'):
            with self.subTest(mismatch=mismatch), self.runtime_peer() as (
                    runtime, files, launch):
                if mismatch == 'source':
                    files[firmware_host.__file__] += b'\nX = 1\n'
                    self.assertRaises(wire.Refused, runtime.current)
                elif mismatch == 'loader':
                    with mock.patch.object(firmware_host, '__loader__',
                                           object()):
                        self.assertRaises(wire.Refused, runtime.current)
                else:
                    with mock.patch.object(firmware_host, '_FIRMWARE_CODE',
                            compile('pass', firmware_host.__file__, 'exec')):
                        self.assertRaises(wire.Refused, runtime.current)
                self.assertTrue(runtime.invalid)
                self.assertRaises(wire.Refused, runtime.current)

    def test_runtime_start_requires_prestart_pins_and_invalidates_mutation(
        self):
        with self.runtime_peer() as (runtime, files, launch):
            first = runtime.current()
            self.assertEqual(1001, first['principal']['uid'])
            self.assertEqual(['/usr/sbin/virtqemud', '--config',
                '/etc/libvirt/virtqemud.conf'], launch.call_args.args[0])
            files['/etc/passwd'] += b'other:x:1002:1002::/:/bin/false\n'
            self.assertRaises(wire.Refused, runtime.current)

    def test_prestart_loading_library_does_not_fabricate_restart(self):
        with self.runtime_peer(load_library=True) as (runtime, files, launch):
            self.assertEqual(['/lib/libvirt.so'], [m['path'] for m in
                runtime.current()['observer']['maps']])

    def test_descriptor_directory_inventory_must_be_complete_and_pinned(self):
        from nova.virt.libvirt import firmware_runtime as p
        self.assertTrue(hasattr(p, 'descriptor_inventory'),
                        'full pinned descriptor inventory missing')
        profile = {'descriptors': ['/usr/share/qemu/firmware/a.json']}

        def dirs(path):
            return (['a.json'] if path == '/usr/share/qemu/firmware' else [],
                    dict(uid=0, mode=16877, readonly=True))
        with mock.patch.object(p, 'directory_snapshot', side_effect=dirs):
            p.descriptor_inventory(profile)
        for names, meta in ((['a.json', 'b.json'], dict(uid=0, mode=16877,
                readonly=True)), (['a.json'], dict(uid=0, mode=16877,
                readonly=False))):
            with mock.patch.object(p, 'directory_snapshot',
                    return_value=(names, meta)), self.assertRaises(
                        wire.Refused):
                p.descriptor_inventory(profile)

    def test_actual_daemon_hostname_must_match_pinned_node(self):
        with self.assertRaises(wire.Refused):
            with self.runtime_peer(observed_node='another-node'):
                pass

    def test_principal_groups_resolve_selected_uid_again(self):
        p = self.module()
        with mock.patch.object(p.pwd, 'getpwnam', return_value=mock.Mock(
                pw_uid=1001, pw_name='alias', pw_gid=9000)), \
                mock.patch.object(p.pwd, 'getpwuid', return_value=mock.Mock(
                    pw_uid=1001, pw_name='nova', pw_gid=1002)), \
                mock.patch.object(p.grp, 'getgrnam', return_value=mock.Mock(
                    gr_gid=1004)), \
                mock.patch.object(p.os, 'getgrouplist',
                    return_value=[1002]) as groups:
            self.assertEqual(dict(uid=1001, gid=1004, groups=[1002, 1004]),
                p.principal(dict(user='alias', group='qemu')))
            groups.assert_called_once_with('nova', 1002)

    def test_nss_cache_or_file_divergence_invalidates_runtime(self):
        from nova.virt.libvirt import firmware_runtime as p
        with self.runtime_peer() as (runtime, files, launch):
            with mock.patch.object(p.os.path, 'exists', return_value=True):
                self.assertRaises(wire.Refused, runtime.current)
        with self.runtime_peer() as (runtime, files, launch):
            with mock.patch.object(p.firmware_host.pwd, 'getpwuid',
                    return_value=mock.Mock(pw_uid=1001, pw_name='stale',
                                          pw_gid=1002)):
                self.assertRaises(wire.Refused, runtime.current)

    def test_numeric_principal_uses_libvirt_plus_prefix(self):
        p = self.module()
        with mock.patch.object(p.pwd, 'getpwnam', side_effect=KeyError), \
                mock.patch.object(p.pwd, 'getpwuid', return_value=mock.Mock(
                    pw_uid=1001, pw_name='nova', pw_gid=1002)), \
                mock.patch.object(p.grp, 'getgrnam', side_effect=KeyError), \
                mock.patch.object(p.grp, 'getgrgid', return_value=mock.Mock(
                    gr_gid=1002)), \
                mock.patch.object(p.os, 'getgrouplist', return_value=[1002]):
            for user, group in (('+1001', '+1002'), ('1001', '1002')):
                self.assertEqual(dict(uid=1001, gid=1002, groups=[1002]),
                    p.principal(dict(user=user, group=group)))
            self.assertRaises(wire.Refused, p.principal,
                              dict(user='#1001', group='#1002'))

    def test_source_defaults_do_not_invent_build_or_runtime_values(self):
        p = self.module()
        minimal = b'user="nova"\ngroup="nova"\nsecurity_driver="none"\n'
        self.assertRaises(wire.Refused, p.parse_qemu, minimal)
        complete = minimal + b'remember_owner=1\nnamespaces=["mount"]\n'
        parsed = p.parse_qemu(complete)
        self.assertEqual(1, parsed['security_default_confined'])
        self.assertEqual(0, parsed['security_require_confined'])

    def test_profile_rejects_root_client_or_invalid_host_cell_identity(self):
        for changed in (dict(client_uid=0), dict(client_gid=0),
                        dict(client_uid=True), dict(host=''),
                        dict(cell_uuid='caller-echo'), dict(node='')):
            with self.subTest(changed=changed), self.assertRaises(
                wire.Refused):
                with self.runtime_peer(profile_changes=changed):
                    pass

    def test_runtime_rejects_same_path_different_mapped_object(self):
        for changed in (dict(map_ino_delta=1), dict(map_dev='00:09')):
            with self.subTest(changed=changed), \
                    self.assertRaises(wire.Refused):
                with self.runtime_peer(**changed):
                    pass
