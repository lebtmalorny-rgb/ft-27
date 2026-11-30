# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Invocation-owned libvirt and VIF consumers."""
import copy
from importlib import metadata
import inspect
import sys
import time
import types

import wrapt

from ovs.db import idl
from ovsdbapp import api as ovs_api
from ovsdbapp.backend.ovs_idl import transaction as idl_transaction
from ovsdbapp.schema.open_vswitch import impl_idl as switch_idl
from vif_plug_ovs.ovsdb import impl_vsctl
from vif_plug_ovs.ovsdb import ovsdb_lib

from nova import exception
import nova.conf
from nova.virt.libvirt import event as libvirt_event
from nova.virt.libvirt import mutation_native


DEPENDENCIES = {'os-vif': '4.1.0', 'ovs': '3.5.0', 'ovsdbapp': '2.11.0',
                'oslo.concurrency': '7.1.0', 'debtcollector': '3.0.0',
                'wrapt': '2.4.0'}


def qualify_vif():
    from vif_plug_linux_bridge import linux_bridge
    from vif_plug_ovs import ovs
    from nova.privsep import network_mutation
    network_mutation.qualify()
    try:
        versions = {name: metadata.version(name) for name in DEPENDENCIES}
        if versions != DEPENDENCIES:
            raise exception.DeviceMutationUnsupported()
    except metadata.PackageNotFoundError:
        raise exception.DeviceMutationUnsupported()
    for method, parameters in (
        (idl_transaction.Transaction.commit, ('self',)),
        (idl_transaction.Transaction.do_commit, ('self',)),
        (switch_idl.OvsVsctlTransaction.pre_commit, ('self', 'txn')),
        (switch_idl.OvsVsctlTransaction.do_post_commit, ('self', 'txn')),
        (impl_vsctl.Transaction.run_vsctl, ('self', 'args')),
        (impl_vsctl.BaseCommand.execute, ('self', 'check_error',
            'log_errors')),
        (idl.Transaction.commit_block, ('self',)),
        (ovs.OvsPlugin.plug, ('self', 'vif', 'instance_info')),
        (ovs.OvsPlugin.unplug, ('self', 'vif', 'instance_info')),
        (linux_bridge.LinuxBridgePlugin.plug, ('self', 'vif',
            'instance_info')),
        (linux_bridge.LinuxBridgePlugin.unplug, ('self', 'vif',
            'instance_info')),
    ):
        if tuple(inspect.signature(method).parameters) != parameters:
            raise exception.DeviceMutationUnsupported()


def _raw(command):
    return command.command if isinstance(command, _Command) else command


class NativeTransaction(switch_idl.OvsVsctlTransaction):
    """Existing OVS commands, one native attempt, strict acknowledgement.

    Registration precedes queueing and is released by the queue consumer,
    including when the waiting caller has already timed out.
    """
    def __init__(self, api, connection, scope):
        super().__init__(api, connection, check_error=True)
        self.scope = scope
        self._worker = None
        self._consumed = False

    def add(self, command):
        return super().add(_raw(command))

    def commit(self):
        if self._worker is not None:
            raise exception.DeviceMutationConflict()
        self._worker = self.scope.worker()
        self._worker.__enter__()
        try:
            return super().commit()
        except BaseException:
            self.scope.mark_incomplete()
            raise

    def do_commit(self):
        if self._worker is None or self._consumed:
            raise exception.DeviceMutationConflict()
        self._consumed = True
        try:
            self.scope.check_native()
            self.start_time = time.time()
            if not self.commands:
                return []
            txn = idl.Transaction(self.api.idl)
            try:
                self.pre_commit(txn)
                for command in self.commands:
                    self.scope.check_native()
                    command.run_idl(txn)
                self.scope.check_native()
                status = txn.commit_block()
                if status not in (txn.SUCCESS, txn.UNCHANGED):
                    # TRY_AGAIN includes connection loss. No resubmission.
                    raise exception.DeviceMutationConflict()
                self.scope.check_native()
                if status == txn.SUCCESS:
                    self.post_commit(txn)
                self.scope.check_native()
                return [command.result for command in self.commands]
            except BaseException:
                txn.abort()
                raise
        except BaseException:
            self.scope.mark_incomplete()
            raise
        finally:
            if self._worker is not None:
                self._worker.__exit__(*sys.exc_info())

    def post_commit(self, txn):
        # Keep command callbacks and vswitchd acknowledgement in their normal
        # order; the installed convenience wrapper suppresses the latter.
        for command in self.commands:
            self.scope.check_native()
            command.post_commit(txn)
        self.scope.check_native()
        self.do_post_commit(txn)


