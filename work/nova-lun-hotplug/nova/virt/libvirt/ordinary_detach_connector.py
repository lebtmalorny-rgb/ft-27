# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""One collector owned by the actual legacy NFS detach invocation."""
import copy
import os

from nova import exception, objects
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_detach_connector as contract
from nova.compute import ordinary_md_runtime as runtime
from nova.compute import storage_contract


def current_call(scope):
    from nova.compute.storage_mutation import _DetachInvocation
    if type(scope) is not _DetachInvocation:
        return None
    # Classify from the immutable envelope before touching a possibly inherited
    # lock. A selected operation cannot silently become an old subset caller.
    if not contract.selected(scope._record):
        if hasattr(scope, '_detach_connector_dispatch') or hasattr(scope, '_detach_connector'):
            common.conflict()
        return None
    contract.owner(scope)
    call = getattr(scope, '_detach_connector', None)
    if type(call) is not DetachCall or call.scope is not scope:
        common.conflict()
    call._owner()
    return call


class DetachCall:
    def __init__(self, original, driver, scope, instance, volume_api):
        from nova.virt.libvirt.ordinary_nvme_guard import Guard
        contract.owner(scope)
        self.scope, self.original, self.driver = scope, original, driver
        self.instance, self.volume_api = instance, volume_api
        self.guard = getattr(original._host, '_ordinary_nvme_guard', None)
        if type(self.guard) is not Guard:
            common.conflict()
        self.guard.require_driver(original)
        record = scope.snapshot
        self.record, self.grant = record, scope.grant
        self.before = copy.deepcopy(record['request']['binding'])
        if (getattr(scope, '_detach_connector', None) is not None or scope._started or scope._settled or scope._workers or
                record['admitted_host'] != self.guard.host or instance.host != self.guard.host or
                instance.uuid != record['instance_uuid'] or instance.project_id != record['project_id'] or
                driver._storage_mutation_scope is not scope or driver._host._helper is not original._host or
                driver._volume_api._scope is not scope or driver._volume_api._api is not volume_api or
                scope._nfs_swap_detach.scope is not scope):
            common.conflict()
        self._discovered = self._collection_started = self._acknowledged = False
        self._remote_started, self._remote_done = [], []
        self.guard.reader.refresh()
        self.cell = self.guard.reader.cell_uuid
        projections = contract.pending(record)
        if self.guard.reader.values != projections or len(projections) != 1:
            common.conflict()
        self.registry = runtime.STATE
        self.key = self.guard.host, self.grant['id']
        self.entry = dict(host=self.guard.host, pid=os.getpid(), thread=runtime.THREAD.get_ident(),
            grant=copy.deepcopy(self.grant), projections=projections, invocation=scope, call=self,
            intent=copy.deepcopy(record['phases'][contract.PHASE]['intent']))
        with self.registry.lock:
            if (len(self.registry.pending) >= runtime.MAX_PENDING or
                    any(entry['host'] == self.guard.host for entry in
                        (*self.registry.pending.values(), *self.registry.scoped_mounts.values()))):
                common.conflict()
            self.registry.pending[self.key] = self.entry
        scope._detach_connector = self

    def _owner(self):
        contract.owner(self.scope)
        if getattr(self.scope, '_detach_connector', None) is not self:
            common.conflict()

    def _registered(self):
        self._owner()
        if runtime.STATE is not self.registry or self._acknowledged:
            common.conflict()
        with self.registry.lock:
            if (self.registry.pending.get(self.key) is not self.entry or
                    self.entry['invocation'] is not self.scope or self.entry.get('call') is not self or
                    self.entry['grant'] != self.grant or
                    self.entry['projections'] != contract.pending(self.record) or
                    self.entry['intent'] != self.record['phases'][contract.PHASE]['intent']):
                common.conflict()

    def _active(self):
        self._registered()
        self.scope.check_native()
        self.guard.require_driver(self.original)
        if (self.scope.snapshot != self.record or self.scope.grant != self.grant or
                self.scope._device is None or storage_contract.bdm_binding(self.scope._device._bdm_obj) != self.before or
                self.driver._storage_mutation_scope is not self.scope or
                self.instance.uuid != self.record['instance_uuid'] or self.instance.host != self.guard.host):
            common.conflict()

    def _current(self):
        self._active()
        # Fixed serving reader verifies the already dispatched owner/history/
        # current BDM. It neither seals a phase nor mints a native grant.
        with self.scope._rpc():
            saved = objects.InstanceDeviceMutation.ordinary_detach_connector_current(
                self.scope._context, self.record['id'], self.guard.host, self.cell,
                self.record['revision'], self.scope._owner, self.grant, self.before)
        from nova.compute.ordinary_scoped_attach import owner_record
        common.exact(saved, ('record', 'binding'))
        # Shared pure OVO timestamp projection only; no attach state or owner.
        saved['record'] = owner_record(saved['record'], self.record)
        if saved != dict(record=self.record, binding=self.before):
            common.conflict()
        self._active()

    def _failed(self):
        try:
            self._owner()
        except BaseException:
            pass
        else:
            self.scope.mark_incomplete()
        raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def collect(self, driver, instance):
        from nova.virt.libvirt.ordinary_connector_identity import Owned
        try:
            self._current()
            self.scope.require_storage_cleanup()
            if driver is not self.driver or instance is not self.instance or self._collection_started:
                common.conflict()
            self._collection_started = True
            collector = Owned(self)
            self._discovery_collector = collector
            collector.collect()
            self._collector_result = collector.consume()
            collector.require_consumed()
            self._current()
            self._discovered = True
            return copy.deepcopy(self._collector_result)
        except BaseException:
            self._failed()

    def before_cinder(self, api, name, args, kwargs):
        self._current()
        self.scope.require_storage_cleanup()
        expected = ('terminate_connection', 'detach')
        if (not self._discovered or api._scope is not self.scope or api._api is not self.volume_api or
                self._remote_started != self._remote_done or len(self._remote_done) >= 2 or
                name != expected[len(self._remote_done)] or kwargs or
                self._collector_result != self._discovery_collector._collected):
            common.conflict()
        if name == 'terminate_connection':
            if len(args) != 3 or args[1:] != (self.before['volume_id'], self._collector_result):
                common.conflict()
        elif len(args) != 4 or args[1:] != (self.before['volume_id'], self.instance.uuid,
                                           self.record['request']['detach_attachment_id']):
            common.conflict()
        self._remote_started.append(name)  # Before dispatch, including lost replies.

    def after_cinder(self, name):
        self._current()
        if self._remote_started != self._remote_done + [name]:
            common.conflict()
        self._remote_done.append(name)

    def require_complete(self):
        self._current()
        if self._remote_done != ['terminate_connection', 'detach'] or self._remote_started != self._remote_done:
            common.conflict()

    def acknowledge(self, saved):
        self._registered()
        self.scope.require_settled()
        if (self.scope.snapshot != saved or saved['id'] != self.record['id'] or
                contract.state(saved)['grant'] != self.grant or contract.pending(saved) or
                self._remote_done != ['terminate_connection', 'detach'] or self._remote_started != self._remote_done):
            common.conflict()
        with self.registry.lock:
            if self.registry.pending.get(self.key) is not self.entry:
                common.conflict()
            del self.registry.pending[self.key]
            self._acknowledged = True
