# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed COMPUTE-local WW observations, not privileged RPC or native grants.

Reading port_state can call an HBA driver method. The fixed collector must retain
its NativeControl lifetime for all reads. Sysfs magic does not prove no hardware
work, nor do bounds qualify driver latency. No scan/write/command is dispatched.
"""
import contextlib
import copy
import os
import re

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_files as files
from os_brick.privileged import ordinary_connector_search as paths


def _names(pinned):
    before = paths._directory(pinned)
    if origin._magic(pinned) != files._SYSFS:
        origin._fail()
    fd = os.open('/proc/thread-self/fd/' + str(pinned),
                 os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        if paths._directory(fd) != before or origin._magic(fd) != files._SYSFS:
            origin._fail()
        names, count = [], 0
        # CPython glob uses the same scandir iterator/order. We intentionally
        # propagate errors instead of glob's error-as-empty behavior. CPython's
        # hidden dup/fdopendir/closedir lifetime is a runtime qualification; its
        # C closedir return is discarded, not proved by Python close(None).
        with os.scandir(fd) as iterator:
            for entry in iterator:
                count += 1
                if count > 256 or type(entry.name) is not str:
                    origin._fail()
                name = entry.name
                if name.startswith('.'):
                    continue
                if not re.fullmatch(r'host[0-9]{1,10}', name) or name in names:
                    origin._fail()
                names.append(name)
        if paths._directory(pinned) != before or paths._directory(fd) != before:
            origin._fail()
        return names
    finally:
        os.close(fd)


def fc_names(expected_origin, kind):
    try:
        expected = copy.deepcopy(expected_origin)
        origin.validate_origin(expected)
        if expected['origin'] != 'compute' or kind not in ('wwpns', 'wwnns'):
            origin._fail()
        origin.require_origin(expected, origin.observe_compute_origin())
        with contextlib.ExitStack() as stack:
            namespaces = stack.enter_context(origin._namespaces())
            if namespaces != expected['namespaces']:
                origin._fail()
            reader = files._Reader(expected, stack)
            directory = reader.walk(('sys', 'class', 'fc_host'), sysfs=True,
                                    missing=(2,), directory=True)
            if directory is None:
                names, hbas, captured = [], [], []
            else:
                names, hbas, captured = _names(directory), [], []
                for name in names:
                    link = reader.walk(('sys', 'class', 'fc_host', name), sysfs=True, link=True)
                    target = os.readlink('', dir_fd=link)
                    if not target.startswith('../../devices/') or not target.endswith('/fc_host/' + name):
                        origin._fail()
                    suffix = paths._parts(target[len('../../devices/'):], False)
                    reader.links.append((link, target))
                    canonical = ('sys', 'devices', *suffix)
                    reader.walk(canonical, sysfs=True, directory=True)
                    hba = {}
                    # Original HBA reader reads all3, even for offline rows.
                    for attribute in ('port_name', 'node_name', 'port_state'):
                        selected = reader.walk((*canonical, attribute), sysfs=True)
                        text = reader.contents(selected, 4096, pseudo=True)
                        captured.append((selected, text))
                        hba[attribute] = text.strip()
                    hbas.append(hba)
            reader.check()
            if directory is not None and _names(directory) != names:
                origin._fail()
            for selected, text in captured:
                if reader.contents(selected, 4096, pseudo=True) != text:
                    origin._fail()
            result = []
            field = 'port_name' if kind == 'wwpns' else 'node_name'
            for hba in hbas:
                if hba['port_state'] == 'Online':
                    value = hba[field].replace('0x', '')
                    if not re.fullmatch('[0-9a-fA-F]{16}', value):
                        origin._fail()
                    result.append(value)
            reader.check()
        origin.require_origin(expected, origin.observe_compute_origin())
        return result
    except BaseException:
        origin._fail()
