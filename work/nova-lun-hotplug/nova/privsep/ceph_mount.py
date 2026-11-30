# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed public Ceph preparation in the actual privileged namespace.

Candidate observations are not installed-source attestation. No key, mount,
module loading or security-policy change is performed by preparation.
"""
import ctypes
import os

from nova.compute import ceph_directory_contract
from nova.compute import ceph_mount_parent
from nova.compute import ceph_mount_options as options
from nova.compute import ceph_mount_profile as profile
from nova.compute import device_mutation_contract as common
from nova import exception
import nova.privsep
from nova.privsep import ceph_config as config
from nova.privsep import ceph_kernel as kernel
from nova.privsep import ceph_mount_observation as observed
from nova.privsep import ceph_mount_worker as worker
from nova.virt.libvirt import ceph_directory as directory
from nova.virt.libvirt import firmware_runtime
from nova.virt.libvirt import share_mount


def _lsm():
    raw = firmware_runtime.lsm_inventory()
    if not isinstance(raw, str) or len(raw) > 64:
        common.conflict()
    names = raw.strip().split(',')
    if (len(names) != len(set(names)) or 'capability' not in names or
            not set(names) <= {'capability', 'yama'}):
        common.conflict()
    return sorted(names)


@nova.privsep.sys_admin_pctxt.entrypoint
def candidate(configured):
    try:
        conf, mode, dummy = None, 'legacy', None
        for item in options.tokens(configured):
            name, separator, value = item.partition('=')
            if name == 'conf':
                conf = options._string(value if separator else None)
            elif name == 'ms_mode':
                if value not in options._MODES:
                    common.conflict()
                mode = value
            elif name == 'test_dummy_encryption':
                if value not in ('', 'v1', 'v2'):
                    common.conflict()
                dummy = value or 'v2'
        with observed._namespace() as namespace:
            lsm = _lsm()
            current_kernel = kernel.capture(mode, dummy)
            configuration = config.capture(conf)
            result = dict(version=1, namespace=namespace, lsm=lsm,
                configuration=configuration, kernel=current_kernel,
                options=options.prepare(configured, configuration['fsid'], current_kernel))
            profile.validate(result)
            if _lsm() != lsm:
                common.conflict()
            with observed._namespace() as current:
                if current != namespace:
                    common.conflict()
        return result
    except Exception:
        # Privsep logs replies/errors. Never return observer diagnostics.
        raise exception.DeviceMutationConflict() from None


def _pin_target(intent):
    """Transfer one verified private target FD; never accept a caller FD."""
    owned = None
    try:
        share_mount.validate(intent)
        ceph = intent['ceph']
        if ceph['mode'] != 'needed' or ceph['directory_ready'] is None:
            common.conflict()
        ready, native = ceph['directory_ready'], ceph['native']
        expected = ready['nodes']
        paths = [node['path'] for node in expected]
        with observed._namespace() as namespace:
            if (namespace != native['namespace'] or
                    observed._boot() != native['kernel']['boot_id']):
                common.conflict()
            with directory._walk(paths) as (fds, nodes, missing):
                if missing is not None or nodes != expected or len(fds) != len(nodes):
                    common.conflict()
                ordinary = observed._ordinary_id(fds[-1])
                firmware_runtime._object_path(fds[-1])
                if observed.parent(fds[-1]) != ceph['parent']:
                    common.conflict()
                if observed.capture(intent['mountpoint']) is not None:
                    common.conflict()
                with directory._walk(paths) as (fresh_fds, fresh_nodes, missing):
                    if missing is not None or fresh_nodes != expected:
                        common.conflict()
                if [observed._statx(fd) for fd in fds] != [node['identity'] for node in expected]:
                    common.conflict()
                with observed._namespace() as current:
                    if (current != namespace or observed._boot() != native['kernel']['boot_id'] or
                            observed._ordinary_id(fds[-1]) != ordinary):
                        common.conflict()
                owned = os.dup(fds[-1])
                firmware_runtime._object_path(owned)
                if (observed._statx(owned) != expected[-1]['identity'] or
                        observed._ordinary_id(owned) != ordinary or
                        observed.parent(owned) != ceph['parent']):
                    common.conflict()
        result, owned = owned, None
        return result
    except Exception:
        raise exception.DeviceMutationConflict() from None
    finally:
        if owned is not None:
            os.close(owned)


@nova.privsep.sys_admin_pctxt.entrypoint
def mount_owned(intent, operation_id, grant_id, armored):
    """One locally privileged invocation; key input never enters Nova RPC.

    Caller original pins the underlying mount for post-call parent observation.
    The original native worker exclusively owns a separate verified FD copy,
    including timeout/late completion. Neither error path removes a mount.
    """
    original = duplicate = None
    try:
        share_mount.validate(intent)
        common.uuid(operation_id)
        common.uuid(grant_id)
        ceph = intent['ceph']
        if ceph['mode'] != 'needed' or ceph['directory_ready'] is None:
            common.conflict()
        native = ceph['native']
        if candidate(native['options']['configured']) != native:
            common.conflict()
        original = _pin_target(intent)
        duplicate = os.dup(original)
        firmware_runtime._object_path(duplicate)
        if (observed._statx(duplicate) != ceph['directory_ready']['node']['identity'] or
                observed.parent(duplicate) != ceph['parent']):
            common.conflict()
        request = dict(source=ceph['source']['source'], mountpoint=intent['mountpoint'],
            flags=native['options']['flags'], options=native['options']['options'])
        transferred, duplicate = duplicate, None
        worker.run(request, 'nova-ceph-' + operation_id + '-' + grant_id,
                   armored, target_fd=transferred)
        if observed.parent(original) != ceph['parent']:
            common.conflict()
        result = observed.capture(intent['mountpoint'])
        share_mount.needed_mount_result(intent, result)
        return result
    except BaseException:
        # The real privsep daemon logs exceptions and replies. No lower-layer
        # diagnostic (including a synthetic key-bearing error) may escape.
        raise exception.DeviceMutationConflict() from None
    finally:
        armored = None
        for fd in (duplicate, original):
            if fd is not None:
                try:
                    os.close(fd)
                except BaseException:
                    pass


def _umount_once(parent_fd, component):
    if (type(parent_fd) is not int or parent_fd < 0 or
            not isinstance(component, str) or component in ('', '.', '..') or
            '/' in component or '\0' in component or len(component.encode('utf-8')) > 255):
        common.conflict()
    libc = worker._libc()
    libc.syscall.restype = ctypes.c_long
    result = libc.syscall(ctypes.c_long(166),
        ctypes.c_char_p(('/proc/self/fd/%d/' % parent_fd + component).encode('utf-8')),
        ctypes.c_int(8))
    if result != 0:
        common.conflict()


@nova.privsep.sys_admin_pctxt.entrypoint
def umount_owned(intent):
    """One normal parent-bound removal, no held target-mount FD at send."""
    try:
        share_mount.validate(intent)
        if intent['version'] != 2 or intent['action'] != 'umount' or intent['ceph']['mode'] != 'retained':
            common.conflict()
        path, expected = intent['mountpoint'], intent['ceph']['mount']
        ceph_directory_contract.path(path)
        if path == '/':
            common.conflict()
        raw = expected['witness']
        paths = ceph_directory_contract.paths(os.path.dirname(path))
        component = os.path.basename(path)
        with observed._namespace() as namespace:
            if namespace != raw['namespace'] or observed._boot() != raw['boot_id']:
                common.conflict()
            with directory._walk(paths) as (fds, nodes, missing):
                if missing is not None or not fds:
                    common.conflict()
                parent_fd = fds[-1]
                parent = observed.parent(parent_fd)
                if (parent['mount_unique_id'] == raw['directory']['mount_unique_id'] or
                        parent['mount']['id'] != raw['mount']['parent'] or
                        parent['boot_id'] != raw['boot_id'] or parent['namespace'] != namespace):
                    common.conflict()
                firmware_runtime._object_path(parent_fd)
                target = os.open(component, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent_fd)
                try:
                    if (observed._statx(target) != raw['directory'] or
                            observed._ordinary_id(target) != raw['mount']['id']):
                        common.conflict()
                    observed.revalidate_binding(path, expected)
                    with directory._walk(paths) as (fresh_fds, fresh_nodes, missing):
                        if missing is not None or fresh_nodes != nodes:
                            common.conflict()
                    if [observed._statx(fd) for fd in fds] != [node['identity'] for node in nodes]:
                        common.conflict()
                    ceph_mount_parent.require_leaf(kernel._read('/proc/self/mountinfo',
                        limit=8 * 1024 * 1024).decode('utf-8'), raw['mount']['id'])
                    if observed.parent(parent_fd) != parent:
                        common.conflict()
                    with observed._namespace() as current:
                        if current != namespace or observed._boot() != raw['boot_id']:
                            common.conflict()
                    observed.revalidate_binding(path, expected)
                finally:
                    os.close(target)
                # All target-mount observation FDs are now closed. Only parent
                # FDs outside it remain, owned by this original invocation.
                _umount_once(parent_fd, component)
                if observed.parent(parent_fd) != parent or observed.capture(path) is not None:
                    common.conflict()
                with observed._namespace() as current:
                    if current != namespace or observed._boot() != raw['boot_id']:
                        common.conflict()
        return dict(outcome='unmounted')
    except BaseException:
        raise exception.DeviceMutationConflict() from None
