# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Exact selected-file backing changes without mount or discovery effects."""

import copy
import os

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_snapshot_contract as snapshots
from nova import exception
from nova.virt.libvirt import device_mutation as descriptors


def _disk(root, target):
    disks = [
        d
        for d in root.findall('./devices/disk')
        if d.find('target') is not None and
        d.find('target').get('dev') == target
    ]
    if len(disks) != 1:
        contract.conflict()
    return disks[0]


def _chain(disk):
    if (
        disk.find('mirror') is not None or
        disk.find('.//dataStore') is not None
    ):
        contract.conflict()
    result, paths, node = [], set(), disk
    for depth in range(32):
        sources = node.findall('source')
        formats = node.findall('driver' if depth == 0 else 'format')
        if (
            node.get('type') != 'file' or
            len(sources) != 1 or
            len(formats) != 1 or
            formats[0].get('type') not in ('raw', 'qcow2') or
            set(sources[0].attrib) != {'file'} or
            len(sources[0])
        ):
            contract.conflict()
        path = sources[0].get('file')
        if (
            not path or
            not os.path.isabs(path) or
            os.path.normpath(path) != path or
            path in paths
        ):
            contract.conflict()
        paths.add(path)
        result.append(dict(path=path, format=formats[0].get('type')))
        stores = node.findall('backingStore')
        if not stores and result[-1]['format'] == 'raw':
            return result
        if len(stores) != 1:
            contract.conflict()
        node = stores[0]
        if not node.attrib and not len(node):
            return result
        if result[-1]['format'] == 'raw':
            contract.conflict()
    contract.conflict()


def _observe(xml, target, volume_id, target_only=False):
    root = descriptors._ordinary_root(xml)
    disk = _disk(root, target)
    if (
        disk.findtext('serial') != volume_id or
        len(
            [
                d
                for d in root.findall('./devices/disk')
                if d.findtext('serial') == volume_id
            ]
        ) !=
        1
    ):
        contract.conflict()
    chain = _chain(disk)
    for child in list(disk):
        if child.tag in ('source', 'backingStore'):
            disk.remove(child)
        elif child.tag == 'driver':
            child.attrib.pop('type')
    return descriptors._ordinary_hash(disk if target_only else root), chain


def expected_chain(chain, operation, kind):
    if not chain or any(
        os.path.dirname(n['path']) != os.path.dirname(chain[0]['path'])
        for n in chain
    ):
        contract.conflict()
    names = [os.path.basename(n['path']) for n in chain]
    if len(names) != len(set(names)):
        contract.conflict()
    if kind == 'volume_snapshot_create':
        if operation['new_file'] in names:
            contract.conflict()
        return [
            dict(
                path=os.path.join(
                    os.path.dirname(chain[0]['path']), operation['new_file']
                ),
                format='qcow2',
            )
        ] + chain
    target, merge = operation['merge_target_file'], operation['file_to_merge']
    if target is None:
        if merge is None:
            if len(chain) < 2:
                contract.conflict()
            return chain[:1]
        if merge not in names or names.index(merge) < 2:
            contract.conflict()
        return chain[:1] + chain[names.index(merge):]
    if merge not in names or target not in names:
        contract.conflict()
    top, base = names.index(merge), names.index(target)
    if top < 1 or base != top + 1:
        contract.conflict()
    return chain[:top] + chain[base:]


def capture(
    instance_uuid,
    observations,
    binding,
    ci,
    operation,
    kind,
    *,
    running,
    topology
):
    path = snapshots.connection_path(ci)
    source = dict(type='file', attributes={'file': path}, children=[])
    before = descriptors.capture_disk_detach(
        instance_uuid,
        observations,
        binding,
        source,
        running=running,
        topology=topology,
        connection_info=ci,
    )
    target = binding['device_name'][5:]
    hashes, chain = {}, None
    for scope in before['scopes']:
        digest, current = _observe(
            observations[scope], target, binding['volume_id']
        )
        if chain is not None and chain != current:
            contract.conflict()
        hashes[scope], chain = digest, current
    if chain[0] != dict(path=path, format='qcow2'):
        contract.conflict()
    result = dict(
        before=before,
        frontend_hashes=hashes,
        chain=chain,
        after_chain=expected_chain(chain, operation, kind),
        proof_mode='managed_full_v1',
    )
    if descriptors._target_mode(before):
        result.update(
            proof_mode='target_v1',
            target_frontend_hashes={
                scope: _observe(
                    xml, target, binding['volume_id'], target_only=True
                )[0]
                for scope, xml in observations.items()
            },
        )
    return result


