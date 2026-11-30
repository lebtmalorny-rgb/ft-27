# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed readonly binary identities for ordinary resource producers."""
import hashlib
import os
import stat

from nova.compute import device_mutation_contract as common

_PATHS = {
    'cryptsetup': ('/usr/sbin/cryptsetup', '/sbin/cryptsetup',
                  '/usr/bin/cryptsetup', '/bin/cryptsetup'),
    'ndctl': ('/usr/sbin/ndctl', '/sbin/ndctl', '/usr/bin/ndctl', '/bin/ndctl'),
    'ceph-conf': ('/usr/bin/ceph-conf', '/bin/ceph-conf'),
}


def observe(kind):
    if kind not in _PATHS:
        common.conflict()
    allowed = _PATHS[kind]
    paths = {os.path.realpath(path) for path in allowed if os.path.exists(path)}
    if len(paths) != 1:
        common.conflict()
    path = paths.pop()
    if path not in allowed:
        common.conflict()
    parent = os.path.dirname(path)
    while True:
        observed = os.stat(parent)
        if observed.st_uid != 0 or observed.st_mode & 0o022:
            common.conflict()
        if parent == '/':
            break
        parent = os.path.dirname(parent)
    before = os.stat(path)
    if (not stat.S_ISREG(before.st_mode) or before.st_uid != 0 or
            before.st_mode & 0o022 or not before.st_mode & 0o111 or
            not 0 < before.st_size <= 64 * 1024 * 1024):
        common.conflict()
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        if os.fstat(fd) != before:
            common.conflict()
        digest, size = hashlib.sha256(), 0
        while True:
            block = os.read(fd, 65536)
            if not block:
                break
            size += len(block)
            if size > before.st_size:
                common.conflict()
            digest.update(block)
        after = os.stat(path)
        fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
        if (size != before.st_size or any(getattr(before, field) !=
                getattr(after, field) for field in fields) or any(
                getattr(before, field) != getattr(os.fstat(fd), field) for field in fields)):
            common.conflict()
        return dict(path=path, dev=before.st_dev, ino=before.st_ino,
            size=size, mtime_ns=before.st_mtime_ns, ctime_ns=before.st_ctime_ns,
            sha256=digest.hexdigest())
    finally:
        os.close(fd)

