# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private NFSv4 creation candidates, not installed-host qualification.

Explicit v1 and detached default v2 keep separate closed policies. Retained
mounts keep full literal observations; no helper command is exposed.
"""
import contextlib
import copy
import ctypes
import platform
import sys
import ipaddress
import os
import stat
import posixpath
import re

import nova.privsep
from nova import exception
from nova.compute import ceph_directory_contract
from nova.compute import ceph_mount_parent
from nova.compute import device_mutation_contract as common
from nova.privsep import ceph_mount_observation as observed
from nova.privsep import ordinary_nfs_graph as graph
from nova.privsep import ordinary_nfs_mount as removal
from nova.privsep import ordinary_nfs_tables as tables
from nova.virt.libvirt import ceph_directory as directory
from nova.virt.libvirt import firmware_runtime


def _ip(value):
    if not isinstance(value, str):
        common.conflict()
    try:
        current = str(ipaddress.IPv4Address(value))
    except ValueError:
        common.conflict()
    if current != value:
        common.conflict()
    return current


def _export(value):
    if not isinstance(value, str) or len(value) > 4096:
        common.conflict()
    server, sep, path = value.partition(':')
    if (sep != ':' or not re.fullmatch(r'/[A-Za-z0-9_./-]*', path) or
            path.startswith('//') or posixpath.normpath(path) != path):
        common.conflict()
    return _ip(server)


def validate(value):
    if isinstance(value, dict) and type(value.get('version')) is int and value['version'] == 2:
        common.exact(value, ('version', 'export', 'server', 'profile'))
        if value['server'] != _export(value['export']) or value['profile'] != 'defaults-v4':
            common.conflict()
        return
    common.exact(value, ('version', 'export', 'server', 'minor', 'clientaddr', 'timeo', 'retrans'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['server'] != _export(value['export']) or value['minor'] not in ('4.1', '4.2') or
            type(value['timeo']) is not int or not 10 <= value['timeo'] <= 6000 or value['timeo'] % 10 or
            type(value['retrans']) is not int or not 1 <= value['retrans'] <= 2**31 - 1):
        common.conflict()
    _ip(value['clientaddr'])


def policy(export, argv):
    server = _export(export)
    if type(argv) is list and argv in ([], ['-o', ''], ['-o', 'defaults']):
        return dict(version=2, export=export, server=server, profile='defaults-v4')
    if (not isinstance(argv, list) or not 2 <= len(argv) <= 24 or len(argv) % 2 or
            any(not isinstance(arg, str) or not arg or len(arg) > 8192 for arg in argv)):
        common.conflict()
    options = {}
    for index in range(0, len(argv), 2):
        if argv[index] != '-o':
            common.conflict()
        for token in argv[index + 1].split(','):
            key, sep, value = token.partition('=')
            if not key or key in options:
                common.conflict()
            options[key] = value if sep else None
    required = {'rw', 'hard', 'vers', 'proto', 'sec', 'port', 'clientaddr', 'timeo', 'retrans'}
    if (set(options) not in (required, required | {'addr'}) or
            any(options[key] is not None for key in ('rw', 'hard')) or
            options['proto'] != 'tcp' or options['sec'] != 'sys' or options['port'] != '2049' or
            options.get('addr', server) != server):
        common.conflict()
    for key in ('timeo', 'retrans'):
        if not isinstance(options[key], str) or not re.fullmatch(r'[1-9][0-9]{0,9}', options[key]):
            common.conflict()
    value = dict(version=1, export=export, server=server, minor=options['vers'],
        clientaddr=options['clientaddr'], timeo=int(options['timeo']), retrans=int(options['retrans']))
    validate(value)
    return value


def data(value):
    validate(value)
    if value['version'] != 1:
        common.conflict()
    # rw is VFS flags=0, not NFS data. The source-derived addr replaces only
    # the admitted equal supplied addr, matching the fixed helper branch.
    return ('vers=%(minor)s,proto=tcp,sec=sys,hard,port=2049,clientaddr=%(clientaddr)s,'
            'timeo=%(timeo)s,retrans=%(retrans)s,addr=%(server)s') % value


def _selected(text, names):
    """Frame full literal options; extract only selected names outside quotes.

    Unknown kernel/security values remain untouched in the caller's full
    private witness. No generic option map, logging, hashing or CLI reuse.
    """
    if (not isinstance(text, str) or not text or len(text) > 65536 or
            any(ord(c) < 33 or ord(c) > 126 for c in text)):
        common.conflict()
    fields, start, quoted, escaped = [], 0, False, False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
        elif char == '\\':
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char == ',' and not quoted:
            fields.append(text[start:index]); start = index + 1
    if quoted or escaped:
        common.conflict()
    fields.append(text[start:])
    if len(fields) > 256:
        common.conflict()
    seen, selected = set(), {}
    for field in fields:
        name, sep, value = field.partition('=')
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', name) or name in seen or sep and not value:
            common.conflict()
        if '"' in value and (not value.startswith('"') or not value.endswith('"')):
            common.conflict()
        seen.add(name)
        if name in names:
            selected[name] = value if sep else None
    return selected


def result_policy(value, observed, selection=None):
    """Check requested relation without altering full literal post-evidence."""
    validate(value)
    common.exact(observed, ('mount', 'mount_options', 'optional', 'super_options'))
    mount = observed['mount']
    common.exact(mount, ('id', 'parent', 'device', 'root', 'mountpoint', 'fstype', 'export'))
    if (mount['root'] != '/' or mount['fstype'] != 'nfs4' or
            mount['export'] != value['export'] or observed['optional'] != []):
        common.conflict()
    flags = _selected(observed['mount_options'], {'rw', 'ro'})
    if flags != {'rw': None}:
        common.conflict()
    selected = _selected(observed['super_options'], {'rw', 'ro', 'vers', 'hard', 'soft',
        'softerr', 'softreval', 'proto', 'sec', 'port', 'clientaddr', 'timeo', 'retrans', 'addr'})
    if value['version'] == 2:
        common.exact(selection, ('minor', 'clientaddr'))
        if selection['minor'] not in ('4.2', '4.1', '4.0'):
            common.conflict()
        _ip(selection['clientaddr'])
        if selected.get('sec') not in ('sys', 'none', 'krb5', 'krb5i', 'krb5p'):
            common.conflict()
        for field in ('timeo', 'retrans'):
            raw = selected.get(field)
            if not isinstance(raw, str) or not re.fullmatch(r'0|[1-9][0-9]{0,9}', raw) or int(raw) > 2**32-1:
                common.conflict()
        expected = dict(rw=None, hard=None, vers=selection['minor'], proto='tcp', sec=selected['sec'],
            clientaddr=selection['clientaddr'], timeo=selected['timeo'], retrans=selected['retrans'],
            addr=value['server'])
    else:
        if selection is not None:
            common.conflict()
        expected = dict(rw=None, hard=None, vers=value['minor'], proto='tcp', sec='sys',
            clientaddr=value['clientaddr'], timeo=str(value['timeo']), retrans=str(value['retrans']),
        addr=value['server'])
    # nfs_show_options normally suppresses the default NFSv4 port2049.
    if 'port' in selected:
        expected['port'] = '2049'
    if selected != expected:
        common.conflict()


def validate_context(value):
    common.exact(value, ('version', 'directory', 'network_namespace'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    ceph_directory_contract.context(value['directory'])
    # Actual unrestricted real-root helper branch; no suid/restricted-user
    # fstab semantics are inferred from a privileged receiver alone.
    if value['directory']['credentials']['uid'] != [0, 0, 0, 0]:
        common.conflict()
    common.exact(value['network_namespace'], ('dev', 'ino'))
    if any(type(item) is not int or not 0 < item < 2**64
           for item in value['network_namespace'].values()):
        common.conflict()


def _context():
    # Namespace membership belongs to the calling worker. Existing directory
    # evidence uses process-leader mnt: require actual thread equality too.
    with contextlib.ExitStack() as stack:
        held = {}
        identities = {}
        for name in ('net', 'mnt'):
            fd = os.open('/proc/thread-self/ns/' + name, os.O_PATH | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            held[name] = fd
            identities[name] = observed._namespace_identity(fd)
        value = dict(version=1, directory=directory.context(), network_namespace=identities['net'])
        ceph_directory_contract.context(value['directory'])
        if value['directory']['namespace'] != identities['mnt']:
            common.conflict()
        for name in ('net', 'mnt'):
            fd = os.open('/proc/thread-self/ns/' + name, os.O_PATH | os.O_CLOEXEC)
            try:
                if (observed._namespace_identity(fd) != identities[name] or
                        observed._namespace_identity(held[name]) != identities[name]):
                    common.conflict()
            finally:
                os.close(fd)
        return value


def context():
    value = _context()
    validate_context(value)
    return value


def caller_namespace():
    """Compute-side identity only; credentials are not worker credentials."""
    value = _context()
    return dict(boot_id=value['directory']['boot_id'],
        namespace=value['directory']['namespace'],
        network_namespace=value['network_namespace'])


class _HelperConfiguration:
    """Private held absence/empty-file profile, not a build attestation.

    No nonempty configuration bytes or filenames leave this lifetime. Build
    paths, actual generic mount/helper provenance and external writers still
    require deployment qualification; this finite observer does not certify it.
    """
    def __init__(self, expected):
        validate_context(expected)
        self.expected = copy.deepcopy(expected)
        self.active = False

    def _capture(self, stack):
        if context() != self.expected:
            common.conflict()
        fds, nodes, missing = stack.enter_context(directory._walk(['/', '/etc']))
        if missing is not None or not fds:
            common.conflict()
        held = list(zip(fds, [node['identity'] for node in nodes]))
        values = {}
        for name, is_directory in (('nfsmount.conf', False), ('nfsmount.conf.d', True)):
            try:
                fd = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fds[-1])
            except FileNotFoundError:
                values[name] = None
                continue
            stack.callback(os.close, fd)
            identity = observed._statx(fd)
            held.append((fd, identity))
            if not (stat.S_ISDIR(identity['mode']) if is_directory else stat.S_ISREG(identity['mode'])):
                common.conflict()
            if not is_directory and os.fstat(fd).st_size != 0:
                common.conflict()
            readable = os.open(firmware_runtime._object_path(fd),
                os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | (os.O_DIRECTORY if is_directory else 0))
            stack.callback(os.close, readable)
            if observed._statx(readable) != identity:
                common.conflict()
            held.append((readable, identity))
            if is_directory:
                if os.listdir(readable):
                    common.conflict()
            elif os.read(readable, 1) != b'' or os.fstat(fd).st_size != 0:
                common.conflict()
            values[name] = identity
        if context() != self.expected or any(observed._statx(fd) != value for fd, value in held):
            common.conflict()
        return dict(parents=nodes, entries=values), held

    def check(self):
        if not self.active or any(observed._statx(fd) != value for fd, value in self.held):
            common.conflict()
        with contextlib.ExitStack() as stack:
            current, unused = self._capture(stack)
            if current != self.before:
                common.conflict()


@contextlib.contextmanager
def helper_checks(expected):
    current = None
    try:
        current = _HelperConfiguration(expected)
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


def validate_plan(plan):
    common.exact(plan, ('version', 'policy', 'recipe', 'context', 'parent', 'filename', 'format'))
    if type(plan['version']) is not int or plan['version'] != 1:
        common.conflict()
    validate(plan['policy'])
    validate_context(plan['context'])
    ceph_directory_contract.validate(plan['recipe'])
    graph.filename(plan['filename'])
    if (plan['format'] not in ('raw', 'qcow2') or
            plan['recipe']['export'] != plan['policy']['export'] or
            plan['recipe']['context'] != plan['context']['directory'] or
            plan['parent']['mount']['propagation']):
        common.conflict()
    ceph_mount_parent.bind(plan['parent'], plan['recipe']['context'], plan['recipe']['existing'][-1])


def _absence(path):
    # Strict complete inventory, not generic read_mount(None). Creation has no
    # old ordinary ID; every exact target or child mount is refused.
    removal._absent(path, None, descendants=True)


def _pinned(plan, fds, nodes, *, after_mount=False):
    if context() != plan['context'] or [observed._statx(fd) for fd in fds] != [node['identity'] for node in nodes]:
        common.conflict()
    expected = nodes[:-1] if after_mount else nodes
    with directory._walk([node['path'] for node in expected]) as (fresh, current, missing):
        if missing is not None or current != expected:
            common.conflict()
    parent = observed.parent(fds[-1])
    if parent != plan['parent'] or observed._ordinary_id(fds[-1]) != parent['mount']['id']:
        common.conflict()
    ceph_mount_parent.bind(parent, plan['recipe']['context'], nodes[-1])


@nova.privsep.sys_admin_pctxt.entrypoint
def capture_context():
    """Observe this privileged worker; never require compute credentials root."""
    try:
        return context()
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_create(base, export, argv, filename, fmt, expected_context):
    """Fixed read-only candidate before any directory or mount effect."""
    try:
        selected = policy(export, argv)
        validate_context(expected_context)
        recipe = directory.capture(base, export)
        parent = directory.parent(recipe)
        plan = dict(version=1, policy=selected, recipe=recipe,
            context=copy.deepcopy(expected_context), parent=parent, filename=filename, format=fmt)
        validate_plan(plan)
        with helper_checks(expected_context), tables.creation_checks(recipe['path']):
            with directory._walk([node['path'] for node in recipe['existing']]) as (fds, nodes, missing):
                if missing is not None or nodes != recipe['existing']:
                    common.conflict()
                _pinned(plan, fds, nodes)
                _absence(recipe['path'])
                if directory.capture(base, export) != recipe:
                    common.conflict()
                _pinned(plan, fds, nodes)
        return plan
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def mkdir_owned(plan, index, confirmed):
    """One derived component; only own settled prior outputs form the prefix."""
    try:
        validate_plan(plan)
        intent = ceph_directory_contract.creation(plan['recipe'], index, confirmed)
        with helper_checks(plan['context']) as helper, tables.creation_checks(plan['recipe']['path']) as local_tables:
            with directory._walk([node['path'] for node in intent['parents']]) as (fds, nodes, missing):
                if missing is not None or nodes != intent['parents']:
                    common.conflict()
                def check():
                    helper.check(); local_tables.check()
                    _pinned(plan, fds, nodes)
                    _absence(plan['recipe']['path'])
                check()
                result = directory.create(intent, check)
                ceph_directory_contract.result(plan['recipe'], index, result)
                directory.revalidate_result(intent, result)
                check()
                return result
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _libc():
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        common.conflict()
    return ctypes.CDLL(None, use_errno=True)


def _mount_once(selected, fd):
    validate(selected)
    if type(fd) is not int or fd < 0:
        common.conflict()
    target = firmware_runtime._object_path(fd)
    libc = _libc()
    libc.mount.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                          ctypes.c_ulong, ctypes.c_void_p]
    libc.mount.restype = ctypes.c_int
    payload = ctypes.c_char_p(data(selected).encode('ascii'))
    # One native call. EINTR/any nonzero is uncertain; never retry or cleanup.
    result = libc.mount(selected['export'].encode('ascii'), target.encode('ascii'),
        b'nfs', 0, ctypes.cast(payload, ctypes.c_void_p))
    ctypes.get_errno()
    if type(result) is not int or result != 0:
        common.conflict()


def validate_result(plan, result):
    validate_plan(plan)
    version = plan['policy']['version']
    keys = ('version', 'context', 'parent', 'directory', 'observed')
    common.exact(result, keys + ('selection',) if version == 2 else keys)
    if (type(result['version']) is not int or result['version'] != version or
            result['context'] != plan['context'] or result['parent'] != plan['parent']):
        common.conflict()
    ceph_directory_contract.identity(result['directory'])
    path = plan['recipe']['path']
    expected = dict(mountpoint=path, fstype='nfs4', export=plan['policy']['export'])
    graph.validate_swap(result['observed'], posixpath.join(path, plan['filename']), plan['format'], expected)
    result_policy(plan['policy'], result['observed']['policy'], result.get('selection'))
    mounted = result['observed']['policy']['mount']
    selected = result['observed']['graph']['directory']['file']
    identity = result['directory']
    if (mounted['parent'] != plan['parent']['mount']['id'] or
            mounted['id'] == plan['parent']['mount']['id'] or
            identity['mount_unique_id'] == plan['parent']['mount_unique_id'] or
            selected['mount_id'] != mounted['id'] or selected['ino'] != identity['ino'] or
            identity['device'] != [os.major(selected['dev']), os.minor(selected['dev'])] or
            len(result['observed']['graph']['nodes']) != 1):
        common.conflict()


@nova.privsep.sys_admin_pctxt.entrypoint
def mount_owned(plan, confirmed):
    """One held-directory mount; outer dispatched owner prevents any replay."""
    try:
        validate_plan(plan)
        ready = ceph_directory_contract.ready(plan['recipe'], confirmed)
        nodes = ready['nodes']
        path = plan['recipe']['path']
        with helper_checks(plan['context']) as helper, tables.creation_checks(path) as local_tables:
            with directory._walk([node['path'] for node in nodes]) as (fds, current, missing):
                if missing is not None or current != nodes:
                    common.conflict()
                _pinned(plan, fds, nodes)
                _absence(path)
                helper.check(); local_tables.check()
                _pinned(plan, fds, nodes)
                selection = None
                if plan['policy']['version'] == 2:
                    from nova.privsep import ordinary_nfs_defaults
                    def check():
                        _pinned(plan, fds, nodes)
                        _absence(path)
                        helper.check(); local_tables.check()
                        _pinned(plan, fds, nodes)
                    selection = ordinary_nfs_defaults.publish(plan['policy'], fds[-1], check, _libc())
                else:
                    _mount_once(plan['policy'], fds[-1])
                # The original underlying FD stays owned by this leaf until all
                # postchecks finish, including a daemon result arriving late.
                _pinned(plan, fds, nodes, after_mount=True)
                fd = os.open(os.path.basename(path), os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fds[-2])
                try:
                    identity = observed._statx(fd)
                    expected = dict(mountpoint=path, fstype='nfs4', export=plan['policy']['export'])
                    literal = graph._mount_policy(fd, path, expected)
                    actual = graph._observe_swap(posixpath.join(path, plan['filename']), plan['format'], expected)
                    if actual['policy'] != literal or observed._statx(fd) != identity:
                        common.conflict()
                    result = dict(version=plan['policy']['version'], context=copy.deepcopy(plan['context']),
                        parent=copy.deepcopy(plan['parent']), directory=identity, observed=actual)
                    if selection is not None:
                        result['selection'] = selection
                    validate_result(plan, result)
                    ceph_mount_parent.require_leaf(graph._kernel_text('/proc/self/mountinfo'), literal['mount']['id'])
                    if graph._mount_policy(fd, path, expected) != literal:
                        common.conflict()
                    _pinned(plan, fds, nodes, after_mount=True)
                    helper.check(); local_tables.check()
                    return result
                finally:
                    os.close(fd)
    except BaseException:
        raise exception.DeviceMutationConflict() from None
