# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Restricted Unix exchange. Authentication precedes any protected lookup."""
import os
import socket
import stat

from nova.virt.libvirt import firmware_protocol as wire

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code


def _socket_identity():
    for directory in ('/run', '/run/nova-lun-firmware'):
        value = os.lstat(directory)
        wire.require(stat.S_ISDIR(value.st_mode) and value.st_uid == 0 and
                     not value.st_mode & 0o022, 'unprotected_socket_directory')
    value = os.lstat(wire.SOCKET)
    wire.require(stat.S_ISSOCK(value.st_mode) and value.st_uid == 0 and
                 not value.st_mode & 0o007, 'unprotected_observer_socket')
    return value.st_dev, value.st_ino


def observe(request):
    wire.request(request)
    try:
        before = _socket_identity()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
            stream.settimeout(wire.TIMEOUT)
            stream.connect(wire.SOCKET)
            pid, uid, gid = wire.peer(stream)
            wire.require(uid == 0 and gid == 0 and pid > 0,
                         'untrusted_observer_peer')
            wire.send(stream, request)
            response = wire.reply(wire.receive(stream), request, pid)
            wire.require(_socket_identity() == before, 'socket_replaced')
        if 'refusal' in response:
            wire.exact(response, ('refusal', 'observer_incarnation'))
            reason = response['refusal']
            wire.require(isinstance(reason, str) and len(reason) <= 128,
                         'invalid_refusal')
            raise wire.Refused(reason)
        return response
    except OSError as exc:
        raise wire.Refused('observer_transport_unavailable') from exc


def serve_one(stream, observer):
    pid, uid, gid = wire.peer(stream)
    profile = observer.runtime.profile
    wire.require(pid > 0 and uid == profile['client_uid'] and
                 gid == profile['client_gid'], 'untrusted_compute_peer')
    request = wire.request(wire.receive(stream))
    try:
        evidence = observer.observe(request)
    except wire.Refused as exc:
        evidence = dict(refusal=str(exc))
    wire.send(stream, dict(version=1, nonce=request['nonce'],
        observer_pid=os.getpid(),
        observer_incarnation=observer.runtime.incarnation, evidence=evidence))
