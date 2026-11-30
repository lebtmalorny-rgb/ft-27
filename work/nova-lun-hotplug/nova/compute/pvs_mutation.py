# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Private PVS producers; public transport selection belongs to rollout."""
import copy

from oslo_concurrency import lockutils
from oslo_utils import uuidutils

from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_repository as repository
from nova.compute import pvs_contract
from nova.compute import instance_actions
import nova.conf
from nova import exception
from nova import objects


def selected_transport(api):
    from nova.compute import device_mutation_wire
    return device_mutation_wire.selected(api, '_pvs_mutation_transport')


def begin(api, context, instance, kind, request):
    version = 2 if kind == 'boot_order_replace' else 1
    repository.require_pvs(context, version)
    transport = selected_transport(api)
    if transport.require_pvs_contract(context, instance.host,
        version) != version:
        raise exception.DeviceMutationUnsupported()
    record, unused = repository.begin(context, uuidutils.generate_uuid(),
        instance_uuid=instance.uuid, project_id=instance.project_id,
        kind=kind, request=request, admitted_host=instance.host,
        initial_owner=dict(role='api', id=uuidutils.generate_uuid(),
                           generation=0, host=nova.conf.CONF.host))
    return record


def action(context, record, method, **kwargs):
    return getattr(repository, method)(context, record['id'],
        expected_revision=record['revision'], owner=mutation.owner(record),
        **kwargs)


def replace_boot(api, context, instance, order):
    record = begin(api, context, instance, 'boot_order_replace',
                   dict(version=2, order=order))
    args = objects.InstanceDeviceMutation.pvs_boot_inputs(
        context, instance.uuid, instance.project_id, order, version=2)
    args['devices'] = [dict(uuid=uuidutils.generate_uuid(), boot_index=index,
                            **device) for index, device in enumerate(order)]
    record = action(context, record, 'seal', phase='boot_order_replace',
                    intent=args)
    record = action(context, record, 'apply_local', phase='boot_order_replace',
                    intent=args)
    result = common.output(record, 'boot_order_replace')
    action(context, record, 'finish', outcome='succeeded', completion=result)
    saved = objects.InstanceBootDeviceList(objects=[objects.InstanceBootDevice(
        context, instance_uuid=instance.uuid, **device)
        for device in result['devices']])
    return saved, result['pending_power_cycle']


def produce_share(api, context, instance, mapping, kind):
    record = begin(api, context, instance, kind, dict(
        version=1, mapping=pvs_contract.mapping_value(mapping)))
    args = record['request']['mapping']
    record = action(context, record, 'seal', phase='share_mapping_prepare',
                    intent=args)
    record = action(
        context,
        record,
        'apply_local',
        phase='share_mapping_prepare',
        intent=args)
    saved = common.output(record, 'share_mapping_prepare')
    mapping.status = saved['status']
    api._record_action_start(context, instance,
        instance_actions.ATTACH_SHARE if kind == 'share_allow' else
        instance_actions.DETACH_SHARE)
    record = action(context, record, 'handoff', next_role='compute',
                    next_host=instance.host, next_step=kind)
    selected_transport(api).execute_pvs_mutation(
        context, instance, record['id'], record['handoff']['generation'], kind)


class _ShareInvocation(mutation._AttachInvocation):
    def __init__(self, context, record, owner, grant):
        super().__init__(context, record, owner, grant)
        self._phase = 'compute_' + record['kind']

    def complete(self, result):
        with self._rpc():
            with self._lock:
                self._ready()
                if not self._settled or self._workers:
                    common.conflict()
                record = copy.deepcopy(self._record)
            try:
                current = repository.complete_pvs_share(self._context,
                    record['id'], expected_revision=record['revision'],
                    owner=self._owner, grant=self._grant, result=result)
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
            return current


def receive(compute, context, instance, token_id, generation, step):
    from nova.share import mutation as shares
    repository.require_pvs(context)
    shares.qualify()
    record = repository.get(context, token_id, instance_uuid=instance.uuid,
                            project_id=instance.project_id)
    if (record['kind'] not in pvs_contract.SHARES or step != record['kind'] or
            record['admitted_host'] != compute.host or
            type(generation) is not int or record['handoff'] != dict(
                generation=generation, to_role='compute', to_host=compute.host,
                next_step=step)):
        common.conflict()
    if record['owner_id'] is not None or record['status'] != 'open':
        return record
    record = repository.claim(context, token_id,
        expected_revision=record['revision'], handoff_generation=generation,
        step=step, receiver=dict(role='compute', id=uuidutils.generate_uuid(),
                                 host=compute.host))
    mapping = objects.ShareMapping(context,
        **common.output(record, 'share_mapping_prepare'))
    mapping.set_access_according_to_protocol()
    with lockutils.lock(mapping.share_id, lock_file_prefix='nova-',
                        external=True):
        instance = objects.Instance.get_by_uuid(context, instance.uuid,
            expected_attrs=['flavor', 'info_cache'])
        if instance.host != compute.host:
            common.conflict()
        references = objects.InstanceDeviceMutation.pvs_share_references(
            context, mapping.share_id, token_id, mapping.uuid)
        if references['unsettled']:
            common.conflict()
        before = shares.find_rule(shares.owned_proxy(context), mapping)
        phase = 'compute_' + step
        args = dict(
            mapping=pvs_contract.mapping_value(mapping),
            access_type=mapping.access_type,
            access_to=mapping.access_to,
            rule_before=before,
            references=references,
            qualification=(
                shares.qualify_final_deny(
                    context, instance, compute.host, mapping
                )
                if step == 'share_deny' and not references['mappings']
                else None
            ),
        )
        record = action(context, record, 'seal', phase=phase, intent=args)
        record, grant = action(
            context, record, 'dispatch', phase=phase,
            intent_hash=record['phases'][phase]['hash'])
        scope = _ShareInvocation(
            context, record, mutation.owner(record), grant)
        owned = copy.copy(compute)
        owned._pvs_mutation_scope = scope
        try:
            method = owned.allow_share if step == 'share_allow' else (
                owned.deny_share)
            from nova.compute import utils as compute_utils
            from nova.objects import fields
            notification = (
                fields.NotificationAction.SHARE_ATTACH
                if step == 'share_allow'
                else fields.NotificationAction.SHARE_DETACH
            )
            compute_utils.notify_about_share_attach_detach(
                context,
                instance,
                instance.host,
                action=notification,
                phase=fields.NotificationPhase.START,
                share_id=mapping.share_id)
            result = scope.run_helper(
                lambda: method(context, instance, mapping))
            record = scope.complete(result)
            record = action(context, record, 'finish', outcome='succeeded',
                            completion=result)
            compute_utils.notify_about_share_attach_detach(context, instance,
                instance.host, action=notification,
                phase=fields.NotificationPhase.END, share_id=mapping.share_id)
            return record
        except BaseException:
            scope.mark_incomplete()
            current = scope.poll()
            if current['phases'][phase]['state'] == 'DISPATCHED':
                action(context, current, 'mark_unknown', grant=grant,
                       reason_code='share_helper_incomplete')
            raise