class _VsctlTransaction(impl_vsctl.Transaction):
    def __init__(self, context, scope, **kwargs):
        super().__init__(context, check_error=True, **kwargs)
        self.scope = scope
        self._sent = False

    def add(self, command):
        return super().add(_raw(command))

    def commit(self):
        if self._sent:
            raise exception.DeviceMutationConflict()
        self._sent = True
        with self.scope.worker():
            return super().commit()


class _Command:
    def __init__(self, command, backend):
        self.command, self.backend = command, backend

    def __getattr__(self, name):
        return getattr(self.command, name)

    def execute(self, check_error=True, log_errors=True):
        with self.backend.transaction() as txn:
            txn.add(self.command)
        return self.command.result


class _Backend:
    def __init__(self, backend, scope):
        self.backend, self.scope = backend, scope

    def transaction(self, check_error=True, log_errors=True, **kwargs):
        self.scope.check_native()
        if type(self.backend) is impl_vsctl.OvsdbVsctl:
            return _VsctlTransaction(self.backend.context, self.scope,
                                     log_errors=log_errors, **kwargs)
        return NativeTransaction(self.backend, self.backend.ovsdb_connection,
                                 self.scope)

    def __getattr__(self, name):
        value = getattr(self.backend, name)
        if not callable(value):
            return value

        def call(*args, **kwargs):
            self.scope.check_native()
            result = value(*args, **kwargs)
            return (_Command(result, self) if isinstance(result,
                ovs_api.Command)
                    else result)
        return call


def owned_backend(backend, scope):
    from vif_plug_ovs.ovsdb import impl_idl
    if type(backend) not in (impl_vsctl.OvsdbVsctl, impl_idl.NeutronOvsdbIdl):
        raise exception.DeviceMutationUnsupported()
    return _Backend(backend, scope)


class _OwnedOVS(ovsdb_lib.BaseOVS):
    @property
    def ovsdb(self):
        self._scope.check_native()
        value = super().ovsdb
        if not isinstance(value, _Backend):
            self._ovsdb = owned_backend(value, self._scope)
        return self._ovsdb


def _bind_linux_helpers(owned, original, family, names):
    from nova.privsep import network_mutation
    linux_net = network_mutation.helper_module(family)
    for name, parameters in names.items():
        body = type(original).__dict__[name]
        wrapper = None
        if family == 'bridge' and name == 'plug':
            if (type(body) is not wrapt.FunctionWrapper or
                    body._self_wrapper.__module__ !=
                    'debtcollector.removals' or
                    tuple(inspect.signature(
                        body._self_wrapper).parameters) !=
                    ('f', 'instance', 'args', 'kwargs')):
                raise exception.DeviceMutationUnsupported()
            wrapper, body = body._self_wrapper, body.__wrapped__
        if (type(body) is not types.FunctionType or
                tuple(inspect.signature(body).parameters) != parameters):
            raise exception.DeviceMutationUnsupported()
        namespace = dict(body.__globals__, linux_net=linux_net)
        if family == 'ovs' and name == 'unplug':
            # The outer plugin chooses bridge vs generic teardown here, before
            # entering its rebound Linux helpers. Failed lookup is not absence.
            namespace['ip_lib'] = network_mutation.StrictIP()
        method = network_mutation.rebind(body, namespace)
        if wrapper is not None:
            # Retain the installed deprecation decorator; only its target
            # function's globals become invocation-local.
            method = wrapt.FunctionWrapper(method, wrapper)
        setattr(owned, name, types.MethodType(method, owned))


def _prepared_plugin(plugin, ordinary=False):
    from vif_plug_linux_bridge import linux_bridge
    from vif_plug_noop import noop
    from vif_plug_ovs import ovs
    qualify_vif()
    if type(plugin) is noop.NoOpPlugin and ordinary:
        for action in ('plug', 'unplug'):
            method = type(plugin).__dict__[action]
            if (type(method) is not types.FunctionType or
                    method.__module__ != noop.__name__ or
                    tuple(inspect.signature(method).parameters) !=
                    ('self', 'vif', 'instance_info')):
                raise exception.DeviceMutationUnsupported()
        return copy.copy(plugin)
    if type(plugin) not in (ovs.OvsPlugin, linux_bridge.LinuxBridgePlugin):
        raise exception.DeviceMutationUnsupported()
    owned = copy.copy(plugin)
    if type(plugin) is ovs.OvsPlugin:
        if (type(plugin.ovsdb) is not ovsdb_lib.BaseOVS or
                plugin.ovsdb.interface not in ('native', 'vsctl')):
            raise exception.DeviceMutationUnsupported()
        owned.ovsdb = object.__new__(_OwnedOVS)
        owned.ovsdb.__dict__.update(plugin.ovsdb.__dict__)
        _bind_linux_helpers(owned, plugin, 'ovs', {
            'unplug': ('self', 'vif', 'instance_info'),
            '_plug_bridge': ('self', 'vif', 'instance_info'),
            '_plug_vf': ('self', 'vif', 'instance_info'),
            '_unplug_bridge': ('self', 'vif', 'instance_info',
                'linux_bridge_name'),
            '_unplug_vf': ('self', 'vif'),
        })
        _bind_linux_helpers(owned.ovsdb, plugin.ovsdb, 'ovs', {
            'update_device_mtu': ('self', 'txn', 'dev', 'mtu',
                'interface_type'),
            'delete_ovs_vif_port': ('self', 'bridge', 'dev',
                'delete_netdev', 'qos_type'),
        })
    else:
        _bind_linux_helpers(owned, plugin, 'bridge', {
            'plug': ('self', 'vif', 'instance_info')})
    return owned


