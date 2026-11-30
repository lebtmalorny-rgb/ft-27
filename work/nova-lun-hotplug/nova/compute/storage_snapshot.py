# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Internal existing-file snapshot consumers; no public token transport."""

from oslo_utils import uuidutils

from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as contract
from nova.compute import device_mutation_repository as repository
from nova.compute import storage_contract
from nova.compute import storage_mutation
from nova.compute import storage_snapshot_contract as snapshots
import nova.conf
from nova import exception


def produce(context, instance, bdm, snapshot_id, operation, kind, transport):
    storage_mutation.qualify_dependencies()
    repository.require_storage(context, 3)
    if transport.require_storage_contract(context, instance.host, 3) != 3:
        raise exception.DeviceMutationUnsupported()
    if kind == 'volume_snapshot_delete':
        if operation.get('volume_id', bdm.volume_id) != bdm.volume_id:
            contract.conflict()
        operation = {
            key: operation[key]
            for key in ('type', 'file_to_merge', 'merge_target_file')
        }
    request = dict(
        version=1,
        volume_id=bdm.volume_id,
        snapshot_id=snapshot_id,
        binding=storage_contract.bdm_binding(bdm),
        operation=operation,
    )
    snapshots.request(kind, request)
    record, replay = repository.begin(
        context,
        uuidutils.generate_uuid(),
        instance_uuid=instance.uuid,
        project_id=instance.project_id,
        kind=kind,
        request=request,
        admitted_host=instance.host,
        initial_owner=dict(
            role='api',
            id=uuidutils.generate_uuid(),
            generation=0,
            host=nova.conf.CONF.host,
        ),
    )
    if replay:
        contract.conflict()
    step = kind.removeprefix('volume_')
    record = storage_mutation._action(
        context,
        record,
        'handoff',
        next_role='compute',
        next_host=instance.host,
        next_step=step,
    )
    transport.cast(
        context, instance, record['id'], record['handoff']['generation'], step
    )


class _SnapshotInvocation(mutation._AttachInvocation):
    def __init__(self, context, record, owner, grant):
        self._phase = snapshots.phase(record)
        super().__init__(context, record, owner, grant)
        self._native_result = None
        self._terminal = None

    @property
    def baseline(self):
        return self.snapshot['phases'][self._phase]['intent']['arguments'][
            'baseline'
        ]

    def check_snapshot(self, api, context):
        self.check_native()
        if getattr(self, '_snapshot_checked', False):
            return
        record = self.snapshot
        request = record['request']
        snapshot = api.get_snapshot(context, request['snapshot_id'])
        expected = (
            'creating'
            if record['kind'] == 'volume_snapshot_create'
            else 'deleting'
        )
        if (
            snapshot.get('id') != request['snapshot_id'] or
            snapshot.get('volume_id') != request['volume_id'] or
            snapshot.get('status') != expected
        ):
            contract.conflict()
        self._snapshot_checked = True

    def check_before(self, observations):
        from nova.virt.libvirt import device_mutation as descriptors

        self.check_native()
        descriptors.check_before(self.baseline['before'], observations)

    def native_done(self, driver, instance):
        from nova.virt.libvirt import storage_snapshot as native

        self.check_native()
        running, observations = storage_mutation._observations(
            driver, instance
        )
        if running != ('live' in self.baseline['before']['scopes']):
            contract.conflict()
        self._native_result = native.verify(self.baseline, observations)

    def callback(self, api, context, snapshot_id, status):
        self.check_native()
        request = self.snapshot['request']
        expected = (
            'creating'
            if self.snapshot['kind'] == 'volume_snapshot_create'
            else 'deleting'
        )
        if (
            self._native_result is None or
            snapshot_id != request['snapshot_id'] or
            status != expected or
            getattr(self, '_callback_sent', False)
        ):
            contract.conflict()
        self._callback_sent = True
        self.native_call(
            api.update_snapshot_status_once, context, snapshot_id, status
        )
        self._callback_done = True

    def observe_terminal(self, api, context):
        self.check_native()
        if not getattr(self, '_callback_done', False):
            contract.conflict()
        record = self.snapshot
        request = record['request']
        try:
            value = api.get_snapshot(context, request['snapshot_id'])
        except exception.SnapshotNotFound:
            if record['kind'] != 'volume_snapshot_delete':
                raise
            self._terminal = snapshots.terminal(record)
            return True
        if (
            value.get('id') != request['snapshot_id'] or
            value.get('volume_id') != request['volume_id']
        ):
            contract.conflict()
        if record['kind'] == 'volume_snapshot_create':
            if value.get('status') == 'creating':
                return False
            if (
                value.get('status') != 'available' or
                value.get('progress') != '100%'
            ):
                contract.conflict()
            self._terminal = snapshots.terminal(record)
            return True
        if value.get('status') != 'deleting':
            contract.conflict()
        return False

    def _validate_device(self, device, record):
        if (
            storage_contract.bdm_binding(device._bdm_obj) !=
            record['request']['binding']
        ):
            contract.conflict()

    def save(self, device):
        with self._rpc():
            self.check_native()
            record = self.snapshot
            self._validate_device(device, record)
            if (
                device is not self._device or
                self._terminal is None or
                self._native_result is None
            ):
                contract.conflict()
            try:
                current = repository.write_snapshot_connection(
                    self._context,
                    record['id'],
                    expected_revision=record['revision'],
                    owner=self._owner,
                    grant=self._grant,
                    connection_info=device['connection_info'],
                    verification=self._native_result,
                    terminal=self._terminal,
                    job=snapshots.job(record),
                )
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
                self._ready()


