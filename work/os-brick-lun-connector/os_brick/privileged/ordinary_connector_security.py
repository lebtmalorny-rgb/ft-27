# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private held-main security observation, never child execution authority.

Only absence of security.capability is admitted. Normal exec may transform IDs
and capabilities; parent credentials/AT_SECURE do not prove child LSM behavior.
A future target profile must qualify normal exec without unqualified LSM
transition/secureexec, equivalent proc-FD executable mediation and inherited
seccomp/user-namespace/securebits behavior. No such runtime proof or readiness
flag is supplied here. All blocking reads need retained ownership at integration.
"""
import contextlib
import copy
import ctypes
import errno

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_environment as environment
from os_brick.privileged import ordinary_connector_loader as loader
from os_brick.privileged import ordinary_connector_search as paths

_CONTEXTS = {}


class _Runtime:
    def __init__(self):
        if (ctypes.sizeof(ctypes.c_int) != 4 or
                any(ctypes.sizeof(kind) != 8 for kind in
                    (ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_size_t))):
            origin._fail()
        self.library = ctypes.CDLL(None, use_errno=True)
        self.call = self.library.fgetxattr
        self.call.argtypes = (ctypes.c_int, ctypes.c_char_p,
                              ctypes.c_void_p, ctypes.c_size_t)
        self.call.restype = ctypes.c_ssize_t

    def absent(self, fd):
        if type(fd) is not int or not 2 < fd < 2**31:
            origin._fail()
        ctypes.set_errno(0)
        result = self.call(fd, b'security.capability', None, 0)
        error = ctypes.get_errno()
        if type(result) is not int or result != -1 or type(error) is not int or error != errno.ENODATA:
            origin._fail()


class _Held:
    def __init__(self, selected, selection, files, file_entry, context, context_entry):
        self.selected, self.selection = selected, selection
        self.files, self.file_entry = files, file_entry
        self.context, self.context_entry = context, context_entry
        main = file_entry.files[0]
        if main['role'] != 'nvme' or main['readable'] != selection['held'].readable:
            origin._fail()
        self.pinned, self.readable = main['pinned'], main['readable']
        self.identity = copy.deepcopy(main['before'])
        self.runtime = _Runtime()
        self.check()

    def _current(self):
        if (paths._selection(self.selected) is not self.selection or
                loader._CONTEXTS.get(self.files) is not self.file_entry or
                environment._CONTEXTS.get(self.context) is not self.context_entry):
            origin._fail()
        self.context.check()
        if (paths._identity(self.pinned) != self.identity or
                paths._identity(self.readable) != self.identity):
            origin._fail()

    def check(self):
        self._current()
        self.runtime.absent(self.readable)
        self._current()


class _Observation:
    __slots__ = ()

    def __repr__(self):
        return '<private main security observation>'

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
def observe(selected, files, context):
    """Use only actual held provenance; no caller fd/name/path or RPC."""
    selection = observation = None
    try:
        selection = paths._selection(selected)
        file_entry = loader._CONTEXTS.get(files) if type(files) is loader._Observation else None
        context_entry = environment._CONTEXTS.get(context) if type(context) is environment._Observation else None
        if (selection['taken'] or selection.get('security_started') or
                file_entry is None or file_entry.selected is not selected or
                context_entry is None or context_entry.selected is not selected or
                context_entry.files is not files or context_entry.file_entry is not file_entry):
            origin._fail()
        selection['security_started'] = True
        held = _Held(selected, selection, files, file_entry, context, context_entry)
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
