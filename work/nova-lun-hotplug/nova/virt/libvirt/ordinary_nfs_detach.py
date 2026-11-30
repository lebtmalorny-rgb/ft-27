# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""One selected restored NFS reference, retained through native result and ACK."""
import copy
import posixpath

from eventlet import patcher

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_power_contract as contract
from nova.compute import storage_contract
from nova.privsep import ordinary_nfs_graph as graph
from nova.privsep import ordinary_nfs_mount as removal
from nova.virt.libvirt import ordinary_nfs_swap as mounted
from nova.virt.libvirt.volume import mount


class Prepared:
    def __init__(self, driver, instance, record, value):
        contract.nfs_removal(record, value)
        if value['version'] not in (2, 3):
            common.conflict()
        self.driver, self.instance = driver, instance
        self.value = copy.deepcopy(value)
        self.ref = self.value['selected_attach' if value['version'] == 3 else 'selected_swap']
        from nova.virt.libvirt import ordinary_nfs_attach
        self.guest_reader = ordinary_nfs_attach._guest_reference if value['version'] == 3 else mounted._guest
        self.manager = mount.get_manager()
        self.scope, self.pending, self.result, self.lease = None, None, None, None
        self.owner = patcher.original('_thread').get_ident()
        self.backend = driver._get_volume_driver(value['reference']['connection_info'])
        self.configured = mounted.Mounted._configured(self.backend, value['reference']['connection_info'])
        self.path = value['reference']['mountpoint']
        with self.manager.get_state() as state:
            self.state, self.generation = state, state.generation
            with state._get_locked(self.path) as point:
                state._require_settled(self.path)
                self.point = point
                self.key = point.require_reference(self.ref)
                self.before = mounted.Mounted._point(point)
                self.observed = copy.deepcopy(point.nfs_swaps[self.key])
        if self.observed['graph'] != value['graph_before']:
            common.conflict()
        self.slot = dict(path=self.ref['source'], mounted=value['mount_before'], observed=self.observed)
        self._fresh_graph()
        self.guest_before = self.guest_reader(driver._host.get_guest(instance), self.ref, self.observed['graph'])
        self.users = self._users(False)
        own = [key for key in self.users if key[:4] == (instance.uuid, self.ref['source'], self.ref['target'][5:], self.ref['serial'])]
        if len(own) != 1:
            common.conflict()
        with self.point.lock:
            if (self.point.observations != {key: 1 for key in self.users} or
                    set(self.point.nfs_swaps) - set(self.point.references) or
                    set(self.point.references) - set(self.point.correlations.values()) or
                    self.point.attachments - {(posixpath.basename(key[1]), key[0]) for key in self.users}):
                common.conflict()
        self.own = own[0]
        if self.point.correlations.get(self.own) != self.key:
            common.conflict()
        self.remaining = {key: value for key, value in self.users.items() if key != self.own}
        self.witness = None if self.remaining else removal.inspect_remove(self.observed)
        if self.witness is not None:
            removal._validate(self.witness, self.observed)
        self._registry()

    def _read(self, function, *args, **kwargs):
        # Fixed callers below use read-only leaves outside an active helper.
        if self.scope is not None and not self.scope._settled:
            return self.scope.native_call(function, *args, **kwargs)
        if patcher.original('_thread').get_ident() != self.owner:
            common.conflict()
        return function(*args, **kwargs)

    def _registry(self):
        if mounted.Mounted._configured(self.backend, self.value['reference']['connection_info']) != self.configured:
            common.conflict()
        with self.manager.cond:
            if self.manager.state is not self.state or self.state.generation != self.generation:
                common.conflict()
            with self.point.lock:
                if mounted.Mounted._point(self.point) != self.before:
                    common.conflict()
                expected = [] if self.pending is None else [self.pending]
                if self.manager.pending_mounts.get(self.path, []) != expected:
                    common.conflict()

    def _fresh_graph(self):
        observed = self._read(graph.observe_swap, self.ref['source'], self.ref['format'], self.value['mount_before'])
        graph.validate_swap(observed, self.ref['source'], self.ref['format'], self.value['mount_before'])
        if graph.stable(observed['graph']) != graph.stable(self.observed['graph']) or observed['policy'] != self.observed['policy']:
            common.conflict()

    def _users(self, released):
        active = self.scope if self.scope is not None and not self.scope._settled else None
        return mounted.current_users(self.driver._host, self.instance.uuid, self.ref['target'], self.slot, released, active)

    @staticmethod
    def _same_users(actual, expected):
        if set(actual) != set(expected) or any(graph.stable(actual[k]['graph']) != graph.stable(expected[k]['graph']) or actual[k]['policy'] != expected[k]['policy'] for k in actual):
            common.conflict()

    def bind(self, scope):
        if self.scope is not None or patcher.original('_thread').get_ident() != self.owner or scope._owner_thread != self.owner:
            common.conflict()
        args = scope.snapshot['phases']['compute_volume_detach']['intent']['arguments']
        if args['ordinary_nfs_mount'] != self.value:
            common.conflict()
        self._registry()
        pending = mount.pending_record(scope.snapshot, scope.grant)
        self.lease = self.manager.get_state()
        state = self.lease.__enter__()
        if state is not self.state:
            self.close(); common.conflict()
        self.scope = scope
        with self.manager.cond:
            with self.point.lock:
                if mounted.Mounted._point(self.point) != self.before or self.manager.pending_mounts.get(self.path):
                    common.conflict()
                self.state.retain_pending(self.path, pending)
                self.pending = pending
        scope._nfs_swap_detach = self

    def start(self):
        self.scope.check_native()
        self._registry(); self._fresh_graph()
        if self.value['version'] == 3:
            self._plaintext_secret()
        actual = self._read(self.guest_reader, self.driver._host.get_guest(self.instance), self.ref, self.observed['graph'])
        if actual != self.guest_before:
            common.conflict()
        self._same_users(self._users(False), self.users)

    def _plaintext_secret(self):
        from nova.virt.libvirt import host, ordinary_secret
        connection = self._read(self.driver._host.get_connection)
        secret = self._read(ordinary_secret.lookup, connection.secretLookupByUsage,
                            host.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME, self.ref['volume_id'])
        if secret is not None:
            common.conflict()

    def detach_plaintext(self, connection, encryption):
        self.scope.require_removal()
        if (self.value['version'] != 3 or connection != self.value['reference']['binding']['connection_info'] or
                encryption != {} or connection['data'].get('encrypted', False) is not False):
            common.conflict()
        self._registry(); self._fresh_graph(); self._plaintext_secret()

    def disconnect(self, connection, instance, backend):
        self.scope.require_removal()
        if (self.result is not None or instance.uuid != self.instance.uuid or instance.host != self.ref['host'] or
                connection != self.value['reference']['binding']['connection_info'] or
                backend._get_device_path(connection) != self.ref['source'] or
                mounted.Mounted._configured(backend, connection) != self.configured):
            common.conflict()
        self._registry(); self._fresh_graph()
        self._same_users(self._users(True), self.remaining)
        outcome = 'retained'
        if self.witness is not None:
            output = self.scope.native_call(removal.umount_owned, self.observed, self.witness)
            if output != dict(outcome='unmounted'):
                common.conflict()
            outcome = 'unmounted'
        self.result = dict(outcome=outcome, mount=None if outcome == 'unmounted' else copy.deepcopy(self.value['mount_before']),
            bdm_uuid=self.ref['bdm_uuid'], instance_uuid=self.instance.uuid,
            resource=dict(host=self.ref['host'], mountpoint=self.path))
        contract.nfs_removal_result(self.value, self.result)
        self.verify()
        self.scope.record_nfs_removal(self.result)
        return self.result

    def verify(self):
        if self.scope is None or self.result is None:
            common.conflict()
        self._registry()
        self._same_users(self._users(True), self.remaining)
        if self.result['outcome'] == 'unmounted':
            if self._read(removal.verify_removed, self.observed, self.witness) != dict(outcome='unmounted'):
                common.conflict()
        else:
            # Old source may have been deleted by settled Cinder cleanup;
            # only remaining current users and their full graphs are reread.
            if not self.remaining:
                common.conflict()

    def acknowledge(self, saved, output):
        self.scope.require_settled()
        if patcher.original('_thread').get_ident() != self.owner:
            common.conflict()
        pending = mount.pending_record(saved, self.scope.grant)
        receipt = saved['phase_results']['compute_volume_detach']
        storage_contract.validate_result(saved, 'compute_volume_detach', output)
        if (pending != self.pending or common.output(saved, 'compute_volume_detach') != output or
                receipt['grant'] != self.scope.grant or receipt['dispatch_revision'] != self.scope.grant['revision'] or
                receipt['owner_generation'] != self.scope.grant['owner_generation'] or output['ordinary_nfs_mount'] != self.result):
            common.conflict()
        self.verify()
        with self.manager.cond:
            with self.point.lock:
                if (self.manager.state is not self.state or mounted.Mounted._point(self.point) != self.before or
                        self.manager.pending_mounts.get(self.path) != [self.pending] or
                        self.point.require_reference(self.ref) != self.key):
                    common.conflict()
                if self.result['outcome'] == 'unmounted' and (
                        set(self.point.references) != {self.key} or set(self.point.nfs_swaps) != {self.key} or
                        set(self.point.observations) != {self.own} or
                        self.point.attachments - {(posixpath.basename(self.ref['source']), self.instance.uuid)}):
                    common.conflict()
                self.point.remove_reference(self.ref)
                self.point.observations.pop(self.own, None)
                self.point.attachments.discard((posixpath.basename(self.ref['source']), self.instance.uuid))
                self.point._correlate()
                if self.result['outcome'] == 'unmounted':
                    self.point.identity = None
                    self.manager.owned_mounts.pop(self.path, None)
                del self.manager.pending_mounts[self.path]

    def close(self):
        if self.lease is not None and (self.scope is None or not self.scope._workers):
            lease, self.lease = self.lease, None
            lease.__exit__(None, None, None)
