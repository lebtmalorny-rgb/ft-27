# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Internal ordinary receivers and invocation-only retained helper authority.

No public RPC entrypoint, durable executable continuation, or native adapter.
A saved DISPATCHED row can be polled but cannot construct a live scope.
"""
import contextlib
import copy
import os
import weakref

from eventlet import patcher
from eventlet import semaphore
from oslo_utils import uuidutils

from nova.compute import device_mutation_contract as contract
from nova.compute import device_mutation_repository as repository
from nova.compute import mutation_native
from nova import objects
from nova import utils


_NATIVE_THREAD = patcher.original('_thread')


def owner(record):
    return dict(role=record['owner_role'], id=record['owner_id'],
                host=record['owner_host'],
                generation=record['owner_generation'])


def dispatch_attach(context, token_id, *, instance_uuid, project_id,
                    expected_revision, owner, phase, intent_hash):
    repository.require_v2(context)
    saved = repository.get(context, token_id, instance_uuid=instance_uuid,
                           project_id=project_id)
    if phase != 'compute_volume_attach' or saved['flow_version'] != 2:
        contract.conflict()
    # Scope is created ONLY from this returned, once-only dispatch receipt.
    record, grant = repository.dispatch(
        context, token_id, expected_revision=expected_revision, owner=owner,
        phase=phase, intent_hash=intent_hash)
    if record['flow_version'] != 2:
        contract.conflict()
    return _mint_attach_dispatch(_AttachInvocation(context, record, owner, grant))


class _AttachDispatch:
    """Private identity witness from the once-only dispatch return, not a row."""
    __slots__ = ('scope', 'pid', 'thread', 'grant', 'owner', 'intent')

    def __init__(self, scope):
        self.scope = weakref.ref(scope)
        self.pid = os.getpid()
        self.thread = _NATIVE_THREAD.get_ident()
        self.grant = copy.deepcopy(scope._grant)
        self.owner = copy.deepcopy(scope._owner)
        self.intent = copy.deepcopy(scope._record['phases'][scope._phase]['intent'])


def _mint_attach_dispatch(scope):
    # Called only immediately after the fixed modern/legacy dispatch RPC. A
    # constructor or deserialized receipt by itself has no such provenance.
    if hasattr(scope, '_incoming_dispatch'):
        contract.conflict()
    scope._incoming_dispatch = _AttachDispatch(scope)
    return scope


def _check_attach_dispatch(scope):
    # Check the original live object/PID/thread before any inherited lock.
    proof = getattr(scope, '_incoming_dispatch', None)
    if (type(proof) is not _AttachDispatch or proof.scope() is not scope or
            proof.pid != os.getpid() or proof.thread != _NATIVE_THREAD.get_ident() or
            proof.grant != scope._grant or proof.owner != scope._owner or
            proof.intent != scope._record['phases'][scope._phase]['intent']):
        contract.conflict()


class _AttachInvocation(mutation_native.NativeControl):
    _phase = 'compute_volume_attach'

    def __init__(self, context, record, owner, grant):
        super().__init__()
        self._context = context
        self._incoming_pid = os.getpid()
        self._record = copy.deepcopy(record)
        self._owner = copy.deepcopy(owner)
        self._grant = copy.deepcopy(grant)
        # State is shared with original/native threads. Never yield, perform
        # RPC, invoke a callback or lazily load an OVO while holding this lock.
        self._owner_thread = _NATIVE_THREAD.get_ident()
        # RPCful operations stay on the creator's native thread. Greenlets
        # there serialize cooperatively, without blocking that thread's hub.
        self._rpc_lock = semaphore.Semaphore(1)
        self._device = None

    @property
    def snapshot(self):
        with self._lock:
            return copy.deepcopy(self._record)

    @property
    def grant(self):
        return copy.deepcopy(self._grant)

    @contextlib.contextmanager
    def _rpc(self):
        if _NATIVE_THREAD.get_ident() != self._owner_thread:
            # Native workers marshal RPCful operations to the owner thread.
            # Reject BEFORE touching the green semaphore or any repository.
            contract.conflict()
        with self._rpc_lock:
            yield

    def incoming_current(self, expected, *, continuation=None):
        """Fixed original-owner observation; no second grant or counter write."""
        from nova.compute import ordinary_md_runtime as runtime, ordinary_scoped_attach
        runtime.State._scoped_owner(self)
        try:
            with self._rpc():
                self.check_native()
                if continuation is None:
                    record = runtime.STATE.check_scoped(self._record['admitted_host'], self)
                else:
                    from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
                    if type(continuation) is not ScopedCall or continuation.scope is not self:
                        contract.conflict()
                    record = continuation._continuation_record()
                args = record['phases'][self._phase]['intent']['arguments']
                reply = objects.InstanceDeviceMutation.ordinary_scoped_attach_current(
                    self._context, record['id'], record['admitted_host'],
                    args[ordinary_scoped_attach.MARKER]['source_cell_uuid'], record['revision'],
                    self._owner, self._grant, expected)
                contract.exact(reply, ('record', 'binding'))
                current = ordinary_scoped_attach.owner_record(reply['record'], record)
                if current != record or reply['binding'] != expected:
                    contract.conflict()
                self.check_native()
                if continuation is None:
                    runtime.STATE.check_scoped(record['admitted_host'], self)
                elif continuation._continuation_record() != record:
                    contract.conflict()
                return copy.deepcopy(reply['binding'])
        except BaseException:
            self.mark_incomplete()
            raise

    def incoming_selected(self, call):
        from nova.compute import ordinary_md_runtime as runtime, ordinary_scoped_attach
        from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
        runtime.State._scoped_owner(self)
        try:
            if type(call) is not ScopedCall or call.scope is not self:
                contract.conflict()
            call._discovery()
            if call._selection_started:
                contract.conflict()
            call._selection_started = True
            with self._rpc():
                self.check_native()
                record = runtime.STATE.check_scoped(call.guard.host, self)
                args = record['phases'][self._phase]['intent']['arguments']
                saved = objects.InstanceDeviceMutation.ordinary_scoped_attach_selected(
                    self._context, record['id'], call.guard.host,
                    args[ordinary_scoped_attach.MARKER]['source_cell_uuid'], record['revision'],
                    self._owner, self._grant, call.before, call._discovery_connection)
                current = ordinary_scoped_attach.selected_reply(record, saved, call._discovery_connection)
                call._discovery()
                with self._lock:
                    self._ready()
                    if self._record != record or self._workers != 1 or self._settled:
                        contract.conflict()
                    self._record = current
                    call._selection_saved = copy.deepcopy(current)
                runtime.STATE.check_scoped(call.guard.host, self)
                return self.snapshot
        except BaseException:
            self.mark_incomplete()
            raise

    def poll(self):
        # Observing a receipt is never permission to restart a helper.
        with self._rpc():
            with self._lock:
                record = copy.deepcopy(self._record)
            current = repository.get(self._context, record['id'],
                instance_uuid=record['instance_uuid'],
                project_id=record['project_id'])
            with self._lock:
                self._record = current
                return copy.deepcopy(current)

    def run_helper(self, helper):
        with self._rpc():
            with self._lock:
                self._ready()
                if self._started:
                    contract.conflict()
                record = copy.deepcopy(self._record)
            current = repository.get(self._context, record['id'],
                instance_uuid=record['instance_uuid'],
                project_id=record['project_id'])
            phase = current['phases'].get(self._phase, {})
            with self._lock:
                self._ready()
                if (current['status'] != 'open' or
                        owner(current) != self._owner or
                        current['revision'] != record['revision'] or
                        phase.get('state') != 'DISPATCHED' or
                        phase.get('grant') != self._grant):
                    self._uncertain = True
                    contract.conflict()
                self._started = True
                self._workers = 1
        return self._run_native_helper(helper)

    def _validate_device(self, device, record):
        # OVO reads may lazy-load: this runs outside the native state lock.
        args = record['phases'][contract.attach_phase(record)][
            'intent']['arguments']
        bdm = device._bdm_obj
        request = contract.attach_attributes(record)
        if (bdm.uuid != args['bdm_uuid'] or
                bdm.instance_uuid != record['instance_uuid'] or
                bdm.volume_id != args['volume_id'] or
                device['attachment_id'] != args['attachment_id'] or
                bdm.attachment_id != args['attachment_id'] or
                device['mount_device'] != contract.attach_device_name(
                    record) or
                any(device[k] != request[k] for k in (
                    'disk_bus', 'device_type', 'delete_on_termination')) or
                bdm.tag != request['tag']):
            contract.conflict()
        return args

    def bind_device(self, device):
        with self._rpc():
            with self._lock:
                self._ready()
                if (not self._started or self._settled or
                        self._device is not None):
                    contract.conflict()
                record = copy.deepcopy(self._record)
            self._validate_device(device, record)
            values = copy.deepcopy(dict(device._bdm_obj))
            with self._lock:
                self._ready()
                self._device = device
                self._bdm_values = values

    def save(self, device):
        from nova.virt.libvirt.ordinary_scoped_attach import current_call
        incoming = current_call(self)
        private = {}
        if incoming is not None:
            try:
                if device is not incoming.bdm:
                    contract.conflict()
                # A mounted-file proof refreshes fixed current reservations.
                # Finish those reads before taking this nonrecursive RPC gate.
                discovery, realized = incoming.native_realization()
                prepared = incoming._continuation_record()
                private = dict(discovery_connection_info=discovery,
                               realized_connection_info=realized)
            except BaseException:
                self.mark_incomplete()
                raise
        with self._rpc():
            with self._lock:
                self._ready()
                if device is not self._device or not self._workers:
                    contract.conflict()
                record = copy.deepcopy(self._record)
                before = copy.deepcopy(self._bdm_values)
            args = self._validate_device(device, record)
            if any(v != before.get(k)
                   for k, v in dict(device._bdm_obj).items()
                   if k != 'volume_size'):
                contract.conflict()
            connection_info = copy.deepcopy(device['connection_info'])
            volume_size = device.volume_size
            if incoming is not None:
                try:
                    if (incoming._continuation_record() != prepared or record != prepared or
                            device['connection_info'] is not incoming.connection or connection_info != realized):
                        contract.conflict()
                except BaseException:
                    self.mark_incomplete()
                    raise
            with self._lock:
                self._ready()
            try:
                current = repository.write_volume_attach_state(
                    self._context, record['id'],
                    expected_revision=record['revision'],
                    owner=self._owner, grant=self._grant,
                    bdm_uuid=args['bdm_uuid'], volume_id=args['volume_id'],
                    attachment_id=args['attachment_id'],
                    connection_info=connection_info, volume_size=volume_size,
                    **private)
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                # A worker can poison while the RPC yields. Retain its receipt
                # but stop the helper before its next subcall or final save.
                self._record = current
                self._ready()
            if incoming is not None:
                try:
                    incoming.saved_bdm(record)
                except BaseException:
                    self.mark_incomplete()
                    raise

    def save_device_metadata(self, instance, before):
        with self._rpc():
            with self._lock:
                self._ready()
                if not self._started or self._settled or self._device is None:
                    contract.conflict()
                record = copy.deepcopy(self._record)
            if (instance.uuid != record['instance_uuid'] or
                    instance.obj_what_changed() - {'device_metadata'}):
                contract.conflict()
            after = instance.device_metadata
            old = before.obj_to_primitive() if before is not None else None
            new = after.obj_to_primitive() if after is not None else None
            try:
                current = repository.write_volume_device_metadata(
                    self._context, record['id'],
                    expected_revision=record['revision'], owner=self._owner,
                    grant=self._grant, before=contract.canonical(old),
                    after=contract.canonical(new))
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
                self._ready()
            instance.obj_reset_changes(['device_metadata'])

    def confirm(self, result):
        with self._rpc():
            with self._lock:
                self._ready()
                if not self._settled or self._workers:
                    contract.conflict()
                record = copy.deepcopy(self._record)
            contract.validate_result(record, self._phase, result)
            with self._lock:
                self._ready()
            try:
                current = repository.confirm(self._context, record['id'],
                    expected_revision=record['revision'],
                    owner=self._owner, grant=self._grant, result=result)
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
                self._ready()
                return copy.deepcopy(current)


def reserve(compute, context, instance, token_id, handoff_generation, step):
    repository.require_v2(context)
    if step != 'reserve_bdm' or type(handoff_generation) is not int:
        contract.conflict()
    record = repository.get(context, token_id, instance_uuid=instance.uuid,
                            project_id=instance.project_id)
    if (record['flow_version'] != 2 or record['kind'] != 'volume_attach' or
            record['admitted_host'] != compute.host or
            instance.host != compute.host):
        contract.conflict()
    prior = record['phase_results'].get('reserve_bdm')
    if prior:
        if prior['owner_generation'] != handoff_generation:
            contract.conflict()
        return record  # Completed/waiting status, never a live continuation.
    hand = record['handoff'] or {}
    if hand != dict(generation=handoff_generation,
            to_role='compute', to_host=compute.host, next_step=step,
            return_host=hand.get('return_host')):
        contract.conflict()
    if record['owner_id'] is not None:
        return record  # Busy, including a lost claim response.
    receiver = dict(role='compute', host=compute.host,
                    id=uuidutils.generate_uuid())
    record = repository.claim(context, token_id,
        expected_revision=record['revision'],
        handoff_generation=handoff_generation, step=step, receiver=receiver)
    retained_owner = owner(record)
    return_host = record['handoff']['return_host']

    @utils.synchronized(instance.uuid)
    def reserve_locked():
        nonlocal record
        request = record['request']
        bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
            context, instance.uuid)
        candidate = compute._prepare_volume_bdm(
            context, instance, bdms, request['device'], request['volume_id'],
            request['disk_bus'], request['device_type'], request['tag'],
            request['multiattach'])
        if any(candidate[k] != request[k] for k in (
                'disk_bus', 'device_type', 'tag', 'boot_index',
                'guest_format')):
            contract.conflict()
        intent = dict(bdm_uuid=uuidutils.generate_uuid(),
                      device_name=candidate.device_name)
        record = repository.seal(context, token_id,
            expected_revision=record['revision'], owner=retained_owner,
            phase='reserve_bdm', intent=intent)
        record = repository.apply_local(context, token_id,
            expected_revision=record['revision'], owner=retained_owner,
            phase='reserve_bdm', intent=intent)
    reserve_locked()
    return repository.handoff(context, token_id,
        expected_revision=record['revision'], owner=retained_owner,
        next_role='api', next_host=return_host, next_step='reserve_attachment')
