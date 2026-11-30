# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""One retained compute-origin localhost resolution, without HEAD authority.

NSS can block or have intrinsic library/network effects. A timeout discards its
late result, never cancels/adopts the worker or releases the parent's reservation.
Actual NSS/configuration/plugin qualification remains a native profile obligation.
"""
import copy
import os
import time
import uuid

from eventlet import patcher
from os_brick.privileged import ordinary_connector as origin

from nova import exception
from nova.privsep import ordinary_connector_network as network

socket = patcher.original('socket')
threading = patcher.original('threading')
CAPACITY = 8
_PENDING = {}
_INHERITED = []
_LOCK = threading.Lock()
_INCARNATION = (os.getpid(), uuid.uuid4().hex)


def _fail():
    raise exception.DeviceMutationConflict() from None


def _after_fork():
    global _LOCK, _INCARNATION
    # These belong to the parent process; never join or adopt their results.
    _INHERITED.extend(_PENDING.values())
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
            if _current(entry) and entry['done'] and thread is not None and not thread.is_alive():
                # Local capacity only; no callback/DB/parent settlement follows.
                del _PENDING[token]


def _rows(rows):
    if type(rows) is not list or not 1 <= len(rows) <= 16:
        _fail()
    result = []
    for row in rows:
        if type(row) is not tuple or len(row) != 5:
            _fail()
        family, kind, protocol, canonical, address = row
        if (any(isinstance(v, bool) or not isinstance(v, int) for v in (family, kind, protocol)) or
                family not in (socket.AF_INET, socket.AF_INET6) or kind != socket.SOCK_STREAM or
                protocol != socket.IPPROTO_TCP or canonical != '' or type(address) is not tuple):
            _fail()
        result.append(dict(family=int(family), address=list(address)))
    network._candidates(result)  # Validate EVERY result, not only the first.
    return result  # Original order and duplicates are preserved.


def _check(expected):
    origin.require_origin(expected, origin.observe_compute_origin())


def _worker(entry):
    if not _current(entry):
        return
    try:
        with _LOCK:
            if not _live(entry):
                return
        _check(entry['origin'])
        with _LOCK:
            if not _live(entry):
                return
        # Match socket.create_connection's original defaults, not a new DNS
        # protocol/hints profile. No hostname or resolver callback is accepted.
        rows = socket.getaddrinfo('localhost', 6060, socket.AF_UNSPEC,
                                  socket.SOCK_STREAM, 0, 0)
        with _LOCK:
            if not _live(entry):
                return
        _check(entry['origin'])
        result = _rows(rows)
        with _LOCK:
            if _live(entry):
                entry['result'] = result
    except BaseException:
        pass  # Fixed unavailable result; no private NSS exception is propagated.
    finally:
        with _LOCK:
            if _current(entry):
                entry['done'] = True
        if _current(entry):
            entry['event'].set()


def resolve(expected):
    entry = None
    try:
        expected = copy.deepcopy(expected)
        origin.validate_origin(expected)
        if expected['origin'] != 'compute' or expected['pid'] != os.getpid() or os.getpid() != _INCARNATION[0]:
            _fail()
        _retire_finished()
        entry = dict(origin=expected, incarnation=_INCARNATION,
            deadline=time.monotonic() + 5, expired=False, done=False,
            result=None, event=threading.Event())
        with _LOCK:
            if len(_PENDING) + len(_INHERITED) >= CAPACITY:
                _fail()
            _PENDING[uuid.uuid4().hex] = entry
        thread = threading.Thread(target=_worker, args=(entry,), daemon=True)
        entry['thread'] = thread
        thread.start()
        entry['event'].wait(max(0, entry['deadline'] - time.monotonic()))
        thread.join(max(0, entry['deadline'] - time.monotonic()))
        _retire_finished()
        with _LOCK:
            if thread.is_alive() or not entry['done'] or not _live(entry) or entry['result'] is None:
                _fail()
        _check(entry['origin'])  # Same private origin used by the worker, never caller-mutable data.
        with _LOCK:
            if not _live(entry):
                _fail()
            return copy.deepcopy(entry['result'])
    except BaseException:
        if entry is not None:
            with _LOCK:
                entry['expired'] = True
                entry['result'] = None
        raise exception.DeviceMutationConflict() from None
