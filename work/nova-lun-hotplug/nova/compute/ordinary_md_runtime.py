# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Local exact-grant MD uncertainty; never substitutes for durable authority."""
import copy
import os

from eventlet import patcher
from oslo_concurrency import lockutils

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as reservations
from nova.compute import ordinary_md_restore as flow

THREAD = patcher.original('_thread')
MAX_PENDING = 65536


def gate(host):
    common.identity(host)
    return lockutils.lock('ordinary-md-' + host, 'nova-', external=True)


def _fixed_contract(record):
    from nova.compute import ordinary_nvme_attach, ordinary_nvme_legacy, ordinary_nvme_swap
    return {ordinary_nvme_legacy.KIND: ordinary_nvme_legacy,
            ordinary_nvme_swap.KIND: ordinary_nvme_swap,
            ordinary_nvme_attach.KIND: ordinary_nvme_attach}.get(record['kind'])


class State:
    def __init__(self):
        self.lock = THREAD.allocate_lock()
        self.pending = {}
        # A known NFS selection retires MD potential, not its mount lifetime.
        # Both indices retain the same original entry until their own ACK.
        self.scoped_mounts = {}

    def after_fork(self):
        # Inherited entries remain exclusions, never child ownership. A lock
        # possibly held by a vanished parent thread must not be inherited.
        self.lock = THREAD.allocate_lock()

    def require_available(self, host, values):
        with self.lock:
            for entry in self.pending.values():
                if entry['host'] == host and any(reservations.overlap(
                        projection, value) for projection in entry['projections'] for value in values):
                    common.conflict()

    def require_host_available(self, host):
        # A fixed legacy call may create the shared /dev/md parent and therefore
        # overlaps every current MD projection, including a lost-confirm entry.
        with self.lock:
            if any(entry['host'] == host for entry in self.pending.values()):
                common.conflict()

    def pending_instance(self, host, instance_uuid):
        common.identity(host)
        common.uuid(instance_uuid)
        with self.lock:
            return any(entry['host'] == host and any(
                value['instance_uuid'] == instance_uuid for value in entry['projections'])
                for entry in (*self.pending.values(), *self.scoped_mounts.values()))

    def require_mount_available(self, host, invocation=None, *, incoming=None):
        """Unresolved swaps and unselected incoming calls may affect mounts.

        This local check survives committed confirmation with lost owner ACK.
        A private exemption is the registered live Invocation itself, not a
        copied record. It does not replace the durable mount reader/gate.
        """
        common.identity(host)
        if incoming is not None:
            from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
            if invocation is not None or type(incoming) is not ScopedCall:
                common.conflict()
            incoming._continuation_record()
            self.check_scoped_mount(host, incoming)
            incoming.scope.incoming_current(incoming.current_binding(), continuation=incoming)
            self.check_scoped_mount(host, incoming)
        if invocation is not None:
            from nova.compute import lun_startup, ordinary_nvme_swap
            if (type(invocation) is not lun_startup.Invocation or
                    invocation._owner_thread != THREAD.get_ident()):
                common.conflict()
            invocation.check_native()
            record = invocation.session.record
            status, grant = ordinary_nvme_swap.state(record)
            if (status != 'DISPATCHED' or record['admitted_host'] != host or
                    grant != invocation.grant or invocation.intent != ordinary_nvme_swap.intent(record)):
                common.conflict()
        found = False
        with self.lock:
            own_mount = False
            for entry in self.scoped_mounts.values():
                if entry['host'] != host:
                    continue
                if (incoming is None or entry.get('invocation') is not incoming.scope or
                        entry['grant'] != incoming.scope.grant or entry['pid'] != os.getpid() or
                        entry['thread'] != THREAD.get_ident()):
                    common.conflict()
                own_mount = True
            if incoming is not None and not own_mount:
                common.conflict()
            for entry in self.pending.values():
                if entry['host'] != host:
                    continue
                if any(value['version'] == 7 for value in entry['projections']):
                    common.conflict()
                if (any(value['version'] == 6 for value in entry['projections']) and
                        not entry.get('mount_selection_acknowledged', False)):
                    common.conflict()
                if not any(value['version'] == 4 for value in entry['projections']):
                    continue
                if (invocation is None or entry.get('invocation') is not invocation or
                        entry['pid'] != os.getpid() or entry['thread'] != THREAD.get_ident() or
                        entry['grant'] != invocation.grant):
                    common.conflict()
                found = True
            if invocation is not None and not found:
                common.conflict()

    @staticmethod
    def _scoped_owner(invocation):
        from nova.compute import device_mutation, storage_mutation
        if (type(invocation) not in (device_mutation._AttachInvocation, storage_mutation._LegacyAttachInvocation) or
                getattr(invocation, '_incoming_pid', None) != os.getpid() or
                getattr(invocation, '_owner_thread', None) != THREAD.get_ident()):
            common.conflict()  # Before any possibly inherited scope lock.
        device_mutation._check_attach_dispatch(invocation)

    def _register_scoped(self, host, record, invocation):
        from nova.compute import device_mutation, ordinary_scoped_attach
        self._scoped_owner(invocation)
        value = ordinary_scoped_attach.state(record)
        if (host != record['admitted_host'] or record['status'] != 'open' or record['closed_at'] is not None or
                value['state'] != 'DISPATCHED' or value.get('local_receipts') or
                value['grant'] != invocation.grant or invocation.snapshot != record or
                invocation._owner != device_mutation.owner(record)):
            common.conflict()
        with invocation._lock:
            invocation._ready()
            if invocation._started or invocation._settled or invocation._workers:
                common.conflict()
        selected = ordinary_scoped_attach.pending(record)
        if len(selected) != 1:
            common.conflict()
        grant = invocation.grant
        entry = dict(host=host, pid=os.getpid(), thread=THREAD.get_ident(),
            grant=copy.deepcopy(grant), projections=copy.deepcopy(selected), invocation=invocation,
            intent=copy.deepcopy(value['intent']))
        key = host, grant['id']
        with self.lock:
            if (key in self.pending or key in self.scoped_mounts or len(self.scoped_mounts) >= MAX_PENDING or
                    sum(len(old['projections']) for old in self.pending.values()) + 1 > MAX_PENDING or
                    any(old['host'] == host for old in (*self.pending.values(), *self.scoped_mounts.values()))):
                common.conflict()
            self.pending[key] = entry
            self.scoped_mounts[key] = entry

    def check_scoped(self, host, invocation):
        from nova.compute import ordinary_scoped_attach
        self._scoped_owner(invocation)
        record, grant = invocation.snapshot, invocation.grant
        value = ordinary_scoped_attach.state(record)
        if (record['admitted_host'] != host or record['status'] != 'open' or record['closed_at'] is not None or
                value['state'] != 'DISPATCHED' or value['grant'] != grant):
            common.conflict()
        with self.lock:
            entry = self.pending.get((host, grant['id']))
            if (entry is None or entry.get('invocation') is not invocation or
                    entry['pid'] != os.getpid() or entry['thread'] != THREAD.get_ident() or
                    entry['grant'] != grant or entry.get('intent') != value['intent']):
                common.conflict()
        return record

    def acknowledge_scoped_mount_selection(self, call):
        """Retire only mount potential using this live owner's exact result."""
        from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
        from nova.compute import ordinary_scoped_attach
        if type(call) is not ScopedCall:
            common.conflict()
        invocation = call.scope
        self._scoped_owner(invocation)
        call._discovery()
        record = self.check_scoped(call.guard.host, invocation)
        value = ordinary_scoped_attach.state(record)
        receipt = value.get('local_receipts', {}).get(ordinary_scoped_attach.CHECKPOINT)
        if (not call._selection_started or call._selection_saved != record or receipt is None or
                receipt['output'] != ordinary_scoped_attach.selected_output(record, call._discovery_connection) or
                ordinary_scoped_attach.pending_mounts(record)):
            common.conflict()
        with invocation._lock:
            invocation._ready()
            if not invocation._started or invocation._settled or invocation._workers != 1:
                common.conflict()
        key = call.guard.host, invocation.grant['id']
        with self.lock:
            entry = self.pending.get(key)
            if (entry is None or entry.get('invocation') is not invocation or
                    entry['pid'] != os.getpid() or entry['thread'] != THREAD.get_ident() or
                    entry['grant'] != invocation.grant or entry['intent'] != value['intent'] or
                    entry.get('mount_selection_acknowledged', False) or self.scoped_mounts.get(key) is not entry):
                common.conflict()
            entry['mount_selection_acknowledged'] = True
            del self.scoped_mounts[key]

    def check_scoped_mount(self, host, call):
        """Check one live NFS exclusion; this is not a native mount grant."""
        return self._check_scoped_mount(host, call, settled=False)

    def check_scoped_mount_settled(self, host, call):
        """Original settled caller may observe its result, never replay it."""
        return self._check_scoped_mount(host, call, settled=True)

    def _check_scoped_mount(self, host, call, settled):
        from nova.compute import ordinary_scoped_attach
        from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
        if type(call) is not ScopedCall:
            common.conflict()
        call._owner()
        invocation = call.scope
        if settled:
            invocation.require_settled()
            if not all(getattr(call, name, False) for name in ('_bdm_complete', '_metadata_complete', '_guest_complete')):
                common.conflict()
        else:
            invocation.check_native()
        record = invocation.snapshot
        value = ordinary_scoped_attach.state(record)
        receipt = value.get('local_receipts', {}).get(ordinary_scoped_attach.CHECKPOINT)
        if (host != call.guard.host or host != record['admitted_host'] or
                record['status'] != 'open' or record['closed_at'] is not None or
                value['state'] not in (('DISPATCHED', 'CONFIRMED') if settled else ('DISPATCHED',)) or
                value['grant'] != invocation.grant or
                not call._md_acknowledged or receipt is None or
                receipt['output']['protocol'] != 'nfs' or
                receipt['output'] != ordinary_scoped_attach.selected_output(record, call._discovery_connection) or
                len(ordinary_scoped_attach.pending_mounts(record)) != 1):
            common.conflict()
        with invocation._lock:
            invocation._ready()
            if (not invocation._started or invocation._settled != settled or
                    invocation._workers != (0 if settled else 1)):
                common.conflict()
        if value['state'] == 'CONFIRMED':
            if (not getattr(call, '_final_verified', False) or
                    common.output(record, invocation._phase).get('ordinary_nfs_mount') != call._nfs_mounted.final_output):
                common.conflict()
        with self.lock:
            entry = self.scoped_mounts.get((host, invocation.grant['id']))
            if (entry is None or entry.get('invocation') is not invocation or
                    entry['pid'] != os.getpid() or entry['thread'] != THREAD.get_ident() or
                    entry['grant'] != invocation.grant or entry['intent'] != value['intent'] or
                    entry.get('mount_selection_acknowledged', False)):
                common.conflict()
        return record

    def acknowledge_scoped_mount_finish(self, call, finished):
        from nova.compute import ordinary_scoped_attach
        record = self.check_scoped_mount_settled(call.guard.host, call)
        saved = ordinary_scoped_attach.finished_reply(record, finished)
        if (not call._final_verified or getattr(call, '_finished_record', None) is not None or
                common.output(record, call.scope._phase)['ordinary_nfs_mount'] != call._nfs_mounted.final_output):
            common.conflict()
        call._nfs_mounted.publish(saved)
        self.check_scoped_mount_settled(call.guard.host, call)
        with self.lock:
            key = call.guard.host, call.scope.grant['id']
            entry = self.scoped_mounts.get(key)
            if (entry is None or entry.get('invocation') is not call.scope or
                    not call._nfs_mounted.published):
                common.conflict()
            call._finished_record = saved
            del self.scoped_mounts[key]

    def acknowledge_scoped_selection(self, call):
        from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
        from nova.compute import ordinary_scoped_attach
        if type(call) is not ScopedCall:
            common.conflict()
        invocation = call.scope
        self._scoped_owner(invocation)
        call._discovery()
        record = self.check_scoped(call.guard.host, invocation)
        value = ordinary_scoped_attach.state(record)
        receipt = value.get('local_receipts', {}).get(ordinary_scoped_attach.CHECKPOINT)
        if (not call._selection_started or call._selection_saved != record or
                receipt is None or receipt['output'] != ordinary_scoped_attach.selected_output(record, call._discovery_connection) or
                receipt['output']['protocol'] == 'nvmeof' or ordinary_scoped_attach.pending(record)):
            common.conflict()
        with invocation._lock:
            invocation._ready()
            if not invocation._started or invocation._settled or invocation._workers != 1:
                common.conflict()
        key = call.guard.host, invocation.grant['id']
        mounting = bool(ordinary_scoped_attach.pending_mounts(record))
        with self.lock:
            entry = self.pending.get(key)
            if (entry is None or entry.get('invocation') is not invocation or
                    entry['pid'] != os.getpid() or entry['thread'] != THREAD.get_ident() or
                    entry['grant'] != invocation.grant or entry['intent'] != value['intent'] or
                    (mounting and self.scoped_mounts.get(key) is not entry) or
                    (not mounting and (key in self.scoped_mounts or not entry.get('mount_selection_acknowledged', False)))):
                common.conflict()
            call._md_acknowledged = True
            del self.pending[key]

    def acknowledge_scoped_finish(self, call, finished):
        """Retire only this live producer after its successful finish reply."""
        from nova.compute import ordinary_scoped_attach
        from nova.virt.libvirt import ordinary_nvme_guard, ordinary_nvme_native
        from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
        if type(call) is not ScopedCall:
            common.conflict()
        invocation = call.scope
        self._scoped_owner(invocation)
        call._owner()
        invocation.require_settled()
        record = invocation.snapshot
        saved = ordinary_scoped_attach.finished_reply(record, finished)
        permit = getattr(call, '_nvme_permit', None)
        if (call.connection['driver_volume_type'] != 'nvmeof' or call._md_acknowledged or
                not getattr(call, '_final_verified', False) or
                not getattr(call, '_bdm_complete', False) or
                not getattr(call, '_metadata_complete', False) or
                getattr(call, '_nvme_context_active', False) or
                type(permit) is not ordinary_nvme_guard.ScopedAttachPermit or
                permit.call is not call or permit.scope is not invocation or
                permit.grant != invocation.grant or
                permit.initialization is not call._initialization_claim or
                permit.initialization.context.active or
                getattr(invocation, '_ordinary_nvme_permit', None) is not None or
                getattr(call.instance, '_ordinary_nvme_invocation', None) is not None or
                call.connection != call._realized_connection or len(permit._connections) != 1):
            common.conflict()
        before, after, result = permit._connections[0]
        if (before != call._discovery_connection or after != call.connection or
                result is not call._lower_result or type(result) is not ordinary_nvme_native._ConnectedResult or
                result._scope is not invocation or result._properties != before['data'] or
                dict(result) != call._lower_result_snapshot or result._result != dict(result) or
                result._raw_path != permit._raw_path):
            common.conflict()
        ordinary_scoped_attach.realized(record, before, after)
        value = ordinary_scoped_attach.state(record)
        grant = invocation.grant
        host = call.guard.host
        if record['admitted_host'] != host or value['grant'] != grant:
            common.conflict()
        with self.lock:
            key = host, grant['id']
            entry = self.pending.get(key)
            if (entry is None or entry.get('invocation') is not invocation or
                    entry['pid'] != os.getpid() or entry['thread'] != THREAD.get_ident() or
                    entry['grant'] != grant or entry['intent'] != value['intent'] or
                    entry['projections'] != ordinary_scoped_attach.pending(record)):
                common.conflict()
            call._finished_record = saved
            call._md_acknowledged = True
            del self.pending[key]

    def register(self, host, record, invocation):
        if record['kind'] in ('volume_attach', 'volume_attach_legacy'):
            return self._register_scoped(host, record, invocation)
        grant = invocation.grant
        contract = _fixed_contract(record)
        fixed = contract is not None
        if fixed:
            status, expected = contract.state(record)
            if status != 'DISPATCHED' or expected != grant or invocation.intent != contract.intent(record):
                common.conflict()
        legacy = grant['phase'] == 'resume' and record['kind'] in ('startup_startup', 'startup_resume')
        if (host != record['admitted_host'] or not (fixed or legacy or grant['phase'].startswith('ordinary_md_')) or
                invocation._owner_thread != THREAD.get_ident() or invocation._started or
                invocation.session.record != record):
            common.conflict()
        selected = [value for value in reservations.pending(record) if grant in value['grants']]
        state = record['phases'].get(grant['phase'])
        if (not selected or not legacy and len(selected) != 1 or
                legacy and any(value['version'] != 2 for value in selected) or state is None or state['state'] != 'DISPATCHED' or
                (state['intent'] if fixed else state['intent']['arguments']) != invocation.intent or
                fixed and selected[0]['version'] != {'ordinary_nvme_legacy': 3,
                    'ordinary_nvme_swap': 4, 'ordinary_nvme_attach': 5}[record['kind']]):
            common.conflict()
        key = (host, grant['id'])
        entry = dict(host=host, pid=os.getpid(), thread=THREAD.get_ident(),
                     grant=copy.deepcopy(grant), projections=copy.deepcopy(selected))
        if record['kind'] in ('ordinary_nvme_swap', 'ordinary_nvme_attach'):
            entry['invocation'] = invocation  # Private live identity, never a DTO.
        with self.lock:
            if key in self.pending or sum(len(old['projections']) for old in self.pending.values()) + len(selected) > MAX_PENDING:
                common.conflict()
            if any(old['host'] == host and any(reservations.overlap(projection, value)
                    for projection in old['projections'] for value in selected)
                   for old in self.pending.values()):
                common.conflict()
            self.pending[key] = entry

    def validate_ack(self, host, record, invocation, output):
        if (host != record['admitted_host'] or invocation._owner_thread != THREAD.get_ident()):
            common.conflict()
        invocation.require_settled()
        grant = invocation.grant
        contract = _fixed_contract(record)
        if contract is not None:
            status, actual = contract.state(record)
            if status != 'CONFIRMED' or actual != grant or invocation.intent != contract.intent(record):
                common.conflict()
            confirmed = common.output(record, grant['phase'])
        elif grant['phase'] == 'resume':
            from nova.compute import ordinary_nvme_consumer
            status, actual = ordinary_nvme_consumer.resume_state(record)
            if status != 'CONFIRMED' or actual != grant or invocation.intent != {}:
                common.conflict()
            confirmed = common.output(record, 'resume')
        else:
            checker = None if 'request' in invocation.intent else flow._alias_result
            confirmed = flow._confirmed(record, grant['phase'], invocation.intent, checker)
        if (confirmed is None or confirmed != output or
                record['phases'][grant['phase']]['grant'] != grant):
            common.conflict()
        key = (host, grant['id'])
        with self.lock:
            entry = self.pending.get(key)
            if (entry is None or entry['grant'] != grant or entry['pid'] != os.getpid() or
                    entry['thread'] != THREAD.get_ident() or
                    record['kind'] in ('ordinary_nvme_swap', 'ordinary_nvme_attach') and entry.get('invocation') is not invocation):
                common.conflict()
            return entry

    def acknowledge(self, host, record, invocation, output):
        # Registry updates may validate first while keeping this exclusion.
        # Retire only after those exact local updates have succeeded.
        entry = self.validate_ack(host, record, invocation, output)
        key = (host, invocation.grant['id'])
        with self.lock:
            if self.pending.get(key) is not entry:
                common.conflict()
            del self.pending[key]


