# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Forward-sealed ordinary NFS backing resources, never arbitrary path probes."""
import json
import contextlib
import re
import os
import uuid
import stat
import sys
import platform

import nova.privsep
from nova.privsep import ordinary_luks

from nova.compute import device_mutation_contract as common
from nova import exception

MAX_DEPTH = 200
MAX_CONTROL = 4 * 1024 * 1024
MAX_ENTRIES = 65536


def _uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except (ValueError, AttributeError):
        return False


def filename(value):
    if (not isinstance(value, str) or not value or value in ('.', '..') or
            '/' in value or ':' in value or '\x00' in value or not value.isprintable() or
            len(value.encode('utf-8')) > 255):
        common.conflict()
    return value


def base_candidates(active):
    filename(active)
    base, separator, suffix = active.rpartition('.')
    result = [active]
    if separator and base and _uuid(suffix):
        result.append(filename(base))
    return result


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            common.conflict()
        result[key] = value
    return result


def control_map(raw, base, active):
    try:
        filename(base)
        filename(active)
        if not isinstance(raw, str) or len(raw.encode('utf-8')) > MAX_CONTROL:
            common.conflict()
        value = json.loads(raw, object_pairs_hook=_pairs,
                           parse_constant=lambda unused: common.conflict())
        if (not isinstance(value, dict) or not 1 <= len(value) <= MAX_ENTRIES or
                value.get('active') != active):
            common.conflict()
        for key, name in value.items():
            if key != 'active' and not _uuid(key):
                common.conflict()
            filename(name)
            if name != base and (not name.startswith(base + '.') or
                                  not _uuid(name[len(base) + 1:])):
                common.conflict()
        return value
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _identity(value, directory=False):
    if not (stat.S_ISDIR(value.st_mode) if directory else stat.S_ISREG(value.st_mode)):
        common.conflict()
    return dict(dev=value.st_dev, ino=value.st_ino)


# Fixed Linux x86_64 O_PATH ABI, guarded by the public entrypoint.
_PATH = 0x200000
_KERNEL_LIMIT = 8 * 1024 * 1024


