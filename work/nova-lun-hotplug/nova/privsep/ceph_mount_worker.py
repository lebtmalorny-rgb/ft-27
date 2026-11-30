# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Internal one-mount transport in a fresh native thread with a private keyring.

Not a privsep entrypoint or authority producer. The fixed Ceph caller must bind
and validate the complete public native profile/request before entering this
transport. Retirement here never settles a durable receipt or removes a mount.
"""
import base64
import copy
import ctypes
import os
import platform
import re
import struct
import sys
import time
import uuid

from eventlet import patcher

from nova import exception

threading = patcher.original('threading')
CAPACITY = 8
_PENDING = {}
_LOCK = threading.Lock()
_INCARNATION = (os.getpid(), uuid.uuid4().hex)


def _fail():
    raise exception.DeviceMutationConflict()


def _wipe(value):
    for index in range(len(value)):
        value[index] = 0
    try:
        value.clear()
    except BufferError:
        # A ctypes view can survive a failed call/traceback. The existing
        # storage is already zero; resizing is unnecessary for confidentiality.
        pass


def _after_fork():
    global _LOCK, _INCARNATION
    # The parent's threads do not survive fork. Never join them, use their
    # thread/key identifiers or adopt an in-flight mount as child authority.
    for entry in _PENDING.values():
        _wipe(entry['key'])
        _close_target(entry)
    _PENDING.clear()
    _LOCK = threading.Lock()
    _INCARNATION = (os.getpid(), uuid.uuid4().hex)


os.register_at_fork(after_in_child=_after_fork)


def _key(armored):
    value = bytearray()
    try:
        if not isinstance(armored, str) or not 1 <= len(armored) <= 64:
            _fail()
        value.extend(base64.b64decode(armored.encode('ascii'), validate=True))
        if len(value) < 12:
            _fail()
        kind, seconds, nanos, length = struct.unpack_from('<HIIH', value)
        if (kind != 1 or length not in (16, 24, 32) or
                len(value) != 12 + length or nanos >= 1000000000):
            _fail()
        return value
    except Exception:
        _wipe(value)
        raise exception.DeviceMutationConflict() from None


def _libc():
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        _fail()
    return ctypes.CDLL(None, use_errno=True)


def _add_key(description, key):
    libc = _libc()
    libc.syscall.restype = ctypes.c_long
    payload = (ctypes.c_ubyte * len(key)).from_buffer(key)
    return libc.syscall(ctypes.c_long(248), ctypes.c_char_p(b'ceph'),
        ctypes.c_char_p(description.encode('ascii')), ctypes.cast(payload, ctypes.c_void_p),
        ctypes.c_size_t(len(key)), ctypes.c_int32(-1))


def _mount(request, description, target_fd):
    libc = _libc()
    libc.mount.restype = ctypes.c_int
    libc.mount.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                           ctypes.c_ulong, ctypes.c_void_p]
    options = ','.join(request['options'] + ['name=nova', 'key=' + description])
    return libc.mount(request['source'].encode('utf-8'),
        ('/proc/self/fd/%d' % target_fd).encode('ascii'), b'ceph', request['flags'],
        ctypes.cast(ctypes.c_char_p(options.encode('utf-8')), ctypes.c_void_p))


def _current(entry):
    return entry['incarnation'] == _INCARNATION and os.getpid() == _INCARNATION[0]


def _live(entry):
    return _current(entry) and not entry['expired'] and time.monotonic() < entry['deadline']


def _close_target(entry):
    fd = entry.get('target_fd')
    entry['target_fd'] = None
    if fd is not None:
        # This is only the private local descriptor, never an unmount or an
        # ownership transfer. A failed close is not retried against reused FDs.
        try:
            os.close(fd)
        except BaseException:
            pass


def _worker(token, entry):
    if not _current(entry):
        return
    try:
        with _LOCK:
            if not _live(entry):
                return
            entry['state'] = 'KEY_ENTERED'
        serial = _add_key(entry['description'], entry['key'])
        if type(serial) is not int or serial <= 0:
            return
        # This transition linearizes owner expiry versus the only mount send.
        # The potentially blocking syscall never holds the protocol lock.
        with _LOCK:
            if not _live(entry):
                return
            entry['state'] = 'MOUNT_ENTERED'
        result = _mount(entry['request'], entry['description'], entry['target_fd'])
        with _LOCK:
            entry['success'] = type(result) is int and result == 0 and _live(entry)
    except BaseException:
        # No native error/payload leaves the private worker or thread logger.
        pass
    finally:
        _wipe(entry['key'])
        _close_target(entry)
        with _LOCK:
            entry['done'] = True
        entry['event'].set()
        # Thread exit discards its private thread keyring. No revoke/unmount,
        # callback, replay, receipt or publication is permitted here.


def _retire_finished():
    # Only an observer after actual native-thread exit can release capacity:
    # its private kernel keyring may still exist while finally/event.set runs.
    with _LOCK:
        for token, entry in list(_PENDING.items()):
            thread = entry.get('thread')
            if (_current(entry) and entry['done'] and thread is not None and
                    not thread.is_alive()):
                del _PENDING[token]


def run(request, description, armored, *, target_fd, timeout=10):
    """Consume a locally pinned target FD; timeout retains it in the worker.

    This internal argument is never an IPC argument or a durable field. The
    fixed entrypoint must open and validate it before this ownership transfer.
    """
    key = None
    entry = None
    try:
        if type(target_fd) is not int or target_fd < 0:
            target_fd = None
            _fail()
        key = _key(armored)
        if (not isinstance(request, dict) or set(request) != {
                'source', 'mountpoint', 'flags', 'options'} or
                type(timeout) not in (int, float) or not 0 < timeout <= 30 or
                not isinstance(description, str) or not re.fullmatch(
                    r'nova-ceph-[0-9a-f-]{36}-[0-9a-f-]{36}', description)):
            _fail()
        if (type(request['flags']) is not int or not 0 <= request['flags'] < 2 ** 32 or
                request['flags'] & ~(1 | 2 | 4 | 8 | 16 | 64 | 1024 | 2048 | 2097152 | 16777216) or
                not isinstance(request['options'], list) or len(request['options']) > 128 or
                any(not isinstance(value, str) or not value or '\0' in value
                    for value in [request['source'], request['mountpoint'], *request['options']]) or
                not request['mountpoint'].startswith('/')):
            _fail()
        if (str(uuid.UUID(description[10:46])) != description[10:46] or
                str(uuid.UUID(description[47:])) != description[47:]):
            _fail()
        if any(part.partition('=')[0] in ('name', 'key', 'secret', 'secretfile', 'source')
               for item in request['options'] for part in item.split(',')):
            _fail()
        options = ','.join(request['options'] + ['name=nova', 'key=' + description])
        if any(len(value.encode('utf-8')) + 1 > 4096 for value in (
                options, request['source'], request['mountpoint'])):
            _fail()
        _retire_finished()
        entry = dict(incarnation=_INCARNATION, key=key, request=copy.deepcopy(request),
            description=description, deadline=time.monotonic() + timeout,
            expired=False, state='RESERVED', done=False, success=False,
            event=threading.Event(), target_fd=target_fd)
        token = uuid.uuid4().hex
        with _LOCK:
            if len(_PENDING) >= CAPACITY:
                _fail()
            _PENDING[token] = entry
        target_fd = None  # Private worker retains it through late completion.
        key = None  # Only the worker now owns this buffer, including uncertainty.
        try:
            thread = threading.Thread(target=_worker, args=(token, entry), daemon=True)
        except BaseException:
            # No start() call occurred, so no worker can own these private
            # resources. Do not apply this proof to an ambiguous start reply.
            with _LOCK:
                if _PENDING.get(token) is entry:
                    del _PENDING[token]
            _wipe(entry['key'])
            _close_target(entry)
            raise exception.DeviceMutationConflict() from None
        entry['thread'] = thread
        thread.start()
        entry['event'].wait(max(0, entry['deadline'] - time.monotonic()))
        thread.join(max(0, entry['deadline'] - time.monotonic()))
        _retire_finished()
        with _LOCK:
            if thread.is_alive() or not entry['done'] or not entry['success'] or not _live(entry):
                entry['expired'] = True
                _fail()
    except BaseException:
        if entry is not None:
            with _LOCK:
                entry['expired'] = True
        if key is not None:
            _wipe(key)
        raise exception.DeviceMutationConflict() from None
    finally:
        if target_fd is not None:
            _close_target(dict(target_fd=target_fd))
