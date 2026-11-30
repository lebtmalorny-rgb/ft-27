# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0


"""Qualified owned FC/iSCSI transport, without ordinary backend engines."""
import copy
import inspect
import os
import platform
import sys

from eventlet import patcher
from os_brick.initiator import connector as brick_connector
from os_brick.initiator import linuxscsi
from os_brick.initiator.connectors import base
from os_brick.initiator.connectors import fibre_channel
from os_brick.initiator.connectors import iscsi
from os_brick.privileged import rootwrap
from os_brick import utils as brick_utils

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_dependencies
import nova.conf
from nova import exception
from nova.privsep import libvirt as privileged
from nova import utils
from nova.virt.libvirt.mutation_native import OwnedHelper as _OwnedHelper


def qualify_scsi():
    qualify_iscsi()
    qualify_fc()
    if nova.conf.CONF.libvirt.iscsi_iface not in (None, '', 'default'):
        raise exception.DeviceMutationUnsupported()
    signatures = (
        (linuxscsi.LinuxSCSI.remove_connection,
         ('self', 'devices_names', 'force', 'exc', 'path_used',
             'was_multipath')),
        (linuxscsi.LinuxSCSI.remove_scsi_device,
         ('self', 'device', 'force', 'exc', 'flush')),
        (linuxscsi.LinuxSCSI.is_multipath_running, ('root_helper', 'execute')),
        (brick_utils._device_path_from_symlink, ('symlink',)),
    )
    for function, expected in signatures:
        if tuple(inspect.signature(function).parameters) != expected:
            raise exception.DeviceMutationUnsupported()


def qualify_iscsi():
    storage_dependencies.qualify_dependencies()
    if brick_connector.get_connector_mapping().get('ISCSI') != (
            'os_brick.initiator.connectors.iscsi.ISCSIConnector'):
        raise exception.DeviceMutationUnsupported()
    signatures = {
        'connect_volume': ('self', 'connection_properties'),
        '_connect_single_volume': ('self', 'connection_properties'),
        '_connect_multipath_volume': ('self', 'connection_properties'),
        '_connect_vol': ('self', 'rescans', 'props', 'data'),
        '_connect_to_iscsi_portal_unsafe': ('self', 'connection_properties'),
        '_cleanup_connection': ('self', 'connection_properties',
            'ips_iqns_luns', 'force', 'ignore_errors', 'device_info',
            'is_disconnect_call'),
        'disconnect_volume': ('self', 'connection_properties', 'device_info',
                               'force', 'ignore_errors'),
        '_get_connection_devices': ('self', 'connection_properties',
                                     'ips_iqns_luns', 'is_disconnect_call'),
        '_run_iscsiadm': ('self', 'connection_properties', 'iscsi_command',
                          'kwargs'),
    }
    for name, expected in signatures.items():
        if tuple(inspect.signature(getattr(iscsi.ISCSIConnector,
                                           name)).parameters) != expected:
            raise exception.DeviceMutationUnsupported()


class _Executor:
    def __init__(self, scope, execute):
        self.scope = scope
        self.execute = execute

    def __call__(self, *args, **kwargs):
        # The qualified rootwrap executor accepts these per-request controls.
        # Callers' accepted definite exit statuses remain unchanged.
        kwargs.update(attempts=1, raise_timeout=True)

        return self.scope.native_call(self.execute, *args, **kwargs)


class _StorageSCSI(linuxscsi.LinuxSCSI):
    def __init__(self, scope, root_helper, execute):
        self._mutation_scope = scope
        super().__init__(root_helper, execute=execute)

    def multipath_resize_map(self, dm_path):
        # Installed public method retries an ambiguous daemon timeout. Keep
        # the actual one-shot primitive under the same owned executor.
        return self._mutation_scope.native_call(self._multipath_resize_map,
                                                dm_path)

    def is_multipath_running(self, root_helper=None, execute=None):
        return super().is_multipath_running(
            root_helper=root_helper or self._root_helper,
            execute=execute or self._execute)

    def _remove_scsi_symlinks(self, devices_names):
        # The installed finally path must not run after an ambiguous removal;
        # its no_errors=True unlink would also hide an unknown unlink result.
        self._mutation_scope.check_native()
        devices = {'/dev/' + name for name in devices_names}
        links = [path for path in linuxscsi.glob.glob('/dev/disk/by-id/scsi-*')
                 if os.path.realpath(path) in devices]
        if links:
            self._mutation_scope.native_call(rootwrap.unlink_root, *links)

    def remove_scsi_device(self, device, force=False, exc=None, flush=True):
        self._mutation_scope.check_native()
        path = '/sys/block/%s/device/delete' % device.removeprefix('/dev/')
        if not os.path.exists(path):
            contract.conflict()
        return self._mutation_scope.native_call(super().remove_scsi_device,
            device, force=force, exc=exc, flush=flush)


