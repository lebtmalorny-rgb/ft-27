# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

from oslo_serialization import jsonutils
from oslo_utils import timeutils

from nova.compute import device_mutation_contract as common
from nova.compute import pvs_events
from nova.compute import network_contract
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import models


@db.pick_context_manager_reader
def binding(context, instance_uuid, project_id, kind, tag):
    journal._scope(context, instance_uuid, project_id)
    if kind == 'volume_extended':
        rows = context.session.query(models.BlockDeviceMapping).filter_by(
            instance_uuid=instance_uuid, volume_id=tag, deleted=0).all()
        if len(rows) > 1:
            common.conflict()
        if not rows:
            return None
        value = storage_contract.bdm_binding(rows[0])
        # Capacity is re-observed at admission/seal, not resource identity.
        # This lets a later larger notification follow a completed extension
        # while UUID/attachment/CI/frontend binding remain immutable.
        value.pop('volume_size')
        return value
    if kind != 'network_vif_deleted':
        common.conflict()
    row = context.session.query(models.InstanceInfoCache).filter_by(
        instance_uuid=instance_uuid, deleted=0).first()
    cache = jsonutils.loads(row.network_info or '[]') if row else []
    matches = [v for v in cache if v['id'] == tag]
    if len(matches) > 1:
        common.conflict()
    vif = context.session.query(models.VirtualInterface).filter_by(
        instance_uuid=instance_uuid, uuid=tag, deleted=0).first()
    cached = matches[0] if matches else None
    port = _deleted_port(context, instance_uuid, tag, cached)
    return dict(cache=cached, port=port,
        vif=({k: getattr(vif, k) for k in ('uuid', 'address', 'network_id',
                                          'instance_uuid', 'tag')}
             if vif is not None else None))


@db.pick_context_manager_writer
def enqueue(context, token_id, instance_uuid, project_id, kind, request):
    if not context.is_admin:
        common.conflict()
    pvs_events.validate_request(kind, request)
    instance = journal.instance_barrier(context, instance_uuid,
                                        project_id=project_id)
    journal._topology(context, instance_uuid)
    rows = journal._open(context, instance_uuid, include_waiting=True)
    source = request['source']
    if any(source[k] != getattr(instance, k)
           for k in ('host', 'node', 'compute_id')):
        common.conflict()
    if request['binding'] is not None and binding(
            context,
            instance_uuid,
            project_id,
            kind,
            request['tag']) != request['binding']:
        common.conflict()
    normalized = common.canonical(request)
    for row in rows:
        if row.kind == kind and row.request == normalized:
            return journal._dict(row)
    row = models.InstanceDeviceMutation(
        id=token_id,
        instance_uuid=instance_uuid,
        project_id=project_id,
        kind=kind,
        flow_version=1,
        request=normalized,
        request_hash=common.digest(request),
        admitted_host=source['host'],
        admission_generation=instance.device_admission_generation,
        revision=0,
        owner_generation=0,
        owner_role=None,
        owner_id=None,
        owner_host=None,
        status='waiting',
        phases='{}',
        phase_results='{}',
        action_receipts='{}')
    context.session.add(row)
    context.session.flush()
    return journal._dict(row)


@db.pick_context_manager_writer
def admit(context, token_id, expected_revision, receiver, cell_uuid):
    snapshot = journal._row(context, token_id)
    instance = journal.instance_barrier(context, snapshot.instance_uuid,
                                        project_id=snapshot.project_id)
    topology = journal._topology(context, instance.uuid)
    rows = journal._open(context, instance.uuid, include_waiting=True)
    row = next((r for r in rows if r.id == token_id), None)
    if row is None:
        return journal._dict(snapshot), False
    if row.status != 'waiting':
        return journal._dict(row), False
    if row.revision != expected_revision or row.kind not in pvs_events.KINDS:
        common.conflict()
    common.exact(receiver, ('id', 'host'))
    common.uuid(receiver['id'])
    request = jsonutils.loads(row.request)
    source = request['source']
    if (
        source['cell_uuid'] != cell_uuid or
        receiver['host'] != source['host'] or
        any(
            source[k] != getattr(instance, k)
            for k in ('host', 'node', 'compute_id')
        )
    ):
        return journal._cas(
            context, row,
            dict(
                status='stale', reason_code='event_source_changed',
                closed_at=timeutils.utcnow())), False
    admitted = [r for r in rows if r.id != row.id and r.status != 'waiting']
    if ((topology and topology.active_operation_id) or
            (admitted and topology is not None) or
            any(journal.pvs_resource_conflict(row.kind, request,
                journal._dict(other)) for other in admitted) or
            instance.task_state is not None or
            instance.vm_state not in ('active', 'stopped')):
        return journal._dict(row), False
    if request['status'] != 'completed' or request['binding'] is None or (
            binding(context, instance.uuid, instance.project_id, row.kind,
                    request['tag']) != request['binding']):
        return journal._cas(
            context, row,
            dict(
                status='stale', reason_code='event_resource_changed',
                closed_at=timeutils.utcnow())), False
    return journal._cas(context, row, dict(status='open', owner_role='compute',
        owner_host=receiver['host'], owner_id=receiver['id'],
        owner_generation=row.owner_generation + 1)), True


