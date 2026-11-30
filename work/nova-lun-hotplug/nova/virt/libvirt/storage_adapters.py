# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Invocation-owned adapters for the explicitly qualified storage helpers.

Installed synchronization, discovery and result decorators remain intact. An
unknown subcall poisons the retained invocation before library catches can
turn it into a retry, cleanup or apparently successful composite result.
"""
import copy
import inspect

from os_brick import encryptors
from os_brick.encryptors import luks
from os_brick.encryptors import nop
from os_brick.initiator import linuxscsi
from os_brick.initiator.connectors import fibre_channel
from os_brick.initiator.connectors import iscsi
from os_brick.privileged import rootwrap
from os_brick import utils as brick_utils
from oslo_concurrency import processutils

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_mutation
from nova import exception
from nova.privsep import libvirt as privileged
from nova import utils

from nova.virt.libvirt.mutation_native import OwnedHost as _OwnedHost
from nova.virt.libvirt import scsi_transport


# Compatibility names for existing ordinary consumers.
_Executor = scsi_transport._Executor
_StorageSCSI = scsi_transport._StorageSCSI
_WorkerProgress = scsi_transport._WorkerProgress
qualify_iscsi = scsi_transport.qualify_iscsi
qualify_fc = scsi_transport.qualify_fc
_readonly_connector_execute = scsi_transport._readonly_connector_execute
readonly_connector_properties = scsi_transport.readonly_connector_properties
connector_properties = scsi_transport.connector_properties
os = scsi_transport.os


def qualify_selected():
    scsi_transport.qualify_scsi()
    signatures = (
        (luks.LuksEncryptor.attach_volume, ('self', 'context', 'kwargs')),
        (luks.LuksEncryptor.detach_volume, ('self', 'kwargs')),
        (luks.LuksEncryptor._format_volume, ('self', 'passphrase', 'kwargs')),
        (luks.Luks2Encryptor._format_volume, ('self', 'passphrase', 'kwargs')),
        (luks.LuksEncryptor._format_luks_volume,
         ('self', 'passphrase', 'version', 'kwargs')),
    )
    for function, expected in signatures:
        if tuple(inspect.signature(function).parameters) != expected:
            raise exception.DeviceMutationUnsupported()


def qualify_extension():
    qualify_selected()
    signatures = (
        (
            iscsi.ISCSIConnector.extend_volume,
            ('self', 'connection_properties'),
        ),
        (
            fibre_channel.FibreChannelConnector.extend_volume,
            ('self', 'connection_properties'),
        ),
        (
            linuxscsi.LinuxSCSI.extend_volume,
            ('self', 'volume_paths', 'use_multipath'),
        ),
        (linuxscsi.LinuxSCSI._multipath_resize_map, ('self', 'dm_path')),
        (luks.LuksEncryptor.extend_volume, ('self', 'context', 'kwargs')),
    )
    for function, expected in signatures:
        if tuple(inspect.signature(function).parameters) != expected:
            raise exception.DeviceMutationUnsupported()


class _EncryptionExecutor(_Executor):
    """Keep installed LUKS helpers while replacing their unsafe probe seam."""

    def __init__(self, scope, execute):
        super().__init__(scope, execute)
        self._negative = {}
        self._selected = {}
        self._opened = set()
        self._formatted = set()
        self._existing = set()
        self._close_paths = {}
        self._mappings = {}

    def probe_native_header(self, path):
        if self._existing:
            # An existing external crypt mapping is decrypted data, not the
            # raw input qualified for QEMU's native LUKS formatting branch.
            self.scope.mark_incomplete()
            raise exception.DeviceMutationUnsupported()
        return self._probe(path)

    def _probe(self, path):
        proof = self.scope.native_call(privileged.probe_luks_header_regions,
                                        path)
        contract.exact(proof, ('version', 'device_id',
                       'result', 'read_offsets'))
        contract.exact(proof['device_id'], ('rdev', 'dev', 'ino'))
        if (proof['version'] != 1 or proof['result'] not in
                ('header_present', 'zero_regions') or
                self._selected.get(path) != proof['device_id']):
            self.scope.mark_incomplete()
            contract.conflict()
        if proof['result'] == 'zero_regions':
            if proof['read_offsets'] != [0, 0x4000, 0x8000, 0x10000, 0x20000,
                    0x40000, 0x80000, 0x100000, 0x200000, 0x400000]:
                self.scope.mark_incomplete()
                contract.conflict()
            previous = self._negative.get(path)
            if previous is not None and previous != proof['device_id']:
                self.scope.mark_incomplete()
                contract.conflict()
            self._negative[path] = proof['device_id']
        return proof['result']

    def __call__(self, *args, **kwargs):
        self.scope.check_native()
        if args[:2] == ('cryptsetup', 'resize'):
            names = [name for name, path in self._close_paths.items()
                     if path == args[-1] and name in self._existing]
            if len(names) != 1:
                contract.conflict()
            name = names[0]
            for before in (True, False):
                observed = self.scope.native_call(
                    privileged.inspect_encryption_mapping, args[-1], name)
                if observed != self._mappings[name]:
                    self.scope.mark_incomplete()
                    contract.conflict()
                if before:
                    result = super().__call__(*args, **kwargs)
            return result
        if args[:2] == ('cryptsetup', 'luksClose'):
            self.scope.require_removal()
            name = args[-1]
            path = self._close_paths.get(name)
            if path is None:
                contract.conflict()
            proof = self.scope.native_call(
                privileged.inspect_encryption_mapping, path, name)
            if (proof.get('version') != 1 or proof.get('kind') != 'crypt' or
                    (name in self._mappings and
                     self._mappings[name] != proof)):
                contract.conflict()
            # Wrong-device exit4 is ambiguous for this observed mapping. The
            # installed helper's idempotence exemption cannot settle our grant.
            kwargs['check_exit_code'] = [0]
            result = super().__call__(*args, **kwargs)
            self.scope.native_call(privileged.encryption_mapping_absent, name)
            return result
        if args[:2] == ('cryptsetup', 'isLuks'):
            # Never execute cryptsetup's automatic LUKS2 recovery probe.
            if self._probe(args[-1]) == 'header_present':
                return '', ''
            # Installed is_luks catches this deliberate negative *only after*
            # complete, identity-bound raw reads. It is not CLI exit inference.
            raise processutils.ProcessExecutionError(exit_code=1)
        if args[:2] == ('cryptsetup', 'status'):
            # Existing mapper-name qualification is added with its dedicated
            # identity/sysfs tests. A CLI exit cannot safely choose a name.
            raise exception.DeviceMutationUnsupported()
        if args[:2] == ('cryptsetup', 'luksOpen'):
            path = args[-2]
            if path in self._opened and path not in self._formatted:
                self.scope.mark_incomplete()
                contract.conflict()
            first = path not in self._opened
            self._opened.add(path)
            # Recheck the same selected raw identity even for the open after
            # a known successful format; it cannot inherit a replacement path.
            if args[-1] in self._existing:
                name = args[-1]
                observed = self.scope.native_call(
                    privileged.inspect_encryption_mapping,
                    self._close_paths[name], name)
                if observed != self._mappings[name]:
                    self.scope.mark_incomplete()
                    contract.conflict()
                header = None
            else:
                header = self._probe(path)
            negative = first and header == 'zero_regions'
            kwargs.update(attempts=1, raise_timeout=True)

            def open_once():
                try:
                    return self.execute(*args, **kwargs), None
                except processutils.ProcessExecutionError as exc:
                    if negative and exc.exit_code == 1:
                        # Header evidence already proved no supported LUKS
                        # header for this exact input. Preserve the installed
                        # no-header→format→open branch without a blind retry.
                        return None, exc
                    raise
            result, rejected = self.scope.native_call(open_once)
            if rejected is not None:
                raise rejected
            return result
        if args and args[0] == 'cryptsetup' and 'luksFormat' in args:
            path = args[-1]
            if (self._existing or path in self._formatted or
                    self._probe(path) != 'zero_regions'):
                self.scope.mark_incomplete()
                contract.conflict()
            result = super().__call__(*args, **kwargs)
            self._formatted.add(path)
            return result
        return super().__call__(*args, **kwargs)


def encryption_executor(scope, execute):
    storage_mutation.qualify_dependencies()
    return _EncryptionExecutor(scope, execute)


class _MappingObservation:
    def __init__(self, root_helper, connection_info,
                 keymgr, execute, **kwargs):
        self._mutation_executor = execute
        super().__init__(root_helper, connection_info, keymgr,
                         execute=execute, **kwargs)
        # Installed helpers use both the connector-selected symlink and its
        # resolved raw path. The first read cannot establish a new identity.
        execute._selected[self.dev_path] = copy.deepcopy(
            execute._selected[self.symlink_path])
        execute._close_paths[self.dev_name] = self.symlink_path

    def _is_crypt_device_available(self, dev_name):
        executor = self._mutation_executor
        proof = executor.scope.native_call(
            privileged.inspect_encryption_mapping, self.symlink_path, dev_name)
        contract.exact(proof, ('version', 'kind', 'device_id'))
        contract.exact(proof['device_id'], ('rdev', 'dev', 'ino'))
        if proof['version'] != 1 or proof['kind'] not in (
                'absent', 'multipath', 'crypt'):
            contract.conflict()
        previous = executor._selected.get(self.symlink_path)
        if previous is not None and previous != proof['device_id']:
            executor.scope.mark_incomplete()
            contract.conflict()
        executor._selected[self.symlink_path] = copy.deepcopy(
            proof['device_id'])
        if proof['kind'] == 'crypt':
            executor._existing.add(dev_name)
            executor._mappings[dev_name] = copy.deepcopy(proof)
            return True
        return False


class _LuksEncryptor(_MappingObservation, luks.LuksEncryptor):
    pass


class _Luks2Encryptor(_MappingObservation, luks.Luks2Encryptor):
    pass


class _PlainRemoval:
    def __init__(self, scope, connection_info, encryption):
        self.scope = scope
        self.intent = getattr(scope, 'plain_crypto', None)
        self.removed = False
        if (self.intent is None or self.intent['connection_info'] != connection_info or
                self.intent['encryption'] != encryption):
            contract.conflict()

    def detach_volume(self, **encryption):
        from nova.privsep import ordinary_crypt
        from nova.virt.libvirt import ordinary_storage
        scope, value = self.scope, self.intent
        scope.require_removal()
        if self.removed or encryption != value['encryption']:
            contract.conflict()
        if (scope.native_call(ordinary_storage.scsi_reference, value['connection_info']) != value['evidence'] or
                scope.native_call(ordinary_storage.scsi_reference, value['raw_ci']) != value['raw_evidence']):
            contract.conflict()
        if 'current_source' in value:
            if scope.native_call(ordinary_crypt.source_observation,
                    value['connection_info']['data']['device_path']) != value['current_source']:
                contract.conflict()
        elif scope.native_call(ordinary_crypt.inspect_link, value['publication']) != value['link']:
            contract.conflict()
        result = scope.native_call(ordinary_crypt.remove_plain, value['profile'], value['mapping'])
        if (result != dict(outcome='removed', mapping=value['mapping']) or
                scope.native_call(ordinary_storage.scsi_reference, value['raw_ci']) != value['raw_evidence']):
            contract.conflict()
        self.removed = True
        scope.record_plain_removal(result)


def validate_encryption(encryption):
    if not isinstance(encryption, dict):
        raise exception.DeviceMutationUnsupported()
    if not encryption:
        return
    provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
        encryption.get('provider'), encryption.get('provider'))
    if (encryption.get('control_location', '').lower() != 'front-end' or
            provider not in (encryptors.LUKS, encryptors.LUKS2) or
            not isinstance(encryption.get('encryption_key_id'), str)):
        raise exception.DeviceMutationUnsupported()


def volume_encryptor(scope, connection_info, encryption, keymgr):
    if (not isinstance(encryption, dict) or set(encryption) - {
            'provider', 'control_location', 'encryption_key_id', 'cipher',
            'key_size'}):
        raise exception.DeviceMutationUnsupported()
    provider = encryption.get('provider')
    location = encryption.get('control_location')
    if ((provider is not None and not isinstance(provider, str)) or
            (location is not None and not isinstance(location, str))):
        raise exception.DeviceMutationUnsupported()
    provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
        provider, provider)
    # This is the external selector. Native secret handling and Nova's native
    # LUKS attach precedence have already run in the actual driver consumer.
    # Use the fixed installed built-in directly, never import a supplied class.
    if (not location or location.lower() != 'front-end' or provider is None or
            provider == 'os_brick.encryptors.nop.NoOpEncryptor'):
        scope.check_native()
        return nop.NoOpEncryptor(utils.get_root_helper(), connection_info,
                                 keymgr, **encryption)
    if provider == 'plain':
        return _PlainRemoval(scope, connection_info, encryption)
    if provider not in (encryptors.LUKS, encryptors.LUKS2):
        raise exception.DeviceMutationUnsupported()
    cls = _LuksEncryptor if provider == encryptors.LUKS else _Luks2Encryptor
    return cls(utils.get_root_helper(), connection_info, keymgr,
        execute=encryption_executor(scope, rootwrap.execute), **encryption)


class _OrdinaryConnection:
    """Ordinary incoming and encryption extensions to the shared SCSI core."""

    def _incoming_call(self):
        from nova.virt.libvirt import ordinary_scoped_attach
        return ordinary_scoped_attach.current_call(self._mutation_scope)

    def _prepare_disconnect(self, props, info):
        scope = self._mutation_scope
        symlink = None
        plain = getattr(scope, 'plain_crypto', None)
        if plain is not None:
            from nova.virt.libvirt import ordinary_storage
            if (scope.require_plain_removal() != plain or
                    props != plain['connection_info']['data'] or
                    info not in (None, plain['connection_info']['data'])):
                contract.conflict()
            if scope.native_call(ordinary_storage.scsi_reference, plain['raw_ci']) != plain['raw_evidence']:
                contract.conflict()
            props['device_path'] = plain['raw_ci']['data']['device_path']
            if info:
                info['device_path'] = props['device_path']
            props['encrypted'] = False
            if plain['publication'] is not None:
                symlink = plain['publication']['link']
        elif props.get('encrypted'):
            selected = brick_utils.get_dev_path(props, info)
            original = brick_utils._device_path_from_symlink(selected)
            if not isinstance(selected, str) or not isinstance(original, str):
                raise exception.DeviceMutationUnsupported()
            if selected != original:
                symlink = selected
                props['device_path'] = original
                if info:
                    info['path'] = original
            # Keep installed synchronization/decorators, but the owned seam
            # handles the custom encrypted link strictly inside their lock.
            props['encrypted'] = False
        return props, info, symlink

    def _unlink_disconnect(self):
        scope = self._mutation_scope
        from nova.virt.libvirt.ordinary_nvme_swap import _AdapterScope
        plain = getattr(scope, 'plain_crypto', None)
        if type(scope) is _AdapterScope:
            scope.unlink_ordinary_scsi_publication(self._disconnect_symlink)
        elif plain is not None:
            from nova.privsep import ordinary_crypt
            scope.require_plain_removal()
            result = scope.native_call(ordinary_crypt.unlink_plain,
                self._disconnect_symlink, plain['link'])
            if result != {'state': 'absent'}:
                contract.conflict()
        else:
            scope.native_call(rootwrap.unlink_root, self._disconnect_symlink)


class _ISCSIConnector(_OrdinaryConnection, scsi_transport._ISCSIConnector):
    pass


class _FCConnector(_OrdinaryConnection, scsi_transport._FCConnector):
    pass


def iscsi_connector(scope, root_helper, *, execute, use_multipath,
                    device_scan_attempts, enforce_multipath=False):
    qualify_iscsi()
    return _ISCSIConnector(scope, root_helper, execute=_Executor(scope,
        execute),
        use_multipath=use_multipath, device_scan_attempts=device_scan_attempts,
        enforce_multipath=enforce_multipath, transport='default')


def fc_connector(scope, root_helper, *, execute, use_multipath,
                 device_scan_attempts, enforce_multipath=False):
    qualify_fc()
    return _FCConnector(scope, root_helper, execute=_Executor(scope, execute),
        use_multipath=use_multipath, device_scan_attempts=device_scan_attempts,
        enforce_multipath=enforce_multipath)


class CinderAPI:
    _mutations = {
    'attachment_update': 'attachment_update_once',
    'attachment_complete': 'attachment_complete_once',
    'attachment_delete': 'attachment_delete_once',
    'initialize_connection': 'initialize_connection_once',
    'terminate_connection': 'terminate_connection_once',
    'migrate_volume_completion': 'migrate_volume_completion_once',
    'attach': 'attach_once',
     'detach': 'detach_once'}
    _reads = frozenset(('get', 'check_availability_zone',
                        'get_volume_encryption_metadata', 'attachment_get',
                        'get_snapshot'))

    def __init__(self, api, scope):
        self._api, self._scope = api, scope

    def __getattr__(self, name):
        if name == 'get_volume_encryption_metadata':
            plain = getattr(self._scope, 'plain_crypto', None)
            if plain is not None:
                def captured(context, volume_id):
                    self._scope.check_native()
                    if volume_id != plain['volume_id']:
                        contract.conflict()
                    return copy.deepcopy(plain['encryption'])
                return captured
        if name in self._mutations:
            def invoke(*args, **kwargs):
                from nova.virt.libvirt.ordinary_scoped_attach import current_call
                incoming = current_call(self._scope)
                if incoming is not None:
                    incoming.before_cinder(self, name, args, kwargs)
                from nova.virt.libvirt.ordinary_detach_connector import current_call as detach_call
                detach = detach_call(self._scope)
                if detach is not None:
                    detach.before_cinder(self, name, args, kwargs)
                if name in ('attachment_delete',
                            'terminate_connection', 'detach'):
                    self._scope.require_removal()
                    cleanup = getattr(self._scope, 'require_storage_cleanup', None)
                    if cleanup is not None:
                        cleanup()
                result = self._scope.native_call(
                    getattr(self._api, self._mutations[name]), *args, **kwargs)
                if incoming is not None:
                    incoming.after_cinder(self, name, args, kwargs)
                if detach is not None:
                    detach.after_cinder(name)
                return result
            return invoke
        if name in self._reads:
            return getattr(self._api, name)
        raise exception.DeviceMutationUnsupported()


def volume_driver(host, scope, connection_info):
    protocol = connection_info.get('driver_volume_type')
    if protocol == 'nvmeof':
        from nova.virt.libvirt import ordinary_scoped_attach
        from nova.virt.libvirt.volume import nvme
        incoming = ordinary_scoped_attach.current_call(scope)
        if (incoming is None or not getattr(incoming, '_nvme_context_active', False) or
                connection_info is not incoming.connection or
                host is not ordinary_scoped_attach.require_driver(scope).owned_host):
            raise exception.DeviceMutationUnsupported()
        incoming._continuation_record()
        result = nvme.LibvirtNVMEVolumeDriver(host)
        if getattr(incoming, '_connecting', False):
            incoming.bind_volume_driver(result, host, connection_info)
        else:
            result.host = ordinary_scoped_attach.ConfigHost(incoming)
        return result
    if protocol == 'nfs':
        from nova.virt.libvirt.volume import nfs
        from nova.virt.libvirt import ordinary_scoped_attach, ordinary_nfs_attach
        incoming = ordinary_scoped_attach.current_call(scope)
        if incoming is not None:
            return ordinary_nfs_attach.volume_driver(host, incoming, connection_info)
        record = scope.snapshot
        state = record['phases'].get('compute_volume_detach')
        if (record['kind'] != 'volume_detach' or state is None or
                'ordinary_nfs_mount' not in state['intent']['arguments']):
            raise exception.DeviceMutationUnsupported()
        class OwnedNfs(nfs.LibvirtNFSVolumeDriver):
            def connect_volume(self, *args, **kwargs):
                raise exception.DeviceMutationUnsupported()

            def disconnect_volume(self, ci, instance, force=False, mutation_scope=None):
                if force or mutation_scope is not None:
                    contract.conflict()
                scope.require_removal()
                if scope.nfs_mount['version'] in (2, 3):
                    return scope._nfs_swap_detach.disconnect(ci, instance, self)
                return super().disconnect_volume(ci, instance, mutation_scope=scope)
        return OwnedNfs(host)
    result = scsi_transport._volume_driver(
        host, scope, connection_info, iscsi_connector, fc_connector)
    from nova.virt.libvirt import ordinary_scoped_attach
    incoming = ordinary_scoped_attach.current_call(scope)
    if incoming is not None and getattr(incoming, '_connecting', False):
        incoming.bind_volume_driver(result, host, connection_info)
    elif incoming is not None and getattr(incoming, '_scsi_permit', None) is not None:
        if (connection_info is not incoming.connection or
                host is not ordinary_scoped_attach.require_driver(scope).owned_host):
            contract.conflict()
        incoming._continuation_record()
        result.host = ordinary_scoped_attach.ConfigHost(incoming)
    return result


def extension_volume_driver(host, scope, connection_info):
    """Finite PVS extension helper selection; no ordinary-record dependency.

    The PVS consumer validates and seals source/encryption/target first.
    NFS/RBD helpers only report backing size; libvirt verifies guest capacity.
    Native FC/iSCSI callers keep the independent volume_driver factory.
    """
    protocol = connection_info.get('driver_volume_type')
    if protocol in ('nfs', 'rbd'):
        from nova.virt.libvirt.volume import nfs
        from nova.virt.libvirt.volume import net
        return (nfs.LibvirtNFSVolumeDriver(host) if protocol == 'nfs' else
                net.LibvirtNetVolumeDriver(host))
    return volume_driver(host, scope, connection_info)


def driver_for_attach(driver, scope):
    from nova.virt.libvirt import driver as libvirt_driver
    storage_mutation.qualify_dependencies()
    if type(driver) is not libvirt_driver.LibvirtDriver:
        raise exception.DeviceMutationUnsupported()
    result = copy.copy(driver)
    result._storage_mutation_scope = scope
    result._host = _OwnedHost(scope, driver._host)
    result._volume_api = CinderAPI(driver._volume_api, scope)
    result.volume_drivers = {}
    from nova.compute import lun_startup, lun_target, ordinary_scoped_attach
    # Source and destination startup grants retain their original lifetime;
    # neither is an ordinary incoming attachment with a snapshot.
    if (type(scope) not in (lun_startup.Invocation, lun_target.TargetInvocation)
            and ordinary_scoped_attach.marked(scope.snapshot)):
        from nova.virt.libvirt import ordinary_scoped_attach as incoming
        incoming.bind_driver(driver, result, scope)
    return result


def driver_for_detach(driver, scope):
    return driver_for_attach(driver, scope)


def driver_for_swap(driver, scope):
    return driver_for_attach(driver, scope)


def driver_for_snapshot(driver, scope):
    return driver_for_attach(driver, scope)


def driver_for_extend(driver, scope):
    result = driver_for_attach(driver, scope)
    result._pvs_resize_scope = scope
    return result