class _Disconnect:
    """Qualified connector removal with a verified physical absence result."""

    def _disconnect_owned(self, connection_properties, device_info,
                          force, ignore_errors):
        scope = self._mutation_scope
        if force or ignore_errors or not hasattr(scope, 'require_removal'):
            contract.conflict()
        scope.require_removal()
        props = copy.deepcopy(connection_properties)
        info = copy.deepcopy(device_info)
        props, info, symlink = self._prepare_disconnect(props, info)
        self._disconnect_path = brick_utils.get_dev_path(props, info)
        self._disconnect_proof = None
        self._disconnect_symlink = symlink
        self._disconnect_completed = False
        self._disconnect_active = True
        try:
            cls = (iscsi.ISCSIConnector if isinstance(self,
                iscsi.ISCSIConnector)
                   else fibre_channel.FibreChannelConnector)
            cls.disconnect_volume(self, props, info, force=False,
                                  ignore_errors=False)
            scope.check_native()
            if not self._disconnect_completed:
                contract.conflict()
        finally:
            self._disconnect_active = False

    def _complete_disconnect(self):
        # Called by the final qualified body seam, still under os-brick's
        # installed connect_volume lock, before its permissive link decorator.
        scope = self._mutation_scope
        scope.check_native()
        if self._disconnect_completed or self._disconnect_proof is None:
            contract.conflict()
        if scope.native_call(privileged.connection_devices_absent,
                             self._disconnect_proof) is not True:
            contract.conflict()
        if self._disconnect_symlink is not None:
            self._unlink_disconnect()
        self._disconnect_completed = True

    def _bind_disconnect(self, names):
        if not names:
            contract.conflict()
        proof = self._mutation_scope.native_call(
            privileged.inspect_connection_devices, self._disconnect_path,
            sorted(names))
        if self._disconnect_proof is not None:
            contract.conflict()
        self._disconnect_proof = proof


    def _incoming_call(self):
        if (getattr(self._mutation_scope, '_ordinary_attach_driver', None)
                is not None or
                getattr(self._mutation_scope, '_ordinary_incoming', None)
                is not None):
            contract.conflict()
        return None

    def _prepare_disconnect(self, props, info):
        if (props.get('encrypted') or
                getattr(self._mutation_scope, 'plain_crypto', None) is not None):
            raise exception.DeviceMutationUnsupported()
        return props, info, None

    def _unlink_disconnect(self):
        # An unencrypted whole LUN never grants an encrypted-link unlink.
        contract.conflict()


class _ISCSIConnector(_Disconnect, iscsi.ISCSIConnector):
    def __init__(self, scope, root_helper, **kwargs):
        self._mutation_scope = scope
        self._progress_lock = patcher.original('_thread').allocate_lock()
        super().__init__(root_helper, **kwargs)
        self._linuxscsi = _OwnedHelper(scope,
            _StorageSCSI(scope, root_helper, self._execute))

    def connect_volume(self, connection_properties):
        incoming = self._incoming_call()
        selected = (incoming.before_connector(self, connection_properties)
                    if incoming is not None else connection_properties)
        result = self._mutation_scope.native_call(
            super().connect_volume, selected)
        if incoming is not None:
            incoming.connector_result(self, connection_properties, result)
        return result

    def supports_multipath(self):
        # The upstream static probe otherwise bypasses the injected executor.
        return self._linuxscsi.is_multipath_running(
            root_helper=self._root_helper, execute=self._execute)

    def _connect_single_volume(self, connection_properties):
        return self._mutation_scope.native_call(
            super()._connect_single_volume, connection_properties)

    def _connect_multipath_volume(self, connection_properties):
        return self._mutation_scope.native_call(
            super()._connect_multipath_volume, connection_properties)

    def _connect_vol(self, rescans, props, data):
        # os-brick explicitly joins these workers on normal multipath return.
        # A worker never invokes the conductor or a greenlet-only scope method.
        progress = _WorkerProgress(data, self._progress_lock)
        try:
            return self._mutation_scope.native_call(
                super()._connect_vol, rescans, props, progress)
        except Exception:
            # The installed parent loop joins only after every worker reports
            # settlement. A late worker refused before entering the original
            # body must still count, without starting any native work.
            self._mutation_scope.mark_incomplete()
        finally:
            progress.finish()

    def _cleanup_connection(self, connection_properties, ips_iqns_luns=None,
                            force=False, ignore_errors=False, device_info=None,
                            is_disconnect_call=False):
        if not getattr(self, '_disconnect_active', False):
            # Attach error cleanup has no removal authority.
            self._mutation_scope.mark_incomplete()
            contract.conflict()
        result = self._mutation_scope.native_call(super()._cleanup_connection,
            connection_properties, ips_iqns_luns, force, ignore_errors,
            device_info, is_disconnect_call)
        self._complete_disconnect()
        return result

    def _get_connection_devices(self, connection_properties,
                                ips_iqns_luns=None, is_disconnect_call=False):
        result = self._mutation_scope.native_call(
            super()._get_connection_devices, connection_properties,
            ips_iqns_luns, is_disconnect_call)
        if getattr(self, '_disconnect_active', False):
            self._bind_disconnect(set().union(
                *(remove for remove, keep in result.values())))
        return result

    def _run_iscsiadm(self, connection_properties, iscsi_command, **kwargs):
        if getattr(self, '_disconnect_active', False):
            # A permissive no-session/error exit is not a known successful
            # logout/update/delete of the selected preimage.
            kwargs['check_exit_code'] = [0]
        return super()._run_iscsiadm(connection_properties, iscsi_command,
                                    **kwargs)

    def disconnect_volume(self, connection_properties, device_info=None,
                           force=False, ignore_errors=False):
        return self._mutation_scope.native_call(self._disconnect_owned,
            connection_properties, device_info, force, ignore_errors)


