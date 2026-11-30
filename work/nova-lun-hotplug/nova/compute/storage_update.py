# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Internal ordinary attachment PUT producer; no public wire activation."""

import copy

from oslo_concurrency import lockutils
from oslo_serialization import jsonutils
from oslo_utils import uuidutils

from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as contract
from nova.compute import device_mutation_repository as repository
from nova.compute import storage_contract
from nova.compute import volume_secret_contract as secrets
from nova.compute import storage_mutation
from nova.compute import storage_update_contract as updates
import nova.conf
from nova import exception
from nova import objects


def attributes(context, instance, bdm, values, transport):
    record = _begin(context, instance, bdm, values, transport)
    result = contract.output(record, 'attributes')
    return storage_mutation._action(
        context, record, 'finish', outcome='succeeded', completion=result
    )


def _begin(context, instance, bdm, values, transport, new_volume_id=None):
    storage_mutation.preflight(context, transport, instance.host, version=2,
                               secret=new_volume_id is not None)
    request = dict(
        version=1,
        volume_id=bdm.volume_id,
        binding=storage_contract.bdm_binding(bdm),
        attributes=values,
    )
    kind = 'volume_attributes'
    if new_volume_id is not None:
        kind = 'volume_swap'
        request['new_volume_id'] = new_volume_id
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
    intent = dict(binding=request['binding'], attributes=values)
    record = storage_mutation._action(
        context, record, 'seal', phase='attributes', intent=intent
    )
    record = storage_mutation._action(
        context, record, 'apply_local', phase='attributes', intent=intent
    )
    return record


def combined(controller, req, instance, volume_id, body, transport):
    context = req.environ['nova.context']
    bdm, values = controller._volume_attachment_attributes(
        req, instance, volume_id, body
    )
    _qualify_swap_encryption(
        lambda ctxt, selected: controller._get_swap_encryption_metadata(
            ctxt, selected, volume_id),
        context,
        volume_id,
        body['volumeAttachment']['volumeId'],
    )
    record = _begin(
        context,
        instance,
        bdm,
        values,
        transport,
        new_volume_id=body['volumeAttachment']['volumeId'],
    )

    def swap(context, instance, old, new):
        return controller.compute_api._swap_volume_admitted(
            context, instance, old, new, record
        )

    return controller._update_volume_swap(
        req, instance, volume_id, body, swap=swap
    )


class _PrepareSwapInvocation(mutation._AttachInvocation):
    _phase = 'prepare_swap'


def swap(api, context, instance, old_volume, new_volume, transport):
    from nova import objects

    _qualify_swap_encryption(
        api.volume_api.get_volume_encryption_metadata, context,
        old_volume['id'], new_volume['id']
    )
    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
        context, old_volume['id'], instance.uuid
    )
    record = _begin(
        context, instance, bdm, {}, transport, new_volume_id=new_volume['id']
    )
    return prepare_swap(
        api, context, instance, old_volume, new_volume, record, transport
    )


def _qualify_swap_encryption(get_metadata, context, old_id, new_id):
    from os_brick import encryptors

    for volume_id in (old_id, new_id):
        encryption = get_metadata(context, volume_id)
        if not isinstance(encryption, dict):
            raise exception.DeviceMutationUnsupported()
        provider = encryption.get('provider')
        provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
            provider, provider
        )
        if encryption and (
            provider != 'luks2' or
            encryption.get('control_location') != 'front-end'
        ):
            # Preserve native-LUKSv1 swap rejection before even attribute PUT.
            raise exception.DeviceMutationUnsupported()


