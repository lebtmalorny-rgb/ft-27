# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private legacy NVMe leaf lifetime, not a generic native execution service."""
import copy
import types

from oslo_concurrency import processutils
from os_brick import exception as brick_exception
from os_brick.initiator.connectors import nvmeof

from nova.compute import device_mutation_contract as common


class Uncertain(BaseException):
    """Client-stack only; bypass installed Exception retry/cleanup handlers."""
    def __init__(self):
        super().__init__('ordinary NVMe effect is unresolved')


def check(scope):
    try:
        scope.check_native()
    except BaseException:
        scope.mark_incomplete()
        raise Uncertain() from None


class _ConnectedResult(dict):
    """Ephemeral lineage; normal mapping repr never exposes private inputs."""
    def __init__(self, scope, properties, result, raw_path):
        super().__init__(result)
        self._scope = scope
        self._properties = copy.deepcopy(properties)
        self._result = copy.deepcopy(result)
        self._raw_path = raw_path


def connected_path(scope, properties, result):
    from os_brick import utils
    from nova.compute import ordinary_nvme_consumer as consumer
    check(scope)
    if (type(result) is not _ConnectedResult or result._scope is not scope or
            result._properties != properties or dict(result) != result._result):
        common.conflict()
    keys = set()
    consumer._path(keys, result._raw_path)
    if ('all_host', '*') in keys:
        common.conflict()
    expected = result._raw_path
    if properties.get('encrypted'):
        expected = utils._symlink_name_from_device_path(expected)
        if utils._device_path_from_symlink(expected) != result._raw_path:
            common.conflict()
    if result.get('path') != expected:
        common.conflict()
    return expected


class _ExtendedResult(int):
    """Private successful lower result; the public value remains byte size."""
    def __new__(cls, scope, properties, size, raw_path):
        if type(size) is not int or size <= 0:
            common.conflict()
        result = super().__new__(cls, size)
        result._scope = scope
        result._properties = copy.deepcopy(properties)
        result._size, result._raw_path = size, raw_path
        return result


def _selected_path(path):
    from nova.compute import ordinary_nvme_consumer as consumer
    keys = set()
    consumer._path(keys, path)
    if not isinstance(path, str) or not path or ('all_host', '*') in keys:
        common.conflict()
    return path


def extended_path(scope, properties, result):
    check(scope)
    if (type(result) is not _ExtendedResult or result._scope is not scope or
            result._properties != properties or int(result) != result._size):
        common.conflict()
    return _selected_path(result._raw_path)


class Executor:
    def __init__(self, scope, execute):
        self.scope, self.execute = scope, execute

    def __call__(self, *args, **kwargs):
        check(self.scope)
        kwargs.update(attempts=1, raise_timeout=True)
        # Only these installed metadata probes interpret a normal completed
        # nonzero as a negative result. Timeout is never that classification.
        negative_probe = len(args) == 3 and args[:2] in (
            ('mdadm', '--detail'), ('mdadm', '--examine'))
        def invoke():
            try:
                return False, self.execute(*args, **kwargs)
            except brick_exception.ExecutionTimeout:
                raise
            except processutils.ProcessExecutionError as error:
                if negative_probe:
                    return True, error
                raise
        try:
            failed, result = self.scope.native_call(invoke)
        except BaseException:
            self.scope.mark_incomplete()
            raise Uncertain() from None
        check(self.scope)
        if failed:
            raise result
        return result


def _try_disconnect_all(connector, props, exc=None):
    scope = connector._ordinary_nvme_scope
    check(scope)
    if exc is None:
        exc = brick_exception.ExceptionChainer()
    for target in props.targets:
        # The installed chainer may suppress even BaseException under force.
        # Recheck before discovery and each next effect, including after last.
        check(scope)
        target.set_portals_controllers()
        for portal in target.portals:
            check(scope)
            with exc.context(True, 'Failed to disconnect NVMe controller'):
                connector._try_disconnect(portal)
            check(scope)
    check(scope)


def connector_copy(scope, connector):
    if type(connector) is not nvmeof.NVMeOFConnector:
        common.conflict()
    result = copy.copy(connector)
    result._ordinary_nvme_scope = scope
    result._execute = Executor(scope, connector._execute)
    result._linuxscsi = copy.copy(connector._linuxscsi)
    result._linuxscsi._execute = Executor(scope, connector._linuxscsi._execute)
    result._try_disconnect_all = types.MethodType(_try_disconnect_all, result)
    result.end_raid = types.MethodType(_filesystem_function(scope, nvmeof.NVMeOFConnector.end_raid), result)
    return result


def _leaf(scope, function, *args, **kwargs):
    check(scope)
    try:
        result = scope.native_call(function, *args, **kwargs)
    except BaseException:
        scope.mark_incomplete()
        raise Uncertain() from None
    check(scope)
    return result


def _read_host_nqn():
    import os
    import stat
    path = '/etc/nvme/hostnqn'
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        try:
            os.lstat(path)
        except FileNotFoundError:
            return None
        common.conflict()  # A dangling object is not absence authority.
    try:
        observed = os.fstat(fd)
        if not stat.S_ISREG(observed.st_mode): common.conflict()
        value = os.read(fd, 257)
        if len(value) > 256: common.conflict()
        return value.decode('ascii').strip()
    finally:
        os.close(fd)


