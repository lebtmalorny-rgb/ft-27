# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Closed held-file loader observation. No loading, process or execution grant.

All reads must later belong to retained NativeControl before integration.
Filesystem byte bounds are not latency bounds. File capabilities, AT_SECURE,
environment/cwd and actual consumed owner/process lifetime remain unqualified.
Current checks do not fence concurrent package updates; trusted code deployment
requires normal compute maintenance. No dispatched child exists in this module.
"""
import contextlib
import os
import stat

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_cache as cache
from os_brick.privileged import ordinary_connector_reference as reference
from os_brick.privileged import ordinary_connector_search as paths

_CONTEXTS = {}
_LOADER = 'ld-linux-x86-64.so.2'


def _regular(fd, limit, empty=False, main=False):
    value = paths._identity(fd)
    if (not stat.S_ISREG(value['mode']) or value['uid'] != 0 or
            value['mode'] & 0o022 or not 0 <= value['size'] <= limit or
            not empty and value['size'] == 0 or
            main and (not value['mode'] & 0o111 or value['mode'] & 0o6000)):
        origin._fail()
    return value


class _Files:
    def __init__(self, selected, selection, stack):
        self.selected, self.selection = selected, selection
        self.files = []
        # This uses only the original frozen origin and existing component walk;
        # it does not run another PATH search or choose a second main program.
        self.walker = paths._Search('nvme', selection['held'].expected, stack)
        original = selection['held']
        main = self._record('nvme', original.program, original.readable)
        self._bytes(main)
        cached = self._pin('cache', '/etc/ld.so.cache')
        self.mapping = cache.nvme_libraries(cached['baseline'])
        preload = self.walker.walk('/etc/ld.so.preload')
        if preload is not None:
            self._pin_fd('preload', preload)
        self.interpreter = self._pin(_LOADER, '/lib64/' + _LOADER)
        self.libraries = {role: self._pin(role, self.mapping[role])
                          for role in sorted(self.mapping)}
        self.check()

    def _record(self, role, pinned, readable):
        limit = 0 if role == 'preload' else (cache._LIMIT if role == 'cache'
                                            else reference._REFERENCES[role][0])
        before = _regular(pinned, limit, empty=role == 'preload', main=role == 'nvme')
        if paths._identity(readable) != before:
            origin._fail()
        item = dict(role=role, pinned=pinned, readable=readable, before=before,
                    limit=limit, baseline=None)
        self.files.append(item)
        return item

    def _pin(self, role, path):
        pinned = self.walker.walk(path)
        if pinned is None:
            origin._fail()
        return self._pin_fd(role, pinned)

    def _pin_fd(self, role, pinned):
        limit = 0 if role == 'preload' else (cache._LIMIT if role == 'cache'
                                            else reference._REFERENCES[role][0])
        # Reject special files BEFORE any data-open through the held descriptor.
        _regular(pinned, limit, empty=role == 'preload')
        readable = self.walker.open('/proc/thread-self/fd/' + str(pinned),
                                   os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
        item = self._record(role, pinned, readable)
        self._bytes(item)
        return item

    def _bytes(self, item):
        before, pinned, readable = item['before'], item['pinned'], item['readable']
        if paths._identity(pinned) != before or paths._identity(readable) != before:
            origin._fail()
        data = bytearray()
        limit = item['limit']
        while len(data) <= limit:
            part = os.pread(readable, min(65536, limit + 1 - len(data)), len(data))
            if not part:
                break
            data.extend(part)
        if (len(data) > limit or len(data) != before['size'] or
                paths._identity(pinned) != before or paths._identity(readable) != before):
            origin._fail()
        value = bytes(data)
        role = item['role']
        if role not in ('cache', 'preload'):
            reference.verify(role, value)
        elif role == 'preload' and value:
            origin._fail()
        if item['baseline'] is None:
            item['baseline'] = value if role in ('cache', 'preload') else b''
        elif role in ('cache', 'preload') and value != item['baseline']:
            origin._fail()
        return value

    def _current(self):
        if paths._selection(self.selected) is not self.selection:
            origin._fail()
        self.selection['held'].check()
        self.walker.check()

    def check(self):
        self._current()
        for item in self.files:
            self._bytes(item)
        if self.interpreter['before'] != self.libraries[_LOADER]['before']:
            origin._fail()
        # A late read cannot hide earlier name/identity/origin replacement.
        self._current()
        for item in self.files:
            if (paths._identity(item['pinned']) != item['before'] or
                    paths._identity(item['readable']) != item['before']):
                origin._fail()


class _Observation:
    __slots__ = ()

    def __repr__(self):
        return '<private held loader observation>'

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
def observe(selected):
    """Hold only observed files; future unknown-child lifetime is separate."""
    selection = observation = None
    try:
        selection = paths._selection(selected)
        if (selection['taken'] or selection.get('loader_started') or
                selection['result']['kind'] != 'present'):
            origin._fail()
        selection['loader_started'] = True
        with contextlib.ExitStack() as stack:
            held = _Files(selected, selection, stack)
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