def _kernel_text(path):
    from nova.virt.libvirt import firmware_runtime
    # Pin before opening for data, including masked/non-proc special files.
    pinned = os.open(path, _PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        if (not stat.S_ISREG(os.fstat(pinned).st_mode) or
                firmware_runtime._magic(pinned) != 0x9fa0):
            common.conflict()
        readable = os.open(firmware_runtime._object_path(pinned), os.O_RDONLY |
                           os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            if (_identity(os.fstat(readable)) != _identity(os.fstat(pinned)) or
                    firmware_runtime._magic(readable) != 0x9fa0):
                common.conflict()
            data = bytearray()
            while len(data) <= _KERNEL_LIMIT:
                chunk = os.read(readable, min(65536, _KERNEL_LIMIT + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > _KERNEL_LIMIT:
                common.conflict()
            return data.decode('utf-8')
        finally:
            os.close(readable)
    finally:
        os.close(pinned)


def _mount_id(fd):
    entries = [line.split()[1:] for line in _kernel_text(
        '/proc/self/fdinfo/%d' % fd).splitlines() if line.startswith('mnt_id:')]
    if (len(entries) != 1 or len(entries[0]) != 1 or
            not entries[0][0].isdecimal() or int(entries[0][0]) < 1):
        common.conflict()
    return int(entries[0][0])


def _fd_identity(fd, directory=False):
    return dict(_identity(os.fstat(fd), directory), mount_id=_mount_id(fd))


def _mount(fd, path, expected):
    identity = _fd_identity(fd, directory=True)
    matches, points = [], []
    def decoded(value):
        return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), value)
    for line in _kernel_text('/proc/self/mountinfo').splitlines():
        left, right = line.split(' - ', 1)
        fields, fs = left.split(), right.split()
        if len(fields) < 6 or len(fs) < 3:
            common.conflict()
        target = decoded(fields[4])
        if target == path:
            points.append(int(fields[0]))
        if int(fields[0]) == identity['mount_id']:
            major, minor = [int(v) for v in fields[2].split(':')]
            matches.append(dict(id=int(fields[0]), parent=int(fields[1]),
                device=[major, minor], root=decoded(fields[3]), mountpoint=target,
                fstype=fs[0], export=decoded(fs[1])))
    if len(matches) != 1 or points != [identity['mount_id']]:
        common.conflict()
    value = matches[0]
    if (value['device'] != [os.major(identity['dev']), os.minor(identity['dev'])] or
            {k: value[k] for k in ('mountpoint', 'fstype', 'export')} != expected or
            value['fstype'] not in ('nfs', 'nfs4')):
        common.conflict()
    return value


def _mount_policy(fd, path, expected):
    """Private original fields, never argv, public output, or a digest."""
    mount = _mount(fd, path, expected)
    selected = []
    raw = _kernel_text('/proc/self/mountinfo')
    if not isinstance(raw, str) or len(raw.encode()) > _KERNEL_LIMIT:
        common.conflict()
    for line in raw.splitlines():
        if not line or len(line.encode()) > 65536 or line.count(' - ') != 1:
            common.conflict()
        left, right = line.split(' - ')
        fields, fs = left.split(' '), right.split(' ')
        tokens = fields + fs
        if (len(fields) < 6 or len(fs) != 3 or
                any(not token or not token.isprintable() or any(c.isspace() for c in token) or
                    re.search(r'\\(?![0-7]{3})', token) for token in tokens)):
            common.conflict()
        if fields[0] != str(mount['id']):
            continue
        def decoded(value):
            return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), value)
        observed = dict(id=int(fields[0]), parent=int(fields[1]),
            device=[int(v) for v in fields[2].split(':')], root=decoded(fields[3]),
            mountpoint=decoded(fields[4]), fstype=fs[0], export=decoded(fs[1]))
        if observed != mount or any(value.split(',', 1)[0] not in ('rw', 'ro') for value in (fields[5], fs[2])):
            common.conflict()
        selected.append(dict(mount=mount, mount_options=fields[5],
                             optional=fields[6:], super_options=fs[2]))
    if len(selected) != 1 or _fd_identity(fd, directory=True)['mount_id'] != mount['id']:
        common.conflict()
    return selected[0]