def receive(compute, context, instance, token_id, generation, step):
    import copy
    from oslo_concurrency import lockutils
    from nova import objects
    from nova.virt.libvirt import storage_adapters
    from nova.virt.libvirt import storage_snapshot as native

    storage_mutation.qualify_dependencies()
    repository.require_storage(context, 3)
    record = repository.get(
        context,
        token_id,
        instance_uuid=instance.uuid,
        project_id=instance.project_id,
    )
    if (
        record['kind'] not in snapshots.KINDS or
        record['flow_version'] != 1 or
        record['admitted_host'] != compute.host or
        instance.host != compute.host or
        step != record['kind'].removeprefix('volume_') or
        type(generation) is not int
    ):
        contract.conflict()
    if record['status'] in contract.TERMINAL:
        return record
    if record['handoff'] != dict(
        generation=generation,
        to_role='compute',
        to_host=compute.host,
        next_step=step,
    ):
        contract.conflict()
    if record['owner_id'] is not None:
        return record
    record = repository.claim(
        context,
        token_id,
        expected_revision=record['revision'],
        handoff_generation=generation,
        step=step,
        receiver=dict(
            role='compute', id=uuidutils.generate_uuid(), host=compute.host
        ),
    )
    with lockutils.lock(
        instance.uuid, lock_file_prefix='nova-', external=True
    ):
        instance = objects.Instance.get_by_uuid(context, instance.uuid)
        if instance.host != compute.host:
            contract.conflict()
        binding = record['request']['binding']
        storage_mutation._fresh_bdm(context, instance.uuid, binding)
        try:
            topology = dict(
                objects.InstanceLunTopology.get_by_instance_uuid(
                    context, instance.uuid
                )
            )
        except exception.LunHotplugNotFound:
            topology = None
        running, observations = storage_mutation._observations(
            compute.driver, instance
        )
        baseline = native.capture(
            instance.uuid,
            observations,
            storage_mutation._descriptor_binding(binding),
            binding['connection_info'],
            record['request']['operation'],
            record['kind'],
            running=running,
            topology=topology,
        )
        phase = snapshots.phase(record)
        record = storage_mutation._action(
            context,
            record,
            'seal',
            phase=phase,
            intent=dict(binding=binding, baseline=baseline),
        )
        record, grant = storage_mutation._action(
            context,
            record,
            'dispatch',
            phase=phase,
            intent_hash=record['phases'][phase]['hash'],
        )
        scope = _SnapshotInvocation(
            context, record, mutation.owner(record), grant
        )
        try:
            storage_mutation._fresh_bdm(context, instance.uuid, binding)
            owned = copy.copy(compute)
            owned._storage_mutation_scope = scope
            owned.driver = storage_adapters.driver_for_snapshot(
                compute.driver, scope
            )
            request = record['request']
            if record['kind'] == 'volume_snapshot_create':
                helper = lambda: owned.volume_snapshot_create(
                    context,
                    instance,
                    request['volume_id'],
                    request['operation'],
                )
            else:
                helper = lambda: owned.volume_snapshot_delete(
                    context,
                    instance,
                    request['volume_id'],
                    request['snapshot_id'],
                    request['operation'],
                )
            scope.run_helper(helper)
            result = scope.snapshot['phases'][phase]['local_receipts'][
                'snapshot_connection_refreshed'
            ]['output']
            final_running, observations = storage_mutation._observations(
                compute.driver, instance
            )
            if (
                final_running != running or
                native.verify(baseline, observations) !=
                result['verification']
            ):
                contract.conflict()
            record = scope.confirm(result)
            return storage_mutation._action(
                context,
                record,
                'finish',
                outcome='succeeded',
                completion=result,
            )
        except BaseException:
            scope.mark_incomplete()
            try:
                storage_mutation._action(
                    context,
                    scope.snapshot,
                    'mark_unknown',
                    grant=scope.grant,
                    reason_code='storage_snapshot_incomplete',
                )
            except Exception:
                pass
            raise
