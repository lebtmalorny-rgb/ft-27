# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Trusted resource notifications: durable waiting is never effect authority.\
"""

import functools

from oslo_utils import uuidutils

from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_repository as repository
from nova.compute import pvs_mutation
from nova import exception
from nova import objects

NAMES = {'network-vif-deleted': 'network_vif_deleted',
         'volume-extended': 'volume_extended'}
KINDS = frozenset(NAMES.values())


def cell_identity(context, instance):
    mapping = objects.InstanceMapping.get_by_instance_uuid(
        context, instance.uuid)
    host = objects.HostMapping.get_by_host(context, instance.host)
    if mapping.cell_mapping.uuid != host.cell_mapping.uuid:
        common.conflict()
    return mapping.cell_mapping.uuid


def validate_request(kind, request):
    resource = 'port_id' if kind == 'network_vif_deleted' else 'volume_id'
    common.exact(request, ('version', 'name', 'tag', 'status', 'source',
                           'binding', 'target_size', resource))
    if request[resource] != request['tag']:
        common.conflict()
    if (kind not in KINDS or NAMES.get(request['name']) != kind or
            type(request['version']) is not int or request['version'] != 1 or
            request['status'] not in ('completed', 'failed', 'in-progress')):
        common.conflict()
    if request['tag'] is not None and (not isinstance(request['tag'], str) or
            len(request['tag']) > 255):
        common.conflict()
    common.exact(request['source'], ('cell_uuid',
                 'host', 'node', 'compute_id'))
    common.uuid(request['source']['cell_uuid'])
    common.identity(request['source']['host'])
    if kind == 'volume_extended' and request['binding'] is not None:
        if type(request['target_size']
                ) is not int or request['target_size'] < 1:
            common.conflict()
    elif request['target_size'] is not None and (
        kind != 'volume_extended' or
        type(request['target_size']) is not int or
        request['target_size'] < 1
    ):
        common.conflict()
    if request['binding'] is not None and not isinstance(
            request['binding'], dict):
        common.conflict()
    common.canonical(request)


def enqueue(service, context, instance, event):
    repository.require_pvs(context)
    kind = NAMES[event.name]
    size = None
    usable = (event.status == 'completed' and event.tag is not None and
              uuidutils.is_uuid_like(event.tag))
    if kind == 'volume_extended' and usable:
        size = service.volume_api.get(context, event.tag)['size']
    request = dict(
        version=1,
        name=event.name,
        tag=event.tag,
        status=event.status,
        source=dict(
            cell_uuid=cell_identity(
                context,
                instance),
            host=instance.host,
            node=instance.node,
            compute_id=instance.compute_id),
        binding=objects.InstanceDeviceMutation.pvs_event_binding(
            context,
            instance.uuid,
            instance.project_id,
            kind,
            event.tag) if usable else None,
        target_size=size)
    request['port_id' if kind == 'network_vif_deleted' else
            'volume_id'] = event.tag
    return objects.InstanceDeviceMutation.enqueue_pvs_event(context,
        uuidutils.generate_uuid(), instance.uuid, instance.project_id,
        kind, request)


def produce(service, context, instances, events):
    transport = pvs_mutation.selected_transport(service)
    if transport is None:
        return events
    by_uuid = {i.uuid: i for i in instances}
    remaining = []
    for event in events:
        if event.name not in NAMES:
            remaining.append(event)
            continue
        instance = by_uuid[event.instance_uuid]
        if transport.require_pvs_contract(context, instance.host, 1) != 1:
            raise exception.DeviceMutationUnsupported()
        cell_context = instance._context
        record = enqueue(service, cell_context, instance, event)
        # Sending a wakeup is only a hint. The durable WAITING row is recovery.
        transport.wake_pvs_events(cell_context, instance.host, record['id'])
    return remaining


def enqueue_direct(service, context, instance, name, tag):
    event = objects.InstanceExternalEvent(
        context,
        instance_uuid=instance.uuid,
        name=name,
        tag=tag,
        status='completed')
    record = enqueue(service, context, instance, event)
    pvs_mutation.selected_transport(service).wake_pvs_events(
        context, instance.host, record['id']
    )
    return record


def receive(compute, context, instance, token_id):
    repository.require_pvs(context)
    record = repository.get(context, token_id, instance_uuid=instance.uuid,
                            project_id=instance.project_id)
    if record['kind'] not in KINDS or record['admitted_host'] != compute.host:
        common.conflict()
    # Observing anything other than WAITING never reconstructs live authority.
    if record['status'] != 'waiting':
        return record
    record, won = objects.InstanceDeviceMutation.admit_pvs_event(context,
        token_id, record['revision'], dict(id=uuidutils.generate_uuid(),
            host=compute.host), cell_identity(context, instance))
    if not won:
        return record
    try:
        if record['kind'] == 'network_vif_deleted':
            from nova.compute import network_mutation
            return network_mutation.execute_deleted_event(
                compute, context, instance, record)
        from nova.compute import pvs_resize
        return pvs_resize.execute(compute, context, instance, record)
    except (exception.DeviceMutationUnsupported,
            exception.DeviceMutationConflict) as exc:
        from nova.compute import device_mutation as mutation
        current = repository.get(
            context,
            token_id,
            instance_uuid=instance.uuid,
            project_id=instance.project_id)
        if current['status'] == 'open' and all(
            p['state'] == 'NOT_SENT' for p in current['phases'].values()
        ):
            reason = (
                'pvs_event_unsupported'
                if
                isinstance(exc, exception.DeviceMutationUnsupported) else
                'pvs_event_preflight_conflict')
            repository._action(
                context,
                token_id,
                'hold_pvs_event',
                expected_revision=current['revision'],
                owner=mutation.owner(current),
                reason_code=reason,
            )
        raise


def process_pending(compute, context):
    ("Only WAITING admission and existing receipt observation, "
     "never replay.")
    from oslo_log import log
    from nova.compute import device_mutation as mutation
    for record in objects.InstanceDeviceMutation.list_pvs_events(context,
                                                                 compute.host):
        try:
            instance = objects.Instance.get_by_uuid(
                context, record['instance_uuid'])
            if record['status'] == 'waiting':
                receive(compute, context, instance, record['id'])
            elif (
                record['status'] == 'open' and
                record['owner_host'] == compute.host and
                record['phases'] and
                all(
                    p['state'] == 'CONFIRMED'
                    for p in record['phases'].values()
                )
            ):
                phase = 'compute_' + record['kind']
                repository.finish(
                    context,
                    record['id'],
                    expected_revision=record['revision'],
                    owner=mutation.owner(record),
                    outcome='succeeded',
                    completion=common.output(
                        record,
                        phase))
        except Exception:
            # Keep the exact retained state; continue observing other rows.
            log.getLogger(__name__).exception(
                'PVS event remains pending: %s', record['id'])


def capture_extension(function):
    """Persist direct selected notifications before legacy execution logging.

    Existing action decorators belong to admitted execution. A direct worker
    notification may not yet have an InstanceAction and must first be durable.
    """
    @functools.wraps(function)
    def wrapped(compute, context, instance, extended_volume_id):
        if (pvs_mutation.selected_transport(compute) is not None and
                getattr(compute, '_pvs_resize_scope', None) is None):
            return enqueue_direct(compute, context, instance,
                                  'volume-extended', extended_volume_id)
        if getattr(compute, '_pvs_resize_scope', None) is None:
            from nova.compute import storage_mutation
            storage_mutation.reject_untracked(context, instance.uuid)
        return function(compute, context, instance, extended_volume_id)
    return wrapped
