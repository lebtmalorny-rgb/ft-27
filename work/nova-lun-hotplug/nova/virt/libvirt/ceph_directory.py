# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Compute-local directory observation and one explicitly owned mkdir leaf."""
import contextlib
import copy
import os
import re

from nova.compute import ceph_directory_contract as contract
from nova.compute import device_mutation_contract as common
from nova import exception
from nova.privsep import ceph_kernel as kernel
from nova.privsep import ceph_mount_observation as observed
from nova import utils


def context():
    kernel._uname()
    with observed._namespace() as namespace:
        boot = observed._boot()
        text = kernel._read('/proc/thread-self/status').decode('ascii')
        values = {}
        for name in ('Uid', 'Gid', 'Groups', 'Umask', 'CapEff', 'NoNewPrivs'):
            found = re.findall(r'^' + name + r':([^\n]*)$', text, re.M)
            if len(found) != 1:
                common.conflict()
            values[name] = found[0].strip()
        for name in ('Uid', 'Gid', 'Groups'):
            if values[name] and not re.fullmatch(r'[0-9]+(?:\s+[0-9]+)*', values[name]):
                common.conflict()
        if not re.fullmatch('[0-7]{4}', values['Umask']) or values['NoNewPrivs'] not in ('0', '1'):
            common.conflict()
        result = dict(boot_id=boot, namespace=namespace, credentials=dict(
            uid=[int(value) for value in values['Uid'].split()],
            gid=[int(value) for value in values['Gid'].split()],
            groups=[int(value) for value in values['Groups'].split()],
            umask=int(values['Umask'], 8), cap_effective=values['CapEff'],
            no_new_privs=int(values['NoNewPrivs'])))
        contract.context(result)
        with observed._namespace() as current:
            if current != namespace or observed._boot() != boot:
                common.conflict()
        return result


@contextlib.contextmanager
def _walk(paths):
    descriptors, nodes = [], []
    try:
        for path in paths:
            flags = os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC
            try:
                fd = os.open(path if not descriptors else os.path.basename(path),
                             flags, **({'dir_fd': descriptors[-1]} if descriptors else {}))
            except FileNotFoundError:
                yield descriptors, nodes, path
                return
            descriptors.append(fd)
            value = observed._statx(fd)
            contract.identity(value)
            nodes.append(dict(path=path, identity=value))
        yield descriptors, nodes, None
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def _stable(descriptors, nodes, expected_context):
    if context() != expected_context or [observed._statx(fd) for fd in descriptors] != [
            node['identity'] for node in nodes]:
        common.conflict()
    # Resolve the complete path again while original parents remain held. A
    # renamed/replaced ancestor must not authorize writes through an old FD.
    with _walk([node['path'] for node in nodes]) as (current, values, missing):
        if missing is not None or values != nodes:
            common.conflict()


def capture(base, export):
    try:
        contract.path(base)
        common.identity(export)
        target = os.path.join(base, utils.get_hash_str(export))
        paths, caller = contract.paths(target), context()
        with _walk(paths) as (descriptors, existing, missing):
            _stable(descriptors, existing, caller)
            value = dict(version=1, base=base, path=target, export=export,
                context=caller, existing=copy.deepcopy(existing), missing=paths[len(existing):])
            contract.validate(value)
            return value
    except Exception:
        raise exception.DeviceMutationConflict() from None


def revalidate_result(intent, output):
    """Observe only the exact own-confirmed prefix; no existence adoption."""
    contract.validate_creation(intent)
    recipe, index = intent['recipe'], intent['index']
    contract.result(recipe, index, output)
    expected = copy.deepcopy(recipe)
    expected['existing'] = copy.deepcopy(intent['parents']) + [copy.deepcopy(output['node'])]
    expected['missing'] = recipe['missing'][index + 1:]
    if capture(recipe['base'], recipe['export']) != expected:
        raise exception.DeviceMutationConflict()


def create(intent, check_native):
    """One component, no EEXIST adoption, recursive creation or compensation.

    Caller seals/dispatches the exact child and supplies its live local guard.
    It must validate own confirmed parent outputs before entering this leaf.
    """
    try:
        contract.validate_creation(intent)
        recipe, index = intent['recipe'], intent['index']
        with _walk([node['path'] for node in intent['parents']]) as (fds, parents, missing):
            if missing is not None or parents != intent['parents']:
                common.conflict()
            _stable(fds, parents, recipe['context'])
            try:
                unexpected = os.open(intent['component'], os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC,
                                     dir_fd=fds[-1])
            except FileNotFoundError:
                pass
            else:
                os.close(unexpected)
                common.conflict()
            check_native()
            os.mkdir(intent['component'], intent['mode'], dir_fd=fds[-1])
            check_native()
            child = os.open(intent['component'], os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC,
                            dir_fd=fds[-1])
            try:
                identity = observed._statx(child)
                contract.identity(identity)
                node = dict(path=recipe['missing'][index], identity=identity)
                _stable(fds + [child], parents + [node], recipe['context'])
                result = dict(recipe_sha256=common.digest(recipe), index=index,
                    context=copy.deepcopy(recipe['context']),
                    node=node)
                contract.result(recipe, index, result)
                return result
            finally:
                os.close(child)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def parent(recipe):
    from nova.compute import ceph_mount_parent
    try:
        contract.validate(recipe)
        with _walk([node['path'] for node in recipe['existing']]) as (fds, nodes, missing):
            if missing is not None or nodes != recipe['existing']:
                common.conflict()
            _stable(fds, nodes, recipe['context'])
            value = observed.parent(fds[-1])
            ceph_mount_parent.bind(value, recipe['context'], nodes[-1])
            _stable(fds, nodes, recipe['context'])
            return value
    except Exception:
        raise exception.DeviceMutationConflict() from None
