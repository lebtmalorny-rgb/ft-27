# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed public Ceph mount observation on Linux6.8 x86_64.

No executable, mount, key or mutation. Multiple reads are checked for agreement;
they are not an atomic kernel snapshot or settlement of an uncertain effect.
"""
import contextlib
import ctypes
import os
import re
import stat
import struct

from nova.compute import ceph_mount_state as state
from nova.compute import device_mutation_contract as common
from nova import exception
from nova.privsep import ceph_kernel as kernel


def _statx(fd):
    kernel._uname()
    if type(fd) is not int or fd < 0:
        common.conflict()
    buffer = (ctypes.c_ubyte * 256)()
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    result = libc.syscall(ctypes.c_long(332), ctypes.c_int(fd), ctypes.c_char_p(b''),
        ctypes.c_uint(0x1100), ctypes.c_uint(0x47ff), ctypes.cast(buffer, ctypes.c_void_p))
    if result != 0 or struct.unpack_from('<I', buffer, 0)[0] & 0x47ff != 0x47ff:
        common.conflict()
    value = dict(mode=struct.unpack_from('<H', buffer, 28)[0],
        uid=struct.unpack_from('<I', buffer, 20)[0], gid=struct.unpack_from('<I', buffer, 24)[0],
        ino=struct.unpack_from('<Q', buffer, 32)[0],
        device=list(struct.unpack_from('<II', buffer, 136)),
        mount_unique_id=struct.unpack_from('<Q', buffer, 144)[0])
    current = os.fstat(fd)
    if (value['mount_unique_id'] <= 2**32 or value['ino'] != current.st_ino or
            value['mode'] != current.st_mode or value['uid'] != current.st_uid or
            value['gid'] != current.st_gid or value['device'] != [
                os.major(current.st_dev), os.minor(current.st_dev)]):
        common.conflict()
    return value


def _namespace_identity(fd):
    value = os.fstat(fd)
    if (not stat.S_ISREG(value.st_mode) or
            kernel.firmware_runtime._magic(fd) != 0x6e736673):
        common.conflict()
    return dict(dev=value.st_dev, ino=value.st_ino)


@contextlib.contextmanager
def _namespace():
    # This fixed kernel namespace link is intentionally followed with O_PATH,
    # then checked as nsfs. No special-file data open or namespace switch.
    fd = os.open('/proc/self/ns/mnt', os.O_PATH | os.O_CLOEXEC)
    try:
        yield _namespace_identity(fd)
    finally:
        os.close(fd)


def _boot():
    raw = kernel._read('/proc/sys/kernel/random/boot_id', limit=64).decode('ascii')
    if not raw.endswith('\n'):
        common.conflict()
    result = raw[:-1]
    common.uuid(result)
    return result


def _record(path):
    return state.parse(kernel._read('/proc/self/mountinfo', limit=8 * 1024 * 1024).decode('utf-8'), path)


def _ordinary_id(fd):
    text = kernel._read('/proc/self/fdinfo/' + str(fd), limit=65536).decode('ascii')
    values = re.findall(r'^mnt_id:\s*([0-9]+)$', text, re.M)
    if len(values) != 1 or not 0 < int(values[0]) < 2**31:
        common.conflict()
    return int(values[0])


def _observe(path):
    kernel._uname()
    if (not isinstance(path, str) or not path.startswith('/') or '\0' in path or
            os.path.normpath(path) != path or len(path.encode('utf-8')) >= 4096):
        common.conflict()
    with _namespace() as namespace:
        boot, before = _boot(), _record(path)
        if before is None:
            if _record(path) is not None or _boot() != boot:
                common.conflict()
            with _namespace() as current:
                if current != namespace:
                    common.conflict()
            return None
        fd = os.open(path, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            directory = _statx(fd)
            if (not stat.S_ISDIR(directory['mode']) or
                    directory['device'] != before['device'] or
                    _ordinary_id(fd) != before['id']):
                common.conflict()
            current = os.stat(path, follow_symlinks=False)
            if (directory['ino'] != current.st_ino or directory['device'] != [
                    os.major(current.st_dev), os.minor(current.st_dev)] or
                    directory['mode'] != current.st_mode or
                    _statx(fd) != directory or _record(path) != before or
                    _ordinary_id(fd) != before['id'] or _boot() != boot):
                common.conflict()
            with _namespace() as current_namespace:
                if namespace != current_namespace:
                    common.conflict()
            value = dict(version=1, boot_id=boot, namespace=namespace,
                         directory=directory, mount=before)
            state.validate_witness(value)
            return value
        finally:
            os.close(fd)


def observe(path):
    try:
        return _observe(path)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def revalidate(path, expected):
    state.validate_witness(expected)
    if observe(path) != expected:
        common.conflict()


def capture(path):
    """Public literal witness plus a coherent current congestion default."""
    try:
        before = kernel._memory()
        witness = observe(path)
        if kernel._memory() != before:
            common.conflict()
        return state.bind(witness, before['default_congestion_kb']) if witness else None
    except Exception:
        raise exception.DeviceMutationConflict() from None


def revalidate_binding(path, expected):
    state.validate_binding(expected)
    current = capture(path)
    if current is None or not state.same(expected, current):
        common.conflict()
    return current


def parent(fd):
    """Restricted containing mount from one held internal directory FD."""
    from nova.compute import ceph_mount_parent as contract
    try:
        kernel._uname()
        with _namespace() as namespace:
            boot, identity, ordinary = _boot(), _statx(fd), _ordinary_id(fd)
            kernel.firmware_runtime._object_path(fd)
            if not stat.S_ISDIR(identity['mode']):
                common.conflict()
            def current():
                return contract.parse(kernel._read('/proc/self/mountinfo',
                    limit=8 * 1024 * 1024).decode('utf-8'), ordinary)
            mount = current()
            if (mount['device'] != identity['device'] or current() != mount or
                    _ordinary_id(fd) != ordinary or _statx(fd) != identity or _boot() != boot):
                common.conflict()
            with _namespace() as fresh:
                if fresh != namespace:
                    common.conflict()
            result = dict(version=1, boot_id=boot, namespace=namespace,
                mount_unique_id=identity['mount_unique_id'], mount=mount)
            contract.validate(result)
            return result
    except Exception:
        raise exception.DeviceMutationConflict() from None


def epoch():
    """Actual local kernel incarnation; never settlement of a pending effect."""
    try:
        kernel._uname()
        with _namespace() as namespace:
            value = dict(boot_id=_boot(), namespace=namespace)
            state.validate_epoch(value)
            with _namespace() as current:
                if current != namespace or _boot() != value['boot_id']:
                    common.conflict()
            return value
    except Exception:
        raise exception.DeviceMutationConflict() from None
