# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed private connector origin observation, without execution authority.

No command, filesystem mutation, arbitrary path or environment RPC. The result
belongs only to the caller's live private invocation, never logs or a journal.
This module deliberately has no Nova dependency.
"""
import contextlib
import ctypes
import os
import platform
import re
import stat
import struct
import uuid

from os_brick import privileged

_PATH = 0x200000
_INCARNATION = (os.getpid(), str(uuid.uuid4()))


class ObservationIncomplete(Exception):
    def __init__(self, *args, **kwargs):
        super().__init__('Connector origin observation incomplete')


def _fail():
    raise ObservationIncomplete() from None


def _after_fork():
    global _INCARNATION
    _INCARNATION = (os.getpid(), str(uuid.uuid4()))


os.register_at_fork(after_in_child=_after_fork)


def _exact(value, names):
    if type(value) is not dict or set(value) != set(names):
        _fail()


def _integer(value, maximum=2**64, minimum=0):
    if type(value) is not int or not minimum <= value < maximum:
        _fail()


def _uuid(value):
    if type(value) is not str or str(uuid.UUID(value)) != value:
        _fail()


def _path_value(value):
    if value is not None and (type(value) is not str or len(value) > 8192 or
                             any(not 32 <= ord(c) <= 126 for c in value)):
        _fail()


def _credentials(text):
    if type(text) is not str or len(text) > 65536:
        _fail()
    values = {}
    names = ('Uid', 'Gid', 'Groups', 'Umask', 'CapInh', 'CapPrm', 'CapEff',
             'CapBnd', 'CapAmb', 'NoNewPrivs', 'Seccomp')
    for name in names:
        found = re.findall(r'^' + name + r':([^\n]*)$', text, re.M)
        if len(found) != 1:
            _fail()
        values[name] = found[0].strip()
    for name in ('Uid', 'Gid', 'Groups'):
        if values[name] and not re.fullmatch(r'[0-9]+(?:[ \t]+[0-9]+)*', values[name]):
            _fail()
    if (not re.fullmatch('[0-7]{4}', values['Umask']) or
            values['NoNewPrivs'] not in ('0', '1') or values['Seccomp'] not in ('0', '1', '2')):
        _fail()
    return dict(uid=tuple(map(int, values['Uid'].split())),
                gid=tuple(map(int, values['Gid'].split())),
                groups=tuple(map(int, values['Groups'].split())),
                umask=int(values['Umask'], 8),
                capabilities={key: values[name] for key, name in (
                    ('inheritable', 'CapInh'), ('permitted', 'CapPrm'),
                    ('effective', 'CapEff'), ('bounding', 'CapBnd'), ('ambient', 'CapAmb'))},
                no_new_privs=int(values['NoNewPrivs']), seccomp=int(values['Seccomp']))


def validate_origin(value):
    try:
        _exact(value, ('version', 'origin', 'incarnation', 'pid', 'boot_id',
                       'root', 'namespaces', 'credentials', 'path', 'default_path'))
        if type(value['version']) is not int or value['version'] != 1 or value['origin'] not in ('osbrick', 'compute'):
            _fail()
        _uuid(value['incarnation']); _uuid(value['boot_id'])
        _integer(value['pid'], 2**31, 1)
        _exact(value['root'], ('dev', 'ino', 'mode', 'uid', 'gid', 'mount_id'))
        for item in value['root'].values():
            _integer(item)
        if not stat.S_ISDIR(value['root']['mode']):
            _fail()
        _integer(value['root']['mount_id'], 2**31, 1)
        _exact(value['namespaces'], ('mnt', 'net'))
        for item in value['namespaces'].values():
            _exact(item, ('dev', 'ino'))
            for identity in item.values():
                _integer(identity, minimum=1)
        cred = value['credentials']
        _exact(cred, ('uid', 'gid', 'groups', 'umask', 'capabilities', 'no_new_privs', 'seccomp'))
        for name in ('uid', 'gid', 'groups'):
            ids = cred[name]
            if type(ids) is not tuple or (len(ids) != 4 if name != 'groups' else len(ids) > 1024):
                _fail()
            for identity in ids:
                _integer(identity, 2**32)
        if len(set(cred['groups'])) != len(cred['groups']):
            _fail()
        _integer(cred['umask'], 0o1000)
        _integer(cred['no_new_privs'], 2); _integer(cred['seccomp'], 3)
        _exact(cred['capabilities'], ('inheritable', 'permitted', 'effective', 'bounding', 'ambient'))
        for item in cred['capabilities'].values():
            if type(item) is not str or not re.fullmatch('[0-9a-f]{16}', item):
                _fail()
        _path_value(value['path']); _path_value(value['default_path'])
        if type(value['default_path']) is not str or not value['default_path']:
            _fail()
    except BaseException:
        _fail()


def require_origin(expected, current):
    validate_origin(expected); validate_origin(current)
    if expected != current:
        _fail()


def _magic(fd):
    # Fixed Linux x86_64 fstatfs ABI. The buffer exceeds sizeof(struct statfs).
    data = ctypes.create_string_buffer(256)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.fstatfs(ctypes.c_int(fd), ctypes.byref(data)) != 0:
        _fail()
    return struct.unpack_from('<Q', data.raw)[0]


def _identity(fd):
    value = os.fstat(fd)
    return dict(dev=value.st_dev, ino=value.st_ino, mode=value.st_mode,
                uid=value.st_uid, gid=value.st_gid)


def _read(path):
    if (path not in ('/proc/thread-self/status', '/proc/sys/kernel/random/boot_id') and
            not re.fullmatch(r'/proc/thread-self/fdinfo/[0-9]+', path)):
        _fail()
    return _proc_text(path, 65536, 'ascii')


def _mountinfo():
    # Fixed actual-thread table; no /proc/mounts fallback.
    return _proc_text('/proc/thread-self/mountinfo', 8 * 1024 * 1024, 'utf-8')


def _proc_text(path, limit, encoding):
    pinned = os.open(path, _PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = _identity(pinned)
        if not stat.S_ISREG(before['mode']) or _magic(pinned) != 0x9fa0:
            _fail()
        fd = os.open('/proc/thread-self/fd/' + str(pinned), os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
        try:
            if _identity(fd) != before or _magic(fd) != 0x9fa0:
                _fail()
            data = bytearray()
            while len(data) <= limit:
                chunk = os.read(fd, min(4096, limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > limit or _identity(fd) != before or _identity(pinned) != before:
                _fail()
            return data.decode(encoding)
        finally:
            os.close(fd)
    finally:
        os.close(pinned)


def _root_value(fd):
    value = _identity(fd)
    found = re.findall(r'^mnt_id:\s*([0-9]+)$', _read('/proc/thread-self/fdinfo/' + str(fd)), re.M)
    if not stat.S_ISDIR(value['mode']) or len(found) != 1:
        _fail()
    return dict(value, mount_id=int(found[0]))


@contextlib.contextmanager
def _root():
    flags = _PATH | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_DIRECTORY
    fd = os.open('/', flags)
    try:
        before = _root_value(fd)
        yield before.copy()
        current = os.open('/', flags)
        try:
            if _root_value(current) != before or _root_value(fd) != before:
                _fail()
        finally:
            os.close(current)
    finally:
        os.close(fd)


def _namespace(fd):
    value = _identity(fd)
    if not stat.S_ISREG(value['mode']) or _magic(fd) != 0x6e736673:
        _fail()
    return dict(dev=value['dev'], ino=value['ino'])


@contextlib.contextmanager
def _namespaces():
    with contextlib.ExitStack() as stack:
        held, values = {}, {}
        for name in ('mnt', 'net'):
            # Only these exact kernel nsfs links are intentionally followed.
            fd = os.open('/proc/thread-self/ns/' + name, _PATH | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            held[name], values[name] = fd, _namespace(fd)
        yield {key: value.copy() for key, value in values.items()}
        for name in ('mnt', 'net'):
            fd = os.open('/proc/thread-self/ns/' + name, _PATH | os.O_CLOEXEC)
            try:
                if _namespace(fd) != values[name] or _namespace(held[name]) != values[name]:
                    _fail()
            finally:
                os.close(fd)


def _observe(origin):
    try:
        if (origin not in ('osbrick', 'compute') or platform.system() != 'Linux' or
                platform.machine() != 'x86_64' or _INCARNATION[0] != os.getpid()):
            _fail()
        path, default_path = os.environ.get('PATH'), os.defpath
        boot = _read('/proc/sys/kernel/random/boot_id')
        if not boot.endswith('\n'):
            _fail()
        credentials = _credentials(_read('/proc/thread-self/status'))
        with _root() as root, _namespaces() as namespaces:
            result = dict(version=1, origin=origin, incarnation=_INCARNATION[1],
                          pid=os.getpid(), boot_id=boot[:-1], root=root,
                          namespaces=namespaces, credentials=credentials,
                          path=path, default_path=default_path)
            validate_origin(result)
            if (os.environ.get('PATH') != path or os.defpath != default_path or
                    _read('/proc/sys/kernel/random/boot_id') != boot or
                    _credentials(_read('/proc/thread-self/status')) != credentials or
                    os.getpid() != _INCARNATION[0] or result['incarnation'] != _INCARNATION[1]):
                _fail()
            return result
    except BaseException:
        _fail()


class _PrivateReply(dict):
    # Installed daemon logs repr(reply) before msgpack serialization. msgpack's
    # default non-strict dict encoding preserves values without using repr.
    # The installed client decodes this as an ordinary closed dict, not a class.
    def __repr__(self):
        return '<private connector origin>'

    __str__ = __repr__


@privileged.default.entrypoint
def observe_origin():
    return _PrivateReply(_observe('osbrick'))


def observe_compute_origin():
    """Local compute producer, intentionally NOT a privileged entrypoint."""
    return _observe('compute')


@privileged.default.entrypoint
def root_overlay(expected_origin):
    # Closed observation only, executed in the actual os-brick default worker.
    from os_brick.privileged import ordinary_connector_overlay
    return _PrivateReply(ordinary_connector_overlay.observe(expected_origin))


@privileged.default.entrypoint
def read_initiator(expected_origin):
    from os_brick.privileged import ordinary_connector_files
    return _PrivateReply(ordinary_connector_files.observe('initiator', expected_origin))


@privileged.default.entrypoint
def read_system_uuid(expected_origin):
    from os_brick.privileged import ordinary_connector_files
    return _PrivateReply(ordinary_connector_files.observe('system_uuid', expected_origin))


@privileged.default.entrypoint
def observe_identity(expected_origin, name):
    from os_brick.privileged import ordinary_connector_identity
    return _PrivateReply(ordinary_connector_identity._observe(expected_origin, name, 'osbrick'))


@privileged.default.entrypoint
def create_identity(expected_origin, compute_snapshot, worker_snapshot, system_uuid):
    from os_brick.privileged import ordinary_connector_identity
    return _PrivateReply(ordinary_connector_identity.create(
        expected_origin, compute_snapshot, worker_snapshot, system_uuid))


@privileged.default.entrypoint
def mkdir_identity(expected_origin, compute_snapshot, worker_snapshot):
    from os_brick.privileged import ordinary_connector_identity
    return _PrivateReply(ordinary_connector_identity.mkdir(
        expected_origin, compute_snapshot, worker_snapshot))
