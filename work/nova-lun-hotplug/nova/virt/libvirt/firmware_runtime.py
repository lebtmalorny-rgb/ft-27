# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Pre-start libvirt provenance and read-only Linux observations for v1.

This module is used only by the explicitly installed supervisor. A compute
client cannot construct/adopt an existing daemon or provide its configuration.
"""
import ctypes
import errno
import hashlib
import json
import os
import secrets
import socket
import stat
import subprocess
import time

from nova.compute import device_mutation_contract as common
from nova.virt.libvirt import firmware_helper
from nova.virt.libvirt import firmware_code
from nova.virt.libvirt import firmware_host
from nova.virt.libvirt import firmware_protocol as wire

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code

PROFILE = '/etc/nova-lun-firmware/profile.json'
DAEMON = '/usr/sbin/virtqemud'
QEMU = '/usr/bin/qemu-system-x86_64'
HELPER = firmware_helper.HELPER
DAEMON_SOCKET = '/run/libvirt/virtqemud-sock'
URI = 'qemu+unix:///system?socket=' + DAEMON_SOCKET
DAEMON_CONFIG = '/etc/libvirt/virtqemud.conf'
CONFIG = (DAEMON_CONFIG, '/etc/libvirt/qemu.conf', '/etc/passwd', '/etc/group',
          '/etc/nsswitch.conf')
_KEY = object()


class _StatFS(ctypes.Structure):
    # Linux x86_64 statfs ABI. Unsupported platform is refused before use.
    _fields_ = [(name, ctypes.c_long) for name in ('type', 'bsize', 'blocks',
        'bfree', 'bavail', 'files', 'ffree')] + [
        ('fsid', ctypes.c_int * 2)] + [(name, ctypes.c_long) for name in
        ('namelen', 'frsize', 'flags')] + [('spare', ctypes.c_long * 4)]


def _magic(fd):
    wire.require(os.uname().sysname == 'Linux' and
                 os.uname().machine == 'x86_64', 'unsupported_native_abi')
    libc = ctypes.CDLL(None, use_errno=True)
    call = libc.fstatfs
    call.argtypes = (ctypes.c_int, ctypes.POINTER(_StatFS))
    call.restype = ctypes.c_int
    result = _StatFS()
    wire.require(call(fd, ctypes.byref(result)) == 0, 'fstatfs_unavailable')
    return result.type


def _raw(path, magic=0x9fa0):
    with open(path, 'rb') as stream:
        wire.require(_magic(stream.fileno()) == magic,
            'masked_kernel_evidence')
        data = stream.read(8 * 1024 * 1024 + 1)
    wire.require(len(data) <= 8 * 1024 * 1024, 'kernel_evidence_size')
    return data.decode('utf-8')


def _object_path(fd):
    # Internal proc descriptor link names an already-open object, not the
    # original mutable pathname. fdinfo is separately verified as real procfs.
    path = '/proc/self/fd/%d' % fd
    opened, linked = os.fstat(fd), os.stat(path)
    wire.require((opened.st_dev, opened.st_ino, opened.st_mode) ==
                 (linked.st_dev, linked.st_ino, linked.st_mode),
                 'proc_descriptor_substitution')
    return path


def _xattr(fd, name):
    try:
        # fgetxattr does not accept O_PATH descriptors. The internal proc link
        # provides metadata for the same held object without a data open.
        return os.getxattr(_object_path(fd), name)
    except OSError as exc:
        if exc.errno == errno.ENODATA:
            return None
        raise wire.Refused('unavailable_xattr_evidence') from exc


def _metadata(fd):
    value = os.fstat(fd)
    mount = [line.split()[1] for line in _raw(
        '/proc/self/fdinfo/%s' % fd).splitlines() if line.startswith(
            'mnt_id:')]
    wire.require(len(mount) == 1, 'missing_mount_identity')
    acl = _xattr(fd, 'system.posix_acl_access')
    caps = _xattr(fd, 'security.capability')
    return dict(dev=value.st_dev, ino=value.st_ino, uid=value.st_uid,
        gid=value.st_gid, mode=value.st_mode, size=value.st_size,
        mtime_ns=value.st_mtime_ns, ctime_ns=value.st_ctime_ns,
        readonly=bool(os.fstatvfs(fd).f_flag & os.ST_RDONLY),
        mount_id=int(mount[0]), acl_sha256=hashlib.sha256(
            acl or b'').hexdigest(),
        file_caps=hashlib.sha256(caps).hexdigest() if caps else None)


def file_snapshot(path, immutable=True, pinned=False):
    """Root-side metadata/digest only; never serves as a DAC access check."""
    wire.require(path.startswith('/') and os.path.normpath(path) == path and
                 not path.startswith('//'), 'file_path')
    # No symlink is followed, including ancestor components. This root-side
    # walk is distinct from the worker's full-path unprivileged lookup.
    wire.require(hasattr(os, 'O_PATH'), 'opath_unavailable')
    flags = os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW
    directory = os.open('/', flags | os.O_DIRECTORY)
    ancestors = []
    try:
        parts = path.split('/')[1:]
        for part in parts[:-1]:
            meta = _metadata(directory)
            ancestors.append({k: meta[k] for k in ('dev', 'ino', 'uid', 'gid',
                'mode', 'mount_id', 'acl_sha256', 'readonly')})
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        meta = _metadata(directory)
        ancestors.append({k: meta[k] for k in ('dev', 'ino', 'uid', 'gid',
            'mode', 'mount_id', 'acl_sha256', 'readonly')})
        fd = os.open(parts[-1], flags, dir_fd=directory)
        try:
            wire.require(stat.S_ISREG(os.fstat(fd).st_mode),
                         'resource_not_regular')
            before = _metadata(fd)
            if pinned:
                wire.require(before['readonly'] and before['uid'] == 0 and
                    not before['mode'] & 0o022, 'configuration_not_pinned')
            maximum = 128 * 1024 * 1024
            data = bytearray()
            if immutable:
                # Reopen the held, proven regular inode via the fixed proc
                # descriptor link. Never open the original resource path.
                readable = os.open(_object_path(fd), os.O_RDONLY |
                    os.O_CLOEXEC | os.O_NOATIME)
                try:
                    wire.require(_metadata(readable) == before,
                                 'immutable_reopen_substitution')
                    while len(data) < maximum:
                        chunk = os.read(readable, min(65536,
                                                     maximum - len(data)))
                        if not chunk:
                            break
                        data.extend(chunk)
                finally:
                    os.close(readable)
            after = _metadata(fd)
            if immutable:
                wire.require(before == after and before['size'] <= maximum,
                             'immutable_file_drift')
                after['sha256'] = hashlib.sha256(data).hexdigest()
            else:
                wire.require(all(before[k] == after[k] for k in
                    ('dev', 'ino', 'uid', 'gid', 'mode', 'mount_id',
                     'acl_sha256', 'readonly')), 'mutable_file_identity_drift')
            after['ancestors'] = ancestors
            return bytes(data), after
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def directory_snapshot(path):
    wire.require(path in ('/usr/share/qemu/firmware', '/etc/qemu/firmware'),
                 'descriptor_directory')
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    fd = os.open('/', flags)
    try:
        for part in path.split('/')[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return sorted(os.listdir(fd)), _metadata(fd)
    finally:
        os.close(fd)


def descriptor_inventory(profile):
    result, paths = {}, []
    for path in ('/usr/share/qemu/firmware', '/etc/qemu/firmware'):
        names, metadata = directory_snapshot(path)
        wire.require(metadata['uid'] == 0 and metadata['readonly'] and
                     not metadata['mode'] & 0o022, 'descriptor_directory_pin')
        paths.extend(path + '/' + name for name in names
                     if name.endswith('.json'))
        result[path] = dict(names=names, identity=metadata)
    wire.require(sorted(paths) == sorted(profile['descriptors']) and
                 len(paths) == len(set(paths)), 'descriptor_inventory_changed')
    return result


def mapped_files(data):
    """Retain actual objects, including conflicting pathname identities."""
    objects = set()
    try:
        for line in data.splitlines():
            fields = line.split(None, 5)
            if len(fields) == 6 and fields[5].startswith('/'):
                path = fields[5]
                major, minor = (int(v, 16) for v in fields[3].split(':'))
                inode = int(fields[4])
                wire.require(not path.endswith(' (deleted)') and inode > 0,
                             'unresolved_mapped_object')
                objects.add((path, os.makedev(major, minor), inode))
    except (ValueError, OverflowError) as exc:
        raise wire.Refused('invalid_mapped_object') from exc
    return [dict(path=path, dev=dev, ino=inode)
            for path, dev, inode in sorted(objects)]


def mapped_pins(observed, pins):
    return all(value['path'] in pins and
        value['dev'] == pins[value['path']]['dev'] and
        value['ino'] == pins[value['path']]['ino'] for value in observed)


def process(pid):
    prefix = '/proc/%s/' % pid
    status = dict(line.split(':', 1) for line in _raw(
        prefix + 'status').splitlines()
                  if ':' in line)
    st = _raw(prefix + 'stat').rsplit(')', 1)[1].split()
    root = os.stat(prefix + 'root')
    exe = os.stat(prefix + 'exe')
    maps = mapped_files(_raw(prefix + 'maps'))
    return dict(uid=[int(x) for x in status['Uid'].split()],
        gid=[int(x) for x in status['Gid'].split()],
        seccomp=int(status['Seccomp']),
        uid_map=[[int(v) for v in line.split()] for line in
                 _raw(prefix + 'uid_map').splitlines()],
        gid_map=[[int(v) for v in line.split()] for line in
                 _raw(prefix + 'gid_map').splitlines()],
        namespaces={name: [os.stat(prefix + 'ns/' + name).st_dev,
                           os.stat(prefix + 'ns/' + name).st_ino]
                    for name in ('mnt', 'user')}, root=[root.st_dev,
                        root.st_ino],
        boot_id=_raw('/proc/sys/kernel/random/boot_id').strip(),
        starttime=int(st[19]), exe=os.readlink(prefix + 'exe'),
        exe_identity=[exe.st_dev, exe.st_ino], maps=maps,
        mounts_sha256=hashlib.sha256(_raw(prefix + 'mountinfo').encode(
            )).hexdigest())


def lsm_inventory():
    return _raw('/sys/kernel/security/lsm', magic=0x73636673)


def security(daemon, observer, inventory):
    modules = inventory.strip().split(',')
    wire.require(bool(modules) and set(modules) <= {'capability', 'yama'} and
                 'capability' in modules, 'unqualified_lsm_inventory')
    for proc in (daemon, observer):
        wire.require(proc['uid_map'] == [[0, 0, 4294967295]] and
                     proc['gid_map'] == [[0, 0, 4294967295]],
                     'custom_user_namespace_mapping')
        wire.require(proc['seccomp'] == 0 and proc['uid'] == [0] * 4 and
                     proc['gid'] == [0] * 4, 'inherited_process_security')
    wire.require(all(daemon[k] == observer[k] for k in
        ('namespaces', 'root', 'boot_id')), 'daemon_namespace_identity')


def connect_daemon(pid):
    # Bind a fresh socket to the launched process; never adopt a pidfile.
    deadline = time.monotonic() + 10
    while True:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(1)
                sock.connect(DAEMON_SOCKET)
                wire.require(wire.peer(sock) == (pid, 0, 0), 'daemon_peer')
            break
        except (FileNotFoundError, ConnectionRefusedError):
            wire.require(time.monotonic() < deadline, 'daemon_start_timeout')
            time.sleep(0.05)
    import libvirt
    connection = libvirt.openReadOnly(URI)
    wire.require(connection is not None and connection.getLibVersion() ==
                 10000000 and connection.getVersion() == 8002000,
                 'unqualified_driver_initialization')
    return connection


def _pins(profile):
    result, data = {}, {}
    for path, expected in profile['artifacts'].items():
        wire.require(wire.digest(expected), 'artifact_digest')
        content, identity = file_snapshot(path, pinned=True)
        wire.require(identity['sha256'] == expected, 'artifact_changed')
        result[path], data[path] = identity, content
    for executable in (DAEMON, QEMU, HELPER):
        wire.require(not result[executable]['mode'] & 0o6000 and
                     result[executable]['file_caps'] is None,
                     'privileged_executable')
    return result, data


class Runtime:
    def __init__(self, key, profile, profile_pin, pins, parsed, principal,
                 daemon, connection, before, directories, code_origins):
        wire.require(key is _KEY, 'unqualified_daemon_configuration')
        self.profile, self.profile_pin, self.pins = profile, profile_pin, pins
        self.parsed, self.principal = parsed, principal
        self.daemon, self.connection = daemon, connection
        self.incarnation = secrets.token_hex(32)
        self.before = before
        self.directories = directories
        self.code_origins = code_origins
        self.baseline = None
        self.invalid = False

    @classmethod
    def start(cls):
        content, profile_pin = file_snapshot(PROFILE, pinned=True)
        profile = json.loads(content, object_pairs_hook=wire._pairs)
        wire.exact(profile, ('version', 'profile', 'host', 'node', 'cell_uuid',
            'client_uid', 'client_gid', 'kernel_release', 'kernel_config',
            'descriptors', 'sources', 'artifacts'))
        wire.require(all(type(profile[k]) is int and
            0 < profile[k] < 2**32 - 1 for k in ('client_uid',
                'client_gid')) and
            all(isinstance(profile[k], str) and
                0 < len(profile[k]) <= 255 for k in ('host', 'node')) and
            isinstance(profile['cell_uuid'], str) and
            wire._UUID.fullmatch(profile['cell_uuid']) is not None,
            'observer_profile_identity')
        wire.require(profile['version'] == 1 and
            profile['profile'] == 'local_file_dac_v1' and profile['sources'] ==
            dict(libvirt='v10.0.0', qemu='v8.2.0', linux='v6.8') and
            os.uname().release == profile['kernel_release'], 'source_profile')
        wire.require(set(CONFIG) | {DAEMON, QEMU, HELPER, profile[
            'kernel_config']} <= set(profile['artifacts']) and
            set(profile['descriptors']) <= set(profile['artifacts']),
            'incomplete_package_manifest')
        pins, data = _pins(profile)
        code_origins = firmware_code.verify(data)
        directories = descriptor_inventory(profile)
        firmware_host.local_nss(data['/etc/nsswitch.conf'])
        parsed = firmware_host.parse_qemu(data['/etc/libvirt/qemu.conf'])
        selected = firmware_host.principal(parsed, data)
        before = process(os.getpid())
        security(before, before, lsm_inventory())
        wire.require(not os.path.exists(DAEMON_SOCKET),
                     'existing_daemon_adoption_forbidden')
        for hook in ('/etc/libvirt/hooks/qemu', '/etc/libvirt/hooks/qemu.d',
                     '/run/nscd/socket', '/var/run/nscd/socket'):
            wire.require(not os.path.exists(hook), 'external_libvirt_hook')
        # Fixed foreground daemon. No daemonize, shell, namespace switch,
        # existing-process adoption, or security changes are exposed.
        daemon = subprocess.Popen([DAEMON, '--config', DAEMON_CONFIG],
            cwd='/', close_fds=True,
            env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C'},
            stdin=subprocess.DEVNULL)
        try:
            connection = connect_daemon(daemon.pid)
            wire.require(isinstance(profile['node'], str) and profile[
                'node'] and
                connection.getHostname() == profile['node'],
                'daemon_host_node_mismatch')
            obj = cls(_KEY, profile, profile_pin, pins, parsed, selected,
                      daemon, connection, before, directories, code_origins)
            obj.baseline = obj.current()
            return obj
        except Exception:
            # Only the direct supervised child created above; not a host-wide
            # service operation or arbitrary process target.
            daemon.terminate()
            daemon.wait(timeout=5)
            raise

    def current(self):
        wire.require(not self.invalid and self.daemon.poll() is None,
                     'daemon_incarnation_ended')
        try:
            unused, profile_pin = file_snapshot(PROFILE, pinned=True)
            wire.require(profile_pin == self.profile_pin, 'profile_changed')
            pins, data = _pins(self.profile)
            wire.require(firmware_code.verify(data) == self.code_origins,
                         'python_package_origin_changed')
            wire.require(pins == self.pins, 'configuration_changed')
            firmware_host.local_nss(data['/etc/nsswitch.conf'])
            selected = firmware_host.principal(self.parsed, data)
            wire.require(selected == self.principal, 'nss_principal_changed')
            wire.require(self.connection.getHostname() == self.profile['node'],
                         'daemon_host_node_mismatch')
            daemon, observer = process(self.daemon.pid), process(os.getpid())
            security(daemon, observer, lsm_inventory())
            wire.require(all(observer[k] == self.before[k] for k in observer
                if k != 'maps'), 'supervisor_identity_changed')
            wire.require(mapped_pins(observer['maps'], pins) and
                observer['exe'] in pins and observer['exe_identity'] ==
                [pins[observer['exe']]['dev'], pins[observer['exe']]['ino']],
                'observer_loaded_packages')
            wire.require(descriptor_inventory(
                self.profile) == self.directories,
                         'descriptor_namespace_changed')
            wire.require(daemon['exe'] == DAEMON and daemon['exe_identity'] ==
                [pins[DAEMON]['dev'], pins[DAEMON]['ino']] and
                mapped_pins(daemon['maps'], pins), 'daemon_loaded_packages')
            for hook in ('/etc/libvirt/hooks/qemu',
                '/etc/libvirt/hooks/qemu.d',
                     '/run/nscd/socket', '/var/run/nscd/socket'):
                wire.require(not os.path.exists(hook), 'external_libvirt_hook')
            result = dict(profile='local_file_dac_v1',
                daemon=daemon, observer=observer, principal=selected,
                config_sha256=common.digest(pins),
                parsed_config=self.parsed,
                profile_sha256=self.profile_pin['sha256'])
            wire.require(self.baseline is None or result == self.baseline,
                         'daemon_configuration_incarnation_changed')
            return result
        except Exception:
            self.invalid = True
            raise
