# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Confined public LUKS2 projection; synthetic sensitive values only."""
import copy
import contextlib
import concurrent.futures
import fixtures
from unittest import mock
import json

from nova import exception
from nova import test


class OrdinaryCryptTest(test.NoDBTestCase):
    def metadata(self):
        return dict(keyslots={'0': dict(type='luks2', key_size=64,
            kdf=dict(type='argon2id', time=4, memory=1048576, cpus=4,
                     salt='CANARY-SALT'),
            af=dict(type='luks1', stripes=4000, hash='sha256'),
            area=dict(type='raw', offset='32768', size='258048',
                      encryption='aes-xts-plain64', key_size=64))},
            tokens={}, segments={'0': dict(type='crypt', offset='16777216',
                size='dynamic', iv_tweak='0', encryption='aes-xts-plain64',
                sector_size=4096)},
            digests={'0': dict(type='pbkdf2', keyslots=['0'], segments=['0'],
                hash='sha256', iterations=1000, salt='CANARY-DIGEST-SALT',
                digest='CANARY-DIGEST')},
            config=dict(json_size='12288', keyslots_size='16744448'))

    def project(self, value=None):
        from nova.privsep import ordinary_crypt
        return ordinary_crypt.public_luks2(
            json.dumps(self.metadata() if value is None else value),
            '11111111-1111-1111-1111-111111111111', 32 * 1024 * 1024,
            dict(cipher='aes-xts-plain64', key_size=512))

    def test_projection_keeps_public_relationships_without_sensitive_fields(self):
        value = self.project()
        self.assertEqual((2, 512, 32768, 32768, 4096),
            (value['version'], value['key_size'], value['offset'],
             value['sectors'], value['sector_size']))
        self.assertEqual([dict(id='0', keyslots=['0'], segments=['0'])],
                         value['digests'])
        self.assertNotIn('CANARY', repr(value))
        self.assertNotIn('salt', repr(value))
        self.assertNotIn('kdf', repr(value))

    def test_unsupported_activation_shapes_refuse_without_payload(self):
        variants = []
        value = self.metadata(); value['tokens']['0'] = dict(type='CANARY-TOKEN')
        variants.append(value)
        value = self.metadata(); value['config']['requirements'] = dict(
            mandatory=['online-reencrypt'])
        variants.append(value)
        for key, extra in (('integrity', {'type': 'hmac-sha256'}),
                           ('type', 'hw-opal-crypt'), ('flags', ['backup-final'])):
            value = self.metadata(); value['segments']['0'][key] = extra
            variants.append(value)
        value = self.metadata(); value['segments']['1'] = copy.deepcopy(
            value['segments']['0']); variants.append(value)
        for value in variants:
            error = self.assertRaises(exception.DeviceMutationConflict,
                                      self.project, value)
            self.assertNotIn('CANARY', str(error))

    def test_broken_slot_digest_capacity_and_metadata_refuse(self):
        for section, key, value in (
                ('digests', 'keyslots', ['9']), ('digests', 'segments', []),
                ('keyslots', 'key_size', 32), ('keyslots', 'priority', 0),
                ('segments', 'offset', '999999999999'),
                ('segments', 'sector_size', 8192)):
            data = self.metadata(); data[section]['0'][key] = value
            self.assertRaises(exception.DeviceMutationConflict, self.project, data)

    def test_duplicate_and_malformed_sensitive_json_have_fixed_safe_errors(self):
        from nova.privsep import ordinary_crypt
        for raw in ('{"CANARY":', '{"tokens":{},"tokens":{"CANARY":1}}'):
            error = self.assertRaises(exception.DeviceMutationConflict,
                ordinary_crypt.public_luks2, raw,
                '11111111-1111-1111-1111-111111111111', 33554432, {})
            self.assertNotIn('CANARY', str(error))
            self.assertTrue(error.__suppress_context__)

    def test_profile_and_observer_use_fixed_readonly_commands(self):
        from nova.privsep import ordinary_crypt
        binary = dict(path='/usr/sbin/cryptsetup', dev=1, ino=2, size=3,
                      mtime_ns=4, ctime_ns=5, sha256='a' * 64)
        identity = dict(kind='block', source='/dev/raw', path='/dev/raw',
            identity=dict(dev=1, ino=2, rdev=8), number=[8, 0], capacity=33554432)
        check = mock.Mock()
        @contextlib.contextmanager
        def resource(path, kind):
            self.assertEqual(('/dev/raw', 'block'), (path, kind))
            yield identity, check
        help_text = b'cryptsetup 2.7.0 flags: UDEV BLKID KEYRING\n'
        with mock.patch.object(ordinary_crypt, '_binary', return_value=binary), \
             mock.patch.object(ordinary_crypt, '_resource', side_effect=resource), \
             mock.patch.object(ordinary_crypt.process, 'run', side_effect=[
                help_text, json.dumps(self.metadata()).encode(),
                b'11111111-1111-1111-1111-111111111111\n']) as execute:
            profile = ordinary_crypt._profile('luks2')
            result = ordinary_crypt._observe('/dev/raw', 'block', {}, profile)
        self.assertEqual(2, result['header']['version'])
        self.assertNotIn('CANARY', repr(result))
        calls = [call.args[0] for call in execute.call_args_list]
        self.assertEqual([
            ['/usr/sbin/cryptsetup', '--help'],
            ['/usr/sbin/cryptsetup', '--disable-locks', '--type', 'luks2',
             'luksDump', '--dump-json-metadata', '/dev/raw'],
            ['/usr/sbin/cryptsetup', '--disable-locks', '--type', 'luks2',
             'luksUUID', '/dev/raw']], calls)
        self.assertTrue(all(not call.kwargs.get('value')
                            for call in execute.call_args_list))
        check.assert_called()

    def test_binary_drift_refuses_before_metadata_command(self):
        from nova.privsep import ordinary_crypt
        binary = dict(path='/usr/sbin/cryptsetup', dev=1, ino=2, size=3,
                      mtime_ns=4, ctime_ns=5, sha256='a' * 64)
        with mock.patch.object(ordinary_crypt, '_binary', return_value=binary), \
             mock.patch.object(ordinary_crypt.process, 'run', return_value=
                b'cryptsetup 2.7.0 flags: UDEV\n'):
            profile = ordinary_crypt._profile('luks2')
        with mock.patch.object(ordinary_crypt, '_binary', return_value=dict(
                binary, ino=9)), mock.patch.object(ordinary_crypt.process, 'run') as run:
            self.assertRaises(exception.DeviceMutationConflict,
                ordinary_crypt._observe, '/dev/raw', 'block', {}, profile)
        run.assert_not_called()

    def open_peer(self):
        from nova.privsep import ordinary_crypt
        profile = dict(version=1, native_version='2.7.0', kind='luks2',
            binary=dict(path='/usr/sbin/cryptsetup', dev=1, ino=2, size=3,
                        mtime_ns=4, ctime_ns=5, sha256='a' * 64), defaults=None)
        resource = dict(kind='block', source='/dev/raw', path='/dev/raw',
            identity=dict(dev=1, ino=2, rdev=8), number=[8, 0], capacity=33554432,
            header=self.project())
        public = ordinary_crypt.contract.publication('/dev/raw')
        return profile, resource, public

    def test_luks2_open_uses_exact_flags_and_stdin_only_once(self):
        from nova.privsep import ordinary_crypt
        profile, resource, public = self.open_peer()
        with mock.patch.object(ordinary_crypt, '_binary', return_value=profile['binary']), \
             mock.patch.object(ordinary_crypt, '_observe', return_value=resource), \
             mock.patch.object(ordinary_crypt, '_mapping_absent', return_value=True) as absent, \
             mock.patch.object(ordinary_crypt, '_mapping_identity', return_value=dict(
                 name=public['name'], uuid=ordinary_crypt.contract.mapping_uuid('luks2',
                 public['name'], resource['header']['uuid']), number=[253, 0])), \
             mock.patch.object(ordinary_crypt.process, 'run', return_value=b'') as run:
            result = ordinary_crypt._open(profile, resource, public, {}, '616263')
        self.assertEqual(dict(outcome='opened', name=public['name'], number=[253, 0],
            uuid=ordinary_crypt.contract.mapping_uuid('luks2', public['name'],
                resource['header']['uuid'])), result)
        absent.assert_called_once_with(public['name'], result['uuid'], '/sys')
        run.assert_called_once_with(['/usr/sbin/cryptsetup', 'open', '--type',
            'luks2', '--key-file=-', '--tries', '1', '--batch-mode', '--disable-locks',
            '--disable-external-tokens', '--disable-keyring', '/dev/raw', public['name']],
            value=b'616263', limit=4096)

    def test_actual_privsep_dispatch_and_error_reply_do_not_expose_key(self):
        from oslo_privsep import comm
        from oslo_privsep import daemon
        import nova.privsep
        from nova.privsep import ordinary_crypt
        profile, resource, public = self.open_peer()
        key = '61626363616e617279'
        log = self.useFixture(fixtures.FakeLogger('oslo_privsep.daemon', level=10))
        server = object.__new__(daemon.Daemon)
        server.context = nova.privsep.sys_admin_pctxt
        server.channel = mock.Mock()
        with mock.patch.object(server.context, 'client_mode', False), \
             mock.patch.object(ordinary_crypt, '_supported'), \
             mock.patch.object(ordinary_crypt, '_binary', return_value=profile['binary']), \
             mock.patch.object(ordinary_crypt, '_observe', return_value=resource), \
             mock.patch.object(ordinary_crypt, '_mapping_absent', return_value=True), \
             mock.patch.object(ordinary_crypt.process, 'run', side_effect=RuntimeError(key)):
            reply = server._process_cmd(1, comm.Message.CALL,
                'nova.privsep.ordinary_crypt.open_mapping',
                (profile, resource, public, {}, key), {})
        future = concurrent.futures.Future(); future.set_result(reply)
        server._create_done_callback(1)(future)
        self.assertEqual(comm.Message.ERR.value, reply[0])
        self.assertNotIn(key, repr(reply))
        self.assertNotIn(key, log.output)
        self.assertNotIn(key, repr(server.channel.send.call_args))

    def test_plain_observation_uses_compiled_hash_without_header_command(self):
        from nova.privsep import ordinary_crypt
        profile, resource, publication = self.open_peer()
        profile.update(kind='plain', defaults=dict(cipher='aes-cbc-essiv:sha256',
                                                   key_size=256, hash='ripemd160'))
        resource.pop('header')
        @contextlib.contextmanager
        def opened(path, kind):
            yield resource, mock.Mock()
        with mock.patch.object(ordinary_crypt, '_binary', return_value=profile['binary']), \
             mock.patch.object(ordinary_crypt, '_resource', side_effect=opened), \
             mock.patch.object(ordinary_crypt.process, 'run') as run:
            value = ordinary_crypt._observe('/dev/raw', 'block',
                dict(cipher='aes-xts-plain64', key_size=512), profile)
        run.assert_not_called()
        self.assertNotIn('header', value)
        self.assertEqual(dict(cipher='aes-xts-plain64', key_size=512, hash='ripemd160',
            offset=0, iv_offset=0, sector_size=512, sectors=65536), value['policy'])

    def test_plain_open_preserves_create_order_and_compiled_hash(self):
        from nova.privsep import ordinary_crypt
        profile, resource, publication = self.open_peer()
        profile.update(kind='plain', defaults=dict(cipher='aes-xts-plain64',
                                                   key_size=512, hash='ripemd160'))
        resource.pop('header')
        resource['policy'] = dict(profile['defaults'], offset=0, iv_offset=0,
                                  sector_size=512, sectors=65536)
        identity = dict(name=publication['name'], number=[253, 0],
            uuid=ordinary_crypt.contract.mapping_uuid('plain', publication['name']))
        with mock.patch.object(ordinary_crypt, '_binary', return_value=profile['binary']), \
             mock.patch.object(ordinary_crypt, '_observe', return_value=resource), \
             mock.patch.object(ordinary_crypt, '_mapping_absent', return_value=True), \
             mock.patch.object(ordinary_crypt, '_mapping_identity', return_value=identity), \
             mock.patch.object(ordinary_crypt.process, 'run', return_value=b'') as run:
            value = ordinary_crypt._open(profile, resource, publication, {}, '616263')
        self.assertEqual(dict(identity, outcome='opened'), value)
        run.assert_called_once_with(['/usr/sbin/cryptsetup', 'create', '--key-file=-',
            '--cipher', 'aes-xts-plain64', '--key-size', '512', '--hash', 'ripemd160',
            '--batch-mode', publication['name'], '/dev/raw'], value=b'616263', limit=4096)

    def test_mapping_inventory_rejects_same_uuid_under_different_full_name(self):
        from pathlib import Path
        from nova.privsep import ordinary_crypt
        root = Path(self.useFixture(fixtures.TempDir()).path)
        node = root / 'class/block/dm-0'
        (node / 'dm').mkdir(parents=True)
        (node / 'dm/name').write_text('other-full-name')
        (node / 'dm/uuid').write_text('CRYPT-LUKS2-collision')
        (node / 'dev').write_text('253:0')
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_crypt._mapping_absent, 'requested-full-name', 'CRYPT-LUKS2-collision', root)
        self.assertRaises(exception.DeviceMutationConflict,
            ordinary_crypt._mapping_identity, 'requested-full-name', 'CRYPT-LUKS2-collision', root)
        (node / 'dm/name').write_text('requested-full-name')
        self.assertEqual(dict(name='requested-full-name', uuid='CRYPT-LUKS2-collision',
                              number=[253, 0]), ordinary_crypt._mapping_identity(
                                  'requested-full-name', 'CRYPT-LUKS2-collision', root))

    def test_plain_remove_rechecks_exact_identity_and_requires_absence(self):
        from nova.privsep import ordinary_crypt
        profile, resource, publication = self.open_peer()
        profile.update(kind='plain', defaults=dict(cipher='aes-xts-plain64',
                                                   key_size=512, hash='ripemd160'))
        identity = dict(name=publication['name'], number=[253, 0],
            uuid=ordinary_crypt.contract.mapping_uuid('plain', publication['name']))
        with mock.patch.object(ordinary_crypt, '_binary', return_value=profile['binary']), \
             mock.patch.object(ordinary_crypt, '_mapping_identity', return_value=identity), \
             mock.patch.object(ordinary_crypt, '_mapping_absent', return_value=True) as absent, \
             mock.patch.object(ordinary_crypt.process, 'run', return_value=b'') as run:
            self.assertEqual(dict(outcome='removed', mapping=identity),
                             ordinary_crypt._remove_plain(profile, identity))
        run.assert_called_once_with(['/usr/sbin/cryptsetup', 'remove', identity['name']],
                                    value=b'', limit=4096)
        absent.assert_called_once_with(identity['name'], identity['uuid'], '/sys')

    def test_existing_plain_name_is_selected_by_number_not_creation_alias(self):
        from nova.privsep import ordinary_crypt
        item = dict(name='legacy-wwn', uuid='CRYPT-PLAIN-legacy-wwn', number=[253, 7])
        with mock.patch.object(ordinary_crypt, '_mapping_inventory', return_value=[item]):
            self.assertEqual(item, ordinary_crypt._mapping_for_number([253, 7], item['uuid'], '/sys'))
        collision = dict(item, name='different-name', number=[253, 8])
        with mock.patch.object(ordinary_crypt, '_mapping_inventory', return_value=[item, collision]):
            self.assertRaises(exception.DeviceMutationConflict,
                ordinary_crypt._mapping_for_number, [253, 7], item['uuid'], '/sys')

    def test_existing_source_observation_binds_symlink_and_resolved_number(self):
        import stat
        from types import SimpleNamespace
        from nova.privsep import ordinary_crypt
        link = SimpleNamespace(st_mode=stat.S_IFLNK, st_dev=2, st_ino=9, st_rdev=0)
        device = SimpleNamespace(st_mode=stat.S_IFBLK, st_dev=2, st_ino=10,
                                  st_rdev=ordinary_crypt.os.makedev(5, 7))
        with mock.patch.object(ordinary_crypt.os, 'lstat', return_value=link), \
             mock.patch.object(ordinary_crypt.os, 'stat', return_value=device), \
             mock.patch.object(ordinary_crypt.os, 'readlink', return_value='../dm-7'), \
             mock.patch.object(ordinary_crypt.os.path, 'realpath', return_value='/dev/dm-7'):
            value = ordinary_crypt._source_observation('/dev/old-link')
        self.assertEqual(dict(source='/dev/old-link', kind='symlink', dev=2, ino=9,
            target='../dm-7', resolved='/dev/dm-7', number=[5, 7]), value)