def _data(scope, properties):
    import re
    result = copy.deepcopy(properties)
    targets = result.get('volume_replicas', [result])
    if not isinstance(targets, list) or not 1 <= len(targets) <= 1920: common.conflict()
    current = None
    for target in targets:
        if not isinstance(target, dict): common.conflict()
        value = target.get('host_nqn')
        if not value:
            if current is None:
                current = _leaf(scope, _read_host_nqn)
                if current is None:
                    current = _leaf(scope, nvmeof.priv_nvmeof.create_hostnqn)
                    if not current or _leaf(scope, _read_host_nqn) != current: common.conflict()
            value = current
        if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,255}', value): common.conflict()
        target['host_nqn'] = value
    return result


def _raw(action):
    import inspect
    function = inspect.unwrap(getattr(nvmeof.NVMeOFConnector, action + '_volume'))
    if function.__module__ != nvmeof.__name__ or function.__name__ != action + '_volume':
        common.conflict()
    return function



def _strict_exists(path):
    try:
        nvmeof.os.stat(path)
    except FileNotFoundError:
        return False
    return True


def _filesystem_function(scope, function):
    # Two exact installed bodies contain os.path.exists (which suppresses
    # permission/I/O errors) and end_raid additionally swallows os.remove.
    # Replace only those dependencies in this private function's globals.
    # No mutation of os, connector class or the installed module is performed.
    allowed = (nvmeof.NVMeOFConnector.end_raid, _raw('disconnect'))
    if function not in allowed or function.__module__ != nvmeof.__name__:
        common.conflict()
    namespace = dict(function.__globals__)
    namespace['os'] = types.SimpleNamespace(
        path=types.SimpleNamespace(exists=lambda path: _leaf(scope, _strict_exists, path)),
        remove=lambda path: _leaf(scope, nvmeof.os.remove, path))
    return types.FunctionType(function.__code__, namespace, function.__name__,
                              function.__defaults__, function.__closure__)


def _connect(scope, connector, properties):
    from os_brick import utils
    from os_brick.initiator.connectors import base
    @base.synchronized('connect_volume', external=True)
    def connected():
        check(scope)
        props = nvmeof.NVMeOFConnProps(properties, find_controllers=False)
        for target in props.targets:
            _leaf(scope, target.set_portals_controllers)
        result = _raw('connect')(connector, props)
        check(scope)
        return result
    result = connected()
    check(scope)
    path = utils.convert_str(result['path'])
    if properties.get('encrypted') and isinstance(path, str):
        link = utils._symlink_name_from_device_path(path)
        if utils._device_path_from_symlink(link) != path: common.conflict()
        # The original prepare-result decorator would disconnect on link error.
        # This fixed legacy call instead retains uncertainty without rollback.
        _leaf(scope, nvmeof.priv_rootwrap.link_root, nvmeof.os.path.realpath(path), link, force=True)
        result['path'] = link
    return result, path


def _remove_or_extend(scope, connector, action, properties, force):
    from os_brick import utils
    from os_brick.initiator.connectors import base
    link = utils.get_dev_path(properties, None)
    path = utils._device_path_from_symlink(link) if properties.get('encrypted') else link
    custom = isinstance(link, str) and path != link
    if custom:
        if utils._symlink_name_from_device_path(path) != link: common.conflict()
        properties = dict(properties, device_path=path)
    selected = []
    if action == 'extend':
        original_paths = connector.get_volume_paths
        def paths(*args, **kwargs):
            check(scope)
            result = original_paths(*args, **kwargs)
            check(scope)
            # The fixed installed extend body consumes exactly its first path.
            # Capture that selection, including discovery when CI lacks a path.
            if selected or not isinstance(result, list) or not result:
                common.conflict()
            selected.append(_selected_path(result[0]))
            return result
        connector.get_volume_paths = paths
    @base.synchronized('connect_volume' if action == 'disconnect' else 'extend_volume', external=True)
    def invoke():
        check(scope)
        if action == 'disconnect':
            result = _filesystem_function(scope, _raw(action))(
                connector, properties, None, force=force, ignore_errors=False)
        else:
            result = _raw(action)(connector, properties)
        check(scope)
        if custom and action == 'disconnect':
            _leaf(scope, nvmeof.priv_rootwrap.unlink_root, link)
        if action == 'extend':
            if len(selected) != 1: common.conflict()
            return result, selected[0]
        return result
    return invoke()


def call(scope, connector, action, properties, *, force=False):
    """Three fixed installed consumers with private lifetime-aware dependencies."""
    check(scope)
    if action not in ('connect', 'disconnect', 'extend') or type(force) is not bool:
        common.conflict()
    if nvmeof.nvmeof_agent is not None:
        common.conflict()  # The installed absent-agent profile is explicit.
    private = connector_copy(scope, connector)
    prepared = _data(scope, properties)
    if action == 'connect':
        result, raw_path = _connect(scope, private, prepared)
        check(scope)
        return _ConnectedResult(scope, properties, result, raw_path)
    result = _remove_or_extend(scope, private, action, prepared, force)
    check(scope)
    if action == 'extend':
        size, raw_path = result
        return _ExtendedResult(scope, properties, size, raw_path)
    return result
