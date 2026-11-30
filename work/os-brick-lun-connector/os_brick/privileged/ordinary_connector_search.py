# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Held finite original-PATH observation. No executable dispatch or RPC.

O_PATH avoids opening special-file data. Non-autofs directories can still block
through their filesystem/dependencies; the caller must retain its native lifetime.
A selected file/digest is not an ELF, loader, environment or all-writer proof.
"""
import contextlib
import copy
import hashlib
import os
import re
import stat
import threading

from os_brick.privileged import ordinary_connector as origin

_PATH = 0x200000
_LIMIT = 64 * 1024 * 1024


def _parts(value, absolute):
    if (type(value) is not str or not value or len(value) > 4096 or
            any(not 32 <= ord(c) <= 126 for c in value) or value.startswith('/') != absolute):
        origin._fail()
    if value == '/' and absolute:
        return []
    values = value[1:].split('/') if absolute else value.split('/')
    if len(values) > 64 or any(part in ('', '.', '..') for part in values):
        origin._fail()
    return values


def _identity(fd):
    value = os.fstat(fd)
    ids = re.findall(r'^mnt_id:\s*([0-9]+)$', origin._read('/proc/thread-self/fdinfo/' + str(fd)), re.M)
    if len(ids) != 1 or not 0 < int(ids[0]) < 2**31:
        origin._fail()
    result = dict(dev=value.st_dev, ino=value.st_ino, mode=value.st_mode,
                  uid=value.st_uid, gid=value.st_gid, mount_id=int(ids[0]))
    if not stat.S_ISDIR(value.st_mode):
        result.update(size=value.st_size, mtime_ns=value.st_mtime_ns, ctime_ns=value.st_ctime_ns)
    return result


def _directory(fd):
    value = _identity(fd)
    if (not stat.S_ISDIR(value['mode']) or value['uid'] != 0 or
            value['mode'] & 0o022 or origin._magic(fd) == 0x187):
        origin._fail()
    return value


def _program(value):
    if (not stat.S_ISREG(value['mode']) or value['uid'] != 0 or
            value['mode'] & 0o022 or not value['mode'] & 0o111 or
            not 0 < value['size'] <= _LIMIT):
        origin._fail()


class _Search:
    def __init__(self, purpose, expected, stack):
        self.expected = copy.deepcopy(expected)
        origin.validate_origin(self.expected)
        required = dict(nvme='compute', findmnt='osbrick', dmidecode='osbrick')
        if purpose not in required or self.expected['origin'] != required[purpose]:
            origin._fail()
        self.purpose, self.stack = purpose, stack
        path = self.expected['path'] if self.expected['path'] is not None else self.expected['default_path']
        if type(path) is not str or not path or len(path) > 8192:
            origin._fail()
        self.entries = path.split(':')
        if not 1 <= len(self.entries) <= 32:
            origin._fail()
        for entry in self.entries:
            _parts(entry, True)
        self.held, self.links, self.absent = [], [], []
        self.root = self.open('/', _PATH | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_DIRECTORY)
        self.root_identity = _directory(self.root)
        if self.root_identity != self.expected['root']:
            origin._fail()
        self.program = self.readable = None
        self.program_identity = None
        self.check()

    def open(self, path, flags, **kwargs):
        # Includes all retained source/path handles, not just selected file.
        if len(self.held) + len(self.links) + len(self.absent) > 512:
            origin._fail()
        fd = os.open(path, flags, **kwargs)
        self.stack.callback(os.close, fd)
        return fd

    def walk(self, path):
        pending = _parts(path, True)
        parent, links = self.root, 0
        while pending:
            name = pending.pop(0)
            _directory(parent)  # O_PATH final autofs is checked before descent.
            try:
                fd = self.open(name, _PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
            except FileNotFoundError:
                self.absent.append((parent, name))
                return None
            value = _identity(fd)
            self.held.append((fd, parent, name, value))
            if stat.S_ISLNK(value['mode']):
                if value['uid'] != 0 or links >= 16:
                    origin._fail()
                links += 1
                target = os.readlink('', dir_fd=fd)
                parts = _parts(target, target.startswith('/'))
                self.links.append((fd, target))
                if target.startswith('/'):
                    parent = self.root
                # Relative links start at the held containing directory.
                # Dot/dotdot is refused, never normalized past another link.
                pending = parts + pending
                continue
            if pending:
                _directory(fd)
                parent = fd
            else:
                return fd
        return parent

    def check(self):
        origin.require_origin(self.expected, origin._observe(self.expected['origin']))
        if _directory(self.root) != self.root_identity:
            origin._fail()
        for fd, parent, name, before in self.held:
            _directory(parent)
            current = os.open(name, _PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
            try:
                if _identity(fd) != before or _identity(current) != before:
                    origin._fail()
            finally:
                os.close(current)
        for fd, target in self.links:
            if os.readlink('', dir_fd=fd) != target:
                origin._fail()
        for parent, name in self.absent:
            _directory(parent)
            try:
                fd = os.open(name, _PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
            except FileNotFoundError:
                continue
            else:
                os.close(fd)
                origin._fail()
        if self.program is not None and (
                _identity(self.program) != self.program_identity or
                _identity(self.readable) != self.program_identity):
            origin._fail()
        origin.require_origin(self.expected, origin._observe(self.expected['origin']))

    def observe(self):
        for entry in self.entries:  # Preserve original order and duplicates.
            path = entry.rstrip('/') + '/' + self.purpose
            fd = self.walk(path)
            if fd is None:
                continue
            value = _identity(fd)
            _program(value)  # Never data-open a special or unqualified file.
            self.program, self.program_identity = fd, value
            self.readable = self.open('/proc/thread-self/fd/' + str(fd),
                                      os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
            if _identity(self.readable) != value:
                origin._fail()
            digest, length = hashlib.sha256(), 0
            while True:
                chunk = os.read(self.readable, 65536)
                if not chunk:
                    break
                length += len(chunk)
                if length > value['size']:
                    origin._fail()
                digest.update(chunk)
            if length != value['size']:
                origin._fail()
            return dict(version=1, kind='present', purpose=self.purpose,
                        origin=copy.deepcopy(self.expected), path=path,
                        identity=value, sha256=digest.hexdigest())
        return dict(version=1, kind='absent', purpose=self.purpose,
                    origin=copy.deepcopy(self.expected), path=None,
                    identity=None, sha256=None)


@contextlib.contextmanager
def search(purpose, expected):
    """Local-only observation; neither arguments nor result authorize execution."""
    try:
        with contextlib.ExitStack() as stack:
            held = _Search(purpose, expected, stack)
            result = held.observe()
            held.check()
            yield copy.deepcopy(result)
            held.check()
    except BaseException:
        origin._fail()


# Local provenance only. A future fixed process leaf needs its own exact live
# Owned/Invocation authorization in addition to this selected-file lifetime.
_SELECTIONS = {}


class _NVMeSelection:
    __slots__ = ()

    def __repr__(self):
        return '<private held NVMe selection>'

    def info(self):
        entry = _selection(self)
        try:
            entry['held'].check()
            return copy.deepcopy(entry['result'])
        except BaseException:
            entry['invalid'] = True
            origin._fail()

    def take(self, expected_origin):
        return _take_nvme(self, expected_origin)


def _selection(selected):
    if type(selected) is not _NVMeSelection:
        origin._fail()
    entry = _SELECTIONS.get(selected)
    if entry is None or entry['selected'] is not selected:
        origin._fail()
    if (entry['invalid'] or entry['pid'] != os.getpid() or
            entry['incarnation'] != origin._INCARNATION or
            entry['thread'] != threading.get_native_id() or
            type(entry['held']) is not _Search or entry['held'].purpose != 'nvme'):
        entry['invalid'] = True
        origin._fail()
    return entry


def _take_nvme(selected, expected_origin):
    """One local transfer of the already-open readable FD, never permission."""
    entry = _selection(selected)
    try:
        expected = copy.deepcopy(expected_origin)
        origin.validate_origin(expected)
        if (entry['taken'] or entry['result']['kind'] != 'present' or
                expected != entry['held'].expected):
            origin._fail()
        entry['taken'] = True  # Failed current check cannot be retried.
        entry['held'].check()
        return entry['held'].readable
    except BaseException:
        entry['invalid'] = True
        origin._fail()


@contextlib.contextmanager
def selected_nvme(expected_origin):
    """Separate local NVMe file lifetime; old observation API stays unchanged.

    The file is closed on exit. A future uncertain-child transport must retain
    this lifetime explicitly; this context manager alone cannot do that.
    No subprocess, generic callback or executable RPC exists here.
    """
    selected = None
    try:
        with contextlib.ExitStack() as stack:
            held = _Search('nvme', expected_origin, stack)
            result = held.observe()
            held.check()
            selected = _NVMeSelection()
            _SELECTIONS[selected] = dict(selected=selected, held=held,
                result=copy.deepcopy(result), pid=os.getpid(),
                incarnation=origin._INCARNATION, thread=threading.get_native_id(),
                invalid=False, taken=False)
            try:
                yield selected
                _selection(selected)
                held.check()
            finally:
                _SELECTIONS.pop(selected, None)
    except BaseException:
        origin._fail()