def prepare_swap(
    api, context, instance, old_volume, new_volume, record, transport
):
    request = record['request']
    if (
        request['volume_id'] != old_volume['id'] or
        request['new_volume_id'] != new_volume['id']
    ):
        contract.conflict()
    binding = updates.after_attributes(record)
    intent = dict(
        binding=binding,
        old_size=int(old_volume['size']),
        new_size=int(new_volume['size']),
        new_multiattach=bool(new_volume.get('multiattach', False)),
        is_migration=old_volume.get('migration_status') == 'migrating',
    )
    record = storage_mutation._action(
        context, record, 'seal', phase='prepare_swap', intent=intent
    )
    record, grant = storage_mutation._action(
        context,
        record,
        'dispatch',
        phase='prepare_swap',
        intent_hash=record['phases']['prepare_swap']['hash'],
    )
    scope = _PrepareSwapInvocation(
        context, record, mutation.owner(record), grant
    )

    def prepare():
        storage_mutation._fresh_bdm(context, instance.uuid, binding)
        scope.native_call(
            api.volume_api.begin_detaching_once, context, old_volume['id']
        )
        if api._count_attachments_for_swap(context, old_volume) > 1:
            raise exception.MultiattachSwapVolumeNotSupported()
        attachment = None
        if binding['attachment_id'] is None:
            scope.native_call(
                api.volume_api.reserve_volume_once, context, new_volume['id']
            )
        else:
            api._check_volume_already_attached(context, instance, new_volume)
            attachment = scope.native_call(
                api.volume_api.attachment_create_once,
                context,
                new_volume['id'],
                instance.uuid,
            )['id']
        return dict(
            old_volume_id=old_volume['id'],
            new_volume_id=new_volume['id'],
            bdm_uuid=binding['uuid'],
            new_attachment_id=attachment,
        )

    try:
        result = scope.run_helper(prepare)
        record = scope.confirm(result)
    except BaseException:
        scope.mark_incomplete()
        try:
            storage_mutation._action(
                context,
                scope.snapshot,
                'mark_unknown',
                grant=scope.grant,
                reason_code='swap_prepare_incomplete',
            )
        except Exception:
            pass
        raise
    record = storage_mutation._action(
        context,
        record,
        'handoff',
        next_role='compute',
        next_host=instance.host,
        next_step='swap',
    )
    api._record_action_start(context, instance, 'swap_volume')
    transport.cast(
        context,
        instance,
        record['id'],
        record['handoff']['generation'],
        'swap',
    )


class _SwapInvocation(mutation._AttachInvocation):
    _phase = 'compute_volume_swap'

    @property
    def replacement_baseline(self):
        return self.snapshot['phases'][self._phase]['intent']['arguments'][
            'baseline'
        ]

    @property
    def baseline(self):
        return self.replacement_baseline['before']

    def validate_resources(self, bdm, old, new, attachment):
        self.check_native()
        record = self.snapshot
        prepared = contract.output(record, 'prepare_swap')
        intent = record['phases']['prepare_swap']['intent']['arguments']
        if (
            storage_contract.bdm_binding(bdm) !=
            updates.after_attributes(record) or
            old['id'] != prepared['old_volume_id'] or
            new['id'] != prepared['new_volume_id'] or
            attachment != prepared['new_attachment_id'] or
            old['size'] != intent['old_size'] or
            new['size'] != intent['new_size'] or
            (old.get('migration_status') == 'migrating') !=
            intent['is_migration'] or
            bool(new.get('multiattach', False)) != intent['new_multiattach']
        ):
            contract.conflict()

    def record_switch(self, observations, connection_info):
        from nova.virt.libvirt import device_mutation as descriptors

        self.check_native()
        verification = descriptors.disk_replace(
            self.replacement_baseline,
            observations,
            storage_mutation._attachment_source(connection_info),
        )
        if verification['readonly'] != contract.disk_readonly(
            self.snapshot['request']['binding']['device_type'], connection_info
        ):
            contract.conflict()
        with self._lock:
            self._ready()
            self._switch = verification
        return verification

    def check_before(self, observations):
        from nova.virt.libvirt import device_mutation as descriptors

        self.check_native()
        descriptors.check_before(self.baseline, observations)

    def copy_ready(self, guest, disk_dev, dev, conf):
        from nova.virt.libvirt import device_mutation as descriptors

        self.check_native()
        return descriptors.copy_ready(
            guest.get_xml_desc(),
            disk_dev,
            dict(
                type='block', attributes={'dev': conf.source_path}, children=[]
            ),
            dev.get_job_info(),
        )

    def require_removal(self):
        self.check_native()
        with self._lock:
            if not getattr(self, '_switch', None):
                contract.conflict()

    def save_swapped(self, bdm):
        with self._rpc():
            self.require_removal()
            record = self.snapshot
            ci = jsonutils.loads(bdm.connection_info)
            expected = updates.swapped_binding(
                record, ci, bdm.volume_size, bdm.volume_id, bdm.attachment_id
            )
            if (
                storage_contract.bdm_binding(bdm) != expected or
                bdm.no_device is not False
            ):
                contract.conflict()
            try:
                current = repository.write_volume_swap_state(
                    self._context,
                    record['id'],
                    expected_revision=record['revision'],
                    owner=self._owner,
                    grant=self._grant,
                    connection_info=ci,
                    volume_size=bdm.volume_size,
                    save_volume_id=bdm.volume_id,
                    attachment_id=bdm.attachment_id,
                    verification=self._switch,
                )
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
                self._ready()
            bdm.obj_reset_changes()