def iscsi_connector(scope, root_helper, *, execute, use_multipath,
                    device_scan_attempts, enforce_multipath=False):
    qualify_iscsi()
    return _ISCSIConnector(scope, root_helper, execute=_Executor(scope,
        execute),
        use_multipath=use_multipath, device_scan_attempts=device_scan_attempts,
        enforce_multipath=enforce_multipath, transport='default')


class _WorkerProgress:
    """Track only the installed worker's three monotonic counters."""

    def __init__(self, data, lock):
        self.data, self.lock = data, lock
        self.counted = set()

    def __getitem__(self, name):
        return self.data[name]

    def __setitem__(self, name, value):
        if name not in ('num_logins', 'failed_logins', 'stopped_threads'):
            raise exception.DeviceMutationUnsupported()
        with self.lock:
            if name in self.counted:
                contract.conflict()
            self.data[name] += 1
            self.counted.add(name)

    def finish(self):
        with self.lock:
            if not self.counted.intersection(('num_logins', 'failed_logins')):
                self.data['failed_logins'] = self.data.get(
                    'failed_logins', 0) + 1
                self.counted.add('failed_logins')
            if 'stopped_threads' not in self.counted:
                self.data['stopped_threads'] += 1
                self.counted.add('stopped_threads')


class _FCConnector(_Disconnect, fibre_channel.FibreChannelConnector):
    def __init__(self, scope, root_helper, **kwargs):
        self._mutation_scope = scope
        super().__init__(root_helper, **kwargs)
        self._linuxscsi = _OwnedHelper(scope,
            _StorageSCSI(scope, root_helper, self._execute))
        self._linuxfc = _OwnedHelper(scope, self._linuxfc)

    def supports_multipath(self):
        return self._linuxscsi.is_multipath_running(
            root_helper=self._root_helper, execute=self._execute)

    def connect_volume(self, connection_properties):
        incoming = self._incoming_call()
        selected = (incoming.before_connector(self, connection_properties)
                    if incoming is not None else connection_properties)
        result = self._mutation_scope.native_call(super().connect_volume,
                                                selected)
        if incoming is not None:
            incoming.connector_result(self, connection_properties, result)
        return result

    def disconnect_volume(self, connection_properties, device_info,
                          force=False, ignore_errors=False):
        return self._mutation_scope.native_call(self._disconnect_owned,
            connection_properties, device_info, force, ignore_errors)

    def get_volume_paths(self, connection_properties):
        paths = self._mutation_scope.native_call(super().get_volume_paths,
                                                 connection_properties)
        if getattr(self, '_disconnect_active', False):
            self._bind_disconnect({os.path.basename(
                self._linuxscsi.get_name_from_path(path)) for path in paths})
        return paths

    def _remove_devices(self, connection_properties, devices, device_info,
                        force, exc):
        result = self._mutation_scope.native_call(super()._remove_devices,
            connection_properties, devices, device_info, force, exc)
        if getattr(self, '_disconnect_active', False):
            if exc:
                contract.conflict()
            self._complete_disconnect()
        return result


