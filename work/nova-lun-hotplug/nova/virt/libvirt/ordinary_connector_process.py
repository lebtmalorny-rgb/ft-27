# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Closed NVMe version child mechanics; not an argv/FD execution endpoint.

The retained worker and actual Owned entry gate compose these private leaves.
No target binary is qualified by stdout. Stable native environment, exact
reference loader and supported child LSM/namespace/seccomp/Python behavior are
runtime conditions, not proved by parent AT_SECURE or unit tests. Code updates
require normal compute maintenance. Unknown children must retain their graphs. The installed original Popen class
still references Eventlet-patched os.read/waitpid/threading.Lock (diagnostic1720).
Its constructor is a retained potentially blocking boundary, not a fully
unpatched primitive. Only our original-os genuine status and full drain/closure
can authorize a result. Native-thread/Eventlet acceptance remains task7.
"""
import contextlib
import copy
import uuid
from types import SimpleNamespace

from eventlet import patcher
from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_environment as environment
from os_brick.privileged import ordinary_connector_loader as loader
from os_brick.privileged import ordinary_connector_security as security
from os_brick.privileged import ordinary_connector_search as paths

from nova.compute import device_mutation_contract as common
from nova.privsep import ordinary_connector as values

time = patcher.original('time')
os = patcher.original('os')
select = patcher.original('select')
subprocess = patcher.original('subprocess')
threading = patcher.original('threading')
_PENDING = {}
_INHERITED = []
_LOCK = threading.Lock()
_INCARNATION = (os.getpid(), uuid.uuid4().hex)
CAPACITY = 8


class _Selector:
    """Fixed original Linux epoll, never selectors importing patched select."""
    def __init__(self):
        self.items = {}
        self.poller = select.epoll(-1, select.EPOLL_CLOEXEC)

    def fileno(self):
        return self.poller.fileno()

    def register(self, pipe):
        fd = pipe.fileno()
        if type(fd) is not int or fd in self.items or len(self.items) >= 2:
            common.conflict()
        self.poller.register(fd, select.EPOLLIN | select.EPOLLHUP | select.EPOLLERR)
        self.items[fd] = SimpleNamespace(fd=fd, fileobj=pipe)

    def unregister(self, pipe):
        fd = pipe.fileno()
        self.poller.unregister(fd)
        del self.items[fd]

    def get_map(self):
        return self.items

    def select(self, delay):
        rows = self.poller.poll(delay, 2)
        if type(rows) is not list or len(rows) > 2:
            common.conflict()
        result, seen = [], set()
        mask = select.EPOLLIN | select.EPOLLHUP | select.EPOLLERR
        for row in rows:
            if type(row) is not tuple or len(row) != 2:
                common.conflict()
            fd, flags = row
            if (type(fd) is not int or type(flags) is not int or
                    fd not in self.items or fd in seen or flags <= 0 or flags & ~mask):
                common.conflict()
            seen.add(fd)
            result.append((self.items[fd], flags))
        return result

    def close(self):
        self.poller.close()


class _Entry:
    def __init__(self, scope, expected):
        self.scope, self.origin = scope, copy.deepcopy(expected)
        self.token, self.incarnation = uuid.uuid4().hex, _INCARNATION
        self.deadline = time.monotonic() + 30
        self.unknown = self.attempted = False
        self.process = self.pid = self.status = None
        self.selected = self.context = self.security = None
        self.stack = self.registration = self.thread = None
        self.ready = self.permitted = self.done = self.closed = False
        self.start_returned = self.start_failed = False
        self.wait_failed = False
        self.result = None
        self.signal = threading.Event()
        self.records, self.pipes = {}, {}
        self.selector = None
        self.output, self.error_size = bytearray(), 0


def _current_locked(entry):
    return (type(entry) is _Entry and _PENDING.get(entry.token) is entry and
            entry.incarnation == _INCARNATION and os.getpid() == _INCARNATION[0])


def _current(entry):
    with _LOCK:
        return _current_locked(entry)


def _unknown(entry):
    # Never acquire inherited NativeControl locks after a foreign incarnation.
    if not _current(entry):
        return
    with _LOCK:
        entry.unknown = True
        entry.result = None
        entry.output.clear()
    entry.scope.mark_incomplete()


def _check(entry):
    if not _current(entry) or entry.unknown or time.monotonic() >= entry.deadline:
        common.conflict()
    entry.scope.check_native()


def _record(entry, name, value):
    fd = value.fileno()
    if type(fd) is not int or not 2 < fd < 2**31:
        common.conflict()
    with _LOCK:
        if name in entry.records or any(item['fd'] == fd for item in entry.records.values()):
            common.conflict()
        entry.records[name] = dict(fd=fd, state='open', value=value)
    return fd


def _close(entry, name):
    if not _current(entry):
        common.conflict()
    with _LOCK:
        item = entry.records[name]
        if item['state'] != 'open':
            common.conflict()
        item['state'] = 'close-started'
    # No registry lock around buffered close. A failed close is never retried.
    item['value'].close()
    with _LOCK:
        item['state'] = 'closed'


def _wait_once(entry):
    if not _current(entry):
        common.conflict()
    if entry.status is not None:
        return
    # Popen.poll/wait may synthesize exit0 on ECHILD. Sole worker observes its
    # own actual child status directly; no caller PID or PID adoption.
    reply = os.waitpid(entry.pid, os.WNOHANG)
    if type(reply) is not tuple or len(reply) != 2 or any(type(value) is not int for value in reply):
        common.conflict()
    pid, status = reply
    if pid == 0:
        if status != 0:
            common.conflict()
        return
    if pid != entry.pid or not 0 <= status <= 0xffff:
        common.conflict()
    if os.WIFEXITED(status):
        value = os.WEXITSTATUS(status)
        if type(value) is not int or not 0 <= value <= 255:
            common.conflict()
    elif os.WIFSIGNALED(status):
        value = -os.WTERMSIG(status)
    else:
        common.conflict()
    entry.status = value
    entry.process.returncode = value  # Only own genuine wait status, never ECHILD.
    if value < 0:
        _unknown(entry)


def _wait(entry):
    if entry.wait_failed:
        common.conflict()
    try:
        _wait_once(entry)
    except BaseException:
        # No retry of an uncertain reap, especially ECHILD. Keep the known
        # process graph quarantined without allowing destructor polling.
        entry.wait_failed = True
        raise


def _retain_known_child(entry):
    # A failed stream/setup/close cannot release a known live child. The same
    # worker only continues its own nonblocking reap; failed IO is not retried.
    # If reaping itself becomes uncertain, retain the graph permanently.
    while (_current(entry) and entry.pid is not None and
           entry.status is None and not entry.wait_failed):
        try:
            _wait(entry)
        except BaseException:
            return
        if entry.status is None:
            time.sleep(0.05)


def _drain(entry):
    while True:
        if not _current(entry):
            common.conflict()
        if time.monotonic() >= entry.deadline or entry.scope.uncertain:
            _unknown(entry)
        _wait(entry)
        if entry.status is not None and not entry.selector.get_map():
            break
        for key, unused in entry.selector.select(0.05):
            if not _current(entry):
                common.conflict()
            try:
                data = os.read(key.fd, 4096)
            except BlockingIOError:
                continue
            if type(data) is not bytes or len(data) > 4096:
                common.conflict()
            name = entry.pipes[key.fd]
            if not data:
                entry.selector.unregister(key.fileobj)
                _close(entry, name)
            elif not entry.unknown:
                if name == 'stdout':
                    if len(entry.output) + len(data) > 4096:
                        _unknown(entry)
                    else:
                        entry.output.extend(data)
                else:
                    entry.error_size += len(data)
                    if entry.error_size > 4096:
                        _unknown(entry)
        if time.monotonic() >= entry.deadline:
            _unknown(entry)
    _close(entry, 'selector')


def _child(entry):
    """One fixed child from the already-held private entry, never a public API."""
    try:
        _check(entry)
        if entry.attempted:
            common.conflict()
        context = environment._CONTEXTS.get(entry.context)
        if context is None or context.selected is not entry.selected:
            common.conflict()
        guarded = security._CONTEXTS.get(entry.security)
        if guarded is None or guarded.selected is not entry.selected or guarded.context is not entry.context:
            common.conflict()
        entry.security.check()
        main = entry.selected.take(entry.origin)
        cwd = context.cwd
        if any(type(fd) is not int or not 2 < fd < 2**31 for fd in (main, cwd)) or main == cwd:
            common.conflict()
        _check(entry)
        entry.attempted = True
        entry.process = subprocess.Popen(['nvme', 'version'],
            executable='/proc/self/fd/' + str(main),
            cwd='/proc/self/fd/' + str(cwd), pass_fds=(main,), env=None,
            shell=False, close_fds=True, restore_signals=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        pid = entry.process.pid
        if type(pid) is not int or not 0 < pid < 2**31:
            common.conflict()
        entry.pid = pid
        for name in ('stdin', 'stdout', 'stderr'):
            fd = _record(entry, name, getattr(entry.process, name))
            if name != 'stdin':
                entry.pipes[fd] = name
        _close(entry, 'stdin')
        entry.selector = _Selector()
        _record(entry, 'selector', entry.selector)
        for name in ('stdout', 'stderr'):
            pipe = entry.records[name]
            os.set_blocking(pipe['fd'], False)
            entry.selector.register(pipe['value'])
        _drain(entry)
        _check(entry)
        return dict(version=1, exit_code=entry.status, stdout=bytes(entry.output))
    except BaseException:
        _unknown(entry)
        _retain_known_child(entry)
        common.conflict()


def _register(scope, expected):
    # Private mechanics constructor. The public version path validates actual
    # Owned before reaching this point; this is not a serialized owner grant.
    entry = _Entry(scope, expected)
    with _LOCK:
        if len(_PENDING) + len(_INHERITED) >= CAPACITY:
            common.conflict()
        _PENDING[entry.token] = entry
    try:
        entry.registration = scope.worker()
        entry.registration.__enter__()
    except BaseException:
        _unknown(entry)
        raise
    return entry


def _await_permission(entry):
    with _LOCK:
        entry.ready = True
    entry.signal.set()
    while True:
        _check(entry)
        with _LOCK:
            if entry.permitted:
                return
        # Native worker only; owner wait will use eventlet yielding separately.
        time.sleep(0.01)


def _safe_to_close(entry):
    if not entry.start_returned or entry.start_failed:
        return False
    if not entry.attempted:
        return True
    return (entry.status is not None and entry.selector is not None and
            set(entry.records) == {'stdin', 'stdout', 'stderr', 'selector'} and
            all(record['state'] == 'closed' for record in entry.records.values()))


def _worker(entry):
    if not _current(entry):
        return
    result = None
    try:
        while not entry.start_returned:
            _check(entry)
            if entry.start_failed:
                common.conflict()
            time.sleep(0.01)
        _check(entry)
        origin.require_origin(entry.origin, origin.observe_compute_origin())
        _check(entry)
        entry.stack = contextlib.ExitStack()
        selected = entry.stack.enter_context(paths.selected_nvme(entry.origin))
        entry.selected = selected
        _check(entry)
        found = selected.info()
        if found['kind'] == 'absent':
            present = False
        elif found['kind'] == 'present':
            files = entry.stack.enter_context(loader.observe(selected))
            _check(entry)
            entry.context = entry.stack.enter_context(environment.observe(selected, files))
            _check(entry)
            entry.security = entry.stack.enter_context(security.observe(selected, files, entry.context))
            _check(entry)
            _await_permission(entry)
            entry.security.check()
            _check(entry)
            present = values.query_value('nvme', _child(entry))
        else:
            common.conflict()
        _check(entry)
        origin.require_origin(entry.origin, origin.observe_compute_origin())
        _check(entry)
        result = dict(version=1, origin=copy.deepcopy(entry.origin), present=present)
    except BaseException:
        _unknown(entry)
    finally:
        if _current(entry):
            if _safe_to_close(entry):
                try:
                    if entry.stack is not None:
                        entry.stack.close()
                    entry.closed = True
                    entry.registration.__exit__(None, None, None)
                    if result is not None:
                        _check(entry)
                        with _LOCK:
                            if (_current_locked(entry) and not entry.unknown and
                                    time.monotonic() < entry.deadline):
                                entry.result = result
                except BaseException:
                    _unknown(entry)
            # Unknown constructor/child/close retains stack, registration and
            # complete known graph. No thread-affine context unwind or retry.
            with _LOCK:
                entry.done = True
            entry.signal.set()


_FORK_STATE = None


def _before_fork():
    global _FORK_STATE
    lock = _LOCK
    lock.acquire()
    try:
        entries = tuple(_PENDING.values())
        raw = tuple(sorted({item['fd'] for entry in entries
                            for item in entry.records.values()
                            if item['state'] == 'open'}))
        _FORK_STATE = dict(lock=lock, entries=entries, raw=raw, failed=[])
    except BaseException:
        lock.release()
        raise


def _after_fork_parent():
    global _FORK_STATE
    snapshot, _FORK_STATE = _FORK_STATE, None
    if snapshot is not None:
        snapshot['lock'].release()


def _after_fork_child():
    global _FORK_STATE, _PENDING, _LOCK, _INCARNATION
    snapshot, _FORK_STATE = _FORK_STATE, None
    # Keep every KNOWN context/Popen graph strongly reachable. No buffered
    # close, destructor, context unwind/check, wait or inherited scope lock.
    if snapshot is not None:
        for entry in snapshot['entries']:
            entry.fork_snapshot = snapshot
        _INHERITED.extend(snapshot['entries'])
    _PENDING = {}
    _LOCK = threading.Lock()
    _INCARNATION = (os.getpid(), uuid.uuid4().hex)
    if snapshot is not None:
        for fd in snapshot['raw']:
            try:
                os.close(fd)
            except BaseException:
                snapshot['failed'].append(fd)
    # Partial Popen/context-constructor FD gaps are NOT claimed fully known or
    # closed. Ordinary fork overlap remains an explicit target qualification
    # limit. The approved preexec=None internal spawn skips these Python hooks.


os.register_at_fork(before=_before_fork, after_in_parent=_after_fork_parent,
                    after_in_child=_after_fork_child)


def _owner(owned, entry=None):
    from nova.virt.libvirt import ordinary_connector_identity, ordinary_nvme_attach, ordinary_scoped_attach, ordinary_detach_connector
    if (type(owned) is not ordinary_connector_identity.Owned or
            type(getattr(owned, "call", None)) not in (ordinary_nvme_attach.AttachCall, ordinary_scoped_attach.ScopedCall, ordinary_detach_connector.DetachCall)):
        common.conflict()
    # PID/thread check precedes any possible inherited scope lock.
    owned.call._owner()
    owned._check()
    if (owned._system is None or 'version' not in owned.used or
            owned._version is not None or owned._consumed):
        common.conflict()
    if entry is not None and (
            getattr(owned, '_version_query', None) is not entry or
            entry.owner is not owned or entry.scope is not owned.scope or
            entry.grant != owned.grant or entry.intent != owned.intent or
            entry.origin != owned.compute):
        common.conflict()


def execute(owned):
    """Closed actual Owned version step, before final collector consumption."""
    import eventlet
    entry = None
    try:
        _owner(owned)
        if getattr(owned, '_version_query_started', False):
            common.conflict()
        owned._version_query_started = True
        owned.call._current()
        _owner(owned)
        origin.validate_origin(owned.compute)
        if owned.compute['origin'] != 'compute' or owned.compute['pid'] != os.getpid():
            common.conflict()
        entry = _register(owned.scope, owned.compute)
        entry.owner = owned
        entry.grant, entry.intent = copy.deepcopy(owned.grant), copy.deepcopy(owned.intent)
        owned._version_query = entry
        entry.thread = threading.Thread(target=_worker, args=(entry,), daemon=True,
                                        name='nova-nvme-version')
        try:
            entry.thread.start()
        except BaseException:
            with _LOCK:
                entry.start_failed = True
            _unknown(entry)
            entry.signal.set()
            raise
        with _LOCK:
            entry.start_returned = True
        entry.signal.set()
        while True:
            _check(entry)
            with _LOCK:
                ready = entry.ready and not entry.permitted
                done = entry.done
            if ready:
                _owner(owned, entry)
                owned.call._current()  # Original owner, never native worker.
                _owner(owned, entry)
                _check(entry)
                with _LOCK:
                    if (not _current_locked(entry) or entry.unknown or
                            time.monotonic() >= entry.deadline):
                        common.conflict()
                    entry.permitted = True
                entry.signal.set()
            if done and not entry.thread.is_alive():
                break
            # Do not block Nova's eventlet hub on native Event.wait/join.
            eventlet.sleep(min(0.01, max(0, entry.deadline - time.monotonic())))
        _owner(owned, entry)
        owned.call._current()
        _owner(owned, entry)
        _check(entry)
        with _LOCK:
            if (not _current_locked(entry) or entry.unknown or not entry.closed or
                    entry.result is None or time.monotonic() >= entry.deadline):
                common.conflict()
            result = copy.deepcopy(entry.result)
            entry.result = None
            del _PENDING[entry.token]
        common.exact(result, ('version', 'origin', 'present'))
        if type(result['version']) is not int or result['version'] != 1 or type(result['present']) is not bool:
            common.conflict()
        origin.require_origin(entry.origin, result['origin'])
        return result
    except BaseException:
        if entry is not None:
            _unknown(entry)
        common.conflict()
