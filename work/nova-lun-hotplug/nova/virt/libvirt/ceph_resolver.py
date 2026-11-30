# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Bounded readonly pre-HARD DNS realization; no mount or journal authority."""
import os
import time
import uuid

from eventlet import patcher

from nova.compute import ceph_mount_source as source
from nova import exception

socket = patcher.original('socket')
threading = patcher.original('threading')
CAPACITY = 8
_LOCK = threading.Lock()
_PENDING = {}
_INCARNATION = (os.getpid(), uuid.uuid4().hex)


def _fail():
    raise exception.DeviceMutationConflict()


def _after_fork():
    global _LOCK, _INCARNATION
    _PENDING.clear()
    _LOCK = threading.Lock()
    _INCARNATION = (os.getpid(), uuid.uuid4().hex)


os.register_at_fork(after_in_child=_after_fork)


def _current(entry):
    return entry['incarnation'] == _INCARNATION and os.getpid() == _INCARNATION[0]


def _live(entry):
    return _current(entry) and not entry['expired'] and time.monotonic() < entry['deadline']


def _retire_finished():
    with _LOCK:
        for token, entry in list(_PENDING.items()):
            thread = entry.get('thread')
            if (_current(entry) and entry['done'] and thread is not None and
                    not thread.is_alive()):
                del _PENDING[token]


def _worker(entry):
    if not _current(entry):
        return
    try:
        answers = []
        tokens, unused = source.parse(entry['export'])
        for token in tokens:
            with _LOCK:
                if not _live(entry):
                    return
            rows = socket.getaddrinfo(token['host'], token['service'],
                socket.AF_UNSPEC, socket.SOCK_STREAM, socket.IPPROTO_TCP)
            with _LOCK:
                if not _live(entry):
                    return
            if not isinstance(rows, list) or not 1 <= len(rows) <= 31:
                _fail()
            addresses = []
            for family, kind, protocol, name, value in rows:
                if (kind != socket.SOCK_STREAM or protocol != socket.IPPROTO_TCP or
                        family not in (socket.AF_INET, socket.AF_INET6) or
                        (family == socket.AF_INET6 and value[2:] != (0, 0))):
                    _fail()
                addresses.append(dict(family='ipv4' if family == socket.AF_INET else 'ipv6',
                    address=value[0], port=value[1]))
            answers.append(addresses)
        result = source.realization(entry['export'], answers)
        with _LOCK:
            if _live(entry):
                entry['result'] = result
    except BaseException:
        pass
    finally:
        with _LOCK:
            entry['done'] = True
        entry['event'].set()


def resolve(export, timeout=10):
    """Call outside SQL/native closures, then seal the complete public result."""
    entry = None
    try:
        source.parse(export)
        if type(timeout) not in (int, float) or not 0 < timeout <= 30:
            _fail()
        _retire_finished()
        entry = dict(incarnation=_INCARNATION, export=export,
            deadline=time.monotonic() + timeout, expired=False,
            done=False, result=None, event=threading.Event())
        with _LOCK:
            if len(_PENDING) >= CAPACITY:
                _fail()
            _PENDING[uuid.uuid4().hex] = entry
        thread = threading.Thread(target=_worker, args=(entry,), daemon=True)
        entry['thread'] = thread
        thread.start()
        entry['event'].wait(max(0, entry['deadline'] - time.monotonic()))
        thread.join(max(0, entry['deadline'] - time.monotonic()))
        _retire_finished()
        with _LOCK:
            if thread.is_alive() or not _live(entry) or entry['result'] is None:
                _fail()
            return entry['result']
    except BaseException:
        if entry is not None:
            with _LOCK:
                entry['expired'] = True
                entry['result'] = None
        raise exception.DeviceMutationConflict() from None
