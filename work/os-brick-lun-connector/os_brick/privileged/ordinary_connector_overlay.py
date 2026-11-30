# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed root overlay projection with held block-source exclusion; no exec."""
import contextlib
import copy
import errno
import os
import posixpath
import re
import stat

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_files as files
from os_brick.privileged import ordinary_connector_search as paths


def _decode(value):
    if (len(value.encode('utf-8')) > 4096 or '\0' in value or
            re.search(r'\\(?![0-7]{3})', value)):
        origin._fail()
    value = re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), value)
    if '\0' in value:
        origin._fail()
    return value


_PSEUDO = frozenset(('overlay', 'proc', 'sysfs', 'tmpfs', 'devtmpfs', 'devpts',
    'cgroup', 'cgroup2', 'securityfs', 'pstore', 'mqueue', 'debugfs', 'tracefs',
    'hugetlbfs', 'fusectl', 'configfs', 'binfmt_misc', 'nsfs', 'efivarfs', 'ramfs', 'rootfs'))


def overlay_table(text):
    """First all-pseudofs profile; not ordinary Kolla block bind-mount parity.

    Pinned libmount2.40.2 compares pseudofs sources literally. Each source is
    checked before selecting '/', preserving source-first/target-second lookup
    without pathname canonicalization, tag reads or arbitrary source traversal.
    The complete original table must remain private and equal around the query.
    """
    root, blocks = _table(text)
    if blocks:
        origin._fail()  # Pure parsing alone never proves source non-aliasing.
    return root


def _table(text):
    if (not isinstance(text, str) or not text or not text.endswith('\n') or
            len(text.encode('utf-8')) > 8 * 1024 * 1024):
        origin._fail()
    lines = text[:-1].split('\n')
    if len(lines) > 4096:
        origin._fail()
    seen, roots, blocks = set(), [], []
    for line in lines:
        if not line or len(line.encode('utf-8')) > 65536 or line.count(' - ') != 1:
            origin._fail()
        left, right = line.split(' - ')
        fields, fs = left.split(' '), right.split(' ')
        if (len(fields) < 6 or len(fs) != 3 or
                any(not value or not value.isprintable() or any(c.isspace() for c in value) or
                    re.search(r'\\(?![0-7]{3})', value) for value in fields + fs) or
                any(not re.fullmatch('[1-9][0-9]{0,9}', value) for value in fields[:2]) or
                not re.fullmatch(r'[0-9]+:[0-9]+', fields[2]) or fs[0] not in _PSEUDO | {'ext4', 'xfs', 'btrfs'} or
                fields[5].split(',', 1)[0] not in ('ro', 'rw') or fs[2].split(',', 1)[0] not in ('ro', 'rw') or
                max(map(int, fields[:2])) >= 2**31 or int(fields[0]) in seen):
            origin._fail()
        seen.add(int(fields[0]))
        major, minor = map(int, fields[2].split(':'))
        if not 0 <= major < 4096 or not 0 <= minor < 2**20:
            origin._fail()
        root, point, source = map(_decode, (fields[3], fields[4], fs[1]))
        for path in (root, point):
            if (not path.startswith('/') or path.startswith('//') or not path.isprintable() or
                    posixpath.normpath(path) != path or len(path.encode('utf-8')) > 4096):
                origin._fail()
        if source == '/':
            origin._fail()  # Original positional SOURCE match precedes TARGET.
        if fs[0] not in _PSEUDO:
            paths._parts(source, True)
            if source not in blocks:
                blocks.append(source)
            if len(blocks) > 128:
                origin._fail()
        if point == '/':
            roots.append(dict(id=int(fields[0]), parent=int(fields[1]), device=[major, minor],
                root=root, mountpoint=point, fstype=fs[0], source=source))
    if (len(roots) != 1 or roots[0]['fstype'] != 'overlay' or roots[0]['source'] != 'overlay' or
            roots[0]['root'] != '/'):
        origin._fail()
    return roots[0], blocks


