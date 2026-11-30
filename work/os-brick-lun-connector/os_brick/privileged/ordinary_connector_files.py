# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Two fixed direct worker reads, without arbitrary path or execution RPC."""
import contextlib
import copy
import os
import stat
import uuid

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_search as paths

_SYSFS = 0x62656572


class _Reader:
    def __init__(self, expected, stack):
        self.expected, self.stack = expected, stack
        self.held, self.absent, self.links = [], [], []
        self.root = self.open('/', paths._PATH | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_DIRECTORY)
        self.root_identity = paths._directory(self.root)
        if self.root_identity != expected['root']:
            origin._fail()
        self.check()

    def open(self, path, flags, **kwargs):
        if len(self.held) + len(self.absent) >= 4096:
            origin._fail()
        fd = os.open(path, flags, **kwargs)
        self.stack.callback(os.close, fd)
        return fd

    def walk(self, parts, sysfs=False, missing=(), link=False, directory=False):
        parent = self.root
        for index, name in enumerate(parts):
            paths._directory(parent)
            try:
                fd = self.open(name, paths._PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
            except FileNotFoundError:
                if index not in missing:
                    origin._fail()
                self.absent.append((parent, name))
                return None
            value = paths._identity(fd)
            if sysfs and origin._magic(fd) != _SYSFS:
                origin._fail()
            self.held.append((fd, parent, name, value, sysfs))
            if index + 1 < len(parts):
                paths._directory(fd)
            elif directory:
                paths._directory(fd)
            elif link:
                if not stat.S_ISLNK(value['mode']) or value['uid'] != 0:
                    origin._fail()
            elif (not stat.S_ISREG(value['mode']) or value['uid'] != 0 or value['mode'] & 0o022):
                origin._fail()
            parent = fd
        return parent

    def check(self):
        origin.require_origin(self.expected, origin._observe(self.expected['origin']))
        if paths._directory(self.root) != self.root_identity:
            origin._fail()
        current = os.open('/', paths._PATH | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_DIRECTORY)
        try:
            if paths._directory(current) != self.root_identity:
                origin._fail()
        finally:
            os.close(current)
        for fd, parent, name, value, sysfs in self.held:
            paths._directory(parent)
            current = os.open(name, paths._PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
            try:
                if (paths._identity(fd) != value or paths._identity(current) != value or
                        sysfs and (origin._magic(fd) != _SYSFS or origin._magic(current) != _SYSFS)):
                    origin._fail()
            finally:
                os.close(current)
        for fd, target in self.links:
            if os.readlink('', dir_fd=fd) != target:
                origin._fail()
        for parent, name in self.absent:
            paths._directory(parent)
            try:
                fd = os.open(name, paths._PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
            except FileNotFoundError:
                continue
            os.close(fd)
            origin._fail()
        origin.require_origin(self.expected, origin._observe(self.expected['origin']))

    def contents(self, pinned, limit, pseudo=False):
        before = paths._identity(pinned)
        if not pseudo and not 0 <= before['size'] <= limit:
            origin._fail()
        fd = os.open('/proc/thread-self/fd/' + str(pinned), os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
        try:
            if paths._identity(fd) != before or pseudo and origin._magic(fd) != _SYSFS:
                origin._fail()
            data = bytearray()
            while len(data) <= limit:
                chunk = os.read(fd, min(4096, limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if (len(data) > limit or not pseudo and len(data) != before['size'] or
                    paths._identity(fd) != before or paths._identity(pinned) != before):
                origin._fail()
            text = data.decode('ascii')
            if any(ord(c) < 32 and c not in '\n\r\t' or ord(c) == 127 for c in text):
                origin._fail()
            return text
        finally:
            os.close(fd)


def _project(purpose, text):
    if purpose == 'initiator':
        for line in text.split('\n'):
            if line.startswith('InitiatorName='):
                value = line.partition('=')[2].strip()
                if value and (len(value) > 223 or any(not 33 <= ord(c) <= 126 for c in value)):
                    origin._fail()
                return value or None
        return None
    value = text.strip()
    if len(value) != 36 or str(uuid.UUID(value)) != value.lower():
        origin._fail()
    return value


def observe(purpose, expected_origin):
    try:
        expected = copy.deepcopy(expected_origin)
        origin.validate_origin(expected)
        if expected['origin'] != 'osbrick' or purpose not in ('initiator', 'system_uuid'):
            origin._fail()
        # Original initiator retrieval executes cat: exec resets fsuid to
        # euid. Direct read equivalence is qualified only for the all-root UID
        # profile. DMI was already a direct Python read in the same worker.
        if purpose == 'initiator' and expected['credentials']['uid'] != (0, 0, 0, 0):
            origin._fail()
        origin.require_origin(expected, origin._observe('osbrick'))
        with contextlib.ExitStack() as stack:
            namespaces = stack.enter_context(origin._namespaces())
            if namespaces != expected['namespaces']:
                origin._fail()
            reader = _Reader(expected, stack)
            if purpose == 'initiator':
                selected = reader.walk(('etc', 'iscsi', 'initiatorname.iscsi'), missing=(1, 2))
                limit, pseudo = 4096, False
            else:
                link = reader.walk(('sys', 'class', 'dmi', 'id'), sysfs=True, link=True)
                target = os.readlink('', dir_fd=link)
                if target != '../../devices/virtual/dmi/id':
                    origin._fail()
                reader.links.append((link, target))
                # This single qualified kernel relation is explicit. We never
                # normalize arbitrary caller or link '..' path components.
                selected = reader.walk(('sys', 'devices', 'virtual', 'dmi', 'id', 'product_uuid'), sysfs=True)
                limit, pseudo = 64, True
            reader.check()
            if selected is None:
                kind, value = 'absent', None
            else:
                text = reader.contents(selected, limit, pseudo)
                reader.check()
                if reader.contents(selected, limit, pseudo) != text:
                    origin._fail()
                kind, value = 'read', _project(purpose, text)
            reader.check()
        origin.require_origin(expected, origin._observe('osbrick'))
        return dict(version=1, purpose=purpose, origin=expected, kind=kind, value=value)
    except BaseException:
        origin._fail()
