# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private native-environment/cwd observation, not child execution authority.

SUPPORTED PROFILE: process environment is fixed while compute serves calls;
configuration changes use worker restart. No overlapping Python or C mutation
of native environ is supported. PyDLL holds GIL per call, NOT across this Python
loop. Repeated snapshots detect observed drift; they are not an atomic capture,
a mutex or a fence against reallocated native pointer arrays. This condition
must be retained in target qualification, including third-party plugins.

No environment export, parent mutation, C helper, RPC or spawn. Native PATH
inherited by a child is distinct from Python PATH used for original selection.
Filecaps/child LSM/AT_SECURE/SIGPIPE and consumed owner transport remain required.
"""
import contextlib
import ctypes
import os
import re
import stat

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_loader as loader
from os_brick.privileged import ordinary_connector_search as paths

_COUNT = 4096
_ENTRY = 65536  # Includes terminating NUL.
_TOTAL = 1024 * 1024  # Includes all terminating NULs.
_CONTEXTS = {}
_CATEGORIES = tuple(b'LC_' + name for name in (
    b'COLLATE', b'CTYPE', b'MONETARY', b'NUMERIC', b'TIME', b'MESSAGES',
    b'PAPER', b'NAME', b'ADDRESS', b'TELEPHONE', b'MEASUREMENT', b'IDENTIFICATION'))


class _Runtime:
    """Fixed already-trusted process C runtime; no external library path."""
    def __init__(self):
        if ctypes.sizeof(ctypes.c_void_p) != 8 or ctypes.sizeof(ctypes.c_size_t) != 8:
            origin._fail()
        self.library = ctypes.PyDLL(None)
        self.array = ctypes.POINTER(ctypes.c_void_p).in_dll(self.library, 'environ')
        self.strnlen = self.library.strnlen
        self.strnlen.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
        self.strnlen.restype = ctypes.c_size_t

    def base(self):
        return ctypes.cast(self.array, ctypes.c_void_p).value or 0

    def pointer(self, index):
        return self.array[index]

    def length(self, pointer, limit):
        return self.strnlen(pointer, limit)

    def copy(self, pointer, length):
        # Called only after bounded strnlen/total checks. Include exactly the
        # terminating NUL, never copy an unbounded c_char_p.value.
        return ctypes.string_at(pointer, length)


def _capture(runtime):
    base = runtime.base()
    if type(base) is not int or not 0 <= base < 2**64 or base % 8:
        origin._fail()
    pointers, entries, seen, total = [], [], set(), 0
    if base:
        for index in range(_COUNT + 1):
            if runtime.base() != base:
                origin._fail()
            pointer = runtime.pointer(index)
            if pointer is None:
                break
            if type(pointer) is not int:
                origin._fail()
            if pointer == 0:
                break
            if index == _COUNT or not 0 < pointer < 2**64:
                origin._fail()
            length = runtime.length(pointer, _ENTRY)
            if type(length) is not int or not 0 <= length < _ENTRY:
                origin._fail()
            total += length + 1
            if total > _TOTAL:
                origin._fail()
            value = runtime.copy(pointer, length + 1)
            if (type(value) is not bytes or len(value) != length + 1 or
                    value[-1:] != b'\0' or b'\0' in value[:-1]):
                origin._fail()
            name, separator, content = value[:-1].partition(b'=')
            if (separator != b'=' or re.fullmatch(rb'[A-Za-z_][A-Za-z0-9_]*', name) is None or
                    name in seen):
                origin._fail()
            seen.add(name)
            pointers.append(pointer)
            entries.append((name, content))
        else:
            origin._fail()
    if runtime.base() != base:
        origin._fail()
    return base, tuple(pointers), tuple(entries)


def _policy(entries):
    values = dict(entries)
    for name in values:
        if (name.startswith((b'LD_', b'MALLOC_', b'LIBNVME_', b'OPENSSL_')) or
                name in (b'GLIBC_TUNABLES', b'LOCPATH', b'GCONV_PATH')):
            origin._fail()
    for category in _CATEGORIES:
        effective = values.get(b'LC_ALL') or values.get(category) or values.get(b'LANG') or b'C'
        if effective not in (b'C', b'POSIX'):
            origin._fail()


class _Held:
    def __init__(self, selected, selection, files, file_entry, stack):
        self.selected, self.selection = selected, selection
        self.files, self.file_entry = files, file_entry
        files.check()
        self.cwd = os.open('.', paths._PATH | os.O_CLOEXEC | os.O_DIRECTORY)
        stack.callback(os.close, self.cwd)
        self.cwd_identity = paths._identity(self.cwd)
        if not stat.S_ISDIR(self.cwd_identity['mode']):
            origin._fail()
        self.runtime = _Runtime()
        self._current()
        self.snapshot = _capture(self.runtime)
        _policy(self.snapshot[2])
        self.check()

    def _current(self):
        if (paths._selection(self.selected) is not self.selection or
                loader._CONTEXTS.get(self.files) is not self.file_entry):
            origin._fail()
        self.files.check()
        self._cwd_current()

    def _cwd_current(self):
        current = os.open('.', paths._PATH | os.O_CLOEXEC | os.O_DIRECTORY)
        try:
            if (paths._identity(current) != self.cwd_identity or
                    paths._identity(self.cwd) != self.cwd_identity):
                origin._fail()
        finally:
            os.close(current)

    def check(self):
        self._current()
        if _capture(self.runtime) != self.snapshot:
            origin._fail()
        self._current()
        if _capture(self.runtime) != self.snapshot:
            origin._fail()
        # The final capture may finish after cwd changed. Check that actual
        # directory and local provenance once; this is not an atomic snapshot
        # or permission for concurrent environment mutation.
        self._cwd_current()
        if (paths._selection(self.selected) is not self.selection or
                loader._CONTEXTS.get(self.files) is not self.file_entry):
            origin._fail()


class _Observation:
    __slots__ = ()

    def __repr__(self):
        return '<private native environment observation>'

    def check(self):
        entry = _CONTEXTS.get(self) if type(self) is _Observation else None
        if entry is None:
            origin._fail()
        try:
            entry.check()
        except BaseException:
            entry.selection['invalid'] = True
            origin._fail()


@contextlib.contextmanager
def observe(selected, files):
    """Capture privately under actual local provenance; never export a child env."""
    selection = observation = None
    try:
        selection = paths._selection(selected)
        file_entry = loader._CONTEXTS.get(files) if type(files) is loader._Observation else None
        if (selection['taken'] or selection.get('environment_started') or
                file_entry is None or file_entry.selected is not selected):
            origin._fail()
        selection['environment_started'] = True
        with contextlib.ExitStack() as stack:
            held = _Held(selected, selection, files, file_entry, stack)
            observation = _Observation()
            _CONTEXTS[observation] = held
            try:
                yield observation
                observation.check()
            finally:
                _CONTEXTS.pop(observation, None)
    except BaseException:
        if selection is not None:
            selection['invalid'] = True
        origin._fail()
