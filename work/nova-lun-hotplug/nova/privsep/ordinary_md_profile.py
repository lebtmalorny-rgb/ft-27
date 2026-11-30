# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Bounded MD loader candidate observations, not host/build attestation.

Kernel helper init-root equivalence and stable udev/monitor/all-writer behavior
remain deployment qualifications. A container query cannot establish those.
No configuration content, rejected loader command or option leaves this module.
"""
import contextlib
import hashlib
import os
import re
import stat

from nova.compute import device_mutation_contract as common
from nova import exception
from nova.privsep import ceph_kernel as kernel
from nova.privsep import ceph_mount_observation as observed
from nova.privsep import ordinary_crypt_process as process


def graph(raw, release):
    """Positive kmod31 loadable MD/raid1 graph; never an install-command DTO."""
    try:
        if (not isinstance(raw, bytes) or len(raw) > 65536 or
                not isinstance(release, str) or not re.fullmatch(
                    r'6\.8(?:\.[0-9]+)?(?:[-+][A-Za-z0-9_.+-]{1,200})?', release)):
            common.conflict()
        lines = raw.decode('ascii').splitlines()
        if len(lines) != 2:
            common.conflict()
        result = []
        for line, name, filename in zip(lines, ('md_mod', 'raid1'), ('md-mod', 'raid1')):
            match = re.fullmatch(r'insmod (/lib/modules/' + re.escape(release) +
                r'/kernel/drivers/md/' + filename + r'\.ko(?:\.(?:xz|gz|zst))?)[ \t]*', line)
            if match is None:
                common.conflict()
            result.append(dict(name=name, path=match[1]))
        return result
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _context():
    uname = kernel._uname()
    page = os.sysconf('SC_PAGE_SIZE')
    if page != 4096:
        common.conflict()
    with observed._namespace() as namespace:
        boot = observed._boot()
        fd = os.open('/', os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            value = os.fstat(fd)
            if not stat.S_ISDIR(value.st_mode):
                common.conflict()
            current = os.stat('/', follow_symlinks=False)
            if (value.st_dev, value.st_ino) != (current.st_dev, current.st_ino):
                common.conflict()
            root = dict(dev=value.st_dev, ino=value.st_ino)
        finally:
            os.close(fd)
        with observed._namespace() as current:
            if current != namespace or observed._boot() != boot:
                common.conflict()
        return dict(version=1, uname=uname, page_size=page, boot_id=boot,
                    namespace=namespace, root=root)


def _modules():
    loaded = kernel.modules(kernel._read('/proc/modules').decode('ascii'))
    names = ('md_mod', 'raid1')
    if any(name not in loaded or loaded[name]['state'] != 'Live' for name in names):
        common.conflict()
    return [kernel._module(name, loaded[name]) for name in names]


def _helper_path():
    raw = kernel._read('/proc/sys/kernel/modprobe', limit=4096).decode('ascii')
    if not raw.endswith('\n'):
        common.conflict()
    path = raw[:-1]
    if (not path.startswith('/') or os.path.normpath(path) != path or
            len(path) > 4095 or not re.fullmatch(r'/[A-Za-z0-9_./+-]+/modprobe', path)):
        common.conflict()
    return path


def _paths(path):
    """Finite logical alias walk, including every traversed symlink/parent."""
    queue, base, nodes, links = path.strip('/').split('/'), '/', [], 0
    while True:
        value = os.lstat(base)
        node = dict(path=base, dev=value.st_dev, ino=value.st_ino,
                    mode=value.st_mode, uid=value.st_uid, gid=value.st_gid)
        if value.st_uid != 0:
            common.conflict()
        if stat.S_ISLNK(value.st_mode):
            links += 1
            target = os.readlink(base)
            if (links > 32 or not isinstance(target, str) or len(target) > 4095 or
                    not re.fullmatch(r'[A-Za-z0-9_./+-]+', target)):
                common.conflict()
            node.update(target=target, mtime_ns=value.st_mtime_ns, ctime_ns=value.st_ctime_ns)
            nodes.append(node)
            resolved = os.path.normpath(target if target.startswith('/') else
                                        os.path.join(os.path.dirname(base), target))
            queue = resolved.strip('/').split('/') + queue
            base = '/'
            continue
        if value.st_mode & 0o022:
            common.conflict()
        if queue:
            if not stat.S_ISDIR(value.st_mode):
                common.conflict()
        elif (not stat.S_ISREG(value.st_mode) or not value.st_mode & 0o111 or
                not 0 < value.st_size <= 64 * 1024 * 1024):
            common.conflict()
        nodes.append(node)
        if not queue:
            if os.path.basename(base) not in ('modprobe', 'kmod'):
                common.conflict()
            return base, nodes, value
        base = os.path.join(base, queue.pop(0))


@contextlib.contextmanager
def _loader():
    """Hold executable through private queries; still require all-writer gate."""
    fd = None
    try:
        call_path = _helper_path()
        path, nodes, before = _paths(call_path)
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
        fields = ('st_dev', 'st_ino', 'st_mode', 'st_uid', 'st_gid', 'st_size',
                  'st_mtime_ns', 'st_ctime_ns')
        identity = lambda value: tuple(getattr(value, field) for field in fields)
        if identity(os.fstat(fd)) != identity(before):
            common.conflict()
        digest, size = hashlib.sha256(), 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            size += len(chunk)
            if size > before.st_size:
                common.conflict()
            digest.update(chunk)
        if size != before.st_size or identity(os.fstat(fd)) != identity(before):
            common.conflict()
        binary = dict(path=path, dev=before.st_dev, ino=before.st_ino, size=size,
                      mtime_ns=before.st_mtime_ns, ctime_ns=before.st_ctime_ns,
                      sha256=digest.hexdigest())
        yield dict(call_path=call_path, binary=binary, paths=nodes)
        after_path, after_nodes, after = _paths(call_path)
        if (_helper_path() != call_path or after_path != path or after_nodes != nodes or
                identity(after) != identity(before) or identity(os.fstat(fd)) != identity(before)):
            common.conflict()
    except Exception:
        raise exception.DeviceMutationConflict() from None
    finally:
        if fd is not None:
            os.close(fd)


def capture():
    try:
        context, modules = _context(), _modules()
        with _loader() as loader:
            def query(args):
                return process.run([loader['call_path']] + args, limit=65536,
                                   reject_stderr=True, environment='kernel-module')
            raw = query(['--version']).decode('ascii')
            # This is our bounded supported-output constraint. The compiled
            # feature macro/build equivalence is a deployment qualification.
            match = re.fullmatch(r'kmod version 31\n([+-]ZSTD) +([+-]XZ) +([+-]ZLIB) +'
                                 r'([+-]LIBCRYPTO) +([+-]EXPERIMENTAL)[ \t]*\n', raw)
            if match is None:
                common.conflict()
            features = list(match.groups())
            dependencies = graph(query(['--show-depends', '--', 'md-level-1']), context['uname']['release'])
            if _context() != context or _modules() != modules:
                common.conflict()
            return dict(version=1, source='linux:v6.8/kmod:v31', native_version='31',
                        context=context, modules=modules, loader=loader,
                        features=features, graph=dependencies)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def validate(value):
    """Pure finite public schema; validity does not confer native readiness."""
    try:
        common.exact(value, ('version', 'source', 'native_version', 'context',
                            'modules', 'loader', 'features', 'graph'))
        if (type(value['version']) is not int or value['version'] != 1 or
                value['source'] != 'linux:v6.8/kmod:v31' or value['native_version'] != '31'):
            common.conflict()
        def integers(item, fields, maximum=2 ** 64):
            if any(type(item[field]) is not int or not 0 <= item[field] < maximum for field in fields):
                common.conflict()
        def identity(item):
            common.exact(item, ('dev', 'ino'))
            integers(item, ('dev', 'ino'))
        def path(item):
            if (not isinstance(item, str) or not 1 <= len(item) <= 4095 or
                    not re.fullmatch(r'/[A-Za-z0-9_./+-]*', item) or os.path.normpath(item) != item):
                common.conflict()
        ctx = value['context']
        common.exact(ctx, ('version', 'uname', 'page_size', 'boot_id', 'namespace', 'root'))
        if type(ctx['version']) is not int or ctx['version'] != 1 or ctx['page_size'] != 4096:
            common.conflict()
        common.uuid(ctx['boot_id'])
        identity(ctx['namespace']); identity(ctx['root'])
        uname = ctx['uname']
        common.exact(uname, ('sysname', 'machine', 'release', 'version'))
        if (uname['sysname'] != 'Linux' or uname['machine'] != 'x86_64' or
                not isinstance(uname['version'], str) or len(uname['version']) > 1024 or '\0' in uname['version']):
            common.conflict()
        if not isinstance(value['modules'], list) or [m['name'] for m in value['modules']] != ['md_mod', 'raid1']:
            common.conflict()
        for module in value['modules']:
            common.exact(module, ('name', 'loaded', 'identity', 'srcversion', 'version', 'taint', 'initstate'))
            identity(module['identity'])
            common.exact(module['loaded'], ('size', 'state', 'taint'))
            integers(module['loaded'], ('size',))
            taint = module['loaded']['taint']
            if (module['loaded']['state'] != 'Live' or module['initstate'] != 'live' or
                    taint is not None and (not isinstance(taint, str) or not re.fullmatch(
                        r'\(P?F?C?O?E?K?X?T?N?[-+]?\)', taint))):
                common.conflict()
            for field in ('srcversion', 'version', 'taint'):
                if module[field] is not None and (not isinstance(module[field], str) or
                        len(module[field]) > 511 or '\0' in module[field] or '\n' in module[field]):
                    common.conflict()
        loader = value['loader']
        common.exact(loader, ('call_path', 'binary', 'paths'))
        path(loader['call_path'])
        if os.path.basename(loader['call_path']) != 'modprobe':
            common.conflict()
        binary = loader['binary']
        common.exact(binary, ('path', 'dev', 'ino', 'size', 'mtime_ns', 'ctime_ns', 'sha256'))
        path(binary['path'])
        integers(binary, ('dev', 'ino', 'size', 'mtime_ns', 'ctime_ns'))
        if (not 0 < binary['size'] <= 64 * 1024 * 1024 or
                os.path.basename(binary['path']) not in ('kmod', 'modprobe') or
                not isinstance(binary['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', binary['sha256'])):
            common.conflict()
        if not isinstance(loader['paths'], list) or not 1 <= len(loader['paths']) <= 65536:
            common.conflict()
        for node in loader['paths']:
            common.exact(node, ('path', 'dev', 'ino', 'mode', 'uid', 'gid') +
                (('target', 'mtime_ns', 'ctime_ns') if 'target' in node else ()))
            path(node['path'])
            integers(node, ('dev', 'ino', 'mode', 'uid', 'gid'))
            if node['uid'] != 0:
                common.conflict()
            if 'target' in node:
                integers(node, ('mtime_ns', 'ctime_ns'))
                if (not stat.S_ISLNK(node['mode']) or not isinstance(node['target'], str) or
                        not 1 <= len(node['target']) <= 4095 or
                        not re.fullmatch(r'[A-Za-z0-9_./+-]+', node['target'])):
                    common.conflict()
            elif node['mode'] & 0o022 or not (stat.S_ISDIR(node['mode']) or stat.S_ISREG(node['mode'])):
                common.conflict()
        last = loader['paths'][-1]
        if (last['path'] != binary['path'] or last['dev'] != binary['dev'] or
                last['ino'] != binary['ino'] or not stat.S_ISREG(last['mode']) or not last['mode'] & 0o111):
            common.conflict()
        expected = ('ZSTD', 'XZ', 'ZLIB', 'LIBCRYPTO', 'EXPERIMENTAL')
        if (not isinstance(value['features'], list) or len(value['features']) != len(expected) or
                any(item not in ('+' + name, '-' + name) for item, name in zip(value['features'], expected))):
            common.conflict()
        if not isinstance(value['graph'], list) or len(value['graph']) != 2:
            common.conflict()
        for item in value['graph']:
            common.exact(item, ('name', 'path'))
        raw = ''.join('insmod ' + item['path'] + '\n' for item in value['graph']).encode('ascii')
        if graph(raw, uname['release']) != value['graph']:
            common.conflict()
    except Exception:
        raise exception.DeviceMutationConflict() from None