def receive(compute, context, instance, token_id, generation, step):
    from nova.virt.libvirt import device_mutation as descriptors
    from nova.virt.libvirt import storage_adapters

    storage_adapters.qualify_selected()
    repository.require_storage(context, 2)
    record = repository.get(
        context,
        token_id,
        instance_uuid=instance.uuid,
        project_id=instance.project_id,
    )
    if (
        record['kind'] != 'volume_swap' or
        record['flow_version'] != 1 or
        record['admitted_host'] != compute.host or
        instance.host != compute.host or
        step != 'swap' or
        type(generation) is not int
    ):
        contract.conflict()
    if record['status'] in contract.TERMINAL:
        return record
    if record['handoff'] != dict(
        generation=generation,
        to_role='compute',
        to_host=compute.host,
        next_step='swap',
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
    ), secrets.gate(compute.host, {record['request']['volume_id'],
                                 record['request']['new_volume_id']}):
        instance = objects.Instance.get_by_uuid(context, instance.uuid)
        if instance.host != compute.host:
            contract.conflict()
        binding = updates.after_attributes(record)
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
        baseline = descriptors.capture_disk_replacement(
            instance.uuid,
            observations,
            storage_mutation._descriptor_binding(binding),
            storage_mutation._attachment_source(binding['connection_info']),
            running=running,
            topology=topology,
            connection_info=binding['connection_info'],
        )
        prepared = contract.output(record, 'prepare_swap')
        intent = dict(binding=binding, baseline=baseline, prepared=prepared)
        phase = 'compute_volume_swap'
        record = storage_mutation._action(
            context, record, 'seal', phase=phase, intent=intent
        )
        record, grant = storage_mutation._action(
            context,
            record,
            'dispatch',
            phase=phase,
            intent_hash=record['phases'][phase]['hash'],
        )
        scope = _SwapInvocation(context, record, mutation.owner(record), grant)
        try:
            storage_mutation._fresh_bdm(context, instance.uuid, binding)
            owned = copy.copy(compute)
            owned._storage_mutation_scope = scope
            owned.driver = storage_adapters.driver_for_swap(
                compute.driver, scope
            )
            owned.volume_api = storage_adapters.CinderAPI(
                compute.volume_api, scope
            )
            scope.run_helper(
                lambda: owned._do_swap_volume(
                    context,
                    prepared['old_volume_id'],
                    prepared['new_volume_id'],
                    instance,
                    prepared['new_attachment_id'],
                )
            )
            result = scope.snapshot['phases'][phase]['local_receipts'][
                'bdm_swapped'
            ]['output']
            final_running, observations = storage_mutation._observations(
                compute.driver, instance
            )
            if final_running != running:
                contract.conflict()
            bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
                context, result['save_volume_id'], instance.uuid
            )
            proof = descriptors.disk_replace(
                baseline,
                observations,
                storage_mutation._attachment_source(
                    jsonutils.loads(bdm.connection_info)
                ),
            )
            if proof != result['verification']:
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
                    reason_code='storage_swap_incomplete',
                )
            except Exception:
                pass
            raise
