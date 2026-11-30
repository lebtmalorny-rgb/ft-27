# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite firmware wire protocol; requests never grant path capabilities."""
import json
import re
import socket
import struct
import time

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code

MAX_BYTES = 65536
TIMEOUT = 5.0
SOCKET = '/run/nova-lun-firmware/observer.sock'
_HEX = re.compile(r'[0-9a-f]{64}\Z')
_UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z')


class Refused(Exception):
    """A concrete profile/protocol refusal, never permission to repair."""


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def digest(value):
    return isinstance(value, str) and _HEX.fullmatch(value) is not None


def exact(value, fields):
    require(type(value) is dict and set(value) == set(fields), 'wire_schema')


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate_key')
        result[key] = value
    return result


def _read(stream, length, deadline):
    result = bytearray()
    while len(result) < length:
        remaining = deadline - time.monotonic()
        require(remaining > 0, 'protocol_timeout')
        stream.settimeout(remaining)
        part = stream.recv(length - len(result))
        require(bool(part), 'truncated_message')
        result.extend(part)
    return bytes(result)


def receive(stream):
    deadline = time.monotonic() + TIMEOUT
    try:
        length = struct.unpack('!I', _read(stream, 4, deadline))[0]
        require(0 < length <= MAX_BYTES, 'message_size')
        value = json.loads(_read(stream, length, deadline),
                           object_pairs_hook=_pairs)
        require(type(value) is dict, 'wire_schema')
        return value
    except (OSError, ValueError, RecursionError) as exc:
        raise Refused('invalid_message') from exc


def send(stream, value):
    data = json.dumps(value, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')
    require(len(data) <= MAX_BYTES, 'message_size')
    stream.settimeout(TIMEOUT)
    stream.sendall(struct.pack('!I', len(data)) + data)


def request(value):
    exact(value, ('version', 'purpose', 'nonce', 'token_id', 'instance_uuid',
                  'owner', 'topology_revision', 'topology_sha256',
                  'boot_sha256'))
    require(type(value['version']) is int and value['version'] == 1 and
            value['purpose'] in ('same_host_reuse', 'initial_lun_attach',
                                 'lun_adoption', 'local_power'),
            'protocol_version')
    for name in ('nonce', 'topology_sha256', 'boot_sha256'):
        require(digest(value[name]), 'invalid_' + name)
    for name in ('token_id', 'instance_uuid'):
        require(isinstance(value[name], str) and
                _UUID.fullmatch(value[name]), 'invalid_' + name)
    exact(value['owner'], ('role', 'id', 'host', 'generation'))
    owner = value['owner']
    require(owner['role'] == 'compute' and
            all(isinstance(owner[k], str) and 0 < len(owner[k]) <= 255
                for k in ('id', 'host')) and
            type(owner['generation']) is int and owner['generation'] >= 1,
            'invalid_owner')
    require(type(value['topology_revision']) is int and
            value['topology_revision'] >= 0, 'invalid_topology_revision')
    return value


def reply(value, sent, peer_pid):
    exact(value, ('version', 'nonce', 'observer_pid', 'observer_incarnation',
                  'evidence'))
    require(type(value['version']) is int and value['version'] == 1 and
            value['nonce'] == sent['nonce'], 'stale_nonce')
    require(type(value['observer_pid']) is int and
            value['observer_pid'] == peer_pid and peer_pid > 0 and
            digest(value['observer_incarnation']), 'observer_incarnation')
    require(type(value['evidence']) is dict, 'wire_schema')
    return dict(value['evidence'],
                observer_incarnation=value['observer_incarnation'])


def peer(stream):
    require(hasattr(socket, 'SO_PEERCRED'), 'unsupported_peer_credentials')
    try:
        return struct.unpack('3i', stream.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
    except (OSError, struct.error) as exc:
        raise Refused('peer_credentials') from exc
