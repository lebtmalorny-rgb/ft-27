# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private, bounded local-table candidate for the fixed NFS removal leaf.

This is the selected util-linux 2.40.2 writer format, not a general libmount
parser or proof of a deployed build/root/environment. Table contents never
become journal data, errors, logs, hashes or command arguments.
"""
import posixpath
import re
import contextlib
import os
import stat

from nova import exception
from nova.compute import device_mutation_contract as common
from nova.privsep import ceph_mount_observation as observed
from nova.virt.libvirt import ceph_directory as directory
from nova.virt.libvirt import firmware_runtime

_LIMIT = 1024 * 1024
_LINES = 4096
_FIELDS = frozenset(('ID', 'SRC', 'TARGET', 'ROOT', 'BINDSRC', 'ATTRS', 'OPTS'))
_ESCAPES = {'040': ' ', '011': '\t', '012': '\n', '134': '\\'}


def _path(value):
    if (not isinstance(value, str) or not value.startswith('/') or
            value.startswith('//') or '\0' in value or
            posixpath.normpath(value) != value or len(value.encode('utf-8')) >= 4096):
        common.conflict()
    return value


def _unmangle(value):
    # The pinned writer escapes only these four bytes. Broader libc/libmount
    # reader acceptance is deliberately not inferred for malformed input.
    if any(not char.isprintable() for char in value) or re.search(
            r'\\(?!040|011|012|134)', value):
        common.conflict()
    return re.sub(r'\\(040|011|012|134)', lambda item: _ESCAPES[item[1]], value)


def _utab_clear(raw, target):
    """Return only exact target absence; every row must fit the profile."""
    try:
        _path(target)
        if type(raw) is not bytes or len(raw) > _LIMIT:
            common.conflict()
        if not raw:
            return True
        if not raw.endswith(b'\n'):
            common.conflict()
        rows = raw[:-1].decode('utf-8').split('\n')
        if len(rows) > _LINES:
            common.conflict()
        for row in rows:
            fields = {}
            for token in row.split(' '):
                if not token:
                    continue  # The writer permits trailing separator spaces.
                key, separator, value = token.partition('=')
                if not separator or key not in _FIELDS or key in fields:
                    common.conflict()
                value = _unmangle(value)
                if key == 'ID' and (not re.fullmatch(r'[1-9][0-9]{0,9}', value) or
                                    int(value) >= 2 ** 31):
                    common.conflict()
                fields[key] = value
            if 'TARGET' not in fields or _path(fields['TARGET']) == target:
                common.conflict()
        return True
    except Exception:
        raise exception.DeviceMutationConflict() from None


class _Tables:
    """Private held local objects; no serialization or runtime attestation."""
    def __init__(self, target, forbidden_mount):
        _path(target)
        if type(forbidden_mount) is not int or forbidden_mount <= 2 ** 32:
            common.conflict()
        self.target, self.forbidden_mount = target, forbidden_mount
        self.active = False

    def _identity(self, fd):
        value = observed._statx(fd)
        if value['mount_unique_id'] == self.forbidden_mount:
            # Keeping even a local table FD on the mount being removed would
            # itself change the normal umount busy predicate.
            common.conflict()
        return value

    def _capture(self, stack):
        if 'LIBMOUNT_UTAB' in os.environ:
            common.conflict()
        epoch, held = observed.epoch(), []
        parents = {}
        endpoints = {}
        for name, paths in (('etc', ['/', '/etc']),
                            ('run', ['/', '/run', '/run/mount']),
                            ('proc', ['/', '/proc'])):
            fds, nodes, missing = stack.enter_context(directory._walk(paths))
            if missing is not None and (name != 'run' or missing != '/run/mount'):
                common.conflict()
            for fd, node in zip(fds, nodes):
                identity = self._identity(fd)
                if identity != node['identity']:
                    common.conflict()
                held.append((fd, identity))
            parents[name] = dict(nodes=nodes, missing=missing)
            endpoints[name] = fds[-1]

        def pin(name, parent=None, *, optional=False, flags=None):
            try:
                fd = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC
                    if flags is None else flags,
                    **({'dir_fd': parent} if parent is not None else {}))
            except FileNotFoundError:
                if optional:
                    return None, None
                raise
            stack.callback(os.close, fd)
            value = self._identity(fd)
            held.append((fd, value))
            return fd, value

        link, link_identity = pin('mtab', endpoints['etc'])
        if not stat.S_ISLNK(link_identity['mode']):
            common.conflict()
        destination = os.readlink('', dir_fd=link)
        if destination not in ('/proc/mounts', '/proc/self/mounts'):
            common.conflict()
        proc_link_identity = None
        if destination == '/proc/mounts':
            proc_link, proc_link_identity = pin('mounts', endpoints['proc'])
            if (not stat.S_ISLNK(proc_link_identity['mode']) or
                    os.readlink('', dir_fd=proc_link) != 'self/mounts'):
                common.conflict()
        proc_mounts, proc_identity = pin('self/mounts', endpoints['proc'])
        actual, actual_identity = pin('mtab', endpoints['etc'],
            flags=os.O_PATH | os.O_CLOEXEC)
        if (not stat.S_ISREG(proc_identity['mode']) or
                actual_identity != proc_identity or
                firmware_runtime._magic(proc_mounts) != 0x9fa0 or
                firmware_runtime._magic(actual) != 0x9fa0):
            common.conflict()
        utab = None
        if parents['run']['missing'] is None:
            fd, identity = pin('utab', endpoints['run'], optional=True)
            if fd is not None:
                if not stat.S_ISREG(identity['mode']):
                    common.conflict()
                size = os.fstat(fd).st_size
                if not 0 <= size <= _LIMIT:
                    common.conflict()
                readable, reading = pin(firmware_runtime._object_path(fd),
                    flags=os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                if reading != identity:
                    common.conflict()
                content = bytearray()
                while len(content) <= _LIMIT:
                    chunk = os.read(readable, min(65536, _LIMIT + 1 - len(content)))
                    if not chunk:
                        break
                    content.extend(chunk)
                raw = bytes(content)
                if len(raw) != size or os.fstat(fd).st_size != size:
                    common.conflict()
                _utab_clear(raw, self.target)
                utab = dict(identity=identity, content=raw)
        if observed.epoch() != epoch or any(self._identity(fd) != identity for fd, identity in held):
            common.conflict()
        return dict(epoch=epoch, parents=parents,
            mtab=dict(identity=link_identity, destination=destination,
                proc_link=proc_link_identity, proc_mounts=proc_identity), utab=utab), held

    def check(self):
        try:
            if not self.active or any(self._identity(fd) != identity for fd, identity in self.held):
                common.conflict()
            with contextlib.ExitStack() as fresh:
                current, unused = self._capture(fresh)
                if current != self.before:
                    common.conflict()
        except BaseException:
            raise exception.DeviceMutationConflict() from None


@contextlib.contextmanager
def checks(target, forbidden_mount):
    """Fixed private read/check lifetime around one owned removal attempt."""
    current = None
    try:
        current = _Tables(target, forbidden_mount)
        with contextlib.ExitStack() as stack:
            current.before, current.held = current._capture(stack)
            current.active = True
            current.check()
            yield current
            current.check()
    except BaseException:
        raise exception.DeviceMutationConflict() from None
    finally:
        if current is not None:
            current.active = False


class _CreationTables(_Tables):
    """Creation does not remove an existing mount: no invented forbidden ID."""
    def __init__(self, target):
        self.target = _path(target)
        self.active = False

    def _identity(self, fd):
        return observed._statx(fd)


@contextlib.contextmanager
def creation_checks(target):
    current = None
    try:
        current = _CreationTables(target)
        with contextlib.ExitStack() as stack:
            current.before, current.held = current._capture(stack)
            current.active = True
            current.check()
            yield current
            current.check()
    except BaseException:
        raise exception.DeviceMutationConflict() from None
    finally:
        if current is not None:
            current.active = False
