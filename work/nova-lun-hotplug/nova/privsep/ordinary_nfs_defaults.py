# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private NFSv4 defaults candidate with one namespace publication.

Reference profile: nfs-utils 2.6.4, Linux 6.8, numeric IPv4 and empty helper
configuration. Native build/LSM/NFS qualification remains required. Failed
detached preparation is not a mount at the target; kernel RPC/referral/client
effects still exist. No retry follows an uncertain result or publication.
"""
import contextlib
import ctypes
import errno
import os

from eventlet import patcher

from nova.compute import device_mutation_contract as common


def _callback_address(server):
    # nfs-utils network.c:nfs_ca_sockname, numeric IPv4 successful-route path.
    # No send, DNS fallback, hostname lookup or process is used here.
    socket = patcher.original('socket')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
        sock.bind(('0.0.0.0', 0))
        sock.connect((server, 0))
        address = sock.getsockname()
    if not isinstance(address, tuple) or len(address) != 2:
        common.conflict()
    return address[0]


def _call(libc, number, *args):
    # Fixed Linux x86_64 syscall ABI, checked by the caller's _libc().
    # glibc 2.34 need not export fsopen/fsconfig/fsmount/move_mount wrappers.
    libc.syscall.argtypes = [ctypes.c_long]
    libc.syscall.restype = ctypes.c_long
    value = libc.syscall(ctypes.c_long(number), *args)
    error = ctypes.get_errno()
    if type(value) is not int or value < -1 or value > 2**31 - 1:
        common.conflict()
    return value, error


def publish(selected, target_fd, check, libc):
    """Prepare detached NFSv4, then attach once to the original held FD."""
    from nova.privsep import ordinary_nfs_create as creation
    creation.validate(selected)
    if selected['version'] != 2 or type(target_fd) is not int or target_fd < 0:
        common.conflict()
    check()
    clientaddr = creation._ip(_callback_address(selected['server']))
    check()
    # nfs-utils' default preference, not a forced minor version. Advance only
    # after a settled CREATE failure, before any target namespace publication.
    for minor in ('4.2', '4.1', '4.0'):
        check()
        with contextlib.ExitStack() as owned:
            fd, error = _call(libc, 430, ctypes.c_char_p(b'nfs'), ctypes.c_uint(1))
            if fd < 0:
                common.conflict()
            owned.callback(os.close, fd)
            for key, value in (('source', selected['export']), ('vers', minor),
                               ('addr', selected['server']), ('clientaddr', clientaddr)):
                result, error = _call(libc, 431, ctypes.c_int(fd), ctypes.c_uint(1),
                    ctypes.c_char_p(key.encode('ascii')), ctypes.c_char_p(value.encode('ascii')), ctypes.c_int(0))
                if result != 0:
                    common.conflict()
            check()
            result, error = _call(libc, 431, ctypes.c_int(fd), ctypes.c_uint(6),
                ctypes.c_char_p(None), ctypes.c_char_p(None), ctypes.c_int(0))
            if result == -1 and error in (errno.EPROTONOSUPPORT, errno.EINVAL, errno.EACCES):
                continue
            if result != 0:
                common.conflict()
            check()
            mounted, error = _call(libc, 432, ctypes.c_int(fd), ctypes.c_uint(1), ctypes.c_uint(0))
            if mounted < 0:
                common.conflict()
            owned.callback(os.close, mounted)
            check()
            result, error = _call(libc, 429, ctypes.c_int(mounted), ctypes.c_char_p(b''),
                ctypes.c_int(target_fd), ctypes.c_char_p(b''), ctypes.c_uint(0x44))
            # Includes EINTR/ENOSYS and ambiguous positive returns: no legacy
            # mount fallback, second publication, adoption or target cleanup.
            if result != 0:
                common.conflict()
            return dict(minor=minor, clientaddr=clientaddr)
    common.conflict()
