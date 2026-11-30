# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite private localhost HEAD framing; no resolver or network authority.

Strict CRLF/ASCII fields and bounded interim responses are supported-format
constraints, not a general HTTP parser or full legacy HTTP compatibility claim.
"""
import re

from nova.compute import device_mutation_contract as common

LIMIT = 65536
REQUEST = b'HEAD /metrics HTTP/1.1\r\nHost: localhost:6060\r\nAccept-Encoding: identity\r\n\r\n'


def response(raw, *, final=False):
    if type(raw) is not bytes or len(raw) > LIMIT or type(final) is not bool:
        common.conflict()
    start, interim = 0, 0
    while True:
        end = raw.find(b'\r\n\r\n', start)
        if end < 0:
            if final:
                common.conflict()
            return None
        lines = raw[start:end].split(b'\r\n')
        status = re.fullmatch(rb'HTTP/1\.[01] ([1-5][0-9]{2})(?: [\x20-\x7e]*)?', lines[0])
        if status is None or len(lines) > 101:
            common.conflict()
        fields = {}
        for line in lines[1:]:
            field = re.fullmatch(rb"([!#$%&'*+.^_`|~0-9A-Za-z-]+):[ \t]*([\x20-\x7e\t]*)", line)
            if field is None:
                common.conflict()
            name, value = field[1].lower(), field[2].strip(b' \t')
            fields.setdefault(name, []).append(value)
        length, encoding = fields.get(b'content-length'), fields.get(b'transfer-encoding')
        if length is not None and (len(length) != 1 or not re.fullmatch(rb'[0-9]{1,20}', length[0])):
            common.conflict()
        if encoding is not None and (len(encoding) != 1 or encoding[0].lower() != b'chunked' or length is not None):
            common.conflict()
        code = int(status[1])
        start = end + 4
        if code == 100:
            interim += 1
            if interim > 8 or length is not None or encoding is not None:
                common.conflict()
            continue
        if start != len(raw):
            common.conflict()  # No body/redirect/second response is consumed.
        return 'found' if code == 200 else ''


import contextlib
import errno
import ipaddress
import os
import time
from eventlet import patcher
from nova import exception
from nova.privsep import ceph_mount_observation as observed

socket = patcher.original('socket')


@contextlib.contextmanager
def _network(expected):
    common.exact(expected, ('dev', 'ino'))
    if any(type(value) is not int or not 0 < value < 2**64 for value in expected.values()):
        common.conflict()
    fd = os.open('/proc/thread-self/ns/net', os.O_PATH | os.O_CLOEXEC)
    try:
        def check():
            current = os.open('/proc/thread-self/ns/net', os.O_PATH | os.O_CLOEXEC)
            try:
                if observed._namespace_identity(fd) != expected or observed._namespace_identity(current) != expected:
                    common.conflict()
            finally:
                os.close(current)
        check()
        yield check
        check()
    finally:
        os.close(fd)


def _candidates(values):
    if type(values) is not list or not 1 <= len(values) <= 16:
        common.conflict()
    result = []
    for value in values:
        common.exact(value, ('family', 'address'))
        family, address = value['family'], value['address']
        if (type(family) is not int or family not in (socket.AF_INET, socket.AF_INET6) or
                type(address) is not list or len(address) != (2 if family == socket.AF_INET else 4) or
                type(address[1]) is not int or address[1] != 6060 or not isinstance(address[0], str) or '%' in address[0]):
            common.conflict()
        try:
            ip = ipaddress.ip_address(address[0])
        except ValueError:
            common.conflict()
        if (not ip.is_loopback or ip.version != (4 if family == socket.AF_INET else 6) or
                family == socket.AF_INET6 and any(type(part) is not int or part != 0 for part in address[2:])):
            common.conflict()
        item = (family, tuple(address))
        result.append(item)  # Preserve original getaddrinfo order, including duplicates.
    return result


def transport(namespace, candidates):
    """One HEAD over already qualified ordered addresses, never DNS/reconnect.

    Resolution/NSS lifetime is a separate required producer. Native owner must
    retain its invocation for this entire worker; no local return settles it.
    """
    sock = None
    try:
        addresses = _candidates(candidates)  # Reject any foreign address first.
        deadline = time.monotonic() + 5
        with _network(namespace) as check:
            def remaining():
                check()
                left = deadline - time.monotonic()
                if left <= 0:
                    common.conflict()
                return left
            for family, address in addresses:
                remaining()
                sock = socket.socket(family, socket.SOCK_STREAM, socket.IPPROTO_TCP)
                try:
                    sock.settimeout(remaining())
                    try:
                        sock.connect(address)
                    except OSError as error:
                        remaining()
                        if error.errno not in (errno.ECONNREFUSED, errno.ENETUNREACH, errno.EHOSTUNREACH):
                            raise
                        closing, sock = sock, None
                        closing.close()
                        remaining()
                        continue
                    remaining()
                    sock.settimeout(remaining())
                    sock.sendall(REQUEST)
                    remaining()
                    raw = bytearray()
                    while True:
                        result = response(bytes(raw))
                        if result is not None:
                            closing, sock = sock, None
                            closing.close()
                            remaining()
                            return result
                        sock.settimeout(remaining())
                        chunk = sock.recv(min(4096, LIMIT + 1 - len(raw)))
                        remaining()
                        if not chunk:
                            response(bytes(raw), final=True)
                            common.conflict()
                        raw.extend(chunk)
                finally:
                    if sock is not None:
                        closing, sock = sock, None
                        closing.close()
            remaining()
            return ''  # All candidates failed before any request, settled only.
    except BaseException:
        raise exception.DeviceMutationConflict() from None