def qualify_network(network, ordinary=False):
    """Validate concrete plugin paths without opening an OVS connection."""
    import os_vif
    from nova.network import os_vif_util
    from nova.privsep import network_mutation
    for vif in network:
        converted = os_vif_util.nova_to_osvif_vif(vif)
        if converted is None and ordinary and vif['type'] in (
                '802.1qbg', '802.1qbh', 'hostdev_physical'):
            # Both actual LibvirtGenericVIFDriver paths are no-ops. Device
            # configuration remains in the sealed full guest XML.
            qualify_vif()
            continue
        if converted is None and ordinary and vif['type'] in ('tap', 'midonet'):
            qualify_vif()
            network_mutation._legacy_helpers()
            continue
        if converted is None or os_vif._EXT_MANAGER is None:
            raise exception.DeviceMutationUnsupported()
        try:
            plugin = os_vif._EXT_MANAGER[converted.plugin].obj
        except KeyError:
            raise exception.DeviceMutationUnsupported()
        _prepared_plugin(plugin, ordinary=ordinary)


def owned_plugin(plugin, scope):
    ordinary = getattr(scope, 'grant', {}).get('phase') in (
        'ordinary_plug', 'ordinary_unplug')
    owned = _prepared_plugin(plugin, ordinary=ordinary)
    if isinstance(getattr(owned, 'ovsdb', None), _OwnedOVS):
        owned.ovsdb._scope = scope
    return mutation_native.OwnedHelper(scope, owned)


def osvif_call(scope, action, vif, instance_info):
    import os_vif
    scope.check_native()
    if os_vif._EXT_MANAGER is None or action not in ('plug', 'unplug'):
        raise exception.DeviceMutationUnsupported()
    plugins = getattr(scope, '_vif_plugins', None)
    if plugins is None:
        plugins = scope._vif_plugins = {}
    if vif.plugin not in plugins:
        try:
            plugin = os_vif._EXT_MANAGER[vif.plugin].obj
        except KeyError:
            raise exception.DeviceMutationUnsupported()
        plugins[vif.plugin] = owned_plugin(plugin, scope)
    return getattr(plugins[vif.plugin], action)(vif, instance_info)


def detach_once(driver, scope, guest, instance, config, running):
    """One acknowledged send; no retry or cleanup on ambiguous completion."""
    scope.check_native()
    waiter = None
    try:
        if running:
            if not config.alias:
                raise exception.DeviceMutationConflict()
            waiter = driver._device_event_handler.create_waiter(
                instance.uuid, config.alias,
                {libvirt_event.DeviceRemovedEvent,
                 libvirt_event.DeviceRemovalFailedEvent})
        guest.detach_device(config, persistent=True, live=running)
        if running:
            event = scope.native_call(driver._device_event_handler.wait,
                waiter, timeout=nova.conf.CONF.libvirt.device_detach_timeout)
            if type(event) is not libvirt_event.DeviceRemovedEvent:
                raise exception.DeviceMutationConflict()
        scope.check_native()
    except BaseException:
        scope.mark_incomplete()
        raise
    finally:
        if waiter is not None:
            driver._device_event_handler.delete_waiter(waiter)


def driver_for_interface(driver, scope):
    from nova.virt.libvirt import driver as libvirt_driver
    if type(driver) is not libvirt_driver.LibvirtDriver:
        raise exception.DeviceMutationUnsupported()
    qualify_vif()
    owned = copy.copy(driver)
    owned._network_mutation_scope = scope
    owned._host = mutation_native.OwnedHost(scope, driver._host)
    vifs = copy.copy(driver.vif_driver)
    vifs._network_mutation_scope = scope
    owned.vif_driver = mutation_native.OwnedHelper(scope, vifs)
    return owned