STATE = State()
if hasattr(os, 'register_at_fork'):
    os.register_at_fork(after_in_child=STATE.after_fork)


class Reader:
    """Fixed serving-host/cell source; refresh only on original owner side."""
    def __init__(self, context, host):
        common.identity(host)
        self.context, self.host = context, host
        self.cell_uuid, self.values = None, []

    def refresh(self):
        from nova import objects
        value = objects.InstanceDeviceMutation.ordinary_md_reservations(
            self.context, self.host, self.cell_uuid)
        common.exact(value, ('version', 'host', 'cell_uuid', 'reservations'))
        common.uuid(value['cell_uuid'])
        if (type(value['version']) is not int or value['version'] != 1 or
                value['host'] != self.host or self.cell_uuid not in (None, value['cell_uuid']) or
                not isinstance(value['reservations'], list) or len(value['reservations']) > MAX_PENDING):
            common.conflict()
        seen = set()
        for item in value['reservations']:
            reservations.validate(item)
            identity = (item['operation_id'], item['slot'] if item['version'] in (3, 4, 5, 6, 7) else item['bdm_uuid'])
            if item['host'] != self.host or identity in seen:
                common.conflict()
            seen.add(identity)
        self.cell_uuid, self.values = value['cell_uuid'], copy.deepcopy(value['reservations'])


def failed_authority(context, host, instance_uuid):
    """Classify only after a fixed lifecycle admission has already failed."""
    from nova import exception
    try:
        if STATE.pending_instance(host, instance_uuid):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        reader = Reader(context, host)
        reader.refresh()
        if any(value['instance_uuid'] == instance_uuid for value in reader.values):
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        # Unreadable authority cannot prove absence of a lost producer after
        # restart. This retains resources; it never grants a native call.
        raise exception.OrdinaryNVMeConsumerIncomplete() from None