def qualify_fc():
    storage_dependencies.qualify_dependencies()
    mapping = brick_connector.get_connector_mapping()
    if mapping.get('FIBRE_CHANNEL') != (
            'os_brick.initiator.connectors.fibre_channel.'
            'FibreChannelConnector'):
        raise exception.DeviceMutationUnsupported()
    for name, arguments in (
            ('connect_volume', ('self', 'connection_properties')),
            ('disconnect_volume', ('self', 'connection_properties',
                                   'device_info', 'force', 'ignore_errors')),
            ('_remove_devices', ('self', 'connection_properties', 'devices',
                                 'device_info', 'force', 'exc')),
            ('get_volume_paths', ('self', 'connection_properties'))):
        if tuple(inspect.signature(getattr(
                fibre_channel.FibreChannelConnector, name)).parameters
                ) != arguments:
            raise exception.DeviceMutationUnsupported()


def fc_connector(scope, root_helper, *, execute, use_multipath,
                 device_scan_attempts, enforce_multipath=False):
    qualify_fc()
    return _FCConnector(scope, root_helper, execute=_Executor(scope, execute),
        use_multipath=use_multipath, device_scan_attempts=device_scan_attempts,
        enforce_multipath=enforce_multipath)


def _readonly_connector_execute(*args, **kwargs):
    """Only the installed iSCSI identity-file read is permitted here."""
    if (args != ('cat', '/etc/iscsi/initiatorname.iscsi') or
            set(kwargs) != {'run_as_root', 'root_helper'} or
            kwargs['run_as_root'] is not True or
            kwargs['root_helper'] != utils.get_root_helper()):
        raise exception.DeviceMutationUnsupported()
    return rootwrap.execute(*args, **kwargs)


def readonly_connector_properties():
    """Read selected FC/iSCSI identity; never initialize any host identity.

    The qualified FC getter reads sysfs attributes using open(..., 'rt').
    Default-transport iSCSI construction has no setup; its initiator getter
    issues only the allowlisted cat. The generic all-protocol collector also
    invokes mutation-capable NVMe getters and must not be called here.
    """
    qualify_scsi()
    conf = nova.conf.CONF
    result = dict(host=conf.host, ip=conf.my_block_storage_ip)
    for cls in (iscsi.ISCSIConnector, fibre_channel.FibreChannelConnector):
        result.update(cls.get_connector_properties(
            utils.get_root_helper(), execute=_readonly_connector_execute))
    return result


def connector_properties(scope):
    """Collect the installed getters for this qualified FC/iSCSI subset."""
    qualify_iscsi()
    qualify_fc()
    conf = nova.conf.CONF
    result = dict(platform=platform.machine(), os_type=sys.platform,
                  host=conf.host, ip=conf.my_block_storage_ip)
    for cls in (base.BaseLinuxConnector, iscsi.ISCSIConnector,
                fibre_channel.FibreChannelConnector):
        result.update(scope.native_call(cls.get_connector_properties,
            utils.get_root_helper(), host=conf.host,
            multipath=conf.libvirt.volume_use_multipath,
            enforce_multipath=True, execute=_Executor(scope,
                rootwrap.execute)))
    return result


def _volume_driver(host, scope, connection_info, iscsi_factory, fc_factory):
    from nova.virt.libvirt.volume import fibrechannel as volume_fc
    from nova.virt.libvirt.volume import iscsi as volume_iscsi
    from nova.virt.libvirt.volume import volume
    conf = nova.conf.CONF.libvirt
    protocol = connection_info.get('driver_volume_type')
    if (protocol not in ('iscsi', 'fibre_channel') or
            (protocol == 'iscsi' and conf.iscsi_iface not in (
                None, '', 'default'))):
        raise exception.DeviceMutationUnsupported()
    # Construct the real volume helper with an invocation-owned connector;
    # never mutate its shared cached counterpart or a global factory.
    cls = (volume_iscsi.LibvirtISCSIVolumeDriver if protocol == 'iscsi'
           else volume_fc.LibvirtFibreChannelVolumeDriver)
    factory = iscsi_factory if protocol == 'iscsi' else fc_factory
    result = object.__new__(cls)
    volume.LibvirtBaseVolumeDriver.__init__(result, host,
                                           is_block_dev=protocol == 'iscsi')
    result.connector = factory(scope, utils.get_root_helper(),
        execute=rootwrap.execute, use_multipath=conf.volume_use_multipath,
        device_scan_attempts=conf.num_volume_scan_tries,
        enforce_multipath=conf.volume_enforce_multipath)
    return result


def volume_driver(host, scope, connection_info):
    """Construct only the owned, unencrypted FC/iSCSI LUN transport."""
    if (connection_info.get('data', {}).get('encrypted') or
            getattr(scope, 'plain_crypto', None) is not None):
        raise exception.DeviceMutationUnsupported()
    if (getattr(scope, '_ordinary_attach_driver', None) is not None or
            getattr(scope, '_ordinary_incoming', None) is not None):
        contract.conflict()
    return _volume_driver(host, scope, connection_info,
                          iscsi_connector, fc_connector)