@contextlib.contextmanager
def _regular_fd(directory, name):
    from nova.virt.libvirt import firmware_runtime
    pinned = os.open(name, _PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=directory)
    try:
        # This type check precedes every data open, including FIFO/device paths.
        _identity(os.fstat(pinned))
        identity = _fd_identity(pinned)
        parent = _fd_identity(directory, directory=True)
        if (identity['dev'], identity['mount_id']) != (parent['dev'], parent['mount_id']):
            common.conflict()
        readable = os.open(firmware_runtime._object_path(pinned),
                           os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            if _fd_identity(readable) != identity:
                common.conflict()
            yield readable
            if _fd_identity(readable) != identity or _fd_identity(pinned) != identity:
                common.conflict()
        finally:
            os.close(readable)
    except FileNotFoundError:
        # Only the initial sibling lookup, outside this try, is absence.
        # Lost proc evidence or disappearance after pinning is a conflict.
        raise exception.DeviceMutationConflict() from None
    finally:
        os.close(pinned)


def _same_file(fd, directory, name, identity):
    if (_fd_identity(fd) != identity or
            _identity(os.stat(name, dir_fd=directory, follow_symlinks=False)) !=
            {k: identity[k] for k in ('dev', 'ino')}):
        common.conflict()
    current = os.open(name, _PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=directory)
    try:
        if _fd_identity(current) != identity:
            common.conflict()
    finally:
        os.close(current)


def _control(directory, active):
    matches = []
    for base in base_candidates(active):
        name = filename(base + '.info')
        try:
            # Missing candidate is allowed; no other error becomes absence.
            with _regular_fd(directory, name) as fd:
                before = os.fstat(fd)
                identity = _fd_identity(fd)
                if not 0 < before.st_size <= MAX_CONTROL:
                    common.conflict()
                raw = os.read(fd, MAX_CONTROL + 1)
                after = os.fstat(fd)
                if (len(raw) != before.st_size or any(getattr(before, key) != getattr(after, key)
                        for key in ('st_size', 'st_mtime_ns', 'st_ctime_ns'))):
                    common.conflict()
                value = control_map(raw.decode('utf-8'), base, active)
                _same_file(fd, directory, name, identity)
                matches.append(dict(name=name, base=base, file=identity, mapping=value))
        except FileNotFoundError:
            continue
    if len(matches) > 1:
        common.conflict()
    return matches[0] if matches else None


def _member(directory, name, image_format, encrypted, encryption):
    filename(name)
    with _regular_fd(directory, name) as fd:
        identity = _fd_identity(fd)
        size = os.fstat(fd).st_size
        if not 0 < size < 2 ** 63:
            common.conflict()
        def exact(length, offset):
            if offset < 0 or offset + length > size:
                common.conflict()
            data = os.pread(fd, length, offset)
            if len(data) != length:
                common.conflict()
            return data
        if image_format is None:
            image_format = 'qcow2' if exact(4, 0) == b'QFI\xfb' else 'raw'
        if image_format not in ('raw', 'qcow2'):
            common.conflict()
        container = header = dirty = backing = None
        if image_format == 'qcow2':
            layout = ordinary_luks.qcow_layout(exact, size, encrypted=encrypted)
            container, dirty = layout['container'], layout['dirty']
            if container['incompatible'] & 4 or container['compression']:
                # Separate external-data resource and actual-build zstd rows.
                raise exception.DeviceMutationUnsupported()
            if encrypted:
                def public(length, offset):
                    if offset < 0 or offset + length > container['crypto_length']:
                        common.conflict()
                    return exact(length, container['crypto_offset'] + offset)
                header = ordinary_luks.public_header(public, container['crypto_length'],
                                                      encryption, metadata_extent=True)
            if container['backing_offset']:
                edge = exact(container['backing_size'], container['backing_offset']).decode('utf-8')
                backing = dict(name=filename(edge), format=layout['backing_format'])
        elif encrypted:
            header = ordinary_luks.public_header(exact, size, encryption)
        latest = os.fstat(fd).st_size
        if image_format == 'qcow2':
            ordinary_luks._qcow_layout(container, latest, dirty, encrypted=encrypted)
        elif latest != size:
            common.conflict()
        _same_file(fd, directory, name, identity)
        return dict(name=name, format=image_format, file=identity,
                    physical_size=latest, container=container, header=header,
                    dirty=dirty, backing=backing)


def _graph(directory, active, image_format, encrypted, encryption):
    control = _control(directory, active)
    allowed = ({control['base']} | set(control['mapping'].values())) if control else {active}
    nodes, identities, names = [], set(), set()
    name, selected_format = active, image_format
    while True:
        if name not in allowed or name in names or len(nodes) >= MAX_DEPTH:
            common.conflict()
        node = _member(directory, name, selected_format, encrypted, encryption)
        identity = (node['file']['dev'], node['file']['ino'])
        if identity in identities:
            common.conflict()
        identities.add(identity)
        names.add(name)
        nodes.append(node)
        edge = node['backing']
        if edge is None:
            break
        if control is None:
            common.conflict()
        name, selected_format = edge['name'], edge['format']
    if _control(directory, active) != control:
        common.conflict()
    return dict(control=control, nodes=nodes)


def stable(value):
    return dict(value, nodes=[ordinary_luks.stable_header(node) for node in value['nodes']])


def validate(value, path, image_format, encrypted, encryption):
    """Validate public transport data without consulting paths or native state."""
    common.exact(value, ('version', 'source', 'directory', 'mount', 'encrypted', 'control', 'nodes'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['source'] != path or not os.path.isabs(path) or
            os.path.normpath(path) != path or type(encrypted) is not bool or
            type(value['encrypted']) is not bool or value['encrypted'] != encrypted):
        common.conflict()
    def identity(v):
        common.exact(v, ('dev', 'ino', 'mount_id'))
        if any(type(n) is not int or n < 0 for n in v.values()):
            common.conflict()
        if v['mount_id'] < 1:
            common.conflict()
        return (v['dev'], v['ino'])
    directory = value['directory']
    common.exact(directory, ('path', 'resolved', 'file'))
    identity(directory['file'])
    if (directory['path'] != os.path.dirname(path) or
            not os.path.isabs(directory['resolved']) or
            os.path.normpath(directory['resolved']) != directory['resolved']):
        common.conflict()
    mounted = value['mount']
    common.exact(mounted, ('id', 'parent', 'device', 'root', 'mountpoint', 'fstype', 'export'))
    if (type(mounted['id']) is not int or mounted['id'] != directory['file']['mount_id'] or
            type(mounted['parent']) is not int or mounted['parent'] < 0 or
            not isinstance(mounted['device'], list) or len(mounted['device']) != 2 or
            any(type(v) is not int or v < 0 for v in mounted['device']) or
            not isinstance(mounted['root'], str) or not mounted['root'].startswith('/') or
            mounted['mountpoint'] != directory['path'] or mounted['fstype'] not in ('nfs', 'nfs4') or
            not isinstance(mounted['export'], str) or not mounted['export']):
        common.conflict()
    def same_mount(v):
        if any(v[k] != directory['file'][k] for k in ('dev', 'mount_id')):
            common.conflict()
    active = filename(os.path.basename(path))
    control = value['control']
    allowed = {active}
    if control is not None:
        common.exact(control, ('name', 'base', 'file', 'mapping'))
        identity(control['file'])
        same_mount(control['file'])
        if (control['base'] not in base_candidates(active) or
                control['name'] != filename(control['base'] + '.info')):
            common.conflict()
        if control_map(json.dumps(control['mapping']), control['base'], active) != control['mapping']:
            common.conflict()
        allowed |= {control['base']} | set(control['mapping'].values())
    nodes = value['nodes']
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_DEPTH:
        common.conflict()
    identities, names = set(), set()
    name, selected_format = active, image_format
    for index, node in enumerate(nodes):
        common.exact(node, ('name', 'format', 'file', 'physical_size', 'container',
                            'header', 'dirty', 'backing'))
        number = identity(node['file'])
        same_mount(node['file'])
        if (node['name'] != name or name not in allowed or name in names or
                number in identities or node['format'] not in ('raw', 'qcow2') or
                selected_format is not None and node['format'] != selected_format or
                type(node['physical_size']) is not int or not 0 < node['physical_size'] < 2 ** 63):
            common.conflict()
        identities.add(number)
        names.add(name)
        if node['format'] == 'qcow2':
            c = node['container']
            ordinary_luks._qcow_layout(c, node['physical_size'], node['dirty'], encrypted=encrypted)
            if c['incompatible'] & 4 or c['compression']:
                raise exception.DeviceMutationUnsupported()
            if encrypted:
                ordinary_luks.validate_public(node['header'], c['crypto_length'],
                                              encryption, metadata_extent=True)
            elif node['header'] is not None:
                common.conflict()
            if bool(c['backing_offset']) != (node['backing'] is not None):
                common.conflict()
        else:
            if any(node[k] is not None for k in ('container', 'dirty', 'backing')):
                common.conflict()
            if encrypted:
                ordinary_luks.validate_public(node['header'], node['physical_size'], encryption)
            elif node['header'] is not None:
                common.conflict()
        edge = node['backing']
        if index == len(nodes) - 1:
            if edge is not None:
                common.conflict()
        else:
            common.exact(edge, ('name', 'format'))
            if (control is None or edge['format'] not in (None, 'raw', 'qcow2') or
                    len(filename(edge['name']).encode('utf-8')) != node['container']['backing_size']):
                common.conflict()
            name, selected_format = edge['name'], edge['format']
    return value


def _observe(path, image_format, encrypted, encryption, expected_mount, _private_policy=False):
    try:
        if (not os.path.isabs(path) or os.path.normpath(path) != path or
                image_format not in ('raw', 'qcow2') or type(encrypted) is not bool or
                not isinstance(encryption, dict) or not encrypted and encryption):
            common.conflict()
        active = filename(os.path.basename(path))
        parent = os.path.dirname(path)
        resolved = os.path.realpath(parent)
        before = _identity(os.stat(parent), directory=True)
        fd = os.open(resolved, _PATH | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if _identity(os.fstat(fd), directory=True) != before:
                common.conflict()
            pinned = _fd_identity(fd, directory=True)
            mount = _mount(fd, parent, expected_mount)
            policy = _mount_policy(fd, parent, expected_mount) if _private_policy else None
            first = _graph(fd, active, image_format, encrypted, encryption)
            current = _graph(fd, active, image_format, encrypted, encryption)
            if (stable(first) != stable(current) or _mount(fd, parent, expected_mount) != mount or
                    _fd_identity(fd, directory=True) != pinned or
                    _identity(os.fstat(fd), directory=True) != before or
                    _identity(os.stat(parent), directory=True) != before or
                    os.path.realpath(parent) != resolved):
                common.conflict()
            result = dict(version=1, source=path, directory=dict(path=parent, resolved=resolved,
                          file=pinned), mount=mount, encrypted=encrypted, **current)
            validate(result, path, image_format, encrypted, encryption)
            if _private_policy:
                if policy['mount'] != mount or _mount_policy(fd, parent, expected_mount) != policy:
                    common.conflict()
                return dict(version=1, graph=result, policy=policy)
            return result
        finally:
            # Read-only observation descriptors; no file/mount/volume cleanup.
            os.close(fd)
    except exception.DeviceMutationUnsupported:
        raise
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def observe(path, image_format, encrypted, encryption, expected_mount):
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        raise exception.DeviceMutationUnsupported()
    return _observe(path, image_format, encrypted, encryption, expected_mount)


def validate_swap(value, path, image_format, expected):
    common.exact(value, ('version', 'graph', 'policy'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    validate(value['graph'], path, image_format, False, {})
    policy = value['policy']
    common.exact(policy, ('mount', 'mount_options', 'optional', 'super_options'))
    if (policy['mount'] != value['graph']['mount'] or
            {k: policy['mount'][k] for k in ('mountpoint', 'fstype', 'export')} != expected or
            not isinstance(policy['optional'], list) or len(policy['optional']) > 64):
        common.conflict()
    tokens = [policy['mount_options'], policy['super_options']] + policy['optional']
    if (any(not isinstance(token, str) or not token or not token.isprintable() or
            len(token.encode()) > 65536 or any(c.isspace() for c in token) or
            re.search(r'\\(?![0-7]{3})', token) for token in tokens) or
            sum(len(token.encode()) for token in tokens) > 65536 or
            any(token.split(',', 1)[0] not in ('rw', 'ro') for token in tokens[:2])):
        common.conflict()
    return value


def _observe_swap(path, image_format, expected_mount):
    return validate_swap(_observe(path, image_format, False, {}, expected_mount, _private_policy=True),
                         path, image_format, expected_mount)


@nova.privsep.sys_admin_pctxt.entrypoint
def observe_swap(path, image_format, expected_mount):
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        raise exception.DeviceMutationUnsupported()
    return _observe_swap(path, image_format, expected_mount)
