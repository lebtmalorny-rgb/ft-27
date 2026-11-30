# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed external collector leaves for actual incoming owner integration.

No Owned/collect/authority bypass: actual closed composition and OVO still run.
Profiles cover complete CLI absence and the actual retained version transport
with fake OS/Popen leaves, overlay, existing or fixed-created identities.
No real executable, identity-file, storage or network effects are exercised.
"""
import contextlib
import copy
import errno
import os
from unittest import mock

from oslo_utils.fixture import uuidsentinel as uuids


def install(case, call, *, program=False, missing=False, evidence=None, block_overlay=False, overlay_drift=False, overlay_missing=False):
    from os_brick.privileged import ordinary_connector as origin
    from os_brick.privileged import ordinary_connector_identity as identity
    from os_brick.privileged import ordinary_connector_search as search
    from os_brick.privileged import ordinary_connector_fc as fc
    from os_brick.initiator.connectors import nvmeof
    from oslo_utils import netutils
    from nova.privsep import ordinary_connector as values
    from nova.privsep import ordinary_connector_network as network
    from nova.virt.libvirt import ordinary_connector_resolver as resolver
    case.flags(host=call.guard.host, my_block_storage_ip='192.0.2.2')
    case.flags(volume_use_multipath=False, group='libvirt')
    case.enterContext(mock.patch.object(nvmeof.NVMeOFConnector, 'native_multipath_supported', False))
    case.enterContext(mock.patch.object(netutils, '_IS_IPV6_ENABLED', False))
    from os_brick.tests.privileged import test_ordinary_connector_search as search_tests
    if program:
        from nova.virt.libvirt import ordinary_connector_process as transport
        from nova.tests.unit.virt.libvirt import test_ordinary_connector_process as process_tests
        clock = transport.time.monotonic
        data = process_tests.ProcessTest.fixture(case)
        transport, security, env, nodes, fds, calls, initial, unused_scope, state, child = data
        case.enterContext(mock.patch.object(transport.time, 'monotonic', clock))
        if evidence is not None:
            evidence.update(state=state, child=child, fds=fds)
    else:
        nodes, fds, calls, initial = search_tests.SearchTest.fixture(case)
        del nodes['/usr/bin/nvme']
    origin.os.getpid = lambda: os.getpid()
    case.enterContext(mock.patch.object(origin, '_INCARNATION', (os.getpid(), origin._INCARNATION[1])))
    compute = origin._observe('compute')
    worker = copy.deepcopy(compute)
    worker.update(origin='osbrick', incarnation=uuids.worker_process, pid=os.getpid()+1)
    worker['credentials'].update(uid=(0,)*4, gid=(0,)*4, groups=(0,))
    events = []
    def owned(step):
        case.assertGreater(call.scope._workers, 1)
        from nova.virt.libvirt import ordinary_scoped_attach
        from nova.virt.libvirt import ordinary_detach_connector
        if type(call) is ordinary_scoped_attach.ScopedCall:
            case.assertIs(call, call.scope._ordinary_incoming)
        elif type(call) is ordinary_detach_connector.DetachCall:
            case.assertIs(call, call.scope._detach_connector)
        else:
            case.assertIs(call, call.scope.session)
        case.assertFalse(call._discovered)
        events.append(step)
    def compute_origin():
        owned('compute-origin'); return copy.deepcopy(compute)
    def worker_origin():
        owned('worker-origin'); return copy.deepcopy(worker)
    def initiator(expected):
        owned('initiator'); case.assertEqual(worker, expected)
        return dict(version=1, purpose='initiator', kind='absent', value=None, origin=copy.deepcopy(worker))
    def names(expected, kind):
        owned(kind); case.assertEqual(compute, expected); return []
    actual_overlay = origin.root_overlay
    def overlay(expected):
        owned('overlay'); case.assertEqual(worker, expected)
        if not block_overlay:
            return dict(version=1, kind='overlay', origin=copy.deepcopy(worker))
        from os_brick import privileged
        from os_brick.privileged import ordinary_connector_files as fixed_files
        from os_brick.privileged import ordinary_connector_overlay as fixed_overlay
        nodes['/proc/thread-self/mountinfo'] = dict(dev=5, ino=480, mode=0o100444,
            magic=0x9fa0, data=(
                '77 20 0:11 / / rw - overlay overlay rw,lowerdir=/lower\n'
                '78 77 8:17 /container/hosts /etc/hosts rw - xfs /dev/mapper/volume rw\n').encode())
        nodes['/dev'] = dict(dev=12, ino=481, mode=0o40755, magic=0x1021994)
        nodes['/dev/mapper'] = dict(dev=12, ino=482, mode=0o40755, magic=0x1021994)
        nodes['/dev/dm-0'] = dict(dev=12, ino=483, mode=0o060660, magic=0x1021994, rdev=253)
        nodes['/dev/mapper/volume'] = dict(dev=12, ino=484, mode=0o120777, magic=0x1021994, target='../dm-0')
        absent_block = nodes.pop('/dev/dm-0') if overlay_missing else None
        original_status = nodes['/proc/thread-self/status']['data']
        worker_status = original_status.replace(b'1001', b'0').replace(b'1002', b'0').replace(b'Groups:\t0 1003 ', b'Groups:\t0 ')
        stated, check, opening = origin.os.fstat, fixed_overlay._BlockSources.check, origin.os.open
        def opened(path, flags, **kwargs):
            if path == 'dm-0' and '/dev/dm-0' not in nodes:
                raise FileNotFoundError(errno.ENOENT, 'fake unexposed block source')
            return opening(path, flags, **kwargs)
        def stat(fd):
            value = stated(fd); value.st_rdev = fds[fd][1].get('rdev', 0)
            return value
        def checked(held):
            result = check(held)
            if held.blocks or held.missing:
                owned('overlay-absence-held' if held.missing else 'overlay-block-held')
                case.assertIn(held.missing[0][0] if held.missing else held.blocks[0][0], fds)
                if overlay_drift and not evidence.get('overlay_drift'):
                    evidence['overlay_drift'] = True
                    nodes['/dev/dm-0'] = dict(absent_block or nodes['/dev/dm-0'], ino=999)
            return result
        nodes['/proc/thread-self/status']['data'] = worker_status
        try:
            with mock.patch.object(origin.os, 'getpid', return_value=worker['pid']), mock.patch.object(
                    origin, '_INCARNATION', (worker['pid'], worker['incarnation'])), mock.patch.object(
                    origin.os, 'fstat', stat), mock.patch.object(origin.os, 'open', opened), mock.patch.object(fixed_files, 'os', origin.os), mock.patch.object(
                    privileged.default, 'client_mode', False), mock.patch.object(fixed_overlay._BlockSources, 'check', checked):
                result = actual_overlay(expected)
            owned('overlay-block-complete')
            return result
        finally:
            nodes['/proc/thread-self/status']['data'] = original_status
            case.assertEqual({}, fds)

    def system(expected):
        owned('dmi'); case.assertEqual(worker, expected)
        return dict(version=1, purpose='system_uuid', kind='read', value=uuids.system, origin=copy.deepcopy(worker))
    actual_selected = search.selected_nvme
    @contextlib.contextmanager
    def selected(expected):
        owned('search'); case.assertEqual(compute, expected)
        with actual_selected(expected) as held:
            yield held
        owned('search-close')
    parents = dict(root=compute['root'], etc=dict(compute['root'], ino=10),
                   nvme=dict(compute['root'], ino=11))
    nqn = 'nqn.2014-08.org.nvmexpress:uuid:' + uuids.system if missing else 'nqn.test:host'
    identity_values = dict(hostnqn=nqn, hostid=uuids.system)
    files = {}
    def file(name):
        return dict(value=identity_values[name], identity=dict(dev=11,
            ino=20 if name == 'hostnqn' else 21, mode=0o100644, uid=0, gid=0,
            mount_id=77, size=len(identity_values[name]) + (name == 'hostid'),
            mtime_ns=1, ctime_ns=1))
    if not missing:
        files.update({name: file(name) for name in identity_values})
    def snapshot(expected, name):
        return dict(version=1, origin=copy.deepcopy(expected), name=name,
            kind='present' if name in files else 'file_absent',
            parents=copy.deepcopy(parents), file=copy.deepcopy(files.get(name)))
    def read(expected, name):
        owned('read-' + name); case.assertEqual(compute, expected)
        case.assertIn(name, identity_values)
        return snapshot(compute, name)
    def worker_read(expected, name):
        owned('worker-read-' + name); case.assertEqual(worker, expected)
        return snapshot(worker, name)
    def create(expected, before, remote, system_uuid):
        owned('create-' + before['name']); case.assertEqual(worker, expected)
        case.assertEqual(uuids.system, system_uuid)
        identity.missing_target(before, remote)
        name = before['name']
        case.assertNotIn(name, files)
        payload = identity.creation(name, system_uuid)
        case.assertEqual(identity_values[name] + ('\n' if name == 'hostid' else ''), payload.decode())
        files[name] = file(name)
        return snapshot(worker, name)
    def resolve(expected):
        owned('resolve'); case.assertEqual(compute, expected)
        return [dict(family=2, address=['127.0.0.1', 6060])]
    def head(namespace, candidates):
        owned('head'); case.assertEqual(compute['namespaces']['net'], namespace); return ''
    def ips(expected, enabled):
        owned('interfaces'); case.assertEqual(compute, expected); case.assertIs(False, enabled); return []
    for target, name, leaf in ((origin, 'observe_compute_origin', compute_origin),
            (origin, 'observe_origin', worker_origin), (origin, 'read_initiator', initiator),
            (fc, 'fc_names', names), (origin, 'root_overlay', overlay),
            (origin, 'read_system_uuid', system), (search, 'selected_nvme', selected),
            (identity, 'read_identity', read), (origin, 'observe_identity', worker_read),
            (origin, 'create_identity', create), (resolver, 'resolve', resolve),
            (network, 'transport', head), (values, 'interface_addresses', ips)):
        case.enterContext(mock.patch.object(target, name, new=leaf))
    expected = dict(platform='x86_64', os_type='linux', ip='192.0.2.2', host=call.guard.host,
        multipath=False, enforce_multipath=True, do_local_attach=False,
        **{'system uuid': uuids.system}, nvme_native_multipath=False,
        nqn=nqn, found_dsc='', host_ips=[])
    if program:
        expected['nvme_hostid'] = uuids.system
    return expected, events
