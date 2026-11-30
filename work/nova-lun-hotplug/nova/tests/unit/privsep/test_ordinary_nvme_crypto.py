# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Typed private legacy crypto leaves with fake process/native boundaries."""
from unittest import mock
import copy
import contextlib
import json
from oslo_utils.fixture import uuidsentinel as uuids

from nova import test
import nova.privsep


class TypedLegacyCryptoTest(test.NoDBTestCase):
    def test_scsi_raw_link_is_one_no_clobber_publication_bound_to_ready(self):
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
        from os_brick import utils
        import os, stat
        from nova import exception
        self.assertTrue(callable(getattr(native, 'prepare_scsi_link', None)))
        ready = SelectedHeaderTest().scsi_ready()
        path = utils._symlink_name_from_device_path(ready['source']['path'])
        absent = dict(path=path, resolved=path, source=None, device=None)
        linked = dict(path=path, resolved='/dev/sda', device=ready['source']['device'],
            source=dict(dev=1, ino=99, mode=stat.S_IFLNK | 0o777, target='/dev/sda'))
        for variant in ('new', 'retained', 'foreign', 'loss'):
            current = {'value': copy.deepcopy(linked if variant in ('retained', 'foreign') else absent)}
            if variant == 'foreign': current['value']['source']['target'] = '/dev/sdb'
            effects = []
            def symlink(target, selected):
                effects.append((target, selected)); current['value'] = copy.deepcopy(linked)
                if variant == 'loss': raise RuntimeError('lost publication')
            with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                    mock.patch.object(native.ordinary_crypt, '_supported'), \
                    mock.patch.object(header, '_ready_scsi', return_value=ready), \
                    mock.patch.object(native, '_path_state', side_effect=lambda *a, **kw: copy.deepcopy(current['value'])), \
                    mock.patch.object(os, 'symlink', side_effect=symlink), \
                    mock.patch.object(os, 'unlink', side_effect=AssertionError('no cleanup')):
                if variant in ('foreign', 'loss'):
                    self.assertRaises(exception.DeviceMutationConflict, native.prepare_scsi_link, ready)
                else:
                    self.assertEqual(linked, native.prepare_scsi_link(ready))
            self.assertEqual([('/dev/sda', path)] if variant in ('new', 'loss') else [], effects)

    @contextlib.contextmanager
    def scsi_fixture(self, kind='luks2'):
        from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
        from nova.privsep import ordinary_nvme_header as header
        with self.resize_fixture(kind) as f:
            f.ready = SelectedHeaderTest().scsi_ready(f.capacity)
            f.path = f.ready['source']['path']
            f.binding['raw'].update(number=[8, 0], sysfs=f.ready['node']['path'])
            f.binding['table']['segments'][0]['number'] = [8, 0]
            f.observed['proof'].update(version=2, ready=f.ready, uuid=f.observed['uuid'])
            with mock.patch.object(header, '_ready_scsi', return_value=f.ready), \
                    mock.patch.object(header, 'inspect_scsi', return_value=f.observed['proof']):
                yield f

    def test_scsi_mapping_observation_binds_raw_header_uuid_and_graph(self):
        for kind in ('luks1', 'luks2'):
            with self.scsi_fixture(kind) as f:
                self.assertTrue(callable(getattr(f.native, 'scsi_observation', None)))
                result = f.native.scsi_observation(f.profile, f.ready, f.binding, f.encryption)
                self.assertEqual(2, result['version'])
                self.assertEqual(f.binding, result['binding'])
                self.assertEqual(f.ready, result['ready'])
                self.assertEqual('11111111-1111-1111-1111-111111111111', result['uuid'])
                self.assertNotIn('CANARY', repr(result))
                self.assertFalse(any('resize' in args for args, kw in f.calls))

    def test_scsi_close_refuses_wrong_raw_header_uuid_before_process(self):
        from nova import exception
        with self.scsi_fixture() as f:
            self.assertTrue(callable(getattr(f.native, 'scsi_observation', None)))
            f.binding['mapping']['uuid'] = 'CRYPT-LUKS2-' + 'a' * 32 + '-crypt-test'
            self.assertRaises(exception.DeviceMutationConflict, f.native.scsi_observation,
                f.profile, f.ready, f.binding, f.encryption)
            self.assertFalse(any('luksClose' in args or 'remove' in args for args, kw in f.calls))

    def test_scsi_close_revalidates_full_observation_and_never_retries_loss(self):
        from nova import exception
        for variant in ('success', 'header_drift', 'loss'):
            with self.scsi_fixture() as f:
                self.assertTrue(callable(getattr(f.native, 'close_scsi', None)))
                expected = f.native.scsi_observation(f.profile, f.ready, f.binding, f.encryption)
                queries = f.runner.side_effect
                effects = []
                def run(argv, **kw):
                    if 'luksClose' not in argv:
                        return queries(argv, **kw)
                    effects.append((argv, kw)); f.current['binding'] = None
                    if variant == 'loss': raise RuntimeError('PRIVATE-CLOSE-CANARY')
                    return dict(version=1, exit_code=0)
                f.runner.side_effect = run
                if variant == 'header_drift':
                    f.metadata['segments']['0']['iv_tweak'] = '1'
                if variant == 'success':
                    self.assertEqual(dict(version=1, exit_code=0),
                        f.native.close_scsi(f.profile, expected, f.encryption))
                else:
                    error = self.assertRaises(exception.DeviceMutationConflict,
                        f.native.close_scsi, f.profile, expected, f.encryption)
                    self.assertNotIn('CANARY', str(error))
                self.assertEqual(0 if variant == 'header_drift' else 1, len(effects))
                if effects:
                    self.assertEqual(['/usr/sbin/cryptsetup', 'luksClose', f.name], effects[0][0])
                    self.assertEqual(b'', effects[0][1]['value'])

    def test_scsi_header_projection_before_open_has_no_token_or_format_fallback(self):
        from nova import exception
        for kind in ('luks1', 'luks2'):
            with self.scsi_fixture(kind) as f:
                self.assertTrue(callable(getattr(f.native, 'scsi_header', None)))
                observed = f.native.scsi_header(f.profile, f.ready, f.encryption)
                self.assertEqual(kind, observed['format'])
                self.assertEqual('11111111-1111-1111-1111-111111111111', observed['uuid'])
                self.assertEqual(f.ready, observed['ready'])
                self.assertNotIn('CANARY', repr(observed))
                if kind == 'luks2':
                    f.metadata['tokens']['0'] = dict(type='PRIVATE-TOKEN-CANARY')
                    error = self.assertRaises(exception.DeviceMutationConflict,
                        f.native.scsi_header, f.profile, f.ready, f.encryption)
                    self.assertNotIn('CANARY', str(error))
                self.assertFalse(any('luksOpen' in argv or 'luksFormat' in argv for argv, kw in f.calls))

    def test_scsi_open_keeps_key_stdin_and_requires_same_produced_header_mapping(self):
        from nova import exception
        for variant in ('success', 'existing', 'loss', 'wrong_uuid'):
            with self.scsi_fixture() as f:
                self.assertTrue(callable(getattr(f.native, 'open_mapping_scsi', None)))
                before = f.native.scsi_header(f.profile, f.ready, f.encryption)
                f.current['binding'] = copy.deepcopy(f.binding) if variant == 'existing' else None
                queries = f.runner.side_effect
                effects = []
                def run(argv, **kw):
                    if 'luksOpen' not in argv: return queries(argv, **kw)
                    effects.append((argv, kw)); f.current['binding'] = copy.deepcopy(f.binding)
                    if variant == 'wrong_uuid': f.current['binding']['mapping']['uuid'] = 'CRYPT-LUKS2-' + 'a' * 32 + '-' + f.name
                    if variant == 'loss': raise RuntimeError('PRIVATE-KEY-CANARY')
                    return dict(version=1, exit_code=0)
                f.runner.side_effect = run
                request = self.request('open', kind='luks2', path=f.path, name=f.name)
                if variant == 'success':
                    result = f.native.open_mapping_scsi(f.profile, request, before, f.encryption, '616263')
                    self.assertEqual(f.binding, result)
                    self.assertNotIn('616263', repr(result))
                else:
                    error = self.assertRaises(exception.DeviceMutationConflict,
                        f.native.open_mapping_scsi, f.profile, request, before, f.encryption, '616263')
                    self.assertNotIn('CANARY', str(error))
                self.assertEqual(0 if variant == 'existing' else 1, len(effects))
                if effects:
                    self.assertEqual(['/usr/sbin/cryptsetup', 'luksOpen', '--key-file=-', '/dev/sda', f.name], effects[0][0])
                    self.assertEqual(b'616263', effects[0][1]['value'])

    def test_scsi_crypto_link_steps_bind_same_graph_and_mapping_without_clobber(self):
        from os_brick import utils
        import os, stat
        with self.scsi_fixture() as f:
            self.assertTrue(callable(getattr(f.native, 'unlink_scsi_link', None)))
            path = utils._symlink_name_from_device_path(f.path)
            before = dict(path=path, resolved=f.path, source=dict(dev=1, ino=9,
                mode=stat.S_IFLNK | 0o777, target=f.path), device=f.ready['source']['device'])
            absent = dict(path=path, resolved=path, source=None, device=None)
            after = dict(path=path, resolved='/dev/dm-0', source=dict(dev=1, ino=10,
                mode=stat.S_IFLNK | 0o777, target='/dev/mapper/' + f.name),
                device=dict(dev=1, ino=11, mode=stat.S_IFBLK | 0o600, number=[253, 0]))
            current, effects = {'value': before}, []
            def unlink(selected):
                effects.append(('unlink', selected)); current['value'] = absent
            def link(target, selected):
                effects.append(('symlink', target, selected)); current['value'] = after
            with mock.patch.object(f.native, '_path_state', side_effect=lambda *a, **kw: copy.deepcopy(current['value'])), \
                    mock.patch.object(os, 'unlink', side_effect=unlink), \
                    mock.patch.object(os, 'symlink', side_effect=link):
                result = f.native.unlink_scsi_link(path, before, f.binding, f.kind, f.ready)
                self.assertEqual(absent, result)
                self.assertEqual(after, f.native.publish_scsi_link(path, result, f.binding, f.kind, f.ready))
            self.assertEqual([('unlink', path), ('symlink', '/dev/mapper/' + f.name, path)], effects)

    def test_scsi_link_refuses_individually_current_but_unrelated_raw_mapping(self):
        from os_brick import utils
        from nova import exception
        import os, stat
        with self.scsi_fixture() as f:
            path = utils._symlink_name_from_device_path(f.path)
            before = dict(path=path, resolved=f.path, source=dict(dev=1, ino=9,
                mode=stat.S_IFLNK | 0o777, target=f.path), device=f.ready['source']['device'])
            absent = dict(path=path, resolved=path, source=None, device=None)
            f.binding['raw']['number'] = [8, 16]
            f.binding['table']['segments'][0]['number'] = [8, 16]
            with mock.patch.object(f.native, '_path_state', side_effect=[before, absent]), \
                    mock.patch.object(os, 'unlink') as unlink:
                self.assertRaises(exception.DeviceMutationConflict, f.native.unlink_scsi_link,
                    path, before, f.binding, f.kind, f.ready)
            unlink.assert_not_called()

    def test_scsi_plain_create_remove_bind_raw_policy_without_header_or_format(self):
        from nova.privsep import ordinary_nvme_header as header
        with self.scsi_fixture() as f:
            self.assertTrue(callable(getattr(f.native, 'scsi_plain', None)))
            f.binding['format'] = 'plain'
            identifier = 'CRYPT-PLAIN-' + f.name
            f.binding['mapping']['uuid'] = f.binding['table']['uuid'] = identifier
            f.binding['table']['segments'][0].update(offset=0, options=[], sectors=f.capacity // 512)
            f.current['binding'] = None
            effects = []
            def run(argv, **kw):
                if argv == ['/usr/sbin/cryptsetup', '--help']:
                    return b'cryptsetup 2.7.0\n\tplain: aes-cbc-essiv:sha256, Key: 256 bits, Password hashing: ripemd160\n'
                effects.append((argv, kw))
                if 'create' in argv: f.current['binding'] = copy.deepcopy(f.binding)
                elif 'remove' in argv: f.current['binding'] = None
                else: self.fail('plain must not inspect LUKS or format')
                return dict(version=1, exit_code=0)
            f.runner.side_effect = run
            header.inspect_scsi.side_effect = AssertionError('plain has no header')
            expected = f.native.scsi_plain(f.profile, f.ready, f.encryption)
            self.assertEqual('ripemd160', expected['header'].get('hash'))
            request = self.request('plain_open', kind='plain', path=f.path, name=f.name,
                cipher='aes-xts-plain64', key_size=512)
            self.assertEqual(f.binding, f.native.open_mapping_scsi(f.profile, request, expected, f.encryption, '616263'))
            observed = f.native.scsi_observation(f.profile, f.ready, f.binding, f.encryption)
            self.assertEqual(dict(version=1, exit_code=0), f.native.close_scsi(f.profile, observed, f.encryption))
            self.assertEqual([['/usr/sbin/cryptsetup', 'create', '--key-file=-', '--cipher',
                'aes-xts-plain64', '--key-size', '512', f.name, f.path],
                ['/usr/sbin/cryptsetup', 'remove', f.name]], [args for args, kw in effects])
            self.assertEqual([b'616263', b''], [kw['value'] for args, kw in effects])

    def test_scsi_plain_changed_compiled_hash_refuses_before_create(self):
        from nova import exception
        with self.scsi_fixture() as f:
            digest, effects = ['ripemd160'], []
            f.current['binding'] = None
            def run(argv, **kw):
                if argv == ['/usr/sbin/cryptsetup', '--help']:
                    return ('cryptsetup 2.7.0\n\tplain: aes-cbc-essiv:sha256, Key: 256 bits, Password hashing: ' + digest[0] + '\n').encode()
                effects.append(argv)
                return dict(version=1, exit_code=0)
            f.runner.side_effect = run
            before = f.native.scsi_plain(f.profile, f.ready, f.encryption)
            digest[0] = 'sha256'
            request = self.request('plain_open', kind='plain', path=f.path, name=f.name,
                cipher='aes-xts-plain64', key_size=512)
            self.assertRaises(exception.DeviceMutationConflict, f.native.open_mapping_scsi,
                f.profile, request, before, f.encryption, '616263')
            self.assertEqual([], effects)

    def candidate(self):
        return dict(version=1, native_version='2.7.0', binary=dict(
            path='/usr/sbin/cryptsetup', dev=1, ino=2, size=3,
            mtime_ns=4, ctime_ns=5, sha256='a' * 64))

    def request(self, action, **values):
        result = dict(version=1, action=action, kind='luks1', path=None,
                      name=None, cipher=None, key_size=None)
        result.update(values)
        return result

    @contextlib.contextmanager
    def resize_fixture(self, kind='luks2'):
        from types import SimpleNamespace
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        from nova.tests.unit.privsep.test_ordinary_crypt import OrdinaryCryptTest
        from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
        identifier = '11111111-1111-1111-1111-111111111111'
        ready, capacity = SelectedHeaderTest().ready(), 40 * 1024 * 1024
        raw_header = OrdinaryLuksTest().parse(capacity=capacity) if kind == 'luks1' else None
        proof = dict(version=1, ready=ready, capacity=capacity, kind='luks1' if raw_header else 'recognized_header',
            signature=kind, header=raw_header, offsets=[] if raw_header else [0])
        observed = dict(version=1, proof=proof, uuid=identifier if raw_header else None)
        offset = 4096 if raw_header else 32768
        sector_size = 512 if raw_header else 4096
        name = 'crypt-test'
        uuid = 'CRYPT-' + kind.upper() + '-' + identifier.replace('-', '') + '-' + name
        binding = dict(version=1, format=kind,
            mapping=dict(name=name, uuid=uuid, number=[253, 0]),
            raw=dict(number=[9, 127], sysfs=ready['node']['path'], sectors=capacity // 512),
            table=dict(version=1, number=[253, 0], uuid=uuid, event=7, readonly=False,
                segments=[dict(kind='crypt', start=0, sectors=8192, number=[9, 127],
                    offset=offset, cipher='aes-xts-plain64', key_size=512, iv_offset=0,
                    options=[] if sector_size == 512 else ['sector_size:4096'])]))
        target = capacity // 512 - offset
        current = {'binding': binding}
        metadata = OrdinaryCryptTest().metadata()
        calls = []
        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            if 'luksDump' in argv: return json.dumps(metadata).encode('utf-8')
            if 'luksUUID' in argv: return (identifier + '\n').encode('ascii')
            self.assertIn('resize', argv)
            after = copy.deepcopy(binding)
            after['table']['event'] += 1
            after['table']['segments'][0]['sectors'] = target
            current['binding'] = after
            return dict(version=1, exit_code=0)
        profile = self.candidate()
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(header, '_ready', return_value=ready), \
                mock.patch.object(header, 'inspect_resize', return_value=observed), \
                mock.patch.object(native, '_mapping', side_effect=lambda *args: copy.deepcopy(current['binding'])), \
                mock.patch.object(native.process, 'run', side_effect=run) as runner:
            yield SimpleNamespace(native=native, profile=profile, kind=kind, ready=ready,
                capacity=capacity, binding=binding, target=target, current=current,
                metadata=metadata, calls=calls, runner=runner, observed=observed,
                path=ready['source']['path'], name=name,
                encryption=dict(cipher='aes-xts-plain64', key_size=512))

    def test_resize_observation_binds_actual_header_uuid_raw_and_dynamic_capacity(self):
        for kind in ('luks1', 'luks2'):
            with self.resize_fixture(kind) as f:
                result = f.native.resize_observation(f.profile, f.path, f.ready,
                    f.binding, f.encryption, f.capacity)
                self.assertEqual(f.binding, result['binding'])
                self.assertEqual(f.target, result['sectors'])
                self.assertNotIn('CANARY', repr(result))
                self.assertEqual(0 if kind == 'luks1' else 2, len(f.calls))
                if kind == 'luks2':
                    self.assertEqual(['--disable-locks', '--type', 'luks2', 'luksDump',
                        '--dump-json-metadata', '/dev/md127'], f.calls[0][0][1:])

    def test_resize_observation_rejects_tokens_static_segment_and_wrong_uuid(self):
        from nova import exception
        for failure in ('tokens', 'static', 'uuid', 'capacity', 'raw'):
            with self.resize_fixture() as f:
                if failure == 'tokens': f.metadata['tokens']['0'] = {'type': 'PRIVATE-TOKEN-CANARY'}
                elif failure == 'static': f.metadata['segments']['0']['size'] = str(8 * 1024 * 1024)
                elif failure == 'uuid': f.binding['mapping']['uuid'] = 'CRYPT-LUKS2-' + 'a' * 32 + '-crypt-test'
                elif failure == 'capacity': f.observed['proof']['capacity'] -= 512
                else: f.binding['raw']['number'] = [9, 128]
                error = self.assertRaises(exception.DeviceMutationConflict,
                    f.native.resize_observation, f.profile, f.path, f.ready,
                    f.binding, f.encryption, f.capacity)
                self.assertNotIn('CANARY', str(error))
                self.assertFalse(any('resize' in args for args, kwargs in f.calls))

    def test_fixed_resize_stdin_explicit_size_and_only_justified_table_changes(self):
        for kind in ('luks1', 'luks2'):
            with self.resize_fixture(kind) as f:
                before = f.native.resize_observation(f.profile, f.path, f.ready,
                    f.binding, f.encryption, f.capacity)
                result = f.native.resize_mapping(f.profile, before, f.encryption, '616263')
                self.assertEqual(f.target, result['binding']['table']['segments'][0]['sectors'])
                self.assertEqual(before['header'], result['header'])
                self.assertEqual(before['binding']['mapping'], result['binding']['mapping'])
                calls = [(args, kw) for args, kw in f.calls if 'resize' in args]
                self.assertEqual([(['/usr/sbin/cryptsetup', '--disable-locks',
                    '--disable-external-tokens', '--batch-mode', '--key-file=-',
                    '--size', str(f.target), 'resize', f.name],
                    dict(value=b'616263', limit=4096, status_codes=(0, 1, 2, 3, 4, 5)))], calls)
                self.assertNotIn('616263', repr(result))
                self.assertNotIn('--disable-keyring', calls[0][0])

    def test_resize_lost_nonzero_and_changed_mapping_never_return_success(self):
        from nova import exception
        for failure in ('lost', 'nonzero', 'cipher', 'readonly', 'uuid', 'offset', 'size'):
            with self.resize_fixture() as f:
                before = f.native.resize_observation(f.profile, f.path, f.ready,
                    f.binding, f.encryption, f.capacity)
                original = f.runner.side_effect
                def run(argv, **kwargs):
                    if 'resize' not in argv: return original(argv, **kwargs)
                    if failure == 'lost':
                        f.calls.append((argv, kwargs))
                        raise RuntimeError('616263-PRIVATE-DIAGNOSTIC')
                    result = original(argv, **kwargs)
                    if failure == 'nonzero': return dict(version=1, exit_code=1)
                    after = f.current['binding']
                    if failure == 'cipher': after['table']['segments'][0]['cipher'] = 'aes-cbc-plain64'
                    elif failure == 'readonly': after['table']['readonly'] = True
                    elif failure == 'uuid': after['mapping']['uuid'] = 'CRYPT-LUKS2-' + 'b' * 32 + '-crypt-test'
                    elif failure == 'offset': after['table']['segments'][0]['offset'] += 1
                    elif failure == 'size': after['table']['segments'][0]['sectors'] -= 8
                    return result
                f.runner.side_effect = run
                error = self.assertRaises(exception.DeviceMutationConflict,
                    f.native.resize_mapping, f.profile, before, f.encryption, '616263')
                self.assertNotIn('616263', str(error))
                self.assertEqual(1, sum('resize' in args for args, kw in f.calls))
                if failure in ('lost', 'nonzero'):
                    self.assertIn('resize', f.calls[-1][0])

    def test_resize_accepts_actual_keyless_dm_inline_and_keyring_observations(self):
        from types import SimpleNamespace
        from nova.privsep import ordinary_dm
        from nova.tests.unit.privsep.test_ordinary_dm import OrdinaryDmTableTest
        for token in (b'a' * 128, b':64:logon:PRIVATE-KEYRING-CANARY'):
            with self.resize_fixture() as f:
                buffers = []
                def ioctl(fd, command, buffer, mutate):
                    buffers.append(buffer)
                    OrdinaryDmTableTest.response(SimpleNamespace(UUID=f.binding['mapping']['uuid']),
                        buffer, [('crypt', 0, 8192, b'aes-xts-plain64 ' + token +
                            b' 0 9:127 32768 1 sector_size:4096')])
                with mock.patch.object(ordinary_dm.os, 'open', return_value=91), \
                        mock.patch.object(ordinary_dm.os, 'close'), \
                        mock.patch.object(ordinary_dm.fcntl, 'ioctl', side_effect=ioctl):
                    f.binding['table'] = ordinary_dm.active_table(f.binding['mapping']['uuid'], [253, 0])
                before = f.native.resize_observation(f.profile, f.path, f.ready,
                    f.binding, f.encryption, f.capacity)
                result = f.native.resize_mapping(f.profile, before, f.encryption, '616263')
                self.assertEqual(512, result['binding']['table']['segments'][0]['key_size'])
                self.assertNotIn('CANARY', repr(result))
                self.assertTrue(buffers and all(not any(buffer) for buffer in buffers))

    def test_fixed_status_and_open_return_only_typed_exit(self):
        from nova.privsep import ordinary_nvme_crypto as native
        profile = self.candidate()
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(native.process, 'run', return_value=dict(version=1, exit_code=1)) as run:
            result = native.execute(profile, self.request('status', name='crypt-test'))
            self.assertEqual(dict(version=1, exit_code=1), result)
            run.assert_called_once_with(['/usr/sbin/cryptsetup', 'status', 'crypt-test'],
                value=b'', limit=4096, status_codes=(0, 1, 2, 3, 4, 5))
            run.reset_mock()
            key = '616263'
            native.execute(profile, self.request('open', path='/dev/nvme4n2', name='crypt-test'), key)
            run.assert_called_once_with(['/usr/sbin/cryptsetup', 'luksOpen', '--key-file=-',
                '/dev/nvme4n2', 'crypt-test'], value=key.encode('ascii'), limit=4096,
                status_codes=(0, 1, 2, 3, 4, 5))

    def test_fixed_nonformat_actions_preserve_installed_command_grammar(self):
        from nova.privsep import ordinary_nvme_crypto as native
        profile = self.candidate()
        cases = [
            (self.request('is_luks', path='/dev/nvme4n2'), None,
             ['isLuks', '--verbose', '/dev/nvme4n2']),
            (self.request('close', name='crypt-test'), None, ['luksClose', 'crypt-test']),
            (self.request('close', kind='plain', name='crypt-test'), None, ['remove', 'crypt-test']),
            (self.request('plain_open', kind='plain', name='crypt-test', path='/dev/nvme4n2',
                cipher='aes-cbc-essiv:sha256', key_size=256), '616263',
             ['create', '--key-file=-', '--cipher', 'aes-cbc-essiv:sha256', '--key-size', '256', 'crypt-test', '/dev/nvme4n2']),
        ]
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(native.process, 'run', return_value=dict(version=1, exit_code=0)) as run:
            for request, key, args in cases:
                native.execute(profile, request, key)
                run.assert_called_with(['/usr/sbin/cryptsetup'] + args,
                    value=b'' if key is None else key.encode('ascii'), limit=4096, status_codes=(0, 1, 2, 3, 4, 5))

    def test_candidate_reuses_actual_fixed_version_and_binary_observer(self):
        from nova.privsep import ordinary_nvme_crypto as native
        candidate = self.candidate()
        full = dict(candidate, kind='luks2', defaults=None)
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_profile', return_value=full) as observe:
            self.assertEqual(candidate, native.candidate())
        observe.assert_called_once_with('luks2')

    def test_actual_daemon_reply_and_callback_confine_private_key_errors(self):
        import concurrent.futures
        import fixtures
        from oslo_privsep import comm, daemon
        from nova.privsep import ordinary_nvme_crypto as native
        profile = self.candidate()
        key = '61626363616e617279'
        log = self.useFixture(fixtures.FakeLogger('oslo_privsep.daemon', level=10))
        server = object.__new__(daemon.Daemon)
        server.context, server.channel = nova.privsep.sys_admin_pctxt, mock.Mock()
        for result in (RuntimeError(key), dict(version=1, exit_code=1),
                       dict(version=1, exit_code=0, output=key)):
            with mock.patch.object(server.context, 'client_mode', False), \
                    mock.patch.object(native.ordinary_crypt, '_supported'), \
                    mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                    mock.patch.object(native.process, 'run', **(
                        {'side_effect': result} if isinstance(result, BaseException) else {'return_value': result})):
                reply = server._process_cmd(1, comm.Message.CALL,
                    'nova.privsep.ordinary_nvme_crypto.execute',
                    (profile, self.request('open', path='/dev/nvme4n2', name='crypt-test'), key), {})
            future = concurrent.futures.Future(); future.set_result(reply)
            server._create_done_callback(1)(future)
            expected = comm.Message.RET if result == dict(version=1, exit_code=1) else comm.Message.ERR
            self.assertEqual(expected.value, reply[0])
            for public in (repr(reply), log.output, repr(server.channel.send.call_args)):
                self.assertNotIn(key, public)

    def test_invalid_command_shape_key_and_binary_drift_never_gain_success(self):
        import copy
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native
        profile = self.candidate()
        cases = [self.request('arbitrary'), self.request('open', path='--option', name='crypt-test'),
            self.request('open', path='/dev/../etc/secret', name='crypt-test'),
            self.request('status', name='--help'), self.request('status', name='crypt-test', path='/dev/nvme4n2')]
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(native.process, 'run') as run:
            for request in cases:
                self.assertRaises(exception.DeviceMutationConflict, native.execute, profile, request)
            self.assertRaises(exception.DeviceMutationConflict, native.execute, profile,
                self.request('open', path='/dev/nvme4n2', name='crypt-test'), 'PRIVATE-NONHEX')
            run.assert_not_called()
        changed = copy.deepcopy(profile['binary']); changed['ino'] += 1
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', side_effect=[profile['binary'], changed]), \
                mock.patch.object(native.process, 'run', return_value=dict(version=1, exit_code=0)) as run:
            self.assertRaises(exception.DeviceMutationConflict, native.execute, profile,
                self.request('status', name='crypt-test'))
            self.assertEqual(1, run.call_count)

    def test_paths_observes_block_and_absent_candidates_without_open(self):
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_nvme_crypto as native
        node = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFBLK | 0o600,
                               st_rdev=__import__('os').makedev(8, 2))
        def observe(path):
            if path == '/dev/mapper/crypt-nvme4n2': raise FileNotFoundError()
            return node
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch('os.lstat', side_effect=observe), \
                mock.patch('os.stat', side_effect=observe), \
                mock.patch('os.path.realpath', side_effect=lambda path: path), \
                mock.patch('os.open', side_effect=AssertionError('no device open')):
            result = native.paths('/dev/nvme4n2', ['nvme4n2', 'crypt-nvme4n2'])
        self.assertEqual([8, 2], result['source']['device']['number'])
        self.assertEqual([8, 2], result['candidates'][0]['device']['number'])
        self.assertIsNone(result['candidates'][1]['device'])

    def test_paths_never_interprets_io_error_as_absence(self):
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch('os.lstat', side_effect=PermissionError()):
            self.assertRaises(exception.DeviceMutationConflict, native.paths,
                '/dev/nvme4n2', ['nvme4n2'])

    def test_mapping_requires_actual_crypt_target_and_exact_slave(self):
        import fixtures
        from pathlib import Path
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_dm
        root = Path(self.useFixture(fixtures.TempDir()).path)
        node, raw = root / 'class/block/dm-0', root / 'class/block/nvme4n2'
        (node / 'dm').mkdir(parents=True); (node / 'slaves').mkdir(); raw.mkdir()
        (root / 'dev/block').mkdir(parents=True)
        (root / 'dev/block/253:0').symlink_to(node)
        (root / 'dev/block/8:2').symlink_to(raw)
        (node / 'slaves/nvme4n2').symlink_to(raw)
        for path, value in [(node / 'dev', '253:0'), (node / 'size', '1000'),
                (node / 'dm/name', 'crypt-test'), (node / 'dm/uuid', 'CRYPT-PLAIN-crypt-test'),
                (raw / 'dev', '8:2'), (raw / 'size', '1000')]: path.write_text(value)
        segment = dict(kind='crypt', start=0, sectors=1000, number=[8, 2], offset=0,
                       cipher='aes-cbc-plain', key_size=256, iv_offset=0, options=[])
        table = dict(version=1, uuid='CRYPT-PLAIN-crypt-test', number=[253, 0],
                     event=1, readonly=False, segments=[segment])
        with mock.patch.object(ordinary_dm, 'active_table', return_value=table):
            result = native._mapping('crypt-test', 'plain', root)
            self.assertEqual([8, 2], result['raw']['number'])
            self.assertEqual(table, result['table'])
            segment['kind'] = 'linear'
            self.assertRaises(exception.DeviceMutationConflict, native._mapping, 'crypt-test', 'plain', root)
            segment['kind'] = 'crypt'; segment['number'] = [8, 3]
            self.assertRaises(exception.DeviceMutationConflict, native._mapping, 'crypt-test', 'plain', root)
            segment['number'] = [8, 2]
            identifier = 'CRYPT-LUKS1-' + 'a' * 32 + '-crypt-test'
            (node / 'dm/uuid').write_text(identifier); table['uuid'] = identifier
            legacy = native._mapping('crypt-test', 'luks2', root)
            self.assertEqual('luks1', legacy['format'])
            self.assertEqual(identifier, legacy['mapping']['uuid'])

    def test_mapping_absence_is_kernel_inventory_not_mapper_node_absence(self):
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_dm
        foreign = dict(name='crypt-test', uuid='LVM-foreign', number=[253, 0])
        with mock.patch.object(native.ordinary_crypt, '_mapping_inventory', return_value=[foreign]), \
                mock.patch.object(ordinary_dm, 'active_table') as table:
            self.assertRaises(exception.DeviceMutationConflict, native._mapping, 'crypt-test', 'plain', '/sys')
            table.assert_not_called()
        with mock.patch.object(native.ordinary_crypt, '_mapping_inventory', return_value=[]):
            self.assertIsNone(native._mapping('crypt-test', 'plain', '/sys'))

    def test_checked_close_revalidates_exact_mapping_before_send_and_absence_after(self):
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native
        binding = dict(version=1, mapping=dict(name='crypt-test', uuid='CRYPT-PLAIN-crypt-test', number=[253, 0]))
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native, '_mapping', side_effect=[binding, None]), \
                mock.patch.object(native, 'execute', return_value=dict(version=1, exit_code=0)) as execute:
            result = native.close(self.candidate(), 'plain', 'crypt-test', binding)
            self.assertEqual(dict(version=1, exit_code=0), result)
            self.assertEqual(1, execute.call_count)
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native, '_mapping', return_value=None), \
                mock.patch.object(native, 'execute') as execute:
            self.assertRaises(exception.DeviceMutationConflict, native.close,
                self.candidate(), 'plain', 'crypt-test', binding)
            execute.assert_not_called()

    def test_fixed_open_binds_ready_raw_and_confirms_mapping_without_error_cleanup(self):
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        ready = dict(version=1, source=dict(path='/dev/nvme4n2', resolved='/dev/nvme4n2',
                     device=dict(number=[8, 2])), md=None, state=None, node={})
        binding = dict(version=1, mapping=dict(name='crypt-test', number=[253, 0]),
                       raw=dict(number=[8, 2]), table=dict(segments=[dict(cipher='aes-cbc-plain', key_size=256)]))
        request = self.request('plain_open', kind='plain', path='/dev/nvme4n2', name='crypt-test')
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(header, '_ready', return_value=ready), \
                mock.patch.object(native, '_mapping', side_effect=[None, binding]), \
                mock.patch.object(native, 'execute', return_value=dict(version=1, exit_code=0)) as execute:
            self.assertEqual(binding, native.open_mapping(self.candidate(), request, ready, '6162'))
            self.assertEqual(1, execute.call_count)
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(header, '_ready', return_value=ready), \
                mock.patch.object(native, '_mapping', return_value=None), \
                mock.patch.object(native, 'execute', return_value=dict(version=1, exit_code=1)) as execute:
            self.assertRaises(exception.DeviceMutationConflict, native.open_mapping,
                self.candidate(), request, ready, '6162')
            self.assertEqual(1, execute.call_count)

    def test_custom_link_uses_separate_owned_unlink_and_no_clobber_publication(self):
        from os_brick import utils
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        ready = dict(version=1, source=dict(path='/dev/nvme4n2', resolved='/dev/nvme4n2',
                     device=dict(number=[8, 2])), md=None, state=None, node={})
        path = utils._symlink_name_from_device_path('/dev/nvme4n2')
        before = dict(path=path, resolved='/dev/nvme4n2', source=dict(target='/dev/nvme4n2', mode=0o120777), device=dict(number=[8, 2]))
        absent = dict(path=path, resolved=path, source=None, device=None)
        after = dict(path=path, resolved='/dev/dm-0', source=dict(target='/dev/mapper/crypt-test', mode=0o120777), device=dict(number=[253, 0]))
        binding = dict(mapping=dict(name='crypt-test', number=[253, 0]))
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(header, '_ready', return_value=ready), \
                mock.patch.object(native, '_mapping', return_value=binding), \
                mock.patch.object(native, '_path_state', side_effect=[before, absent, absent, after]), \
                mock.patch('os.unlink') as unlink, mock.patch('os.symlink') as symlink:
            proof = native.unlink_link(path, before, binding, 'plain', ready)
            self.assertEqual(absent, proof)
            symlink.assert_not_called()
            self.assertEqual(after, native.publish_link(path, proof, binding, 'plain', ready))
        unlink.assert_called_once_with(path)
        symlink.assert_called_once_with('/dev/mapper/crypt-test', path)

    def scsi_initialization_case(self, kind='luks1', failure=None):
        import copy
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        from nova.tests.unit.privsep.test_ordinary_nvme_header import SelectedHeaderTest
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        ready = SelectedHeaderTest().scsi_ready(capacity=1 << 24)
        zero = dict(version=2, ready=ready, capacity=1 << 24, kind='zero_regions',
            signature=None, header=None, uuid=None, offsets=list(header._OFFSETS))
        after = dict(zero, kind='luks1' if kind == 'luks1' else 'recognized_header',
            signature=kind, header=OrdinaryLuksTest().parse(capacity=1 << 24) if kind == 'luks1' else None,
            uuid=uuids.header if kind == 'luks1' else None, offsets=[] if kind == 'luks1' else [0])
        fresh = copy.deepcopy(zero)
        if failure == 'fresh-capacity': fresh['capacity'] += 512
        if failure == 'recognized': fresh = copy.deepcopy(after)
        if failure == 'v1': zero = dict(zero, version=1)
        if failure == 'produced-signature': after['signature'] = 'other'
        profile = self.candidate()
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(header, '_ready', side_effect=AssertionError('NVMe proof for SCSI')), \
                mock.patch.object(header, '_ready_scsi', return_value=ready), \
                mock.patch.object(header.sysfs,
                    '_inventory_names', return_value=['holder'] if failure == 'holders' else []), \
                mock.patch.object(header, 'inspect_scsi', side_effect=[fresh, after]) as inspect, \
                mock.patch.object(native.process, 'run', return_value=dict(version=1, exit_code=0),
                    side_effect=TimeoutError('format reply lost') if failure == 'process-loss' else None) as run:
            if failure:
                self.assertRaises(exception.DeviceMutationConflict, native.initialize_scsi,
                    profile, kind, zero, {'cipher': None, 'key_size': None}, '6162')
                self.assertEqual(int(failure in ('process-loss', 'produced-signature')), run.call_count)
            else:
                result = native.initialize_scsi(profile, kind, zero, {'cipher': None, 'key_size': None}, '6162')
                self.assertEqual(dict(version=2, format=kind, header=after), result)
                self.assertEqual(2, inspect.call_count)
                run.assert_called_once_with(['/usr/sbin/cryptsetup', '--batch-mode', 'luksFormat',
                    '--type', kind, '--key-file=-', '/dev/sda'], value=b'6162', limit=4096,
                    status_codes=(0, 1, 2, 3, 4, 5))

    def test_scsi_initialization_keeps_v2_graph_and_formats_once(self):
        self.scsi_initialization_case()

    def test_scsi_luks2_initialization_checks_produced_signature(self):
        self.scsi_initialization_case('luks2')

    def test_scsi_initialization_rejects_stale_nonzero_v1_or_used_source(self):
        for failure in ('fresh-capacity', 'recognized', 'v1', 'holders'):
            self.scsi_initialization_case(failure=failure)

    def test_scsi_initialization_lost_reply_or_wrong_header_cannot_repeat(self):
        for failure in ('process-loss', 'produced-signature'):
            self.scsi_initialization_case(failure=failure)

    def test_initialization_requires_fresh_equal_zero_proof_before_one_fixed_format(self):
        import copy
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        ready = dict(version=1, source=dict(path='/dev/nvme4n2'), state=None)
        zero = dict(version=1, ready=ready, capacity=1 << 24, kind='zero_regions', signature=None, header=None,
                    offsets=[0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000, 0x80000, 0x100000, 0x200000, 0x400000])
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        after = dict(zero, kind='luks1', signature='luks1', header=OrdinaryLuksTest().parse(capacity=1 << 24), offsets=[])
        profile = self.candidate()
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(header, 'inspect', side_effect=[zero, after]), \
                mock.patch.object(native, '_unused'), \
                mock.patch.object(header, '_ready', return_value=ready), \
                mock.patch.object(native.process, 'run', return_value=dict(version=1, exit_code=0)) as run:
            result = native.initialize(profile, 'luks1', zero, {'cipher': 'aes-xts-plain64', 'key_size': 512}, '6162')
            self.assertEqual(after, result['header'])
            run.assert_called_once_with(['/usr/sbin/cryptsetup', '--batch-mode', 'luksFormat',
                '--type', 'luks1', '--key-file=-', '--cipher', 'aes-xts-plain64', '--key-size', '512', '/dev/nvme4n2'],
                value=b'6162', limit=4096, status_codes=(0, 1, 2, 3, 4, 5))
        changed = copy.deepcopy(zero); changed['capacity'] += 512
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(header, 'inspect', return_value=changed), \
                mock.patch.object(native, '_unused'), \
                mock.patch.object(native.process, 'run') as run:
            self.assertRaises(exception.DeviceMutationConflict, native.initialize,
                profile, 'luks1', zero, {'cipher': None, 'key_size': None}, '6162')
            run.assert_not_called()

    def test_format_readiness_rejects_any_current_raw_holder(self):
        import fixtures
        from pathlib import Path
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        node = Path(self.useFixture(fixtures.TempDir()).path)
        (node / 'holders').mkdir()
        ready = dict(version=1, source=dict(path='/dev/nvme4n2'),
                     node=dict(path=str(node)), md=None, state=None)
        with mock.patch.object(header, '_ready', return_value=ready):
            native._unused(ready)
            (node / 'holders/dm-foreign').write_text('')
            self.assertRaises(exception.DeviceMutationConflict, native._unused, ready)

    def test_new_luks2_never_reports_requested_type_from_unqualified_signature(self):
        from nova import exception
        from nova.privsep import ordinary_nvme_crypto as native, ordinary_nvme_header as header
        ready = dict(version=1, source=dict(path='/dev/nvme4n2'), state=None)
        zero = dict(version=1, ready=ready, capacity=1 << 24, kind='zero_regions', signature=None, header=None,
                    offsets=[0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000, 0x80000, 0x100000, 0x200000, 0x400000])
        after = dict(zero, kind='recognized_header', signature='other', offsets=[0])
        profile = self.candidate()
        with mock.patch.object(nova.privsep.sys_admin_pctxt, 'client_mode', False), \
                mock.patch.object(native.ordinary_crypt, '_supported'), \
                mock.patch.object(native.ordinary_crypt, '_binary', return_value=profile['binary']), \
                mock.patch.object(native, '_unused'), \
                mock.patch.object(header, 'inspect', side_effect=[zero, after]), \
                mock.patch.object(native.process, 'run', return_value=dict(version=1, exit_code=0)) as run:
            self.assertRaises(exception.DeviceMutationConflict, native.initialize,
                profile, 'luks2', zero, {'cipher': None, 'key_size': None}, '6162')
        self.assertEqual(1, run.call_count)