def _deleted_port(context, instance_uuid, tag, cached):
    if cached is None:
        return None
    # A completed typed attach receipt preserves the former Neutron projection,
    # including resource quantities absent from the legacy info cache.
    rows = context.session.query(
        models.InstanceDeviceMutation).filter_by(
        instance_uuid=instance_uuid,
        kind='interface_attach',
        status='succeeded').order_by(
            models.InstanceDeviceMutation.created_at.desc()).all()
    for row in rows:
        saved = jsonutils.loads(row.phase_results).get(
            'compute_interface_attach')
        if saved and saved['output']['change']['port']['id'] == tag:
            port = saved['output']['change']['port']
            if (port['mac'] == cached['address'] and
                    port['network_id'] == cached['network']['id'] and
                    port['vnic_type'] == cached['vnic_type'] and
                    port['profile'] == (cached.get('profile') or {})):
                return port
            break
    # Older ordinary unallocated ports have sufficient local identity. A QoS
    # allocation without retained exact request quantities is not releasable.
    profile = cached.get('profile') or {}
    if profile.get('allocation'):
        return None
    port = dict(
        id=tag,
        network_id=cached['network']['id'],
        mac=cached['address'],
        vnic_type=cached['vnic_type'],
        host='',
        allocation=None,
        profile=profile,
        resource_request={},
        device_id=instance_uuid,
        fixed_ips=[])
    network_contract.validate_port(port)
    return port


@db.pick_context_manager_writer
def complete_extension(
        context,
        token_id,
        *,
        expected_revision,
        owner,
        grant,
        result):
    from nova.compute import pvs_resize
    row, topology, instance = journal._locked(context, token_id,
        expected_revision, owner=owner)
    record = journal._dict(row)
    phase, state = journal._grant(record, grant)
    if record['kind'] != 'volume_extended':
        common.conflict()
    pvs_resize.validate_result(record, phase, result)
    binding = record['phases']['compute_volume_extended']['intent'][
        'arguments'
    ]['binding']
    bdm = journal._storage_binding(context, instance.uuid, binding)
    bdm.volume_size = record['request']['target_size']
    context.session.flush()
    return journal._cas(
        context, row, journal._result(
            record, phase, result, grant))


def check_extension(context, record, instance):
    expected = dict(record['phases']['compute_volume_extended']['intent'][
        'arguments']['binding'], volume_size=record['request']['target_size'])
    journal._storage_binding(context, instance.uuid, expected)


@db.pick_context_manager_reader
def list_pending(context, host):
    if not context.is_admin:
        common.conflict()
    return [journal._dict(row) for row in context.session.query(
        models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.admitted_host == host,
            models.InstanceDeviceMutation.closed_at.is_(None),
            models.InstanceDeviceMutation.kind.in_(pvs_events.KINDS)).order_by(
                models.InstanceDeviceMutation.created_at,
                models.InstanceDeviceMutation.id).all()]


@db.pick_context_manager_reader
def history(context, instance_uuid, project_id, limit=100, after_id=None):
    """Bounded UUID-keyset discovery, including closed stale event records.

    Continue with after_id=last returned id; an empty page ends the scan.
    This is observation, not a stable snapshot or execution authority.
    """
    journal._scope(context, instance_uuid, project_id)
    if type(limit) is not int or not 1 <= limit <= 1000:
        common.conflict()
    query = context.session.query(models.InstanceDeviceMutation).filter(
        models.InstanceDeviceMutation.instance_uuid == instance_uuid,
        models.InstanceDeviceMutation.project_id == project_id,
        models.InstanceDeviceMutation.kind.in_(pvs_events.KINDS))
    if after_id is not None:
        common.uuid(after_id)
        if query.filter(models.InstanceDeviceMutation.id ==
                        after_id).first() is None:
            common.conflict()
        query = query.filter(models.InstanceDeviceMutation.id > after_id)
    return [journal._dict(row) for row in query.order_by(
        models.InstanceDeviceMutation.id).limit(limit).all()]


@db.pick_context_manager_writer
def hold(context, token_id, *, expected_revision, owner, reason_code):
    """Inspectable no-effect refusal; cannot rewrite dispatched evidence."""
    row, topology, instance = journal._locked(context, token_id,
        expected_revision, owner=owner)
    record = journal._dict(row)
    if (row.kind not in pvs_events.KINDS or reason_code not in
            ('pvs_event_unsupported', 'pvs_event_preflight_conflict') or
            any(p['state'] != 'NOT_SENT' for p in record['phases'].values())):
        common.conflict()
    return journal._cas(context, row, dict(status='needs_reconciliation',
                                           reason_code=reason_code))
