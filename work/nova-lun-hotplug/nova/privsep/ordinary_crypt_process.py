# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Private bounded child transport. It has no receipt or publication authority.

Fixed local callers alone use this helper. A late process
is drained and reaped, never signalled or treated as a completed durable effect.
"""
import os
import fcntl
import selectors
import stat
import time
import uuid

from eventlet import patcher

from nova import exception

subprocess = patcher.original('subprocess')
threading = patcher.original('threading')
CAPACITY = 8
_PENDING = {}
_INHERITED = []
_LOCK = threading.Lock()
_INCARNATION = (os.getpid(), uuid.uuid4().hex)


def _wipe(value):
    for index in range(len(value)):
        value[index] = 0
    value.clear()


def _after_fork():
    global _LOCK, _INCARNATION
    # Close only this fork's local transport copies, otherwise an inherited
    # stdin writer can suppress EOF when the actual owner closes its writer.
    # Quarantine Popen objects to avoid destructor polling of parent-owned PIDs.
    for entry in _PENDING.values():
        _wipe(entry.get('input', bytearray()))
        _wipe(entry.get('output', bytearray()))
        process = entry.get('process')
        if process is not None:
            _INHERITED.append(process)
            for name in ('stdin', 'stdout', 'stderr'):
                try:
                    getattr(process, name).close()
                except Exception:
                    pass
        if entry.get('selector') is not None:
            try:
                entry['selector'].close()
            except Exception:
                pass
    _PENDING.clear()
    _LOCK = threading.Lock()
    _INCARNATION = (os.getpid(), uuid.uuid4().hex)


os.register_at_fork(after_in_child=_after_fork)


def _close_input(entry):
    _wipe(entry['input'])
    process, selector = entry.get('process'), entry.get('selector')
    if process is not None:
        if selector is not None:
            try:
                selector.unregister(process.stdin)
            except Exception:
                pass
        try:
            process.stdin.close()
        except Exception:
            pass


def _release(token, entry):
    if entry['incarnation'] != _INCARNATION or os.getpid() != _INCARNATION[0]:
        return
    for pipe in ('stdin', 'stdout', 'stderr'):
        try:
            getattr(entry['process'], pipe).close()
        except Exception:
            pass
    if entry.get('selector') is not None:
        entry['selector'].close()
    _wipe(entry['input'])
    _wipe(entry['output'])
    with _LOCK:
        if _PENDING.get(token) is entry:
            del _PENDING[token]


def _drain(token, entry):
    """No secret input, result, callback, conductor, signal or native cleanup."""
    if entry['incarnation'] != _INCARNATION or os.getpid() != _INCARNATION[0]:
        return
    process = entry.get('process')
    if process is None:
        # A spawn exception provides no process handle/absence proof. Retain
        # capacity conservatively until process restart; never adopt a PID.
        return
    _close_input(entry)
    selector = selectors.DefaultSelector()
    try:
        for name in ('stdout', 'stderr'):
            pipe = getattr(process, name)
            try:
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ, name)
            except Exception:
                # Closing a local transport copy is not removal of a mapping.
                try:
                    pipe.close()
                except Exception:
                    pass
        while entry['incarnation'] == _INCARNATION:
            for key, unused in selector.select(0.25):
                try:
                    value = os.read(key.fileobj.fileno(), 4096)
                except BlockingIOError:
                    continue
                except Exception:
                    value = b''
                if not value:
                    selector.unregister(key.fileobj)
                    key.fileobj.close()
            if process.poll() is not None and not selector.get_map():
                _release(token, entry)
                return
            if not selector.get_map():
                time.sleep(0.25)
    except Exception:
        # Keep the handle/slot. A failed drainer cannot establish settlement.
        return
    finally:
        selector.close()


def run(argv, value=b'', timeout=30, limit=4 * 1024 * 1024, pass_fds=(),
        reject_stderr=False, environment=None, status_codes=None, connector_query=False):
    """Internal transport; argv is constructed/qualified by fixed local callers."""
    if (not isinstance(value, bytes) or len(value) > 8192 or
            type(timeout) not in (int, float) or not 0 < timeout <= 60 or
            type(limit) is not int or not 0 < limit <= 4 * 1024 * 1024 or
            not isinstance(argv, list) or not argv or
            any(not isinstance(arg, str) or '\x00' in arg for arg in argv) or
            not os.path.isabs(argv[0]) or os.getpid() != _INCARNATION[0]):
        raise exception.DeviceMutationConflict() from None
    try:
        if (type(reject_stderr) is not bool or
                not isinstance(pass_fds, tuple) or len(pass_fds) > 1 or
                (pass_fds and value) or any(
                    type(fd) is not int or fd < 3 or
                    not stat.S_ISREG(os.fstat(fd).st_mode) or
                    fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY
                    for fd in pass_fds)):
            raise exception.DeviceMutationConflict()
    except Exception:
        raise exception.DeviceMutationConflict() from None
    env = dict(LC_ALL='C', LANG='C', PATH='/usr/sbin:/usr/bin:/sbin:/bin')
    if environment is not None:
        if (environment != 'kernel-module' or value or pass_fds or
                not reject_stderr or os.path.basename(argv[0]) != 'modprobe' or
                argv[1:] not in (['--show-depends', '--', 'md-level-1'], ['--version'])):
            raise exception.DeviceMutationConflict() from None
        # Exact kernel usermode-helper environment, never the service's env.
        env = dict(HOME='/', TERM='linux', PATH='/sbin:/usr/sbin:/bin:/usr/bin')
    if status_codes is not None and (
            type(status_codes) is not tuple or not status_codes or
            any(type(code) is not int or not 0 <= code <= 5 for code in status_codes) or
            tuple(sorted(set(status_codes))) != status_codes or environment is not None):
        raise exception.DeviceMutationConflict() from None
    if type(connector_query) is not bool:
        raise exception.DeviceMutationConflict() from None
    if connector_query:
        if value or pass_fds or environment is not None or status_codes is not None or limit > 4096:
            raise exception.DeviceMutationConflict() from None
        from nova.privsep import ordinary_connector
        try:
            ordinary_connector.query_argv(argv)
        except BaseException:
            raise exception.DeviceMutationConflict() from None
    token = uuid.uuid4().hex
    entry = dict(incarnation=_INCARNATION, input=bytearray(value), output=bytearray(),
                 process=None, selector=None)
    value = b''  # drop this attempt's immutable argument reference before I/O
    with _LOCK:
        if len(_PENDING) + len(_INHERITED) >= CAPACITY:
            _wipe(entry['input'])
            raise exception.DeviceMutationConflict() from None
        _PENDING[token] = entry
    deadline = time.monotonic() + timeout
    try:
        process = subprocess.Popen(argv, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True,
            pass_fds=pass_fds,
            shell=False, env=env)
        entry['process'] = process
        selector = selectors.DefaultSelector()
        entry['selector'] = selector
        for name, event in (('stdout', selectors.EVENT_READ),
                            ('stderr', selectors.EVENT_READ),
                            ('stdin', selectors.EVENT_WRITE)):
            pipe = getattr(process, name)
            os.set_blocking(pipe.fileno(), False)
            selector.register(pipe, event, name)
        if not entry['input']:
            _close_input(entry)
        counts = dict(stdout=0, stderr=0)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise exception.DeviceMutationConflict()
            for key, unused in selector.select(min(remaining, 0.25)):
                try:
                    if key.data == 'stdin':
                        size = os.write(key.fileobj.fileno(), entry['input'])
                        if not 0 < size <= len(entry['input']):
                            raise exception.DeviceMutationConflict()
                        for index in range(size):
                            entry['input'][index] = 0
                        del entry['input'][:size]
                        if not entry['input']:
                            _close_input(entry)
                    else:
                        chunk = os.read(key.fileobj.fileno(), 4096)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                            continue
                        counts[key.data] += len(chunk)
                        if counts[key.data] > limit or (reject_stderr and key.data == 'stderr'):
                            raise exception.DeviceMutationConflict()
                        if key.data == 'stdout' and status_codes is None:
                            entry['output'].extend(chunk)
                except BlockingIOError:
                    continue
            code = process.poll()
            if code is not None and not selector.get_map():
                accepted = range(256) if connector_query else ((0,) if status_codes is None else status_codes)
                if type(code) is not int or code not in accepted:
                    raise exception.DeviceMutationConflict()
                result = (dict(version=1, exit_code=code, stdout=bytes(entry['output'])) if connector_query else
                          bytes(entry['output']) if status_codes is None else
                          dict(version=1, exit_code=code))
                _release(token, entry)
                return result
    except BaseException:
        _close_input(entry)
        _wipe(entry['output'])
        # The worker only discards/reaps. No durable status changes, even when
        # a timed-out command subsequently exits successfully.
        try:
            threading.Thread(target=_drain, args=(token, entry), daemon=True).start()
        except Exception:
            pass  # retained bounded slot/handle; no retry or PID adoption
        raise exception.DeviceMutationConflict() from None
