# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed, key-free normal NFS removal; no helper, mountd RPC or retry.

Inputs are private current observations under the caller's durable lifetime.
They do not grant replay, settle old uncertainty, or qualify a deployed host.
"""
import os
import re

import nova.privsep
from nova import exception
from nova.compute import ceph_directory_contract as directory_contract
from nova.compute import ceph_mount_parent as parent_contract
from nova.compute import ceph_mount_state
from nova.compute import device_mutation_contract as common
from nova.privsep import ceph_mount
from nova.privsep import ceph_mount_observation as observed
from nova.privsep import ordinary_nfs_graph as graph
from nova.privsep import ordinary_nfs_tables as tables
from nova.virt.libvirt import ceph_directory as directory
from nova.virt.libvirt import firmware_runtime

# The same qualified x86_64 syscall166(flags=UMOUNT_NOFOLLOW) ABI. This internal
# fixed leaf accepts no arbitrary command, syscall number, flags or caller FD.
_umount_once = ceph_mount._umount_once


def _inputs(before):
    path = before['graph']['source']
    fmt = before['graph']['nodes'][0]['format']
    policy = before['policy']
    mounted = {key: policy['mount'][key] for key in ('mountpoint', 'fstype', 'export')}
    graph.validate_swap(before, path, fmt, mounted)
    directory_contract.path(mounted['mountpoint'])
    if mounted['mountpoint'] == '/' or policy['optional']:
        common.conflict()
    return path, fmt, mounted


def _parents(fds, nodes):
    if [observed._statx(fd) for fd in fds] != [node['identity'] for node in nodes]:
        common.conflict()
    with directory._walk([node['path'] for node in nodes]) as (fresh, current, missing):
        if missing is not None or current != nodes:
            common.conflict()


def _capture(policy):
    mounted = {key: policy['mount'][key] for key in ('mountpoint', 'fstype', 'export')}
    path = directory_contract.path(mounted['mountpoint'])
    if path == '/' or policy['optional']:
        common.conflict()
    epoch = observed.epoch()
    with directory._walk(directory_contract.paths(os.path.dirname(path))) as (fds, nodes, missing):
        if missing is not None or not fds:
            common.conflict()
        parent = observed.parent(fds[-1])
        if parent['mount']['propagation']:
            common.conflict()
        target = os.open(os.path.basename(path), os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC,
                         dir_fd=fds[-1])
        try:
            identity = observed._statx(target)
            directory_contract.identity(identity)
            if (identity['mount_unique_id'] == parent['mount_unique_id'] or
                    policy['mount']['parent'] != parent['mount']['id'] or
                    parent['boot_id'] != epoch['boot_id'] or parent['namespace'] != epoch['namespace'] or
                    graph._mount_policy(target, path, mounted) != policy):
                common.conflict()
            parent_contract.require_leaf(graph._kernel_text('/proc/self/mountinfo'), policy['mount']['id'])
            _parents(fds, nodes)
            if (observed._statx(target) != identity or observed.parent(fds[-1]) != parent or
                    graph._mount_policy(target, path, mounted) != policy or observed.epoch() != epoch):
                common.conflict()
            return dict(version=1, epoch=epoch, parents=nodes, directory=identity,
                        parent=parent, policy=policy)
        finally:
            os.close(target)


def _validate(witness, before):
    common.exact(witness, ('version', 'epoch', 'parents', 'directory', 'parent', 'policy'))
    if type(witness['version']) is not int or witness['version'] != 1:
        common.conflict()
    ceph_mount_state.validate_epoch(witness['epoch'])
    directory_contract.identity(witness['directory'])
    parent_contract.validate(witness['parent'])
    path = before['policy']['mount']['mountpoint']
    paths = directory_contract.paths(os.path.dirname(path))
    if not isinstance(witness['parents'], list) or len(witness['parents']) != len(paths):
        common.conflict()
    for node, selected in zip(witness['parents'], paths):
        common.exact(node, ('path', 'identity'))
        directory_contract.identity(node['identity'])
        if node['path'] != selected:
            common.conflict()
    identity = witness['directory']
    selected = before['graph']['directory']['file']
    if (witness['policy'] != before['policy'] or
            identity['ino'] != selected['ino'] or identity['device'] != [
                os.major(selected['dev']), os.minor(selected['dev'])] or
            before['policy']['mount']['id'] != selected['mount_id']):
        common.conflict()


def _current_graph(before):
    path, fmt, mounted = _inputs(before)
    current = graph._observe_swap(path, fmt, mounted)
    graph.validate_swap(current, path, fmt, mounted)
    if graph.stable(current['graph']) != graph.stable(before['graph']) or current['policy'] != before['policy']:
        common.conflict()


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_remove(before):
    """Read-only preflight before Guest work, not an effect or replay grant."""
    try:
        _current_graph(before)
        witness = _capture(before['policy'])
        _validate(witness, before)
        with tables.checks(before['policy']['mount']['mountpoint'],
                           witness['directory']['mount_unique_id']):
            _current_graph(before)
            if _capture(before['policy']) != witness:
                common.conflict()
        return witness
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _absent(path, ordinary_id, *, descendants=False):
    text = graph._kernel_text('/proc/self/mountinfo')
    if not isinstance(text, str) or not text or len(text.encode()) > graph._KERNEL_LIMIT:
        common.conflict()
    seen = set()
    for line in text.splitlines():
        if not line or len(line.encode()) > 65536 or line.count(' - ') != 1:
            common.conflict()
        left, right = line.split(' - ')
        fields, fs = left.split(' '), right.split(' ')
        if (len(fields) < 6 or len(fs) != 3 or
                any(not value or not value.isprintable() or any(c.isspace() for c in value) or
                    re.search(r'\\(?![0-7]{3})', value) for value in fields + fs) or
                any(not re.fullmatch('[1-9][0-9]{0,9}', value) for value in fields[:2]) or
                not re.fullmatch(r'[0-9]+:[0-9]+', fields[2]) or
                not re.fullmatch(r'[a-zA-Z0-9_.-]{1,64}', fs[0]) or
                fields[5].split(',', 1)[0] not in ('ro', 'rw') or fs[2].split(',', 1)[0] not in ('ro', 'rw') or
                max(map(int, fields[:2])) >= 2**31 or int(fields[0]) in seen):
            common.conflict()
        major, minor = map(int, fields[2].split(':'))
        if not 0 <= major < 4096 or not 0 <= minor < 2**20:
            common.conflict()
        seen.add(int(fields[0]))
        directory_contract.path(re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), fields[3]))
        point = re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), fields[4])
        directory_contract.path(point)
        if (point == path or int(fields[0]) == ordinary_id or
                descendants and point.startswith(path.rstrip('/') + '/')):
            common.conflict()


@nova.privsep.sys_admin_pctxt.entrypoint
def umount_owned(before, witness):
    """One settled parent-bound normal remove followed by exact absence."""
    try:
        path, fmt, mounted = _inputs(before)
        path = mounted['mountpoint']
        _validate(witness, before)
        _current_graph(before)
        if _capture(before['policy']) != witness:
            common.conflict()
        with tables.checks(path, witness['directory']['mount_unique_id']) as current_tables:
            with directory._walk([node['path'] for node in witness['parents']]) as (fds, nodes, missing):
                if missing is not None or nodes != witness['parents']:
                    common.conflict()
                parent_fd = fds[-1]
                firmware_runtime._object_path(parent_fd)
                _current_graph(before)
                if _capture(before['policy']) != witness:
                    common.conflict()
                current_tables.check()
                _parents(fds, nodes)
                # Every graph/capture target FD is already closed. The table
                # lifetime separately excludes FDs on this target mount.
                _umount_once(parent_fd, os.path.basename(path))
                _absent(path, before['policy']['mount']['id'])
                _parents(fds, nodes)
                if observed.parent(parent_fd) != witness['parent'] or observed.epoch() != witness['epoch']:
                    common.conflict()
                current_tables.check()
        return dict(outcome='unmounted')
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def verify_removed(before, witness):
    """Current continuation check after the caller's own settled removal only.

    No old file graph is reopened and no absence is promoted to effect success.
    The private owner must already hold its exact successful removal result.
    """
    try:
        _, _, mounted = _inputs(before)
        _validate(witness, before)
        path = mounted['mountpoint']
        with tables.checks(path, witness['directory']['mount_unique_id']) as current_tables:
            with directory._walk([node['path'] for node in witness['parents']]) as (fds, nodes, missing):
                if missing is not None or nodes != witness['parents']:
                    common.conflict()
                for _ in range(2):
                    _parents(fds, nodes)
                    if observed.parent(fds[-1]) != witness['parent'] or observed.epoch() != witness['epoch']:
                        common.conflict()
                    _absent(path, before['policy']['mount']['id'])
                    current_tables.check()
        return dict(outcome='unmounted')
    except BaseException:
        raise exception.DeviceMutationConflict() from None
