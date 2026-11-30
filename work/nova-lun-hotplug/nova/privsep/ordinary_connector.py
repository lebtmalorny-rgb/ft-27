# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed incoming connector observations, private to the owning invocation.

These value functions grant no I/O or optional-negative authority. Native
collectors must establish each observation's settled lifetime and identity.
"""
import contextlib
import os
import platform
import stat
import ipaddress
import posixpath
import re
import uuid

from nova import exception
from nova.compute import device_mutation_contract as common


def _text(value):
    if type(value) is not bytes or len(value) > 4096:
        common.conflict()
    try:
        result = value.decode('ascii')
    except UnicodeError:
        common.conflict()
    if any(ord(c) < 32 and c not in '\n\r\t' or ord(c) == 127 for c in result):
        common.conflict()
    return result


def _token(value, limit=4096):
    if (not isinstance(value, str) or not 0 < len(value) <= limit or
            any(not 33 <= ord(c) <= 126 for c in value)):
        common.conflict()
    return value


def root_source(value):
    source = _text(value).split('\n')[0]
    if source == 'overlay':
        return None
    _token(source)
    if (not source.startswith('/dev/') or posixpath.normpath(source) != source or
            not re.fullmatch(r'/dev/[A-Za-z0-9_./:+-]+', source)):
        common.conflict()
    return source


def filesystem_uuid(value):
    # Filesystem identifiers include FAT's XXXX-XXXX and are not RFC UUIDs.
    first = _text(value).split('\n')[0]
    return _token(first) if first else None


def initiator(value):
    if value is None:
        return None  # Caller must have positively observed optional absence.
    for line in _text(value).split('\n'):
        if line.startswith('InitiatorName='):
            result = line.partition('=')[2].strip()
            return _token(result, 223) if result else None
    return None


def _uuid(value):
    _token(value, 36)
    try:
        if str(uuid.UUID(value)) != value.lower():
            common.conflict()
    except ValueError:
        common.conflict()
    return value


def _nqn(value):
    _token(value, 223)
    if not value.startswith(('nqn.', 'uuid:', 'eui.')):
        common.conflict()
    return value


def properties(values, host, ip, multipath):
    """Installed Linux/x86_64 field order; no getter or discovery execution."""
    common.exact(values, ('initiator', 'wwpns', 'wwnns', 'root_uuid', 'system_uuid',
        'nvme_present', 'hostid', 'nvme_nqn', 'lightos_nqn', 'native_multipath',
        'found_dsc', 'host_ips'))
    _token(host, 255)
    try:
        ipaddress.ip_address(ip)
    except (ValueError, TypeError):
        common.conflict()
    if any(type(v) is not bool for v in (multipath, values['nvme_present'], values['native_multipath'])):
        common.conflict()
    for name in ('wwpns', 'wwnns'):
        if (type(values[name]) is not list or len(values[name]) > 256 or
                any(not isinstance(v, str) or not re.fullmatch('[0-9A-Fa-f]{16}', v) for v in values[name])):
            common.conflict()
    for name, validate in (('initiator', _token), ('root_uuid', _token),
            ('system_uuid', _uuid), ('hostid', _uuid), ('nvme_nqn', _nqn), ('lightos_nqn', _nqn)):
        if values[name] is not None:
            validate(values[name])
    if (not values['nvme_present'] and (values['hostid'] is not None or values['nvme_nqn'] is not None) or
            values['nvme_nqn'] is not None and values['nvme_nqn'] != values['lightos_nqn'] or
            values['found_dsc'] not in ('', 'found') or type(values['host_ips']) is not list or len(values['host_ips']) > 1024):
        common.conflict()
    for address in values['host_ips']:
        try:
            if not isinstance(address, str) or '%' in address:
                common.conflict()
            ipaddress.ip_address(address)
        except ValueError:
            common.conflict()
    result = dict(platform='x86_64', os_type='linux', ip=ip, host=host,
        multipath=multipath, enforce_multipath=True)
    if values['initiator']:
        result['initiator'] = values['initiator']
    for name in ('wwpns', 'wwnns'):
        if values[name]:
            result[name] = list(values[name])
    result['do_local_attach'] = False
    for field, name in (('nvme_hostid', 'hostid'), ('uuid', 'root_uuid'),
            ('system uuid', 'system_uuid'), ('nqn', 'nvme_nqn')):
        if values[name]:
            result[field] = values[name]
    result['nvme_native_multipath'] = values['native_multipath']
    if values['lightos_nqn']:
        result.update(nqn=values['lightos_nqn'], found_dsc=values['found_dsc'], host_ips=list(values['host_ips']))
    return result


def query_argv(argv):
    """Closed installed getter commands, never a caller-selected executable."""
    if argv in (["/usr/bin/findmnt", "-C", "-v", "/", "-n", "-o", "SOURCE"],
                ["/usr/sbin/dmidecode", "-ssystem-uuid"],
                ["/usr/sbin/nvme", "version"]):
        return
    if (len(argv) == 6 and argv[0] == '/usr/sbin/blkid' and
            argv[2:] == ['-s', 'UUID', '-o', 'value']):
        if root_source(argv[1].encode('ascii')) == argv[1]:
            return
    common.conflict()


def _context():
    from nova.privsep import ordinary_nfs_create
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        common.conflict()
    # Reuse only actual-thread root credentials/boot/mnt/net observation;
    # this executes no NFS/configuration/helper operation.
    return ordinary_nfs_create.context()


def _parent(value):
    if (not stat.S_ISDIR(value.st_mode) or value.st_uid != 0 or
            value.st_mode & 0o022):
        common.conflict()
    return dict(dev=value.st_dev, ino=value.st_ino, mode=value.st_mode,
                uid=value.st_uid, gid=value.st_gid)


def query_value(name, reply):
    """Project a settled private reply; errors/lost workers never arrive here."""
    common.exact(reply, ('version', 'exit_code', 'stdout'))
    if (name not in ('findmnt', 'blkid', 'dmidecode', 'nvme') or
            type(reply['version']) is not int or reply['version'] != 1 or
            type(reply['exit_code']) is not int or not 0 <= reply['exit_code'] <= 255 or
            type(reply['stdout']) is not bytes or len(reply['stdout']) > 4096):
        common.conflict()
    if name == 'nvme':
        return reply['exit_code'] == 0
    if reply['exit_code'] != 0:
        return None
    if name == 'findmnt':
        return root_source(reply['stdout'])
    if name == 'blkid':
        return filesystem_uuid(reply['stdout'])
    value = _text(reply['stdout']).strip()
    return _uuid(value) if value else None


def host_ips(entries, ipv6_enabled):
    """Installed LightOS selection over a bounded private interface snapshot."""
    from oslo_utils import netutils
    if type(entries) is not list or len(entries) > 4096 or type(ipv6_enabled) is not bool:
        common.conflict()
    result = []
    for entry in entries:
        common.exact(entry, ('interface', 'address'))
        name, address = entry['interface'], entry['address']
        _token(name, 255)
        if not isinstance(address, str) or len(address) > 1024 or '\x00' in address:
            common.conflict()
        if name == 'lo' or address == '':
            continue
        # The installed producer does not select by snic.family: it collects
        # every address then applies these same pure validity functions.
        if ipv6_enabled and netutils.is_valid_ipv6(address):
            result.append(address.split('%')[0])
        elif netutils.is_valid_ipv4(address):
            result.append(address)
    return result


def _program(value):
    if (not stat.S_ISREG(value.st_mode) or value.st_uid != 0 or value.st_mode & 0o022 or
            not value.st_mode & 0o111 or not 0 < value.st_size <= 64 * 1024 * 1024):
        common.conflict()
    return dict(dev=value.st_dev, ino=value.st_ino, mode=value.st_mode,
        uid=value.st_uid, gid=value.st_gid, size=value.st_size,
        mtime_ns=value.st_mtime_ns, ctime_ns=value.st_ctime_ns)


@contextlib.contextmanager
def _binary(kind):
    """Fixed-path held candidate; never build/dependency/all-writer proof.

    Original executable search order/alternate paths remain separate required
    qualification; missing fixed path always refuses, never optional absence.
    blkid is deliberately not a qualified caller: default-cache effects still
    require a finite disposition, regardless of the internal transport grammar.
    """
    from nova.virt.libvirt import firmware_runtime
    import hashlib
    paths = dict(findmnt='/usr/bin/findmnt', nvme='/usr/sbin/nvme', dmidecode='/usr/sbin/dmidecode')
    try:
        if kind not in paths:
            common.conflict()
        path, epoch = paths[kind], _context()
        with contextlib.ExitStack() as stack:
            flags = os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW
            root = os.open('/', flags | os.O_DIRECTORY); stack.callback(os.close, root)
            held = [(root, '/', None, _parent(os.fstat(root)))]
            parent = root
            for name in path.strip('/').split('/')[:-1]:
                fd = os.open(name, flags | os.O_DIRECTORY, dir_fd=parent); stack.callback(os.close, fd)
                held.append((fd, name, parent, _parent(os.fstat(fd))))
                parent = fd
            try:
                pinned = os.open(kind, flags, dir_fd=parent)
            except FileNotFoundError:
                # One fixed path is never evidence that original execvp/PATH
                # lookup found no executable. Full search qualification is a
                # separate required producer, including alternate locations.
                common.conflict()
            if pinned is not None:
                stack.callback(os.close, pinned)
                identity = _program(os.fstat(pinned))
                fd = os.open(firmware_runtime._object_path(pinned), os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
                stack.callback(os.close, fd)
                if _program(os.fstat(fd)) != identity:
                    common.conflict()
                digest, length = hashlib.sha256(), 0
                while True:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    length += len(chunk)
                    if length > identity['size']:
                        common.conflict()
                    digest.update(chunk)
                if length != identity['size'] or _program(os.fstat(fd)) != identity:
                    common.conflict()
                binary = dict(identity, path=path, sha256=digest.hexdigest())
            else:
                binary = None
            def check():
                if _context() != epoch:
                    common.conflict()
                for descriptor, name, at, before in held:
                    current = os.stat(name, follow_symlinks=False, **({} if at is None else {'dir_fd': at}))
                    if _parent(os.fstat(descriptor)) != before or _parent(current) != before:
                        common.conflict()
                if pinned is None:
                    try:
                        os.stat(kind, dir_fd=parent, follow_symlinks=False)
                    except FileNotFoundError:
                        return
                    common.conflict()
                if (_program(os.fstat(pinned)) != identity or _program(os.fstat(fd)) != identity or
                        _program(os.stat(kind, dir_fd=parent, follow_symlinks=False)) != identity):
                    common.conflict()
            check()
            yield binary
            check()
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def overlay_table(text):
    # Atomic companion bundle shares the source-qualified pure projection.
    from os_brick.privileged import ordinary_connector_overlay
    try:
        return ordinary_connector_overlay.overlay_table(text)
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@contextlib.contextmanager
def _overlay():
    """Held private overlay observation; no query, origin or execution grant.

    A fixed caller must separately establish the original executor's context and
    program/dependency profile. Full mount text stays within this lifetime and
    is never returned, logged, hashed into a receipt or used as command options.
    """
    from nova.privsep import ceph_mount_observation as observed
    from nova.privsep import ordinary_nfs_graph as graph
    try:
        epoch = _context()
        fd = os.open('/', os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_DIRECTORY)
        try:
            parent = _parent(os.fstat(fd))
            root = observed._statx(fd)
            text = graph._kernel_text('/proc/self/mountinfo')
            mount = overlay_table(text)
            if root['device'] != mount['device'] or graph._mount_id(fd) != mount['id']:
                common.conflict()
            def check():
                if (_context() != epoch or _parent(os.fstat(fd)) != parent or
                        _parent(os.stat('/', follow_symlinks=False)) != parent or
                        observed._statx(fd) != root or graph._mount_id(fd) != mount['id'] or
                        graph._kernel_text('/proc/self/mountinfo') != text):
                    common.conflict()
            check()
            # Independent copies: a caller cannot alter the expected witness.
            import copy
            yield copy.deepcopy(dict(context=epoch, root=root, mount=mount))
            check()
        finally:
            os.close(fd)
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _caller_context():
    from nova.privsep import ordinary_nfs_create
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        common.conflict()
    # Same actual-thread observation, without NFS's real-root prerequisite.
    # These original getters run in compute, often under an unprivileged uid.
    return ordinary_nfs_create._context()


def _kernel_flag(kind):
    from nova.virt.libvirt import firmware_runtime
    paths = dict(native_multipath=('/sys/module/nvme_core/parameters/multipath', 0x62656572, 'Y', 'N'),
                 ipv6=('/proc/sys/net/ipv6/conf/default/disable_ipv6', 0x9fa0, '0', '1'))
    if kind not in paths:
        common.conflict()
    path, magic, yes, no = paths[kind]
    epoch = _caller_context()
    with contextlib.ExitStack() as stack:
        flags = os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC
        root = os.open('/', flags | os.O_DIRECTORY); stack.callback(os.close, root)
        held = [(root, '/', None, _parent(os.fstat(root)))]
        parent, missing, pinned = root, None, None
        parts = path.strip('/').split('/')
        for index, name in enumerate(parts):
            try:
                fd = os.open(name, flags | (os.O_DIRECTORY if index < len(parts) - 1 else 0), dir_fd=parent)
            except FileNotFoundError:
                if index == 0:
                    common.conflict()  # Missing proc/sys mount is not a flag observation.
                missing = (parent, name)
                break
            stack.callback(os.close, fd)
            if firmware_runtime._magic(fd) != magic:
                common.conflict()
            if index < len(parts) - 1:
                held.append((fd, name, parent, _parent(os.fstat(fd))))
                parent = fd
            else:
                pinned = fd
        def parents():
            if _caller_context() != epoch:
                common.conflict()
            for descriptor, name, at, identity in held:
                current = os.stat(name, follow_symlinks=False, **({} if at is None else {'dir_fd': at}))
                if _parent(current) != identity or _parent(os.fstat(descriptor)) != identity:
                    common.conflict()
            if missing is not None:
                try:
                    os.stat(missing[1], dir_fd=missing[0], follow_symlinks=False)
                except FileNotFoundError:
                    return
                common.conflict()
        parents()
        if missing is not None:
            parents()
            return False
        def identity(value):
            if not stat.S_ISREG(value.st_mode) or value.st_uid != 0 or value.st_mode & 0o022:
                common.conflict()
            # Pseudo-file st_size is not the readable payload length.
            return (value.st_dev, value.st_ino, value.st_mode, value.st_uid, value.st_gid)
        before = identity(os.fstat(pinned))
        def read():
            fd = os.open(firmware_runtime._object_path(pinned), os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            try:
                if identity(os.fstat(fd)) != before or firmware_runtime._magic(fd) != magic:
                    common.conflict()
                data = bytearray()
                while len(data) <= 64:
                    chunk = os.read(fd, 65 - len(data))
                    if not chunk:
                        break
                    data.extend(chunk)
                if len(data) > 64 or identity(os.fstat(fd)) != before:
                    common.conflict()
                value = _text(bytes(data)).strip()
                if value not in (yes, no):
                    common.conflict()
                return value
            finally:
                os.close(fd)
        value = read()
        parents()
        if (identity(os.fstat(pinned)) != before or
                identity(os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)) != before or read() != value):
            common.conflict()
        parents()
        return value == yes


def compute_flag(kind):
    """Original compute caches; no privsep forwarding or broad getter fallback."""
    from os_brick.initiator.connectors import nvmeof
    from oslo_utils import netutils
    try:
        if kind == 'native_multipath':
            owner, name = nvmeof.NVMeOFConnector, 'native_multipath_supported'
        elif kind == 'ipv6':
            owner, name = netutils, '_IS_IPV6_ENABLED'
        else:
            common.conflict()
        cached = getattr(owner, name)
        if type(cached) is bool:
            return cached
        if cached is not None:
            common.conflict()
        result = _kernel_flag(kind)
        if getattr(owner, name) is not None or type(result) is not bool:
            common.conflict()
        # No yield/I/O between the final cache comparison and this assignment.
        # This is compatibility cache state, not native fencing/authority.
        setattr(owner, name, result)
        return result
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def interface_addresses(expected_origin, ipv6_enabled):
    """One original compute-origin psutil producer, not a privsep endpoint.

    The future fixed collector must own this potentially blocking native leaf
    through NativeControl. Bounds on the returned snapshot are not a deadline or
    qualification of psutil's compiled implementation/dependencies.
    """
    import copy
    import psutil
    from oslo_utils import netutils
    from os_brick.privileged import ordinary_connector as origin
    try:
        expected = copy.deepcopy(expected_origin)
        origin.validate_origin(expected)
        if expected['origin'] != 'compute' or type(ipv6_enabled) is not bool:
            common.conflict()
        origin.require_origin(expected, origin.observe_compute_origin())
        with origin._root() as root, origin._namespaces() as namespaces:
            if root != expected['root'] or namespaces != expected['namespaces']:
                common.conflict()
            # The argument is only the caller's expected observation. Read the
            # actual original producer before psutil, in its original order.
            if compute_flag('ipv6') is not ipv6_enabled:
                common.conflict()
            # Preserve the actual psutil wrapper's family sorting and ordered
            # dict/SNIC lists. A raw getifaddrs replacement has different order.
            values = psutil.net_if_addrs()
            if type(values) is not dict or len(values) > 1024:
                common.conflict()
            entries = []
            for name, snics in values.items():
                if type(snics) is not list or len(snics) > 4096:
                    common.conflict()
                for snic in snics:
                    entries.append(dict(interface=name, address=snic.address))
                    if len(entries) > 4096:
                        common.conflict()
            result = host_ips(entries, ipv6_enabled)
            if netutils._IS_IPV6_ENABLED is not ipv6_enabled:
                common.conflict()
            origin.require_origin(expected, origin.observe_compute_origin())
        origin.require_origin(expected, origin.observe_compute_origin())
        if netutils._IS_IPV6_ENABLED is not ipv6_enabled:
            common.conflict()
        return result
    except BaseException:
        raise exception.DeviceMutationConflict() from None
