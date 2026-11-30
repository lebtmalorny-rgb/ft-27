# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Real private permit and owner-only metadata boundaries, fake native peers."""
import contextlib
import copy

from types import SimpleNamespace
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids
from nova import context, test
from nova.compute import lun_startup, volume_secret_contract
from nova.tests import fixtures as nova_fixtures
from nova.tests.fixtures import libvirt as fakelibvirt


class UpperCryptoTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.useFixture(nova_fixtures.LibvirtFixture())
        import fixtures
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path, group='oslo_concurrency')

    def fixture(self, action='connect', multipath_id=None):
        from nova.virt.libvirt import driver, host, ordinary_nvme_guard
        from nova.compute import ordinary_nvme_legacy
        native = object.__new__(driver.LibvirtDriver); native._host = object.__new__(host.Host)
        scope = lun_startup.Invocation(None, dict(token_id=uuids.grant, phase='legacy_nvme_connect'), {})
        instance = SimpleNamespace(uuid=uuids.instance, project_id='project')
        ci = dict(driver_volume_type='nvmeof', serial=uuids.volume,
                  data=dict(encrypted=True, device_path='/dev/nvme4n2', target_nqn='nqn.test:volume',
                      host_nqn='nqn.test:host', vol_uuid=uuids.namespace, portals=[['192.0.2.70', '4420', 'tcp']]))
        if multipath_id is not None: ci['data']['multipath_id'] = multipath_id
        arguments = {'connect': {}, 'disconnect': dict(force=False, destroy_secrets=True),
                     'extend': dict(requested_bytes=1 << 24)}[action]
        scope.intent = dict(request=ordinary_nvme_legacy.request(
            action, instance.uuid, instance.project_id, uuids.cell, ci, arguments))
        permit = ordinary_nvme_guard.LegacyPermit(SimpleNamespace(native_host=native._host),
            scope, instance, ci, action)
        secret = mock.Mock()
        secret.UUIDString.return_value = uuids.secret
        secret.usageType.return_value = fakelibvirt.VIR_SECRET_USAGE_TYPE_VOLUME
        secret.usageID.return_value = uuids.volume
        secret.XMLDesc.return_value = volume_secret_contract.secret_xml(uuids.secret, uuids.volume)
        secret.undefine.return_value = 0
        connection = mock.Mock()
        connection.secretLookupByUsage.return_value = secret
        connection.secretLookupByUUIDString.return_value = secret
        self.stub_out('nova.virt.libvirt.host.Host.get_connection', lambda host: connection)
        native._volume_api = mock.Mock()
        return native, scope, instance, ci, permit, secret, connection

    @contextlib.contextmanager
    def extend_fixture(self, encrypted=True, state=1):
        from nova.virt.libvirt import guest, ordinary_nvme_crypto as crypto, ordinary_nvme_native as native
        from nova.privsep import ordinary_nvme_header as header
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        driver, scope, instance, ci, permit, secret, connection = self.fixture('extend')
        ci['data']['encrypted'] = encrypted
        permit.inputs = [copy.deepcopy(ci)]
        size = 1 << 24
        effects = []
        domain = mock.Mock()
        domain.UUIDString.return_value = instance.uuid
        domain.ID.return_value = 7
        domain.info.return_value = [state, 0, 0, 0, 0]
        domain.XMLDesc.return_value = (
            '<domain><devices><disk type="block" device="disk">'
            '<source dev="/dev/nvme4n2"/><target dev="vdb" bus="virtio"/>'
            '<serial>' + uuids.volume + '</serial></disk></devices></domain>')
        domain.blockResize.side_effect = lambda *args, **kwargs: effects.append(('qemu', args, kwargs))
        selected = guest.Guest(domain)
        metadata = dict(provider='luks', control_location='back-end', encryption_key_id=uuids.key)
        def get_metadata(*args):
            self.assertEqual(1, scope._workers)
            effects.append('metadata')
            return metadata
        driver._volume_api.get_volume_encryption_metadata.side_effect = get_metadata
        ready = dict(version=1, source=dict(path='/dev/nvme4n2'), node={}, md=None, state=None)
        proof = dict(version=1, ready=ready, capacity=size, kind='luks1', signature='luks1',
            header=OrdinaryLuksTest().parse(capacity=size), offsets=[])
        with mock.patch.object(driver._host, 'get_guest', return_value=selected), \
                mock.patch.object(header, 'ready', return_value=ready), \
                mock.patch.object(header, 'inspect', return_value=proof) as inspect, \
                mock.patch.object(driver, '_get_volume_encryptor', side_effect=AssertionError('opaque encryptor')), \
                mock.patch('nova.virt.images.privileged_qemu_img_info', side_effect=AssertionError('qemu-img')):
            def run():
                result = native._ExtendedResult(scope, ci['data'], size, '/dev/nvme4n2')
                permit.extended(driver._host, instance, ci, result)
                return crypto.extend_guest(driver, context.get_admin_context(), instance, ci, permit, result)
            yield SimpleNamespace(run=run, driver=driver, scope=scope, instance=instance, ci=ci,
                permit=permit, domain=domain, effects=effects, proof=proof, inspect=inspect,
                metadata=metadata, size=size)

    def test_native_extend_tracks_actual_guest_block_resize_after_public_header(self):
        with self.extend_fixture() as f:
            f.scope.run(f.run)
            self.assertEqual(['metadata', ('qemu', ('/dev/nvme4n2', f.size - 4096 * 512),
                {'flags': fakelibvirt.VIR_DOMAIN_BLOCK_RESIZE_BYTES})], f.effects)
            self.assertEqual(2, f.inspect.call_count)

    def test_unencrypted_and_stopped_extend_preserve_guest_branch(self):
        for encrypted, state in ((False, 1), (True, 5)):
            with self.extend_fixture(encrypted, state) as f:
                f.scope.run(f.run)
                f.inspect.assert_not_called()
                f.driver._volume_api.get_volume_encryption_metadata.assert_not_called()
                self.assertEqual(1 if state == 1 else 0, f.domain.blockResize.call_count)

    def test_extend_header_capacity_guest_drift_and_lost_qemu_stop_progress(self):
        from nova import exception
        from nova.virt.libvirt import ordinary_nvme_native as native
        for failure in ('capacity', 'guest', 'disk', 'qemu'):
            with self.extend_fixture() as f:
                expected = exception.DeviceMutationConflict
                if failure == 'capacity': f.proof['capacity'] -= 512
                elif failure == 'guest': f.domain.ID.side_effect = [7, 8]
                elif failure == 'disk':
                    original = f.domain.XMLDesc.return_value
                    f.domain.XMLDesc.side_effect = [original, original.replace('vdb', 'vdc')]
                else:
                    f.domain.blockResize.side_effect = RuntimeError('PRIVATE-CANARY')
                    expected = native.Uncertain
                error = self.assertRaises(expected, f.scope.run, f.run)
                self.assertNotIn('PRIVATE-CANARY', str(error))
                self.assertEqual(int(failure == 'qemu'), f.domain.blockResize.call_count)
                self.assertTrue(f.scope.uncertain)

    @contextlib.contextmanager
    def external_extend_fixture(self, kind='luks2'):
        from os_brick import utils
        from nova.virt.libvirt import guest, driver as module, ordinary_nvme_crypto as crypto, ordinary_nvme_native as native
        from nova.privsep import ordinary_nvme_crypto as privileged
        from nova.tests.unit.privsep.test_ordinary_nvme_crypto import TypedLegacyCryptoTest
        driver, scope, instance, ci, permit, secret, connection = self.fixture('extend', multipath_id='crypt-test')
        with TypedLegacyCryptoTest().resize_fixture(kind) as p:
            link = utils._symlink_name_from_device_path(p.path)
            ci['data']['device_path'] = link
            permit.inputs = [copy.deepcopy(ci)]
            metadata = dict(provider='luks2', control_location='front-end',
                encryption_key_id=uuids.key, cipher='aes-xts-plain64', key_size=512)
            effects = []
            def fetch_metadata(*args):
                self.assertEqual(1, scope._workers); effects.append('metadata'); return metadata
            driver._volume_api.get_volume_encryption_metadata.side_effect = fetch_metadata
            key = mock.Mock(id=uuids.key); key.get_encoded.return_value = b'abc'
            backend = mock.Mock()
            def fetch_key(*args):
                self.assertEqual(1, scope._workers); effects.append('key'); return key
            backend.get.side_effect = fetch_key
            domain = mock.Mock()
            domain.UUIDString.return_value = instance.uuid; domain.ID.return_value = 7
            domain.info.return_value = [1, 0, 0, 0, 0]
            domain.XMLDesc.return_value = ('<domain><devices><disk type="block" device="disk">'
                '<source dev="' + link + '"/><target dev="vdb" bus="virtio"/><serial>' +
                uuids.volume + '</serial></disk></devices></domain>')
            domain.blockResize.side_effect = lambda *a, **kw: effects.append(('qemu', a, kw))
            node = dict(number=[253, 0])
            paths = dict(source=dict(device=node), candidates=[dict(device=None), dict(device=node), dict(device=None)])
            with mock.patch.object(driver._host, 'get_guest', return_value=guest.Guest(domain)), \
                    mock.patch.object(module.key_manager, 'API', return_value=backend), \
                    mock.patch.object(privileged, 'candidate', return_value=p.profile), \
                    mock.patch.object(privileged, 'paths', return_value=paths), \
                    mock.patch.object(privileged, 'execute', return_value=dict(version=1, exit_code=0)), \
                    mock.patch.object(driver, '_get_volume_encryptor', side_effect=AssertionError('opaque encryptor')):
                original = p.runner.side_effect
                def process(argv, **kwargs):
                    self.assertGreater(scope._workers, 1)
                    if 'resize' in argv: effects.append('resize')
                    return original(argv, **kwargs)
                p.runner.side_effect = process
                def run():
                    result = native._ExtendedResult(scope, ci['data'], p.capacity, p.path)
                    permit.extended(driver._host, instance, ci, result)
                    return crypto.extend_guest(driver, context.get_admin_context(), instance, ci, permit, result)
                yield SimpleNamespace(run=run, scope=scope, domain=domain, effects=effects,
                    native=p, metadata=metadata, backend=backend, driver=driver, permit=permit)

    def test_external_extend_actual_owner_key_fixed_privsep_and_qemu_order(self):
        for kind in ('luks1', 'luks2'):
            with self.external_extend_fixture(kind) as f:
                f.scope.run(f.run)
                self.assertEqual(['metadata', 'key', 'resize'], f.effects[:3])
                self.assertEqual(('qemu', (f.native.path.replace('/dev/md/array',
                    '/dev/disk/by-id/os-brick+dev+md+array'), f.native.target * 512),
                    {'flags': fakelibvirt.VIR_DOMAIN_BLOCK_RESIZE_BYTES}), f.effects[3])
                self.assertEqual(4, len(f.effects))
                f.backend.get.assert_called_once()

    def test_external_extend_lost_resize_and_post_resize_drift_never_reach_qemu(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        for failure in ('lost', 'drift'):
            with self.external_extend_fixture() as f:
                original = f.native.runner.side_effect
                def run(argv, **kwargs):
                    if 'resize' in argv and failure == 'lost':
                        raise RuntimeError('PRIVATE-616263-CANARY')
                    result = original(argv, **kwargs)
                    if 'resize' in argv: f.native.current['binding']['raw']['number'] = [9, 128]
                    return result
                f.native.runner.side_effect = run
                error = self.assertRaises(native.Uncertain, f.scope.run, f.run)
                self.assertNotIn('616263', str(error))
                self.assertTrue(f.scope.uncertain)
                f.domain.blockResize.assert_not_called()

    def test_retained_native_secret_precedes_unused_metadata_and_key_reads(self):
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto
        driver, scope, instance, ci, permit, secret, connection = self.fixture()
        with mock.patch.object(driver, '_get_volume_encryption', side_effect=AssertionError('unused Cinder')), \
                mock.patch.object(driver, '_get_volume_encryptor', side_effect=AssertionError('unused encryptor')):
            scope.run(lambda: crypto.attach(driver, context.get_admin_context(), instance, ci, None, permit))
        connection.secretDefineXML.assert_not_called()
        secret.setValue.assert_not_called()
        secret.value.assert_not_called()

    def test_external_noop_metadata_fetch_is_actual_getter_on_original_owner(self):
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto
        driver, scope, instance, ci, permit, secret, connection = self.fixture()
        connection.secretLookupByUsage.side_effect = fakelibvirt.make_libvirtError(
            fakelibvirt.libvirtError, 'absent', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        def metadata(context, volume):
            self.assertEqual(1, scope._workers)
            self.assertEqual(uuids.volume, volume)
            return dict(provider='luks2', control_location='back-end', encryption_key_id=uuids.key)
        driver._volume_api.get_volume_encryption_metadata.side_effect = metadata
        with mock.patch.object(driver, '_get_volume_encryptor', side_effect=AssertionError('unused factory')):
            scope.run(lambda: crypto.attach(driver, context.get_admin_context(), instance, ci, None, permit))
        driver._volume_api.get_volume_encryption_metadata.assert_called_once()
        connection.secretDefineXML.assert_not_called()

    def test_native_removal_has_strict_identity_and_no_unused_metadata(self):
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto
        for destroy in (False, True):
            driver, scope, instance, ci, permit, secret, connection = self.fixture('disconnect')
            with mock.patch.object(driver, '_get_volume_encryption', side_effect=AssertionError('unused Cinder')):
                scope.run(lambda: crypto.detach(driver, context.get_admin_context(), instance,
                    ci, None, permit, destroy_secrets=destroy))
            self.assertEqual(int(destroy), secret.undefine.call_count)
            secret.value.assert_not_called()

    def test_lost_native_secret_removal_is_sticky_and_never_retried(self):
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto, ordinary_nvme_native as native
        driver, scope, instance, ci, permit, secret, connection = self.fixture('disconnect')
        secret.undefine.side_effect = RuntimeError('PRIVATE-ERROR-CANARY')
        error = self.assertRaises(native.Uncertain, scope.run,
            lambda: crypto.detach(driver, context.get_admin_context(), instance, ci, None, permit))
        self.assertNotIn('PRIVATE-ERROR-CANARY', str(error))
        self.assertEqual(1, secret.undefine.call_count)
        self.assertTrue(scope.uncertain)
        driver._volume_api.get_volume_encryption_metadata.assert_not_called()

    def test_external_close_preserves_legacy_name_precedence_and_settled_four(self):
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto
        from nova.privsep import ordinary_nvme_crypto as privileged
        for provider in ('plain', 'luks2', 'os_brick.encryptors.luks.Luks2Encryptor'):
            driver, scope, instance, ci, permit, secret, connection = self.fixture('disconnect', multipath_id='distinct-wwn')
            connection.secretLookupByUsage.side_effect = fakelibvirt.make_libvirtError(
                fakelibvirt.libvirtError, 'absent', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
            node = dict(number=[253, 2])
            snapshot = dict(version=1, source=dict(device=node), candidates=[
                dict(device=node), dict(device=node), dict(device=None)])
            commands = []
            def execute(profile, request, passphrase=None):
                commands.append((request['action'], request['name']))
                self.assertIsNone(passphrase)
                return dict(version=1, exit_code=4 if request['action'] == 'close' else 0)
            with mock.patch.object(privileged, 'candidate', return_value={'version': 1}), \
                    mock.patch.object(privileged, 'paths', return_value=snapshot), \
                    mock.patch.object(privileged, 'mapping', return_value=dict(mapping=node)), \
                    mock.patch.object(privileged, 'execute', side_effect=execute), \
                    mock.patch.object(privileged, 'close', side_effect=lambda profile, kind, name, binding: execute(profile, dict(action='close', name=name))):
                scope.run(lambda: crypto.detach(driver, context.get_admin_context(), instance,
                    ci, dict(provider=provider, control_location='front-end'), permit))
            self.assertEqual([('status', 'nvme4n2'), ('close', 'nvme4n2')], commands)
            secret.undefine.assert_not_called()

    def test_external_close_lost_status_never_reaches_close_or_next_candidate(self):
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto, ordinary_nvme_native as native
        from nova.privsep import ordinary_nvme_crypto as privileged
        driver, scope, instance, ci, permit, secret, connection = self.fixture('disconnect')
        connection.secretLookupByUsage.side_effect = fakelibvirt.make_libvirtError(
            fakelibvirt.libvirtError, 'absent', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        node = dict(number=[253, 2])
        snapshot = dict(version=1, source=dict(device=node), candidates=[dict(device=node), dict(device=None)])
        with mock.patch.object(privileged, 'candidate', return_value={'version': 1}), \
                mock.patch.object(privileged, 'paths', create=True, return_value=snapshot), \
                mock.patch.object(privileged, 'execute', side_effect=RuntimeError('PRIVATE-CANARY')) as execute:
            self.assertRaises(native.Uncertain, scope.run, lambda: crypto.detach(driver,
                context.get_admin_context(), instance, ci,
                dict(provider='plain', control_location='front-end'), permit))
        self.assertEqual(1, execute.call_count)
        self.assertTrue(scope.uncertain)

    def test_default_foreign_mapping_refuses_before_close_even_with_same_dev_t(self):
        from nova import exception
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto
        from nova.privsep import ordinary_nvme_crypto as privileged
        from nova.virt.libvirt import ordinary_nvme_native as native
        driver, scope, instance, ci, permit, secret, connection = self.fixture('disconnect')
        connection.secretLookupByUsage.side_effect = fakelibvirt.make_libvirtError(
            fakelibvirt.libvirtError, 'absent', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        node = dict(number=[253, 2])
        snapshot = dict(version=1, source=dict(device=node), candidates=[dict(device=None), dict(device=node)])
        with mock.patch.object(privileged, 'candidate', return_value={'version': 1}), \
                mock.patch.object(privileged, 'paths', return_value=snapshot), \
                mock.patch.object(privileged, 'mapping', create=True, side_effect=exception.DeviceMutationConflict()), \
                mock.patch.object(privileged, 'execute', return_value=dict(version=1, exit_code=0)) as execute:
            self.assertRaises(native.Uncertain, scope.run, lambda: crypto.detach(driver,
                context.get_admin_context(), instance, ci,
                dict(provider='plain', control_location='front-end'), permit))
        execute.assert_not_called()

    def test_missing_volume_id_actual_metadata_getter_is_keyfree_noop(self):
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto, ordinary_nvme_guard
        driver, scope, instance, ci, unused, secret, connection = self.fixture()
        ci.pop('serial')
        permit = ordinary_nvme_guard.LegacyPermit(SimpleNamespace(native_host=driver._host),
            scope, instance, ci, 'connect')
        scope.run(lambda: crypto.attach(driver, context.get_admin_context(), instance, ci, None, permit))
        connection.secretLookupByUsage.assert_not_called()
        driver._volume_api.get_volume_encryption_metadata.assert_not_called()
        connection.secretDefineXML.assert_not_called()


    def connect_selected(self, driver, scope, instance, ci, permit):
        import copy
        from os_brick.initiator.connectors import nvmeof
        from nova.virt.libvirt import ordinary_nvme_native as native
        connector = object.__new__(nvmeof.NVMeOFConnector)
        connector._root_helper = 'fixed-test-helper'
        connector.check_multipath = lambda data: None
        connector._execute = lambda *args, **kwargs: ('', '')
        connector._linuxscsi = SimpleNamespace(_execute=connector._execute)
        connector._connect_target = lambda target: '/dev/nvme4n2'
        before = copy.deepcopy(ci)
        with mock.patch.object(nvmeof.Target, 'set_portals_controllers'), \
                mock.patch.object(nvmeof.priv_rootwrap, 'link_root'):
            result = native.call(scope, connector, 'connect', before['data'])
        ci['data']['device_path'] = result['path']
        permit.connected(driver._host, instance, before, ci, result)

    @contextlib.contextmanager
    def native_new_fixture(self):
        from lxml import etree
        from nova.virt.libvirt import driver as module, ordinary_nvme_crypto as crypto
        from nova.privsep import ordinary_nvme_header as header
        driver, scope, instance, ci, permit, secret, connection = self.fixture()
        absent = fakelibvirt.make_libvirtError(fakelibvirt.libvirtError, 'absent',
                                             error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        state, effects = {}, []
        def lookup(*args):
            if not state: raise absent
            return secret
        connection.secretLookupByUsage.side_effect = lookup
        connection.secretLookupByUUIDString.side_effect = lookup
        def define(xml):
            effects.append('define')
            state['xml'] = xml
            secret.UUIDString.return_value = etree.fromstring(xml.encode()).findtext('uuid')
            secret.XMLDesc.return_value = xml
            return secret
        connection.secretDefineXML.side_effect = define
        secret.setValue.side_effect = lambda value: effects.append(('value', value)) or 0
        metadata = dict(provider='luks', control_location='back-end', encryption_key_id=uuids.key)
        driver._volume_api.get_volume_encryption_metadata.return_value = metadata
        key = mock.Mock(id=uuids.key); key.get_encoded.return_value = b'private-key'
        backend = mock.Mock()
        def fetch(*args):
            self.assertEqual(1, scope._workers)
            return key
        backend.get.side_effect = fetch
        ready = dict(version=1, source=dict(path='/dev/nvme4n2'), node={}, md=None, state=None)
        from nova.tests.unit.privsep.test_ordinary_luks import OrdinaryLuksTest
        fields = OrdinaryLuksTest().parse(capacity=1 << 24, encryption=metadata)
        proof = dict(version=1, ready=ready, capacity=1 << 24, kind='luks1', signature='luks1', header=fields, offsets=[])
        with mock.patch.object(module.key_manager, 'API', return_value=backend), \
                mock.patch.object(header, 'ready', return_value=ready), \
                mock.patch.object(header, 'inspect', return_value=proof):
            def run():
                self.connect_selected(driver, scope, instance, ci, permit)
                crypto.attach(driver, context.get_admin_context(), instance, ci, None, permit)
            yield SimpleNamespace(run=run, scope=scope, driver=driver, instance=instance, ci=ci, permit=permit, connection=connection,
                secret=secret, backend=backend, key=key, effects=effects, proof=proof,
                state=state, absent=absent, define=define)


    def test_native_new_actual_private_connection_separate_define_and_value(self):
        with self.native_new_fixture() as f:
            f.scope.run(f.run)
        self.assertEqual(['define', ('value', b'private-key'.hex())], f.effects)
        self.assertNotEqual(uuids.secret, f.secret.UUIDString.return_value)
        f.secret.value.assert_not_called(); f.secret.undefine.assert_not_called()
        f.driver._volume_api.get_volume_encryption_metadata.assert_called_once()

    def test_native_new_lost_define_or_value_is_sticky_without_cleanup(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        for stage in ('define', 'value'):
            with self.native_new_fixture() as f:
                if stage == 'define':
                    def lost(xml):
                        f.define(xml)
                        raise RuntimeError('PRIVATE-KEY-CANARY')
                    f.connection.secretDefineXML.side_effect = lost
                else:
                    f.secret.setValue.side_effect = RuntimeError('PRIVATE-KEY-CANARY')
                error = self.assertRaises(native.Uncertain, f.scope.run, f.run)
            self.assertNotIn('PRIVATE-KEY-CANARY', str(error))
            self.assertTrue(f.scope.uncertain)
            self.assertEqual(1, f.connection.secretDefineXML.call_count)
            self.assertEqual(int(stage == 'value'), f.secret.setValue.call_count)
            f.secret.undefine.assert_not_called()

    def test_native_new_collision_key_error_and_changed_header_never_define(self):
        from nova import exception
        from nova.virt.libvirt import ordinary_nvme_native as native
        from nova.privsep import ordinary_nvme_header as header
        for failure in ('uuid_collision', 'usage_collision', 'key_error', 'header_change'):
            with self.native_new_fixture() as f:
                expected = exception.DeviceMutationConflict
                if failure == 'uuid_collision':
                    f.connection.secretLookupByUUIDString.side_effect = None
                    f.connection.secretLookupByUUIDString.return_value = f.secret
                elif failure == 'usage_collision':
                    f.connection.secretLookupByUsage.side_effect = [f.absent, f.secret]
                elif failure == 'key_error':
                    f.backend.get.side_effect = RuntimeError('PRIVATE-KEY-CANARY')
                    expected = native.Uncertain
                else:
                    import copy
                    changed = copy.deepcopy(f.proof); changed['capacity'] += 512
                    header.inspect.side_effect = [f.proof, changed]
                error = self.assertRaises(expected, f.scope.run, f.run)
            self.assertNotIn('PRIVATE-KEY-CANARY', str(error))
            f.connection.secretDefineXML.assert_not_called()
            f.secret.setValue.assert_not_called(); f.secret.undefine.assert_not_called()

    @contextlib.contextmanager
    def external_fixture(self, kind='luks2'):
        from os_brick import utils
        from nova.virt.libvirt import driver as module, ordinary_nvme_crypto as crypto
        from nova.privsep import ordinary_nvme_crypto as privileged, ordinary_nvme_header as header
        driver, scope, instance, ci, permit, secret, connection = self.fixture()
        connection.secretLookupByUsage.side_effect = fakelibvirt.make_libvirtError(
            fakelibvirt.libvirtError, 'absent', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        metadata = dict(provider=kind, control_location='front-end', encryption_key_id=uuids.key)
        driver._volume_api.get_volume_encryption_metadata.return_value = metadata
        key = mock.Mock(id=uuids.key); key.get_encoded.return_value = b'private-key'
        backend = mock.Mock()
        def fetch(*args):
            self.assertEqual(1, scope._workers)
            return key
        backend.get.side_effect = fetch
        raw = '/dev/nvme4n2'; link = utils._symlink_name_from_device_path(raw)
        device = dict(number=[8, 2], dev=1, ino=2, mode=0o60600)
        ready = dict(version=1, source=dict(path=raw, resolved=raw, device=device), node={}, md=None, state=None)
        before = dict(path=link, resolved=raw, device=device, source=dict(target=raw, mode=0o120777))
        snapshot = dict(version=1, source=before, candidates=[dict(device=None), dict(device=None)])
        binding = dict(version=1, format=kind, mapping=dict(name='crypt-' + link.rsplit('/', 1)[1], number=[253, 0]),
                       raw=dict(number=[8, 2]), table=dict(segments=[dict(cipher='aes-xts-plain64', key_size=512)]))
        proof = dict(version=1, ready=ready, capacity=1 << 24, kind='recognized_header', signature='luks2', header=None, offsets=[0])
        effects = []
        def opened(profile, request, expected, passphrase):
            self.assertEqual(b'private-key'.hex(), passphrase)
            self.assertEqual(raw, request['path'])
            effects.append('open')
            return binding
        absent = dict(path=link, resolved=link, source=None, device=None)
        after = dict(path=link, resolved='/dev/dm-0', source=dict(target='/dev/mapper/' + binding['mapping']['name'], mode=0o120777),
                     device=dict(number=[253, 0]))
        with mock.patch.object(module.key_manager, 'API', return_value=backend), \
                mock.patch.object(header, 'ready', return_value=ready), \
                mock.patch.object(header, 'inspect', return_value=proof) as inspect, \
                mock.patch.object(privileged, 'candidate', return_value={'version': 1}), \
                mock.patch.object(privileged, 'paths', return_value=snapshot), \
                mock.patch.object(privileged, 'mapping', return_value=None), \
                mock.patch.object(privileged, 'open_mapping', side_effect=opened) as opened_call, \
                mock.patch.object(privileged, 'unlink_link', side_effect=lambda *args: effects.append('unlink') or absent) as unlink, \
                mock.patch.object(privileged, 'publish_link', side_effect=lambda *args: effects.append('publish') or after) as publish:
            def run():
                self.connect_selected(driver, scope, instance, ci, permit)
                crypto.attach(driver, context.get_admin_context(), instance, ci, None, permit)
            yield SimpleNamespace(run=run, scope=scope, effects=effects, ci=ci, link=link,
                opened=opened_call, unlink=unlink, publish=publish, inspect=inspect, proof=proof,
                connection=connection, secret=secret, metadata=metadata, driver=driver,
                instance=instance, permit=permit, binding=binding)

    def test_external_luks2_and_plain_publish_only_after_confirmed_open(self):
        for kind in ('luks2', 'plain'):
            with self.external_fixture(kind) as f:
                f.scope.run(f.run)
            self.assertEqual(['open', 'unlink', 'publish'], f.effects)
            self.assertEqual(f.link, f.ci['data']['device_path'])
            self.assertEqual(int(kind == 'luks2') * 2, f.inspect.call_count)
            f.connection.secretDefineXML.assert_not_called()

    def test_external_lost_open_or_unlink_never_publishes_or_cleans(self):
        from nova.virt.libvirt import ordinary_nvme_native as native
        for stage in ('open', 'unlink'):
            with self.external_fixture() as f:
                leaf = f.opened if stage == 'open' else f.unlink
                leaf.side_effect = RuntimeError('PRIVATE-KEY-CANARY')
                error = self.assertRaises(native.Uncertain, f.scope.run, f.run)
            self.assertNotIn('PRIVATE-KEY-CANARY', str(error))
            self.assertTrue(f.scope.uncertain)
            f.publish.assert_not_called()
            if stage == 'open': f.unlink.assert_not_called()
            f.secret.undefine.assert_not_called()

    def test_false_encrypted_marker_cannot_enable_explicit_frontend_crypto(self):
        from nova import exception
        from nova.virt.libvirt import ordinary_nvme_crypto as crypto, ordinary_nvme_guard
        from nova.privsep import ordinary_nvme_crypto as privileged
        driver, scope, instance, ci, unused, secret, connection = self.fixture()
        ci['data']['encrypted'] = False
        permit = ordinary_nvme_guard.LegacyPermit(SimpleNamespace(native_host=driver._host), scope, instance, ci, 'connect')
        connection.secretLookupByUsage.side_effect = fakelibvirt.make_libvirtError(
            fakelibvirt.libvirtError, 'absent', error_code=fakelibvirt.VIR_ERR_NO_SECRET)
        with mock.patch.object(privileged, 'candidate') as candidate:
            self.assertRaises(exception.DeviceMutationConflict, scope.run,
                lambda: crypto.attach(driver, context.get_admin_context(), instance, ci,
                    dict(provider='luks2', control_location='front-end', encryption_key_id=uuids.key), permit))
        candidate.assert_not_called()
        driver._volume_api.get_volume_encryption_metadata.assert_not_called()
        connection.secretDefineXML.assert_not_called()


    def test_native_initialization_requires_live_origin_and_matching_sealed_audit(self):
        import copy
        from nova import exception
        from nova.compute import ordinary_nvme_legacy
        from nova.privsep import ordinary_nvme_crypto as privileged, ordinary_nvme_header as header
        from nova.virt.libvirt import ordinary_nvme_initialization as origin
        for authorized in (True, False):
            with self.native_new_fixture() as f:
                produced = copy.deepcopy(f.proof)
                zero = dict(produced, kind='zero_regions', signature=None, header=None,
                    offsets=[0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000, 0x80000, 0x100000, 0x200000, 0x400000])
                current = {'proof': zero}
                header.inspect.side_effect = lambda *args: copy.deepcopy(current['proof'])
                def initialize(profile, kind, before, options, value):
                    self.assertEqual('luks1', kind)
                    self.assertEqual(zero, before)
                    self.assertEqual({'cipher': None, 'key_size': None}, options)
                    f.effects.append('format')
                    current['proof'] = produced
                    return dict(version=1, format='luks1', header=copy.deepcopy(produced))
                with origin.Initialization(f.driver, f.instance, [f.ci], 'initial_build') as initial, \
                        mock.patch.object(privileged, 'candidate', return_value={'version': 1}), \
                        mock.patch.object(privileged, 'initialize', side_effect=initialize) as format_call:
                    claim = initial.claim(f.driver, f.instance, f.ci)
                    claim.bind(f.driver, f.instance, f.ci, f.scope)
                    f.permit.initialization = claim
                    arguments = dict(initialization=claim.audit()) if authorized else {}
                    f.scope.intent = dict(version=1, action='connect', request=ordinary_nvme_legacy.request(
                        'connect', f.instance.uuid, f.instance.project_id, uuids.cell, f.ci, arguments))
                    if authorized:
                        f.scope.run(f.run)
                        self.assertEqual(['format', 'define', ('value', b'private-key'.hex())], f.effects)
                        self.assertTrue(claim.formatted)
                    else:
                        self.assertRaises(exception.DeviceMutationConflict, f.scope.run, f.run)
                        format_call.assert_not_called()
                        f.connection.secretDefineXML.assert_not_called()
                        self.assertFalse(claim.formatted)

    def test_external_initial_luks2_requires_produced_signature_and_mapping_kind(self):
        import copy
        from nova import exception
        from nova.compute import ordinary_nvme_legacy
        from nova.privsep import ordinary_nvme_crypto as privileged
        from nova.virt.libvirt import ordinary_nvme_initialization as origin
        from nova.virt.libvirt import ordinary_nvme_native as native
        for failure in (None, 'signature', 'mapping', 'lost_format', 'old_audit'):
            with self.external_fixture() as f:
                produced = copy.deepcopy(f.proof)
                zero = dict(produced, kind='zero_regions', signature=None, header=None,
                    offsets=[0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000, 0x80000, 0x100000, 0x200000, 0x400000])
                current = {'proof': zero}
                f.inspect.side_effect = lambda *args: copy.deepcopy(current['proof'])
                def initialize(profile, kind, before, options, value):
                    self.assertEqual('luks2', kind)
                    self.assertEqual(zero, before)
                    f.effects.append('format')
                    if failure == 'lost_format': raise RuntimeError('PRIVATE-KEY-CANARY')
                    current['proof'] = copy.deepcopy(produced)
                    if failure == 'signature': current['proof']['signature'] = 'other'
                    return dict(version=1, format='luks2', header=copy.deepcopy(current['proof']))
                if failure == 'mapping': f.binding['format'] = 'luks1'
                with origin.Initialization(f.driver, f.instance, [f.ci], 'attach') as initial, \
                        mock.patch.object(privileged, 'initialize', side_effect=initialize) as format_call:
                    claim = initial.claim(f.driver, f.instance, f.ci)
                    claim.bind(f.driver, f.instance, f.ci, f.scope)
                    f.permit.initialization = claim
                    arguments = {} if failure == 'old_audit' else dict(initialization=claim.audit())
                    f.scope.intent = dict(version=1, action='connect', request=ordinary_nvme_legacy.request(
                        'connect', f.instance.uuid, f.instance.project_id, uuids.cell, f.ci, arguments))
                    if failure is None:
                        f.scope.run(f.run)
                        self.assertEqual(['format', 'open', 'unlink', 'publish'], f.effects)
                    else:
                        expected = native.Uncertain if failure == 'lost_format' else exception.DeviceMutationConflict
                        error = self.assertRaises(expected, f.scope.run, f.run)
                        self.assertNotIn('PRIVATE-KEY-CANARY', str(error))
                        f.unlink.assert_not_called(); f.publish.assert_not_called()
                        if failure != 'mapping': f.opened.assert_not_called()
                        if failure == 'old_audit': format_call.assert_not_called()
                    self.assertEqual(failure != 'old_audit', claim.formatted)

    def test_actual_libvirt_owned_resume_connect_uses_private_upper_crypto(self):
        import copy
        from os_brick.initiator.connectors import nvmeof
        from nova.virt.libvirt import ordinary_nvme_guard
        from nova.virt.libvirt.volume import nvme
        with self.native_new_fixture() as f:
            f.scope.session = SimpleNamespace(record={'instance_uuid': f.instance.uuid})
            guard = SimpleNamespace(native_host=f.driver._host)
            permit = ordinary_nvme_guard.Permit(guard, f.scope, [dict(connection_info=copy.deepcopy(f.ci))])
            f.scope._ordinary_nvme_permit = permit
            f.instance._startup_invocation = f.scope
            connector = object.__new__(nvmeof.NVMeOFConnector)
            connector._root_helper = 'fixed-test-helper'
            connector.check_multipath = lambda data: None
            connector._execute = lambda *args, **kwargs: ('', '')
            connector._linuxscsi = SimpleNamespace(_execute=connector._execute)
            connector._connect_target = lambda target: '/dev/nvme4n2'
            volume = object.__new__(nvme.LibvirtNVMEVolumeDriver)
            volume.host, volume.connector = f.driver._host, connector
            with mock.patch.object(f.driver, '_get_volume_driver', return_value=volume), \
                    mock.patch.object(f.driver, '_attach_encryptor', side_effect=AssertionError('unowned legacy crypto')) as legacy, \
                    mock.patch.object(nvmeof.Target, 'set_portals_controllers'), \
                    mock.patch.object(nvmeof.priv_rootwrap, 'link_root'):
                def run():
                    f.driver._connect_volume(context.get_admin_context(), f.ci, f.instance)
                    self.assertEqual('/dev/nvme4n2', permit.realization(f.driver._host, f.instance, f.ci))
                f.scope.run(run)
            legacy.assert_not_called()
            self.assertEqual(['define', ('value', b'private-key'.hex())], f.effects)

    def test_actual_owned_disconnect_checks_secret_before_private_transport(self):
        import copy
        from nova.virt.libvirt import ordinary_nvme_guard, ordinary_nvme_native as native
        from nova.virt.libvirt.volume import nvme
        for lost in (False, True):
            driver, scope, instance, ci, unused, secret, connection = self.fixture('disconnect')
            scope.session = SimpleNamespace(record={'instance_uuid': instance.uuid})
            permit = ordinary_nvme_guard.Permit(SimpleNamespace(native_host=driver._host),
                scope, [dict(connection_info=copy.deepcopy(ci))])
            scope._ordinary_nvme_permit = permit
            instance._startup_invocation = scope
            volume = object.__new__(nvme.LibvirtNVMEVolumeDriver)
            volume.host, volume.connector = driver._host, object()
            effects = []
            def remove():
                effects.append('secret')
                if lost: raise RuntimeError('PRIVATE-SECRET-CANARY')
                return 0
            secret.undefine.side_effect = remove
            with mock.patch.object(driver, '_get_volume_driver', return_value=volume), \
                    mock.patch.object(driver, '_detach_encryptor', side_effect=AssertionError('unowned legacy crypto')) as legacy, \
                    mock.patch.object(native, 'call', side_effect=lambda *args, **kwargs: effects.append('transport')):
                run = lambda: scope.run(lambda: driver._disconnect_volume(context.get_admin_context(), ci, instance))
                if lost:
                    self.assertRaises(native.Uncertain, run)
                    self.assertEqual(['secret'], effects)
                else:
                    run()
                    self.assertEqual(['secret', 'transport'], effects)
            legacy.assert_not_called()
            driver._volume_api.get_volume_encryption_metadata.assert_not_called()
