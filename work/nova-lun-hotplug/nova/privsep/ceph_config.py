# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed public Ceph19.2 config selection/FSID producer, no keyring reads."""
import contextlib
import os
import stat
import re

from nova.compute import device_mutation_contract as common
from nova import exception
from nova.privsep import ordinary_binary as binary
from nova.privsep import ordinary_crypt_process as process
from nova.virt.libvirt import firmware_runtime


def _text(value, maximum=4096):
    if not isinstance(value, str) or len(value) > maximum or '\0' in value:
        common.conflict()
    return value


def _cluster(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,255}', value):
        common.conflict()
    return value


def _expand(path, cluster, home):
    # Finite public default-selection metavariables. Unknown config-derived
    # substitutions cannot become an invented path or trigger an INI parser.
    result, offset = '', 0
    for match in re.finditer(r'\$\{([a-z_]+)\}|\$([a-z_]+)', path):
        result += path[offset:match.start()]
        name = match[1] or match[2]
        if name == 'home':
            result = home or ''  # Exact Ceph _expand_meta assignment semantics.
        elif name in ('cluster', 'name', 'type', 'id', 'num'):
            result += dict(cluster=cluster or '', name='client.nova', type='client',
                           id='nova', num='nova')[name]
        else:
            common.conflict()
        offset = match.end()
    result += path[offset:]
    if '$' in result:
        common.conflict()
    return result


def selection(explicit, cluster, environment, cwd):
    if not isinstance(environment, dict) or environment.get('CEPH_ARGS'):
        common.conflict()
    _text(cwd)
    if not os.path.isabs(cwd):
        common.conflict()
    if cluster is not None:
        _cluster(cluster)
    if explicit is not None:
        _text(explicit)
        if not explicit:
            common.conflict()
    home, env_conf = environment.get('HOME'), environment.get('CEPH_CONF')
    for value in (home, env_conf):
        if value is not None:
            _text(value)
    base_cluster = cluster if cluster is not None else ('ceph' if explicit is None else None)
    text = explicit if explicit is not None else env_conf
    if text is None:
        text = '/etc/ceph/$cluster.conf,$home/.ceph/$cluster.conf,$cluster.conf'
    paths = []
    for item in re.split('[;,]', text):
        item = item.strip()
        if not item or '$data_dir' in item:
            continue
        path = _expand(item, base_cluster, home)
        if not path:
            common.conflict()
        paths.append(os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd, path)))
    if len(paths) > 32:
        common.conflict()
    return dict(version=1, explicit=explicit, cluster=base_cluster,
                environment=dict(HOME=home, CEPH_CONF=env_conf), cwd=cwd, candidates=paths)


def cluster_for(selected, path):
    if path not in selected['candidates']:
        common.conflict()
    value = selected['cluster']
    if value is None:
        name = os.path.basename(path)
        value = name[:-5] if name.endswith('.conf') else 'ceph'
    return _cluster(value)


def read_fsid(binary, fd, cluster):
    """Only caller-pinned regular input FD and selected binary, no raw config."""
    try:
        _cluster(cluster)
        if type(fd) is not int or fd < 3:
            common.conflict()
        output = process.run([binary['path'], '--conf', '/proc/self/fd/' + str(fd),
            '--cluster', cluster, '--name', 'client.nova', '--show-config-value', 'fsid'],
            pass_fds=(fd,), reject_stderr=True, limit=4096).decode('ascii')
        if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\n?', output):
            common.conflict()
        value = output.rstrip('\n')
        common.uuid(value)
        if value == '00000000-0000-0000-0000-000000000000':
            common.conflict()
        return value
    except Exception:
        raise exception.DeviceMutationConflict() from None


class MissingConfig(Exception):
    """Only initial pathname lookup positively reported ENOENT."""


def _environment():
    return {key: os.environ[key] for key in ('HOME', 'CEPH_CONF', 'CEPH_ARGS')
            if key in os.environ}


def _identity(fd):
    value = os.fstat(fd)
    return {field: getattr(value, 'st_' + field) for field in (
        'dev', 'ino', 'mode', 'uid', 'gid', 'size', 'mtime_ns', 'ctime_ns')}


def _trusted(value, directory=False):
    if (value['uid'] != 0 or value['mode'] & 0o022 or
            not (stat.S_ISDIR(value['mode']) if directory else stat.S_ISREG(value['mode']))):
        common.conflict()


@contextlib.contextmanager
def _config_fd(path):
    if (not isinstance(path, str) or not os.path.isabs(path) or
            os.path.normpath(path) != path or not hasattr(os, 'O_PATH')):
        common.conflict()
    flags = os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW
    descriptors, before = [], []
    readable = None
    try:
        current = os.open('/', flags | os.O_DIRECTORY)
        descriptors.append(current)
        value = _identity(current)
        _trusted(value, True)
        before.append(value)
        parts = path.split('/')[1:]
        for position, part in enumerate(parts):
            try:
                current = os.open(part, flags, dir_fd=current)
            except FileNotFoundError:
                raise MissingConfig() from None
            descriptors.append(current)
            value = _identity(current)
            _trusted(value, position != len(parts) - 1)
            before.append(value)
        if not 0 < before[-1]['size'] <= 4 * 1024 * 1024:
            common.conflict()
        # Never open a FIFO/device for data. Only reopen the held proven regular
        # inode via the existing qualified proc-FD primitive; no config reads/hash.
        readable = os.open(firmware_runtime._object_path(current),
                           os.O_RDONLY | os.O_CLOEXEC | os.O_NOATIME)
        def check():
            if ([_identity(fd) for fd in descriptors] != before or
                    _identity(readable) != before[-1] or
                    os.stat(path, follow_symlinks=False).st_ino != before[-1]['ino'] or
                    os.stat(path, follow_symlinks=False).st_dev != before[-1]['dev']):
                common.conflict()
        check()
        yield readable, before[-1], check
        check()
    finally:
        if readable is not None:
            os.close(readable)
        for fd in reversed(descriptors):
            os.close(fd)


def _profile():
    observed = binary.observe('ceph-conf')
    output = process.run([observed['path'], '--version'], limit=4096,
                         reject_stderr=True).decode('ascii')
    match = re.fullmatch(r'ceph version (19\.2\.0) \(([0-9a-f]{40})\) ([a-z]+) \(([a-z]+)\)\n', output)
    if match is None or binary.observe('ceph-conf') != observed:
        common.conflict()
    return dict(version=match[1], git=match[2], release=match[3],
                release_type=match[4], binary=observed)


def capture(explicit=None, cluster=None):
    """Finite candidate observations; installed source equivalence is task7."""
    try:
        selected = selection(explicit, cluster, _environment(), os.getcwd())
        profile = _profile()
        absent = []
        for path in selected['candidates']:
            try:
                with _config_fd(path) as (fd, identity, check):
                    chosen_cluster = cluster_for(selected, path)
                    check()
                    fsid = read_fsid(profile['binary'], fd, chosen_cluster)
                    check()
                    if (selection(explicit, cluster, _environment(), os.getcwd()) != selected or
                            binary.observe('ceph-conf') != profile['binary']):
                        common.conflict()
                    return dict(version=1, explicit=explicit, requested_cluster=cluster,
                        selection=selected, profile=profile, absent=absent, path=path,
                        cluster=chosen_cluster, identity=identity, fsid=fsid)
            except MissingConfig:
                absent.append(path)
        common.conflict()
    except Exception:
        raise exception.DeviceMutationConflict() from None


def revalidate(expected):
    if capture(expected['explicit'], expected['requested_cluster']) != expected:
        common.conflict()
