# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Read-only exclusion evidence for local Guest disk backing chains.

This is neither NFS ownership nor a mount/remove capability. Raw/qcow2 chains
must have explicit formats and one ext4/XFS mount. XML-qualified LUKS1 layers
use public header fields only. External data remains outside this profile.
"""
import os
import platform
import re
import sys

import nova.privsep
from nova import exception
from nova.compute import device_mutation_contract as common
from nova.privsep import ordinary_luks
from nova.privsep import ordinary_nfs_graph as files

_MAGIC = {'ext4': 0xef53, 'xfs': 0x58465342}


def _identity(value):
    common.exact(value, ('dev', 'ino', 'mount_id'))
    if (any(type(v) is not int or v < 0 for v in value.values()) or
            value['mount_id'] < 1):
        common.conflict()


def _row(line):
    if not isinstance(line, str) or len(line.encode()) > 65536 or line.count(' - ') != 1:
        common.conflict()
    left, right = line.split(' - ')
    fields, fs = left.split(' '), right.split(' ')
    if (len(fields) < 6 or len(fields) > 70 or len(fs) != 3 or
            any(not v or not v.isprintable() or any(c.isspace() for c in v) or
                re.search(r'\\(?![0-7]{3})', v) for v in fields + fs) or
            any(v.split(',', 1)[0] not in ('rw', 'ro') for v in (fields[5], fs[2]))):
        common.conflict()
    def decoded(value):
        return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), value)
    device = [int(v) for v in fields[2].split(':')]
    point = decoded(fields[4])
    if (int(fields[0]) < 1 or int(fields[1]) < 0 or len(device) != 2 or
            min(device) < 0 or not decoded(fields[3]).startswith('/') or
            not point.startswith('/') or os.path.normpath(point) != point):
        common.conflict()
    return dict(id=int(fields[0]), device=device, mountpoint=point, fstype=fs[0], line=line)


def _policy(fd):
    from nova.virt.libvirt import firmware_runtime
    identity = files._fd_identity(fd, directory=True)
    rows = [_row(line) for line in files._kernel_text('/proc/self/mountinfo').splitlines()]
    selected = [row for row in rows if row['id'] == identity['mount_id']]
    if len(selected) != 1:
        common.conflict()
    result = selected[0]
    if result['fstype'] not in _MAGIC:
        raise exception.DeviceMutationUnsupported()
    if (result['device'] != [os.major(identity['dev']), os.minor(identity['dev'])] or
            firmware_runtime._magic(fd) != _MAGIC[result['fstype']]):
        common.conflict()
    return result


def _path(path):
    if (not isinstance(path, str) or not path.startswith('/') or
            not path.isprintable() or len(path.encode()) > 4096):
        common.conflict()
    files.filename(os.path.basename(path))
    return path


def _edge(edge):
    if (not isinstance(edge, str) or not edge or not edge.isprintable() or
            len(edge.encode()) > 1023):
        common.conflict()
    if ':' in edge:
        raise exception.DeviceMutationUnsupported()
    files.filename(os.path.basename(edge))
    return edge


def _child(path, edge):
    # QEMU path_combine concatenates; normpath before opening would change
    # link/../base when link is a symlink to another directory.
    _edge(edge)
    return _path(edge if edge.startswith('/') else os.path.dirname(path) + '/' + edge)


def _encrypted(value):
    value = [] if value is None else value
    if (not isinstance(value, list) or len(value) > 200 or
            any(type(index) is not int or not 0 <= index < 200 for index in value) or
            value != sorted(set(value))):
        common.conflict()
    return value


def _validate_node(value):
    common.exact(value, ('source', 'format', 'encrypted', 'directory', 'policy', 'node'))
    path, image_format = _path(value['source']), value['format']
    encrypted = value['encrypted']
    if image_format not in ('raw', 'qcow2') or type(encrypted) is not bool:
        common.conflict()
    directory, node, policy = value['directory'], value['node'], value['policy']
    common.exact(directory, ('path', 'resolved', 'file'))
    _identity(directory['file'])
    if (directory['path'] != os.path.dirname(path) or
            not isinstance(directory['resolved'], str) or
            not directory['resolved'].startswith('/') or
            os.path.normpath(directory['resolved']) != directory['resolved'] or
            not directory['resolved'].isprintable() or len(directory['resolved'].encode()) > 4096):
        common.conflict()
    common.exact(policy, ('id', 'device', 'mountpoint', 'fstype', 'line'))
    if (policy != _row(policy['line']) or policy['fstype'] not in _MAGIC or
            type(policy['id']) is not int or policy['id'] != directory['file']['mount_id'] or
            not isinstance(policy['device'], list) or len(policy['device']) != 2 or
            any(type(v) is not int or v < 0 for v in policy['device']) or
            policy['device'] != [os.major(directory['file']['dev']), os.minor(directory['file']['dev'])] or
            not (directory['resolved'] == policy['mountpoint'] or
                 directory['resolved'].startswith(policy['mountpoint'].rstrip('/') + '/'))):
        common.conflict()
    common.exact(node, ('name', 'format', 'file', 'physical_size', 'container', 'header', 'dirty', 'backing'))
    _identity(node['file'])
    if (node['name'] != files.filename(os.path.basename(path)) or node['format'] != image_format or
            any(node['file'][k] != directory['file'][k] for k in ('dev', 'mount_id')) or
            type(node['physical_size']) is not int or not 0 < node['physical_size'] < 2 ** 63 or
            not encrypted and node['header'] is not None):
        common.conflict()
    if image_format == 'qcow2':
        ordinary_luks._qcow_layout(node['container'], node['physical_size'], node['dirty'], encrypted=encrypted)
        c = node['container']
        if c['incompatible'] & 4 or c['compression']:
            raise exception.DeviceMutationUnsupported()
        if encrypted:
            ordinary_luks.validate_public(node['header'], c['crypto_length'], {}, metadata_extent=True)
        if bool(c['backing_offset']) != bool(node['backing']) or bool(c['backing_size']) != bool(node['backing']):
            common.conflict()
        if node['backing'] is not None:
            common.exact(node['backing'], ('name', 'format'))
            edge = _edge(node['backing']['name'])
            if len(edge.encode()) != c['backing_size']:
                common.conflict()
            if node['backing']['format'] not in ('raw', 'qcow2'):
                raise exception.DeviceMutationUnsupported()
    elif node['container'] is not None or node['dirty'] is not None:
        common.conflict()
    elif node['backing'] is not None:
        common.conflict()
    elif encrypted:
        ordinary_luks.validate_public(node['header'], node['physical_size'], {})


def validate(value, path, image_format, encrypted=None):
    common.exact(value, ('version', 'source', 'format', 'encrypted', 'nodes'))
    encrypted = _encrypted(encrypted)
    _path(path)
    if (type(value['version']) is not int or value['version'] != 3 or
            value['source'] != path or value['format'] != image_format or
            not isinstance(value['encrypted'], list) or
            _encrypted(value['encrypted']) != encrypted or
            image_format not in ('raw', 'qcow2') or os.path.normpath(path) != path or
            not isinstance(value['nodes'], list) or not 1 <= len(value['nodes']) <= 200 or
            encrypted and encrypted[-1] >= len(value['nodes'])):
        common.conflict()
    seen, expected, policy = set(), (path, image_format), None
    for depth, item in enumerate(value['nodes']):
        _validate_node(item)
        node = item['node']
        identity = (node['file']['dev'], node['file']['ino'])
        if ((item['source'], item['format']) != expected or item['encrypted'] != (depth in encrypted) or identity in seen or
                policy is not None and item['policy'] != policy):
            common.conflict()
        seen.add(identity)
        policy = item['policy']
        edge = node['backing']
        expected = (_child(item['source'], edge['name']), edge['format']) if edge else None
    if expected is not None:
        common.conflict()
    return value


def stable(value):
    return dict(value, nodes=[dict(item, node=ordinary_luks.stable_header(item['node']))
                             for item in value['nodes']])


def _member(directory, name, image_format, encrypted=False):
    # Local backing edges can cross directories. Do not widen the NFS sibling
    # reader or use its implicit format detection for this separate profile.
    with files._regular_fd(directory, name) as fd:
        identity, size = files._fd_identity(fd), os.fstat(fd).st_size
        if not 0 < size < 2 ** 63:
            common.conflict()
        def exact(length, offset):
            if offset < 0 or offset + length > size:
                common.conflict()
            data = os.pread(fd, length, offset)
            if len(data) != length:
                common.conflict()
            return data
        container = dirty = backing = header = None
        if image_format == 'qcow2':
            layout = ordinary_luks.qcow_layout(exact, size, encrypted=encrypted)
            container, dirty = layout['container'], layout['dirty']
            if container['incompatible'] & 4 or container['compression']:
                raise exception.DeviceMutationUnsupported()
            if encrypted:
                def public(length, offset):
                    if offset < 0 or offset + length > container['crypto_length']:
                        common.conflict()
                    return exact(length, container['crypto_offset'] + offset)
                header = ordinary_luks.public_header(public, container['crypto_length'], {}, metadata_extent=True)
            if container['backing_offset']:
                if layout['backing_format'] not in ('raw', 'qcow2'):
                    raise exception.DeviceMutationUnsupported()
                edge = _edge(exact(container['backing_size'], container['backing_offset']).decode('utf-8'))
                backing = dict(name=edge, format=layout['backing_format'])
        elif image_format != 'raw':
            common.conflict()
        elif encrypted:
            header = ordinary_luks.public_header(exact, size, {})
        latest = os.fstat(fd).st_size
        if image_format == 'qcow2':
            ordinary_luks._qcow_layout(container, latest, dirty, encrypted=encrypted)
        elif latest != size:
            common.conflict()
        files._same_file(fd, directory, name, identity)
        return dict(name=name, format=image_format, file=identity, physical_size=latest,
                    container=container, header=header, dirty=dirty, backing=backing)


def _one(path, image_format, encrypted):
    name, parent = files.filename(os.path.basename(path)), os.path.dirname(path)
    resolved = os.path.realpath(parent)
    before = files._identity(os.stat(parent), directory=True)
    fd = os.open(resolved, files._PATH | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        pinned = files._fd_identity(fd, directory=True)
        if {k: pinned[k] for k in ('dev', 'ino')} != before:
            common.conflict()
        policy = _policy(fd)
        result = dict(source=path, format=image_format, encrypted=encrypted,
            directory=dict(path=parent, resolved=resolved, file=pinned),
            policy=policy, node=_member(fd, name, image_format, encrypted))
        _validate_node(result)
        if (_policy(fd) != policy or files._fd_identity(fd, directory=True) != pinned or
                files._identity(os.stat(parent), directory=True) != before or
                os.path.realpath(parent) != resolved):
            common.conflict()
        return result
    finally:
        os.close(fd)


def _walk(path, image_format, encrypted):
    result = dict(version=3, source=path, format=image_format, encrypted=list(encrypted), nodes=[])
    seen, policy = set(), None
    for depth in range(200):
        item = _one(path, image_format, depth in encrypted)
        node = item['node']
        identity = (node['file']['dev'], node['file']['ino'])
        if identity in seen or policy is not None and item['policy'] != policy:
            common.conflict()
        seen.add(identity)
        policy = item['policy']
        result['nodes'].append(item)
        edge = node['backing']
        if edge is None:
            return validate(result, result['source'], result['format'], encrypted)
        path, image_format = _child(path, edge['name']), edge['format']
    common.conflict()


def _observe(path, image_format, encrypted=None):
    try:
        _path(path)
        encrypted = _encrypted(encrypted)
        if os.path.normpath(path) != path or image_format not in ('raw', 'qcow2'):
            common.conflict()
        first, current = _walk(path, image_format, encrypted), _walk(path, image_format, encrypted)
        if stable(first) != stable(current):
            common.conflict()
        return current
    except exception.DeviceMutationUnsupported:
        raise
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def observe(path, image_format, encrypted=None):
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        raise exception.DeviceMutationUnsupported()
    return _observe(path, image_format, encrypted)