def verify(baseline, observations):
    before = baseline['before']
    if set(observations) != set(before['scopes']):
        contract.conflict()
    binding = before['snapshot']['removal']['binding']
    target = binding['device_name'][5:]
    for scope, xml in observations.items():
        target_only = baseline.get('proof_mode') == 'target_v1'
        digest, chain = _observe(
            xml, target, binding['volume_id'], target_only=target_only
        )
        hashes = (
            baseline['target_frontend_hashes']
            if target_only
            else baseline['frontend_hashes']
        )
        if target_only:
            descriptors._check_domain(
                before, descriptors._ordinary_root(xml), scope
            )
        if digest != hashes[scope] or chain != baseline['after_chain']:
            contract.conflict()
    return dict(
        kind='snapshot_backing',
        baseline_hash=contract.digest(baseline),
        scopes=before['scopes'],
        before_chain_hash=contract.digest(baseline['chain']),
        after_chain_hash=contract.digest(baseline['after_chain']),
        descriptor=copy.deepcopy(
            before['snapshot']['devices']['disk:' + target]
        ),
    )


class BlockJobCompletion:
    """Invocation-owned native callback, armed before one exact block job.

    Deregistration releases only an event subscription. It never cancels,
    retries, repairs, disconnects, or otherwise changes storage after loss.
    """

    def __init__(self, scope, host, guest, target, kind):
        from nova.compute import device_mutation
        from nova.virt.libvirt import driver
        from nova.virt.libvirt import guest as libvirt_guest
        from nova.virt.libvirt import storage_adapters

        self.scope = scope
        self.lock = device_mutation._NATIVE_THREAD.allocate_lock()
        self.active, self.status = False, None
        self.target, self.kind = target, kind
        self.uuid = scope.snapshot['instance_uuid']
        if (
            not hasattr(driver.libvirt, 'VIR_DOMAIN_EVENT_ID_BLOCK_JOB_2') or
            not hasattr(driver.libvirt, 'VIR_DOMAIN_BLOCK_JOB_COMPLETED') or
            not isinstance(guest, storage_adapters._OwnedHelper) or
            not isinstance(guest._helper, libvirt_guest.Guest) or
            not isinstance(
                guest._helper._domain, storage_adapters._OwnedHelper
            )
        ):
            raise exception.DeviceMutationUnsupported()
        self.domain = guest._helper._domain._helper
        self.connection = host.get_connection()
        self.event = driver.libvirt.VIR_DOMAIN_EVENT_ID_BLOCK_JOB_2
        self.completed = driver.libvirt.VIR_DOMAIN_BLOCK_JOB_COMPLETED
        self.handle = None

    def _callback(self, connection, domain, target, kind, status, opaque):
        # Libvirt calls on its native event thread: no RPC, log or green wait.
        try:
            uuid = domain.UUIDString()
        except BaseException:
            uuid = None
        with self.lock:
            if not self.active:
                return
            if (uuid, target, kind) != (self.uuid, self.target, self.kind):
                self.status = 'mismatch'
            elif self.status is None:
                self.status = status
            elif self.status != status:
                self.status = 'mismatch'

    def __enter__(self):
        self.worker = self.scope.worker()
        self.worker.__enter__()
        with self.lock:
            self.active = True
        try:
            self.handle = self.scope.native_call(
                self.connection.domainEventRegisterAny,
                self.domain,
                self.event,
                self._callback,
                None,
            )
            if type(self.handle) is not int or self.handle < 0:
                contract.conflict()
        except BaseException:
            import sys

            self.worker.__exit__(*sys.exc_info())
            raise
        return self

    def __exit__(self, kind, value, traceback):
        with self.lock:
            self.active = False
        try:
            # Subscription cleanup is allowed even when the grant is poisoned.
            self.connection.domainEventDeregisterAny(self.handle)
        except BaseException:
            self.scope.mark_incomplete()
            if kind is None:
                raise
        finally:
            self.worker.__exit__(kind, value, traceback)

    def is_complete(self, device):
        self.scope.check_native()
        info = device.get_job_info()
        with self.lock:
            status = self.status
        if status is not None:
            if status != self.completed or info is not None:
                contract.conflict()
            return True
        if info is None:
            # Lost/failed/cancelled jobs have the same absence. Keep admission.
            contract.conflict()
        if (
            info.job != self.kind or
            type(info.cur) is not int or
            type(info.end) is not int or
            info.cur < 0 or
            info.end < info.cur
        ):
            contract.conflict()
        return False
