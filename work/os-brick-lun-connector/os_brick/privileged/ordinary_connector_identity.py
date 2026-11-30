# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed identity observations across original compute/worker origins.

Snapshots are private correlation, never parent authority or all-writer fencing.
Only the selected original getter's file is read; unrelated identities are not
opened merely to qualify a LightOS-only NQN observation.
"""
import contextlib
import copy
import os
import stat
import uuid

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_files as files
from os_brick.privileged import ordinary_connector_search as paths


def _value(name, value):
    limit = 223 if name == 'hostnqn' else 36
    if (type(value) is not str or not 0 < len(value) <= limit or
            any(not 33 <= ord(c) <= 126 for c in value)):
        origin._fail()
    if name == 'hostnqn':
        if not value.startswith(('nqn.', 'uuid:', 'eui.')):
            origin._fail()
    elif str(uuid.UUID(value)) != value.lower():
        origin._fail()


def _parent(value):
    origin._exact(value, ('dev', 'ino', 'mode', 'uid', 'gid', 'mount_id'))
    for item in value.values():
        origin._integer(item)
    if (not stat.S_ISDIR(value['mode']) or value['uid'] != 0 or value['mode'] & 0o022 or
            not 0 < value['mount_id'] < 2**31):
        origin._fail()


def validate(value):
    try:
        origin._exact(value, ('version', 'origin', 'name', 'kind', 'parents', 'file'))
        if (type(value['version']) is not int or value['version'] != 1 or
                value['name'] not in ('hostnqn', 'hostid') or
                value['kind'] not in ('present', 'file_absent', 'directory_absent')):
            origin._fail()
        origin.validate_origin(value['origin'])
        origin._exact(value['parents'], ('root', 'etc', 'nvme'))
        for name in ('root', 'etc'):
            _parent(value['parents'][name])
        if value['parents']['root'] != value['origin']['root']:
            origin._fail()
        if value['kind'] == 'directory_absent':
            if value['parents']['nvme'] is not None:
                origin._fail()
        else:
            _parent(value['parents']['nvme'])
        if value['kind'] == 'present':
            origin._exact(value['file'], ('value', 'identity'))
            _value(value['name'], value['file']['value'])
            identity = value['file']['identity']
            origin._exact(identity, ('dev', 'ino', 'mode', 'uid', 'gid', 'mount_id',
                                     'size', 'mtime_ns', 'ctime_ns'))
            for item in identity.values():
                origin._integer(item)
            if (not stat.S_ISREG(identity['mode']) or identity['uid'] != 0 or identity['mode'] & 0o022 or
                    not 0 < identity['size'] <= 4096 or not 0 < identity['mount_id'] < 2**31):
                origin._fail()
        elif value['file'] is not None:
            origin._fail()
    except BaseException:
        origin._fail()


def _observe(expected_origin, name, required):
    try:
        expected = copy.deepcopy(expected_origin)
        origin.validate_origin(expected)
        if expected['origin'] != required or name not in ('hostnqn', 'hostid'):
            origin._fail()
        origin.require_origin(expected, origin._observe(required))
        with contextlib.ExitStack() as stack:
            namespaces = stack.enter_context(origin._namespaces())
            if namespaces != expected['namespaces']:
                origin._fail()
            reader = files._Reader(expected, stack)
            etc = reader.walk(('etc',), directory=True)
            nvme = reader.walk(('etc', 'nvme'), missing=(1,), directory=True)
            parents = dict(root=reader.root_identity, etc=paths._directory(etc),
                           nvme=paths._directory(nvme) if nvme is not None else None)
            selected = None if nvme is None else reader.walk(('etc', 'nvme', name), missing=(2,))
            reader.check()
            if selected is None:
                kind, file = ('directory_absent' if nvme is None else 'file_absent'), None
            else:
                text = reader.contents(selected, 4096)
                reader.check()
                if reader.contents(selected, 4096) != text:
                    origin._fail()
                value = text.strip()
                _value(name, value)
                kind, file = 'present', dict(value=value, identity=paths._identity(selected))
            reader.check()
        origin.require_origin(expected, origin._observe(required))
        result = dict(version=1, origin=expected, name=name, kind=kind, parents=parents, file=file)
        validate(result)
        return result
    except BaseException:
        origin._fail()


def read_identity(expected_compute, name):
    """Local COMPUTE getter only; deliberately not a privileged entrypoint."""
    return _observe(expected_compute, name, 'compute')


def missing_target(compute, worker):
    """Same observed missing target, not execution permission or a live fence."""
    try:
        compute, worker = copy.deepcopy(compute), copy.deepcopy(worker)
        validate(compute); validate(worker)
        if (compute['origin']['origin'] != 'compute' or worker['origin']['origin'] != 'osbrick' or
                compute['name'] != worker['name'] or compute['kind'] != worker['kind'] or
                compute['kind'] not in ('file_absent', 'directory_absent') or
                compute['parents'] != worker['parents'] or
                any(compute['origin'][key] != worker['origin'][key] for key in ('boot_id', 'root')) or
                compute['origin']['namespaces']['mnt'] != worker['origin']['namespaces']['mnt']):
            origin._fail()
        return True
    except BaseException:
        origin._fail()


def creation(name, system_uuid):
    _value('hostid', system_uuid)
    if name == 'hostnqn':
        return ('nqn.2014-08.org.nvmexpress:uuid:' + system_uuid).encode('ascii')
    if name == 'hostid':
        return (system_uuid + '\n').encode('ascii')
    origin._fail()


def _create_once(parent, name):
    import ctypes
    if type(parent) is not int or parent < 0 or name not in ('hostnqn', 'hostid'):
        origin._fail()
    call = ctypes.CDLL(None, use_errno=True).openat
    call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint]
    call.restype = ctypes.c_int
    result = call(parent, name.encode('ascii'),
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    if result < 0:
        origin._fail()  # EEXIST/EINTR are never adoption/retry.
    return result


def _write_once(fd, data):
    import ctypes
    call = ctypes.CDLL(None, use_errno=True).write
    call.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    call.restype = ctypes.c_ssize_t
    buffer = ctypes.create_string_buffer(data)
    return call(fd, buffer, len(data))


def _sync_once(fd):
    import ctypes
    call = ctypes.CDLL(None, use_errno=True).fsync
    call.argtypes = [ctypes.c_int]
    call.restype = ctypes.c_int
    if call(fd) != 0:
        origin._fail()


def _close_once(fd):
    import ctypes
    call = ctypes.CDLL(None, use_errno=True).close
    call.argtypes = [ctypes.c_int]
    call.restype = ctypes.c_int
    if call(fd) != 0:
        origin._fail()


def _expected_missing(expected_origin, compute_snapshot, worker_snapshot, kind):
    expected, compute, worker = copy.deepcopy((expected_origin, compute_snapshot, worker_snapshot))
    origin.validate_origin(expected)
    missing_target(compute, worker)
    origin.require_origin(expected, worker['origin'])
    if expected['origin'] != 'osbrick' or worker['kind'] != kind:
        origin._fail()
    cred = expected['credentials']
    mode = 0o755 if kind == 'directory_absent' else 0o644
    parent = worker['parents']['etc' if kind == 'directory_absent' else 'nvme']
    if (cred['uid'] != (0,)*4 or cred['gid'] != (0,)*4 or cred['umask'] & mode or
            parent['gid'] != 0 or parent['mode'] & stat.S_ISGID):
        origin._fail()
    if _observe(expected, worker['name'], 'osbrick') != worker:
        origin._fail()
    return expected, compute, worker


@contextlib.contextmanager
def _creation_parent(expected, snapshot, directory=False):
    with contextlib.ExitStack() as stack:
        namespaces = stack.enter_context(origin._namespaces())
        if namespaces != expected['namespaces']:
            origin._fail()
        reader = files._Reader(expected, stack)
        etc = reader.walk(('etc',), directory=True)
        if paths._directory(etc) != snapshot['parents']['etc']:
            origin._fail()
        selected = etc if directory else reader.walk(('etc', 'nvme'), directory=True)
        key = 'etc' if directory else 'nvme'
        if paths._directory(selected) != snapshot['parents'][key]:
            origin._fail()
        fd = os.open('/proc/thread-self/fd/' + str(selected), os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NONBLOCK)
        stack.callback(os.close, fd)
        if paths._directory(fd) != snapshot['parents'][key]:
            origin._fail()
        reader.check()
        yield fd, reader
        reader.check()
        if paths._directory(fd) != snapshot['parents'][key]:
            origin._fail()


def _exact_created_bytes(snapshot, data):
    with contextlib.ExitStack() as stack:
        reader = files._Reader(snapshot['origin'], stack)
        selected = reader.walk(('etc', 'nvme', snapshot['name']))
        if paths._identity(selected) != snapshot['file']['identity']:
            origin._fail()
        for unused in range(2):
            if reader.contents(selected, 4096).encode('ascii') != data:
                origin._fail()
        reader.check()


def create(expected_origin, compute_snapshot, worker_snapshot, system_uuid):
    """One derived file create; fixed caller's live owner authorizes dispatch.

    Snapshot/UUID arguments alone are not a parent grant. The owner bridge must
    bind the genuine NVMe result and DMI provenance before this fixed endpoint.
    Every error/reply loss remains UNKNOWN; later existence cannot settle it.
    """
    try:
        expected, compute, worker = _expected_missing(expected_origin, compute_snapshot, worker_snapshot, 'file_absent')
        data = creation(worker['name'], system_uuid)
        with _creation_parent(expected, worker) as (parent, reader):
            if _observe(expected, worker['name'], 'osbrick') != worker:
                origin._fail()
            created = _create_once(parent, worker['name'])
            try:
                opened = paths._identity(created)
                if (opened['mode'] != stat.S_IFREG | 0o644 or opened['uid'] != 0 or
                        opened['gid'] != 0 or opened['size'] != 0):
                    origin._fail()
                if _write_once(created, data) != len(data):
                    origin._fail()
                _sync_once(created)
                written = paths._identity(created)
                if (written['size'] != len(data) or any(written[key] != opened[key] for key in
                        ('dev', 'ino', 'mode', 'uid', 'gid', 'mount_id'))):
                    origin._fail()
            finally:
                # One close, including EINTR; never retry a possibly reused FD.
                closing, created = created, None
                _close_once(closing)
            _sync_once(parent)
            after = _observe(expected, worker['name'], 'osbrick')
            if (after['kind'] != 'present' or after['parents'] != worker['parents'] or
                    after['file']['identity'] != written or after['file']['value'] != data.decode('ascii').strip()):
                origin._fail()
            _exact_created_bytes(after, data)
        if _observe(expected, worker['name'], 'osbrick') != after:
            origin._fail()
        return after
    except BaseException:
        origin._fail()


def mkdir(expected_origin, compute_snapshot, worker_snapshot):
    """One /etc/nvme creation; no existing-directory adoption or chmod."""
    try:
        expected, compute, worker = _expected_missing(expected_origin, compute_snapshot, worker_snapshot, 'directory_absent')
        with _creation_parent(expected, worker, directory=True) as (parent, reader):
            if _observe(expected, worker['name'], 'osbrick') != worker:
                origin._fail()
            # Pinned CPython's mkdirat path performs one call, including EINTR.
            os.mkdir('nvme', 0o755, dir_fd=parent)
            made = reader.walk(('etc', 'nvme'), directory=True)
            identity = paths._directory(made)
            if identity['mode'] != stat.S_IFDIR | 0o755 or identity['gid'] != 0:
                origin._fail()
            readable = os.open('/proc/thread-self/fd/' + str(made), os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NONBLOCK)
            reader.stack.callback(os.close, readable)
            if paths._directory(readable) != identity:
                origin._fail()
            _sync_once(readable)
            _sync_once(parent)
            after = _observe(expected, worker['name'], 'osbrick')
            if (after['kind'] != 'file_absent' or after['parents']['nvme'] != identity or
                    any(after['parents'][key] != worker['parents'][key] for key in ('root', 'etc')) or
                    paths._directory(readable) != identity):
                origin._fail()
        if _observe(expected, worker['name'], 'osbrick') != after:
            origin._fail()
        return after
    except BaseException:
        origin._fail()
