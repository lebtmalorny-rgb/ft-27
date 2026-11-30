# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed MD alias observation and one-call filesystem children.

No MD node open, mknod, replacement, cleanup, chmod/chown or policy change.
The outer durable owner and host resource gate are prerequisites, not inferred
from path existence. MAC/ACL/vendor equivalence remains host qualification.
"""
import contextlib
import os
import re
import stat

import nova.privsep
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_alias as contract
from nova.compute import ordinary_md as md
from nova import exception
from nova.privsep import ceph_kernel as kernel
from nova.privsep import ordinary_md as md_native
from nova.privsep import ceph_mount_observation as observed


def credentials():
    text = kernel._read('/proc/thread-self/status', limit=65536).decode('ascii')
    result = {}
    for field in ('Uid', 'Gid', 'Umask'):
        values = re.findall(r'^' + field + r':([^\n]*)$', text, re.M)
        if len(values) != 1:
            common.conflict()
        raw = values[0].strip()
        if field == 'Umask':
            if not re.fullmatch('[0-7]{4}', raw):
                common.conflict()
            result['umask'] = int(raw, 8)
        else:
            if not re.fullmatch(r'[0-9]+(?:\s+[0-9]+){3}', raw):
                common.conflict()
            result[field.lower()] = [int(number) for number in raw.split()]
    return result



def _selected_name(value, default):
    if value['link'] is None:
        return default
    target = value['link']['target']
    match = re.fullmatch(r'(?:\.\./|/dev/)(md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28}))', target)
    if match is None:
        common.conflict()
    return match.group(1)


@contextlib.contextmanager
def _opened(alias, name, select_name=False):
    if (not isinstance(alias, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', alias) or
            alias in ('.', '..') or not isinstance(name, str) or
            not re.fullmatch(r'md(?:[0-9]+|_[A-Za-z0-9_.-]{1,28})', name)):
        common.conflict()
    descriptors = dict(base=None, directory=None, link=None)
    with observed._namespace() as namespace:
        boot = observed._boot()
        flags = os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW
        try:
            descriptors['base'] = os.open('/dev', flags)
            base = observed._statx(descriptors['base'])
            contract._node(base, stat.S_IFDIR)
            directory = link = None
            try:
                descriptors['directory'] = os.open('md', flags, dir_fd=descriptors['base'])
            except FileNotFoundError:
                pass
            else:
                directory = observed._statx(descriptors['directory'])
                contract._node(directory, stat.S_IFDIR)
                try:
                    descriptors['link'] = os.open(alias, flags, dir_fd=descriptors['directory'])
                except FileNotFoundError:
                    pass
                else:
                    identity = observed._statx(descriptors['link'])
                    contract._node(identity, stat.S_IFLNK)
                    link = dict(identity=identity, target=os.readlink('', dir_fd=descriptors['link']))
            value = dict(version=1, context=dict(boot_id=boot, namespace=namespace),
                         base=base, directory=directory, link=link,
                         credentials=credentials() if directory is None else None)
            contract.observation(value, _selected_name(value, name) if select_name else name)
            yield descriptors, value
            with observed._namespace() as current:
                if current != namespace or observed._boot() != boot:
                    common.conflict()
        finally:
            for fd in reversed(list(descriptors.values())):
                if fd is not None:
                    os.close(fd)


def _capture(alias, name):
    with _opened(alias, name) as (unused, first):
        with _opened(alias, name) as (unused, second):
            if first != second:
                common.conflict()
        return first


@nova.privsep.sys_admin_pctxt.entrypoint
def capture(alias, name):
    try:
        return _capture(alias, name)
    except Exception:
        raise exception.DeviceMutationConflict() from None



@nova.privsep.sys_admin_pctxt.entrypoint
def select(alias, default_name):
    """Select a single prebound slot, without opening/adopting an MD node."""
    try:
        with _opened(alias, default_name, select_name=True) as (unused, first):
            with _opened(alias, default_name, select_name=True) as (unused, second):
                if first != second:
                    common.conflict()
            return dict(name=_selected_name(first, default_name), observation=first)
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def directory(plan, ready):
    try:
        contract.validate(plan)
        contract.observation(ready, plan['name'])
        with _opened(plan['alias'], plan['name']) as (fds, current):
            if current != ready:
                common.conflict()
            outcome = 'retained'
            if ready['directory'] is None:
                # Pinned CPython3.11.15 calls mkdirat once. EINTR/EEXIST is not
                # no-effect authority and is never retried/adopted here.
                os.mkdir('md', 0o755, dir_fd=fds['base'])
                outcome = 'created'
            value = dict(outcome=outcome, observation=_capture(plan['alias'], plan['name']))
            contract.directory_result(plan, ready, value)
            return value
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _array(ci, plan, evidence, required):
    md.evidence(ci, evidence)
    if ci['data']['alias'] != plan['alias'] or evidence['path'] != '/dev/' + plan['name']:
        common.conflict()
    selected = [{key: item[key] for key in ('path', 'block')} for item in evidence['namespaces']]
    array = md_native.observe(selected, '/dev/md/' + plan['alias'], evidence['array']['readonly'],
                              candidate_required=required)
    current = dict(evidence, array=array, path=array['path'], block=array['block'])
    md.evidence(ci, current)
    if md.resource(current) != md.resource(evidence):
        common.conflict()


@nova.privsep.sys_admin_pctxt.entrypoint
def publish(ci, plan, ready, evidence):
    try:
        contract.validate(plan)
        contract.observation(ready, plan['name'])
        _array(ci, plan, evidence, ready['link'] is not None)
        with _opened(plan['alias'], plan['name']) as (fds, current):
            if current != ready or ready['directory'] is None:
                common.conflict()
            outcome = 'retained'
            if ready['link'] is None:
                actual = credentials()
                if any(actual[key][1] != 0 or actual[key][3] != 0 for key in ('uid', 'gid')):
                    common.conflict()
                # Pinned interpreter: one symlinkat, no EEXIST adoption or
                # remainder/retry. Parent FD is held through actual completion.
                os.symlink('../' + plan['name'], plan['alias'], dir_fd=fds['directory'])
                outcome = 'created'
            value = dict(outcome=outcome, observation=_capture(plan['alias'], plan['name']))
            contract.alias_result(plan, ready, value)
            _array(ci, plan, evidence, True)
            return value
    except Exception:
        raise exception.DeviceMutationConflict() from None