class _BlockSources(files._Reader):
    """Local-only current source exclusion, never a device/data or load grant.

    A held block inode cannot be the root directory. Its rdev need not match
    the filesystem mountinfo device (e.g. btrfs); no backing-topology inference.
    Exact held-parent ENOENT preserves libmount's literal non-root fallback;
    this is not proof of unused/absent storage. Parent traversal can block and
    belongs to the caller's retained lifetime.
    """
    def __init__(self, expected, stack):
        self.blocks, self.missing = [], []
        super().__init__(expected, stack)

    def open(self, path, flags, **kwargs):
        if len(self.held) + len(self.missing) >= 512:
            origin._fail()
        return super().open(path, flags, **kwargs)

    def component(self, parent, name):
        paths._directory(parent)  # Refuse autofs before each child lookup.
        try:
            fd = self.open(name, paths._PATH | paths.os.O_CLOEXEC | paths.os.O_NOFOLLOW,
                           dir_fd=parent)
        except OSError as exc:
            if exc.errno != errno.ENOENT:
                raise
            self.missing.append((parent, name))
            return None, None
        value = paths._identity(fd)
        self.held.append((fd, parent, name, value, False))
        return fd, value

    def block(self, source):
        parts = paths._parts(source, True)
        parent, dev = self.root, None
        for index, name in enumerate(parts):
            fd, value = self.component(parent, name)
            if fd is None:
                return  # Exact missing prefix, never descend its remainder.
            if index == 0 and name == 'dev':
                dev = fd
            if index + 1 < len(parts):
                paths._directory(fd)
                parent = fd
            elif stat.S_ISLNK(value['mode']):
                if len(parts) != 3 or parts[:2] != ['dev', 'mapper'] or value['uid'] != 0:
                    origin._fail()
                target = paths.os.readlink('', dir_fd=fd)
                if not re.fullmatch(r'\.\./dm-(0|[1-9][0-9]{0,9})', target):
                    origin._fail()
                self.links.append((fd, target))
                # This exact relation uses the already-held containing /dev;
                # never normalize an arbitrary symlink or '..' component.
                fd, value = self.component(dev, target[3:])
                if fd is None:
                    return
        if not parts or not stat.S_ISBLK(value['mode']) or value['uid'] != 0:
            origin._fail()
        self.blocks.append((fd, paths.os.fstat(fd).st_rdev))

    def check(self):
        super().check()
        for fd, rdev in self.blocks:
            if not stat.S_ISBLK(paths._identity(fd)['mode']) or paths.os.fstat(fd).st_rdev != rdev:
                origin._fail()
        for parent, name in self.missing:
            paths._directory(parent)
            try:
                current = paths.os.open(name, paths._PATH | paths.os.O_CLOEXEC | paths.os.O_NOFOLLOW,
                                        dir_fd=parent)
            except OSError as exc:
                if exc.errno != errno.ENOENT:
                    raise
            else:
                paths.os.close(current)
                origin._fail()
        origin.require_origin(self.expected, origin._observe('osbrick'))


def observe(expected_origin):
    """Source-equivalent overlay branch, not a claim findmnt was executed.

    The original child inherits this worker thread's root and mount namespace;
    thread-self mountinfo therefore describes its /proc/self view. This closed
    algorithm has no inherited loader/locale/debug-tool environment: equivalence
    is limited to the qualified default kernel-table interpretation. Custom
    tool/environment semantics remain separate. Non-pseudo ext4/xfs/btrfs
    rows require current held block-source exclusion; parsing is insufficient.
    """
    try:
        expected = copy.deepcopy(expected_origin)
        origin.validate_origin(expected)
        # Original findmnt tests access(R_OK) with real UID before selecting
        # mountinfo. Only this qualified all-root profile proves that branch;
        # successful effective-UID reading alone cannot waive the fallback.
        if (expected['origin'] != 'osbrick' or
                expected['credentials']['uid'] != (0, 0, 0, 0)):
            origin._fail()
        origin.require_origin(expected, origin._observe('osbrick'))
        with contextlib.ExitStack() as stack:
            sources = None
            with origin._root() as root, origin._namespaces() as namespaces:
                if root != expected['root'] or namespaces != expected['namespaces']:
                    origin._fail()
                text = origin._mountinfo()
                mount, block_sources = _table(text)
                if (mount['id'] != root['mount_id'] or
                        mount['device'] != [os.major(root['dev']), os.minor(root['dev'])]):
                    origin._fail()
                sources = _BlockSources(expected, stack) if block_sources else None
                if sources is not None:
                    for source in block_sources:
                        sources.block(source)
                    sources.check()
                origin.require_origin(expected, origin._observe('osbrick'))
                if origin._mountinfo() != text:
                    origin._fail()
            # Source FDs outlive outer root/namespace exit checks. Current
            # drift here still refuses; these observations are not fencing.
            origin.require_origin(expected, origin._observe('osbrick'))
            if sources is not None:
                sources.check()
        # Every own close must finish before constructing success.
        return dict(version=1, kind='overlay', origin=expected)
    except BaseException:
        origin._fail()
