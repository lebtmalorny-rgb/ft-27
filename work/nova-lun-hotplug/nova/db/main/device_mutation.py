# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Cell-only device admission and receipts. No native effects or callbacks.

Every writer takes the real instance write barrier before topology and token
rows. The instance counter serializes decisions; it never revokes a token.
Effect authority is the token's independent exact owner/generation/revision.
"""
import copy
import datetime

from oslo_db import exception as db_exc
from oslo_serialization import jsonutils
from oslo_utils import timeutils
from oslo_utils import uuidutils
from sqlalchemy import exc as sa_exc

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_contract
from nova.compute import local_power_contract
from nova.compute import pvs_contract
from nova.db.main import api as db
from nova.db.main import models
from nova import exception

JSON_FIELDS = frozenset(('request', 'handoff', 'phases', 'phase_results',
                         'action_receipts'))
conflict = contract.conflict


def _dict(row):
    result = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    for key in JSON_FIELDS:
        if result[key] is not None:
            result[key] = jsonutils.loads(result[key])
    return result


def _scope(context, instance_uuid, project_id):
    if not context.is_admin and context.project_id != project_id:
        conflict()


def _row(context, token_id):
    row = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=token_id).populate_existing().first()
    if row is None:
        raise exception.DeviceMutationNotFound(resource_id=token_id)
    _scope(context, row.instance_uuid, row.project_id)
    return row


def instance_barrier(context, instance_uuid, *, project_id=None,
                     predicates=None, local_power_before=False):
    """Caller owns writer transaction. A losing write must roll it ALL back.

    In particular SQLite BUSY/SNAPSHOT propagates, never counts as admission.
    Existing decorated callers may retry deadlocks with a fresh transaction.
    No stale identity-map state is authoritative here.
    """
    query = context.session.query(models.Instance).filter_by(
        uuid=instance_uuid, deleted=0).populate_existing()
    if local_power_before:
        # Capture takes topology locks before the counter CAS. Acquire the
        # instance lock first, retaining the original counter/task before-image
        # and the generic branch's existing CAS-first ordering.
        query = query.with_for_update()
    instance = query.first()
    if instance is None:
        raise exception.InstanceNotFound(instance_id=instance_uuid)
    _scope(context, instance_uuid, instance.project_id)
    if project_id is not None and instance.project_id != project_id:
        conflict()
    before = None
    if local_power_before:
        from nova.db.main import local_power
        before = local_power.capture(
            context, instance, _topology(context, instance_uuid))
    generation = instance.device_admission_generation
    filters = dict(uuid=instance_uuid, deleted=0,
                   project_id=instance.project_id,
                   device_admission_generation=generation)
    filters.update(predicates or {})
    try:
        count = context.session.query(models.Instance).filter_by(
            **filters).update(
                {'device_admission_generation': generation + 1,
                 'updated_at': models.Instance.updated_at},
                synchronize_session=False)
    except sa_exc.OperationalError as error:
        # A stale SQLite snapshot cannot be upgraded to a writer. The caller's
        # transaction must roll back; never proceed using its earlier reads.
        if getattr(error.orig, 'sqlite_errorcode', 0) & 255 in (5, 6):
            raise exception.DeviceMutationConflict() from error
        raise
    if count != 1:
        conflict()
    context.session.refresh(instance)
    return (instance, before) if local_power_before else instance


def _topology(context, instance_uuid):
    return context.session.query(models.InstanceLunTopology).filter_by(
        instance_uuid=instance_uuid).populate_existing().with_for_update(
        ).first()


def _open(context, instance_uuid, include_waiting=False):
    query = context.session.query(models.InstanceDeviceMutation).filter_by(
        instance_uuid=instance_uuid, closed_at=None)
    if not include_waiting:
        query = query.filter(models.InstanceDeviceMutation.status != 'waiting')
    return query.order_by(models.InstanceDeviceMutation.id).populate_existing(
        ).with_for_update().all()


def check_lun_admission(context, instance_uuid):
    """Called only after the instance barrier and topology lock."""
    if _open(context, instance_uuid, include_waiting=True):
        raise exception.LunHotplugConflict()


def guard_instance_write(context, instance_uuid, values=None):
    """Backstop for actual lifecycle/hardware writes and destruction.

    Unmanaged ordinary tokens do not prohibit lifecycle. Instead its actual
    transition permanently invalidates their future effect authority, even if
    host/task/vm state later returns to the same values (ABA).
    """
    instance = instance_barrier(context, instance_uuid)
    if values is not None and not any(
            getattr(instance, k) != v for k, v in values.items()
            if k in contract.PROTECTED_INSTANCE_FIELDS):
        return
    _invalidate(context, _guard_instance_owner(context, instance_uuid))


def _guard_instance_owner(context, instance_uuid):
    topology = _topology(context, instance_uuid)
    rows = _open(context, instance_uuid, include_waiting=True)
    active = [r for r in rows if r.status != 'waiting']
    if ((topology and topology.active_operation_id) or
            any(topology is not None or
                r.kind in local_power_contract.KINDS or
                r.kind == 'lun_adopt' or
                r.kind.startswith('startup_')
                for r in active)):
        conflict()
    return rows


def _invalidate(context, rows):
    for row in rows:
        if row.status == 'waiting':
            _cas(context, row, {'status': 'stale',
                'closed_at': timeutils.utcnow(),
                'reason_code': 'instance_state_changed'})
        elif row.status != 'revoked':
            _cas(context, row, {'status': 'needs_reconciliation',
                                'reason_code': 'instance_state_changed'})


def guard_metadata_write(context, instance_uuid, value, *, delete=True):
    """ImageMeta consumes image_* properties, including non-hw firmware data.

    Compare only after the barrier; a pre-barrier equality check could become
    stale while another owner is admitted. Unchanged image values and unrelated
    observational keys remain writable, including delete=False merges.
    """
    if value is None:
        return
    old = db.instance_system_metadata_get(context, instance_uuid)
    keys = set(old) | set(value)
    hardware = {k for k in keys if k.startswith(('image_', 'hw_'))}
    if not hardware and not delete:
        return
    instance_barrier(context, instance_uuid)
    old = db.instance_system_metadata_get(context, instance_uuid)
    updated = value if delete else dict(old, **value)
    hardware |= {k for k in old if k.startswith(('image_', 'hw_'))}
    if any(old.get(k) != updated.get(k) for k in hardware):
        _invalidate(context, _guard_instance_owner(context, instance_uuid))


def _owner(record):
    return dict(role=record['owner_role'], id=record['owner_id'],
                generation=record['owner_generation'],
                host=record['owner_host'])


def _validate_owner(record, owner, active=True):
    if (not isinstance(owner, dict) or
            type(owner.get('generation')) is not int or
            owner != _owner(record) or (active and not record['owner_id'])):
        conflict()


def _state(row, instance):
    if local_power_contract.selected(row.kind, row.flow_version):
        from nova.db.main import local_power
        return local_power.check_state(row, instance)
    expected_task = 'powering-off' if row.kind == 'lifecycle_stop' else None
    states = (('active',) if row.kind in ('lifecycle_stop', 'lun_adopt') else
              ('active', 'paused', 'stopped', 'resized', 'soft-delete',
               'shelved'))
    if row.kind in ('boot_order_replace', 'volume_extended',
                    'network_vif_deleted'):
        states = ('active', 'stopped')
    if row.kind in pvs_contract.SHARES:
        states = ('stopped',) if row.kind == 'share_allow' else (
            'stopped', 'error')
    if row.kind in storage_contract.OFFLOADED:
        states = ('shelved_offloaded',)
    if row.kind == 'volume_attributes':
        states += ('shelved_offloaded',)
    if row.kind in ('volume_snapshot_create', 'volume_snapshot_delete'):
        states += (instance.vm_state,)
    if (instance.project_id != row.project_id or
            instance.host != row.admitted_host or
            instance.task_state != expected_task or instance.vm_state not in
            states):
        conflict()


def _storage_binding(context, instance_uuid, binding):
    from nova.compute import storage_contract
    rows = context.session.query(models.BlockDeviceMapping).filter_by(
        instance_uuid=instance_uuid, uuid=binding['uuid'], deleted=0
        ).populate_existing().all()
    if (len(rows) != 1 or storage_contract.bdm_binding(rows[0]) != binding or
            binding['instance_uuid'] != instance_uuid):
        conflict()
    return rows[0]


def _locked(context, token_id, expected_revision, *, owner=None,
            require_owner=True, check_state=True, allow_invalidated=False):
    if type(expected_revision) is not int or expected_revision < 0:
        conflict()
    snapshot = _row(context, token_id)
    instance = instance_barrier(context, snapshot.instance_uuid,
                                project_id=snapshot.project_id)
    topology = _topology(context, snapshot.instance_uuid)
    rows = _open(context, snapshot.instance_uuid)
    row = next((r for r in rows if r.id == token_id), None)
    statuses = ('open', 'needs_reconciliation') if allow_invalidated else (
        'open',)
    if (row is None or row.revision != expected_revision or
            row.status not in statuses or
            (topology and topology.active_operation_id)):
        conflict()
    if check_state:
        _state(row, instance)
    if require_owner:
        _validate_owner(_dict(row), owner)
    return row, topology, instance


def _cas(context, row, changes):
    updates = dict(changes, revision=row.revision + 1,
                   updated_at=timeutils.utcnow())
    for key in JSON_FIELDS.intersection(updates):
        if updates[key] is not None:
            updates[key] = contract.canonical(updates[key])
    count = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=row.id, revision=row.revision,
        owner_generation=row.owner_generation).update(
            updates, synchronize_session=False)
    if count != 1:
        conflict()
    context.session.refresh(row)
    return _dict(row)


def _no_inflight(record):
    if any(p['state'] in ('DISPATCHED', 'UNKNOWN')
           for p in record['phases'].values()):
        conflict()


@db.pick_context_manager_reader
def get(context, token_id, *, instance_uuid, project_id):
    _scope(context, instance_uuid, project_id)
    row = _row(context, token_id)
    if (row.instance_uuid, row.project_id) != (instance_uuid, project_id):
        conflict()
    return _dict(row)


@db.pick_context_manager_reader
def list_open(context, *, instance_uuid, project_id, limit=100, after_id=None):
    _scope(context, instance_uuid, project_id)
    if type(limit) is not int or not 1 <= limit <= 1000:
        conflict()
    query = context.session.query(models.InstanceDeviceMutation).filter_by(
        instance_uuid=instance_uuid, project_id=project_id)
    if after_id is not None:
        contract.uuid(after_id)
        if query.filter_by(id=after_id).first() is None:
            conflict()
        query = query.filter(models.InstanceDeviceMutation.id > after_id)
    return [_dict(row) for row in query.filter_by(closed_at=None).order_by(
        models.InstanceDeviceMutation.id).limit(limit).all()]


@db.pick_context_manager_reader
def get_event(context, token_id, host):
    if not context.is_admin:
        raise exception.AdminRequired()
    contract.uuid(token_id)
    from nova.compute import pvs_events
    row = _row(context, token_id)
    if row.admitted_host != host or row.kind not in pvs_events.KINDS:
        conflict()
    return _dict(row)


def ordinary_nvme_pending(context, instance_uuid, *, project_id=None):
    """Current finite classification; caller owns a closed read transaction."""
    from nova.compute import ordinary_md_reservations
    contract.uuid(instance_uuid)
    marker = None
    while True:
        selected = context.session.query(models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.instance_uuid == instance_uuid,
            models.InstanceDeviceMutation.kind.in_(ordinary_md_reservations.KINDS))
        if marker is not None:
            selected = selected.filter(models.InstanceDeviceMutation.id > marker)
        rows = selected.order_by(models.InstanceDeviceMutation.id).limit(100).with_for_update().populate_existing().all()
        if not rows:
            return False
        for row in rows:
            if project_id is not None and row.project_id != project_id:
                raise exception.OrdinaryNVMeConsumerIncomplete()
            if ordinary_md_reservations.pending(_dict(row)):
                return True
        marker = rows[-1].id


@db.pick_context_manager_writer
def require_legacy_unprotected(context, instance_uuid):
    # Closed current classification only; no later Service/Instance acquisition,
    # publication or native work. This is not lifetime admission or fencing.
    try:
        if ordinary_nvme_pending(context, instance_uuid):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        blocked = context.session.query(models.InstanceDeviceMutation).filter_by(
            instance_uuid=instance_uuid, closed_at=None).first() is not None
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None
    if blocked:
        conflict()
    return True


def pvs_resource_conflict(kind, request, other):
    """Compare fixed PVS claims against an admitted ordinary record.

    Existing ordinary network candidates still arbitrate at claim_ports/seal.
    This adds no claim or executable authority to a WAITING event. Unresolved
    network candidates are not evidence that two port operations are disjoint.
    """
    from nova.compute import network_contract
    wide = {'boot_order_replace', 'lun_adopt'} | local_power_contract.KINDS
    if kind in wide or other['kind'] in wide:
        return True
    pvs = pvs_contract.SHARES | {'volume_extended', 'network_vif_deleted'}
    if kind not in pvs and other['kind'] not in pvs:
        return False
    incoming_volumes = {request.get(k) for k in ('volume_id', 'new_volume_id')}
    other_volumes = {other['request'].get(k)
                     for k in ('volume_id', 'new_volume_id')}
    if (incoming_volumes - {None}).intersection(other_volumes):
        return True
    if kind in pvs_contract.SHARES and other['kind'] in pvs_contract.SHARES:
        return (
            request['mapping']['share_id'] ==
            other['request']['mapping']['share_id']
        )
    if (
        kind in network_contract.KINDS and
        other['kind'] in network_contract.KINDS
    ):
        incoming = ({request['port_id']} if request.get('port_id') else None)
        sealed = [state['intent']['arguments']['ports']
                  for state in other['phases'].values()
                  if 'ports' in state['intent']['arguments']]
        # A fixed-IP helper may own every candidate in its sealed list.
        taken = ({port['id'] for ports in sealed for port in ports}
                 if sealed else ({other['request']['port_id']}
                                 if other['request'].get('port_id') else None))
        return (incoming is None or not taken or
                bool(incoming.intersection(taken)))
    return False


@db.pick_context_manager_writer
def begin(
    context,
    token_id,
    *,
    instance_uuid,
    project_id,
    kind,
    request,
    admitted_host,
    initial_owner,
):
    from nova.compute import pvs_events
    if kind in pvs_events.KINDS:
        raise exception.DeviceMutationUnsupported()
    if kind == 'lun_adopt' and not context.is_admin:
        raise exception.AdminRequired()
    _scope(context, instance_uuid, project_id)
    contract.uuid(token_id)
    contract.uuid(instance_uuid)
    normalized = contract.canonical(request)
    existing = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=token_id).populate_existing().first()
    if existing:
        if (existing.instance_uuid, existing.project_id, existing.kind,
                existing.request) != (instance_uuid, project_id, kind,
                                      normalized):
            conflict()
        if local_power_contract.selected(kind, request.get('version')):
            saved = _dict(existing)
            if (admitted_host != saved['admitted_host'] or
                    contract.canonical(initial_owner) != contract.canonical(
                        saved['action_receipts'][
                            'local_power']['initial_owner'])):
                conflict()
        return _dict(existing), True
    contract.request(kind, request)
    if kind in storage_contract.OFFLOADED:
        if admitted_host is not None:
            conflict()
    elif kind == 'volume_attributes' and admitted_host is None:
        pass
    else:
        contract.identity(admitted_host)
    contract.exact(initial_owner, ('role', 'id', 'generation', 'host'))
    if (initial_owner['role'] != 'api' or
            type(initial_owner['generation']) is not int or
            initial_owner['generation'] != 0):
        conflict()
    contract.identity(initial_owner['id'])
    contract.identity(initial_owner['host'])
    from nova.db.main import lun_source_cleanup
    volumes = (request.get('volume_id'), request.get('new_volume_id'))
    if admitted_host is not None and any(volumes):
        lun_source_cleanup.publication_barrier(context, admitted_host)
    local_power_before = local_power_contract.selected(
        kind, request['version'])
    if local_power_before:
        from nova.db.main import local_power
        local_power.publication_barrier(context, admitted_host)
    instance = instance_barrier(context, instance_uuid, project_id=project_id,
                                predicates={'host': admitted_host,
                                            'task_state': None},
                                local_power_before=local_power_before)
    if local_power_before:
        instance, power_snapshot = instance
        power_snapshot['initial_owner'] = copy.deepcopy(initial_owner)
    lun_source_cleanup.admission_barrier(context, admitted_host, volumes,
        [request['binding']] if 'binding' in request else [])
    states = (('active',) if kind in ('lifecycle_stop', 'lun_adopt') else
              ('active', 'paused', 'stopped', 'resized', 'soft-delete',
               'shelved'))
    if kind in storage_contract.OFFLOADED:
        states = ('shelved_offloaded',)
    if kind == 'volume_attributes':
        states += ('shelved_offloaded',)
    if kind in ('volume_snapshot_create', 'volume_snapshot_delete'):
        states += (instance.vm_state,)
    if kind == 'boot_order_replace':
        states = ('active', 'stopped')
    if kind in pvs_contract.SHARES:
        states = ('stopped',) if kind == 'share_allow' else (
            'stopped', 'error')
    if local_power_contract.selected(kind, request['version']):
        states = local_power_contract.STATES[kind]
    if instance.vm_state not in states:
        conflict()
    if kind in ('volume_snapshot_create', 'volume_snapshot_delete',
                'volume_swap', 'volume_attributes', 'volume_detach',
                'volume_detach_offloaded',
        'volume_attach_legacy',
                'volume_attach_legacy_offloaded'):
        _storage_binding(context, instance_uuid, request['binding'])
    topology = _topology(context, instance_uuid)
    rows = _open(context, instance_uuid, include_waiting=kind == 'lun_adopt')
    # Recheck after the barrier for databases with read-committed isolation.
    existing = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=token_id).populate_existing().first()
    if existing:
        # Roll back the counter too; a retry uses the read-only replay path.
        conflict()
    if (topology and topology.active_operation_id) or (rows and (
            topology is not None or kind in local_power_contract.KINDS or
            kind == 'lun_adopt' or
            any(r.kind in local_power_contract.KINDS or
                r.kind == 'lun_adopt' or r.kind.startswith('startup_')
                for r in rows))):
        conflict()
    if any(pvs_resource_conflict(kind, request, _dict(row)) for row in rows):
        conflict()
    volumes = {request.get(key) for key in ('volume_id', 'new_volume_id')}
    volumes.discard(None)
    if any(volumes.intersection(jsonutils.loads(row.request).get(key)
            for key in ('volume_id', 'new_volume_id')) for row in rows):
        # Distinct unmanaged volumes remain independent; replacement reserves
        # both its old and candidate identities against other ordinary work.
        conflict()
    receipts = {}
    if local_power_contract.selected(kind, request['version']):
        receipts['local_power'] = power_snapshot
        instance.task_state = local_power_contract.TASKS[kind]
    elif kind == 'lifecycle_stop':
        instance.task_state = 'powering-off'
    if kind == 'lun_adopt':
        from nova.db.main import lun_adoption
        receipts = lun_adoption.admitted(context, instance, topology, request)
    row = models.InstanceDeviceMutation(
        id=token_id, instance_uuid=instance_uuid, project_id=project_id,
        kind=kind, flow_version=request['version'], request=normalized,
        request_hash=contract.digest(request), admitted_host=admitted_host,
        admission_generation=instance.device_admission_generation,
        revision=0, owner_generation=0, owner_role='api',
        owner_id=initial_owner['id'], owner_host=initial_owner['host'],
        status='open', phases='{}', phase_results='{}',
        action_receipts=contract.canonical(receipts))
    context.session.add(row)
    try:
        context.session.flush()
    except db_exc.DBDuplicateEntry:
        conflict()
    return _dict(row), False


@db.pick_context_manager_writer
def handoff(context, token_id, *, expected_revision, owner, next_role,
            next_host, next_step):
    row, topology, instance = _locked(context, token_id, expected_revision,
                                      owner=owner)
    record = _dict(row)
    _no_inflight(record)
    contract.handoff(record, next_role, next_step)
    contract.identity(next_host)
    if next_role == 'compute' and next_host != row.admitted_host:
        conflict()
    generation = row.owner_generation + 1
    hand = dict(generation=generation, to_role=next_role,
                to_host=next_host, next_step=next_step)
    if row.flow_version == 2 and next_step == 'reserve_bdm':
        hand['return_host'] = row.owner_host
    if row.flow_version == 2 and next_step == 'reserve_attachment':
        if next_host != record['handoff']['return_host']:
            conflict()
    return _cas(context, row, dict(
        owner_generation=generation, owner_role=None, owner_id=None,
        owner_host=None, handoff=hand))


@db.pick_context_manager_writer
def claim(context, token_id, *, expected_revision, handoff_generation,
          step, receiver):
    row, topology, instance = _locked(context, token_id, expected_revision,
                                      require_owner=False)
    record = _dict(row)
    hand = record['handoff']
    contract.exact(receiver, ('role', 'id', 'host'))
    contract.identity(receiver['id'])
    expected = dict(generation=handoff_generation,
                    to_role=receiver['role'], to_host=receiver['host'],
                    next_step=step)
    if row.flow_version == 2 and step == 'reserve_bdm' and hand:
        contract.identity(hand.get('return_host'))
        expected['return_host'] = hand['return_host']
    if (type(handoff_generation) is not int or record['owner_id'] or
            not hand or hand != expected):
        conflict()
    return _cas(context, row, dict(owner_role=receiver['role'],
                                  owner_id=receiver['id'],
                                  owner_host=receiver['host']))


def _phase_authority(record, name):
    if local_power_contract.selected(record['kind'], record['flow_version']):
        conflict()  # Admission is not a native or local-write grant.
    role, local, predecessors = contract.phase(record['kind'], name)
    if record['owner_role'] != role:
        conflict()
    _no_inflight(record)
    for predecessor in predecessors:
        contract.output(record, predecessor)
    return local, predecessors


@db.pick_context_manager_writer
def seal(context, token_id, *, expected_revision, owner, phase, intent):
    # Only the fixed serving/history publisher can introduce this new mode.
    # A serializable caller flag must never substitute for its current reads.
    if isinstance(intent, dict) and ({'frontend', 'frontend_metadata', 'ordinary_incoming'} & set(intent) or
            isinstance(intent.get('ordinary_nfs_mount'), dict) and intent['ordinary_nfs_mount'].get('version') in (2, 3)):
        conflict()
    return _seal(context, token_id, expected_revision=expected_revision,
                 owner=owner, phase=phase, intent=intent)


def _seal(context, token_id, *, expected_revision, owner, phase, intent,
          locked=None):
    row, topology, instance = (locked if locked is not None else
        _locked(context, token_id, expected_revision, owner=owner))
    record = _dict(row)
    local, predecessors = _phase_authority(record, phase)
    contract.validate_intent(record, phase, intent)
    if row.kind == 'boot_order_replace' and row.flow_version == 2:
        from nova.db.main import pvs_mutation
        pvs_mutation.check_boot(context, record, instance, intent)
    from nova.compute import network_contract
    if row.kind in network_contract.KINDS:
        from nova.db.main import network_mutation
        network_mutation.check_baseline(topology, instance, intent['baseline'])
        if intent['node'] != instance.node:
            conflict()
        network_mutation.claim_ports(context, record, intent)
    if row.kind == 'volume_extended':
        _storage_binding(context, row.instance_uuid, intent['binding'])
        _check_baseline(topology, instance, intent['baseline'],
                        allow_observed_scopes=True)
    if row.kind in ('volume_snapshot_create', 'volume_snapshot_delete'):
        _storage_binding(context, row.instance_uuid,
                         record['request']['binding'])
        _check_baseline(topology, instance, intent['baseline']['before'],
                        allow_observed_scopes=True)
    if row.kind == 'volume_swap':
        from nova.compute import storage_update_contract as updates
        _storage_binding(context, row.instance_uuid,
            record['request']['binding'] if phase == 'attributes' else
            updates.after_attributes(record))
        if phase == 'compute_volume_swap':
            _check_baseline(topology, instance, intent['baseline']['before'])
    if row.kind in storage_contract.OFFLOADED and phase.startswith(
        'offloaded_'):
        _storage_binding(context, row.instance_uuid, intent['binding'])
        if intent.get('metadata_mode') == 'disk_target_v1' and topology:
            conflict()
    if row.kind == 'volume_detach':
        _storage_binding(context, row.instance_uuid,
                         record['request']['binding'])
        if phase == 'compute_volume_detach':
            _check_baseline(topology, instance, intent['baseline'])
    if contract.verified_attach(record, phase):
        _check_baseline(topology, instance, intent['baseline'])
        bdm = _attach_bdm(context, record, intent)
        if contract.canonical(_bdm_state(bdm)) != contract.canonical(
                intent['bdm_before']):
            conflict()
    envelope = dict(version=1, kind=row.kind, token_id=row.id,
                    request_hash=row.request_hash, phase=phase,
                    topology_revision=topology.revision if topology else None,
                    predecessors={p: record['phase_results'][p]['output_hash']
                                  for p in predecessors}, arguments=intent)
    phases = record['phases']
    if phase in phases:
        if phases[phase]['intent'] != envelope:
            conflict()
        return record
    phases[phase] = dict(state='NOT_SENT', intent=envelope,
                         hash=contract.digest(envelope), grant=None)
    return _cas(context, row, {'phases': phases})


def _sealed(record, phase, topology):
    local, unused = _phase_authority(record, phase)
    state = record['phases'].get(phase)
    if (not state or state['state'] != 'NOT_SENT' or
            state['hash'] != contract.digest(state['intent']) or
            state['intent']['topology_revision'] != (
                topology.revision if topology else None)):
        conflict()
    contract.validate_intent(record, phase, state['intent']['arguments'])
    return local, state


@db.pick_context_manager_writer
def dispatch(context, token_id, *, expected_revision, owner, phase,
             intent_hash):
    from nova.compute import volume_secret_contract as secrets
    from nova.db.main import volume_secret
    initial = _dict(_row(context, token_id))
    resources = secrets.dispatch_resources(initial, phase)
    if resources:
        volume_secret.barrier(context, initial)
    row, topology, instance = _locked(context, token_id, expected_revision,
                                      owner=owner)
    record = _dict(row)
    local, state = _sealed(record, phase, topology)
    if local or intent_hash != state['hash']:
        conflict()
    if secrets.dispatch_resources(record, phase) != resources:
        conflict()
    volume_secret.check(context, record, resources)
    grant = dict(id=uuidutils.generate_uuid(), token_id=row.id, phase=phase,
                 seal_hash=state['hash'], revision=row.revision + 1,
                 owner_generation=row.owner_generation)
    state.update(state='DISPATCHED', grant=grant)
    return _cas(context, row, {'phases': record['phases']}), grant


def _grant(record, grant):
    if local_power_contract.selected(record['kind'], record['flow_version']):
        conflict()
    if not isinstance(grant, dict):
        conflict()
    phase = grant.get('phase')
    state = record['phases'].get(phase)
    if (not state or state['state'] != 'DISPATCHED' or
            state['hash'] != contract.digest(state['intent']) or
            state['hash'] != grant.get('seal_hash') or
            contract.canonical(state['grant']) != contract.canonical(grant) or
            record['owner_generation'] != grant['owner_generation']):
        conflict()
    contract.local_chain(record, grant)
    return phase, state


def _result(record, phase, output, grant=None):
    state = record['phases'][phase]
    if phase in record['phase_results']:
        conflict()
    record['phase_results'][phase] = dict(
        phase=phase, seal_hash=state['hash'], grant=grant,
        dispatch_revision=grant['revision'] if grant else record['revision'],
        owner_generation=record['owner_generation'],
        output_hash=contract.digest(output), output=output)
    if grant and (record['flow_version'] == 2 or
                  record['kind'] == 'volume_attach_legacy' or
                  record['kind'] in ('volume_detach', 'volume_swap',
                      'volume_snapshot_create', 'volume_snapshot_delete')):
        local = contract.local_chain(record, grant)
        record['phase_results'][phase]['local_receipt_hash'] = (
            local['hash'] if local else None)
    state['state'] = 'CONFIRMED'
    return dict(phases=record['phases'], phase_results=record['phase_results'])


@db.pick_context_manager_writer
def confirm(context, token_id, *, expected_revision, owner, grant, result):
    row, topology, instance = _locked(context, token_id, expected_revision,
                                      owner=owner)
    record = _dict(row)
    phase, state = _grant(record, grant)
    contract.validate_result(record, phase, result)
    from nova.compute import network_contract
    if row.kind in network_contract.KINDS:
        from nova.db.main import network_mutation
        network_mutation.check_completion(context, record, topology, instance,
                                          result)
    if contract.verified_attach(record, phase):
        _check_attach_completion(context, record, topology, instance, result)
    if row.kind == 'volume_detach' and phase == 'compute_volume_detach':
        _check_detach_completion(context, record, topology, instance)
    if row.kind in ('volume_snapshot_create', 'volume_snapshot_delete'):
        _check_snapshot_completion(context, record, topology, instance)
    if row.kind == 'volume_swap' and phase == 'compute_volume_swap':
        _check_swap_completion(context, record, topology, instance)
    return _cas(context, row, _result(record, phase, result, grant))


@db.pick_context_manager_writer
def mark_unknown(context, token_id, *, expected_revision, owner, grant,
                 reason_code):
    row, topology, instance = _locked(context, token_id, expected_revision,
                                      owner=owner, check_state=False)
    record = _dict(row)
    phase, state = _grant(record, grant)
    contract.reason(reason_code)
    state['state'] = 'UNKNOWN'
    return _cas(context, row, dict(phases=record['phases'],
                                  status='needs_reconciliation',
                                  reason_code=reason_code))


@db.pick_context_manager_writer
def apply_local(context, token_id, *, expected_revision, owner, phase, intent):
    row, topology, instance = _locked(context, token_id, expected_revision,
                                      owner=owner)
    record = _dict(row)
    local, state = _sealed(record, phase, topology)
    if (not local or contract.canonical(intent) !=
            contract.canonical(state['intent']['arguments'])):
        conflict()
    if row.kind in pvs_contract.SHARES and phase == 'share_mapping_prepare':
        from nova.db.main import pvs_mutation
        output = pvs_mutation.prepare_share(context, record, instance)
        return _cas(context, row, _result(record, phase, output))
    if row.kind == 'boot_order_replace':
        from nova.db.main import pvs_mutation
        output = pvs_mutation.replace_boot(context, record, instance, intent)
        return _cas(context, row, _result(record, phase, output))
    if row.kind in (
    'volume_attributes',
     'volume_swap') and phase == 'attributes':
        from nova.compute import storage_update_contract as updates
        bdm = _storage_binding(context, row.instance_uuid, intent['binding'])
        for key, value in intent['attributes'].items():
            setattr(bdm, key, value)
        context.session.flush()
        return _cas(context, row, _result(record, phase,
                                          updates.attributes_result(record)))
    volume_id = record['request']['volume_id']
    bdms = context.session.query(models.BlockDeviceMapping).filter_by(
        instance_uuid=row.instance_uuid, volume_id=volume_id, deleted=0).all()
    if phase == 'reserve_bdm':
        duplicate_name = context.session.query(
            models.BlockDeviceMapping).filter_by(
                instance_uuid=row.instance_uuid, deleted=0,
                device_name=intent['device_name']).first()
        if (bdms or (duplicate_name and intent['device_name'] is not None) or
                context.session.query(
                models.BlockDeviceMapping).filter_by(
                    uuid=intent['bdm_uuid']).first()):
            conflict()
        values = dict(
            uuid=intent['bdm_uuid'], instance_uuid=row.instance_uuid,
            volume_id=volume_id, device_name=intent['device_name'],
            source_type='volume', destination_type='volume',
            device_type=record['request']['device_type'],
            delete_on_termination=record['request']['delete_on_termination'],
            tag=record['request']['tag'], boot_index=-1)
        if row.flow_version == 2 or row.kind == 'volume_attach_offloaded':
            values.update({k: record['request'][k] for k in (
                'disk_bus', 'boot_index', 'guest_format')})
        db.block_device_mapping_create(context, values, legacy=False)
        output = dict(intent, volume_id=volume_id)
    elif phase == 'bind_attachment':
        if (len(bdms) != 1 or bdms[0].uuid != intent['bdm_uuid'] or
                bdms[0].attachment_id is not None):
            conflict()
        bdms[0].attachment_id = intent['attachment_id']
        output = dict(intent)
    else:
        conflict()
    context.session.flush()
    return _cas(context, row, _result(record, phase, output))


def _check_baseline(topology, instance, baseline, *,
                    allow_observed_scopes=False):
    from nova.virt.libvirt import device_mutation as descriptors
    scopes = ([['live', 'config']] if instance.vm_state in ('active', 'paused')
              else [['config']])
    if (allow_observed_scopes or
            instance.vm_state in ('resized', 'soft-delete')):
        # Both powered-off and running instances reach these public states.
        # The receiver captures the actual domain scopes inside the UUID lock.
        scopes = [['config'], ['live', 'config']]
    if (baseline['scopes'] not in scopes or
            baseline['instance_uuid'] != instance.uuid or
            baseline['snapshot']['machine']['uuid'] != instance.uuid or
            baseline['topology_revision'] != (
                topology.revision if topology else None)):
        conflict()
    if topology is None:
        if baseline['topology_hash'] is not None:
            conflict()
    else:
        saved = {k: jsonutils.loads(getattr(topology, k)) for k in (
            'machine', 'controllers', 'allocations', 'preserved_devices')}
        if (baseline['topology_hash'] != contract.digest(saved) or
                descriptors.saved_snapshot(saved) != {
                    k: v for k, v in baseline['snapshot'].items()
                    if k not in ('scope_hashes', 'removal')}):
            conflict()


def _check_attach_completion(context, record, topology, instance, result):
    from nova.virt.libvirt import device_mutation as descriptors
    phase = contract.attach_phase(record)
    state = record['phases'][phase]
    args = state['intent']['arguments']
    _check_baseline(topology, instance, args['baseline'])
    descriptors.validate_delta(args['baseline'],
                               result['verification']['delta'])
    bdm = _attach_bdm(context, record, args)
    metadata_receipt = state.get('local_receipts', {}).get(
        'device_metadata_updated')
    if bdm.tag and metadata_receipt is None:
        conflict()
    if metadata_receipt is not None:
        extra = context.session.query(models.InstanceExtra).filter_by(
            instance_uuid=instance.uuid).populate_existing().one()
        actual_metadata = contract.metadata_value(
            jsonutils.loads(extra.device_metadata)
            if extra.device_metadata is not None else None)
        contract.check_metadata_output(actual_metadata,
            metadata_receipt['output'], bdm.volume_id)
        contract.metadata_disk_binding(actual_metadata, bdm.volume_id,
            bdm.tag, result['verification']['delta'])
    if result['verification']['readonly'] != contract.disk_readonly(
            bdm.device_type, _bdm_state(bdm)['connection_info']):
        conflict()
    if 'ordinary_nfs_mount' in result:
        from nova.compute import ordinary_nfs_attach
        if not ordinary_nfs_attach.matches_binding(result['ordinary_nfs_mount']['reference'],
                                                    storage_contract.bdm_binding(bdm)):
            conflict()
    receipt = contract.local_chain(record, state['grant'])
    if receipt is None or receipt['output'] != contract.connected_output(
            bdm.uuid, bdm.volume_id, bdm.attachment_id, **_bdm_state(bdm)):
        conflict()
    if state['state'] == 'CONFIRMED':
        confirmed = record['phase_results'][phase]
        if (confirmed['local_receipt_hash'] != receipt['hash'] or
                confirmed['dispatch_revision'] != state['grant']['revision']):
            conflict()


def _attach_bdm(context, record, args):
    bdms = context.session.query(models.BlockDeviceMapping).filter_by(
        instance_uuid=record['instance_uuid'], uuid=args['bdm_uuid'],
        volume_id=args['volume_id'], attachment_id=args['attachment_id'],
        deleted=0).populate_existing().all()
    if len(bdms) != 1:
        conflict()
    bdm = bdms[0]
    if record['kind'] == 'volume_attach_legacy':
        current = storage_contract.bdm_binding(bdm)
        original = record['request']['binding']
        if any(current[key] != original[key] for key in current
               if key not in ('connection_info', 'volume_size')):
            conflict()
        return bdm
    reserved = contract.output(record, 'reserve_bdm')
    if (bdm.device_name != reserved['device_name'] or
            bdm.source_type != 'volume' or bdm.destination_type != 'volume' or
            any(getattr(bdm, k) != record['request'][k] for k in (
                'device_type', 'disk_bus', 'delete_on_termination', 'tag',
                'boot_index', 'guest_format'))):
        conflict()
    return bdm


def _bdm_state(bdm):
    return dict(connection_info=jsonutils.loads(bdm.connection_info)
                if bdm.connection_info is not None else None,
                volume_size=bdm.volume_size)


@db.pick_context_manager_writer
def write_volume_attach_state(context, token_id, *, expected_revision, owner,
                              grant, bdm_uuid, volume_id, attachment_id,
                              connection_info, volume_size, discovery_connection_info=None,
                              realized_connection_info=None):
    # Exact original request replay may use R after a lost R+1 reply. Still
    # take every current authority/state/owner check; no historical authority.
    snapshot = _dict(_row(context, token_id))
    current = snapshot['revision']
    if (type(expected_revision) is not int or not isinstance(grant, dict) or
            expected_revision not in (current, grant.get('revision'))):
        conflict()
    row, topology, instance = _locked(context, token_id, current, owner=owner)
    record = _dict(row)
    phase, state = _grant(record, grant)
    if not contract.verified_attach(record, phase):
        conflict()
    if state['intent']['topology_revision'] != (
            topology.revision if topology else None):
        conflict()
    args = state['intent']['arguments']
    if (bdm_uuid, volume_id, attachment_id) != tuple(args[k] for k in (
            'bdm_uuid', 'volume_id', 'attachment_id')):
        conflict()
    output = contract.connected_output(bdm_uuid, volume_id, attachment_id,
                                       connection_info, volume_size)
    bdm = _attach_bdm(context, record, args)
    contract.local_chain(record, grant)
    from nova.compute import ordinary_scoped_attach as incoming
    if incoming.marked(record):
        if connection_info != realized_connection_info:
            conflict()
        incoming.realized(record, discovery_connection_info, realized_connection_info)
        actual = storage_contract.bdm_binding(bdm)
        original = copy.deepcopy(actual); original.update(args['bdm_before'])
        if contract.digest(original) != args[incoming.MARKER]['binding_sha256']:
            conflict()
    elif discovery_connection_info is not None or realized_connection_info is not None:
        conflict()
    previous = state.get('local_receipts', {}).get('bdm_connected')
    if previous:
        actual = contract.connected_output(bdm_uuid, volume_id, attachment_id,
                                            **_bdm_state(bdm))
        if output != previous['output'] or actual != output:
            conflict()
        return record
    if (expected_revision != current or
            contract.canonical(_bdm_state(bdm)) !=
            contract.canonical(args['bdm_before'])):
        conflict()
    bdm.connection_info = contract.canonical(connection_info)
    bdm.volume_size = volume_size
    context.session.flush()
    receipt = dict(checkpoint='bdm_connected', token_id=token_id, phase=phase,
                   seal_hash=state['hash'], grant=grant,
                   owner_generation=grant['owner_generation'],
                   input_hash=contract.digest(output),
                   output_hash=contract.digest(output), output=output,
                   before_revision=current, committed_revision=current + 1)
    receipt['hash'] = contract.digest(receipt)
    state.setdefault('local_receipts', {})['bdm_connected'] = receipt
    return _cas(context, row, {'phases': record['phases']})


@db.pick_context_manager_writer
def write_volume_device_metadata(context, token_id, *, expected_revision,
                                 owner, grant, before, after):
    snapshot = _dict(_row(context, token_id))
    current = snapshot['revision']
    if (type(expected_revision) is not int or not isinstance(grant, dict) or
            expected_revision not in (current, grant.get('revision'))):
        conflict()
    row, topology, instance = _locked(context, token_id, current, owner=owner)
    record = _dict(row)
    phase, state = _grant(record, grant)
    if not contract.verified_attach(record, phase):
        conflict()
    args = state['intent']['arguments']
    bdm = _attach_bdm(context, record, args)
    contract.local_chain(record, grant)
    if not isinstance(before, str) or not isinstance(after, str):
        conflict()
    before, after = (contract.metadata_value(jsonutils.loads(value))
                     for value in (before, after))
    contract.metadata_attach(before, after, bdm.volume_id, bdm.tag)
    extra = context.session.query(models.InstanceExtra).filter_by(
        instance_uuid=instance.uuid).populate_existing().one()
    actual = contract.metadata_value(jsonutils.loads(extra.device_metadata)
        if extra.device_metadata is not None else None)
    output = {k: args[k] for k in ('bdm_uuid', 'volume_id', 'attachment_id')}
    targeted = contract.target_metadata(args)
    if targeted:
        output.update(contract.target_metadata_output(before, after,
                                                       bdm.volume_id))
    else:
        output.update(metadata_before_hash=contract.digest(before),
                      metadata_after_hash=contract.digest(after))
    previous = state.get('local_receipts', {}).get('device_metadata_updated')
    if previous:
        if previous['output'] != output:
            conflict()
        contract.check_metadata_output(actual, output, bdm.volume_id)
        return record
    from nova.compute import ordinary_scoped_attach as incoming
    prefix = {incoming.CHECKPOINT} if incoming.marked(record) else set()
    if set(state.get('local_receipts', {})) != prefix or expected_revision != current:
        conflict()
    if targeted:
        after = contract.merge_target_metadata(actual, before, after,
                                                bdm.volume_id)
    elif actual != before:
        conflict()
    if actual == after:
        return record
    extra.device_metadata = contract.canonical(after) if after else None
    context.session.flush()
    receipt = dict(checkpoint='device_metadata_updated', token_id=token_id,
        phase=phase, seal_hash=state['hash'], grant=grant,
        owner_generation=grant['owner_generation'],
        input_hash=contract.digest(output), output_hash=contract.digest(
            output),
        output=output, before_revision=current, committed_revision=current + 1)
    receipt['hash'] = contract.digest(receipt)
    state.setdefault('local_receipts', {})['device_metadata_updated'] = receipt
    return _cas(context, row, {'phases': record['phases']})


def _stored_metadata(context, instance_uuid):
    extra = context.session.query(models.InstanceExtra).filter_by(
        instance_uuid=instance_uuid).populate_existing().one()
    value = contract.metadata_value(jsonutils.loads(extra.device_metadata)
        if extra.device_metadata is not None else None)
    return extra, value


def _check_detach_completion(context, record, topology, instance):
    state = record['phases']['compute_volume_detach']
    _check_baseline(topology, instance,
                    state['intent']['arguments']['baseline'])
    receipt = contract.local_chain(record, state['grant'])
    if receipt is None:
        conflict()
    confirmed = record['phase_results'].get('compute_volume_detach')
    if confirmed is not None and confirmed.get('local_receipt_hash') != (
            receipt['hash']):
        conflict()
    binding = record['request']['binding']
    bdms = context.session.query(models.BlockDeviceMapping).filter_by(
        uuid=binding['uuid'], instance_uuid=instance.uuid).populate_existing(
            ).all()
    if (len(bdms) != 1 or not bdms[0].deleted or
            storage_contract.bdm_binding(bdms[0]) != binding):
        conflict()
    extra, metadata = _stored_metadata(context, instance.uuid)
    selector = state['intent']['arguments'].get('frontend_metadata')
    if selector is not None:
        from nova.compute import ordinary_frontend_metadata
        ordinary_frontend_metadata.check(metadata, receipt['output'], selector)
    else:
        contract.check_metadata_output(metadata, receipt['output'], binding['volume_id'])


@db.pick_context_manager_writer
def write_volume_detach_state(context, token_id, *, expected_revision,
                              owner, grant, metadata_after):
    current = _dict(_row(context, token_id))['revision']
    if (type(expected_revision) is not int or not isinstance(grant, dict) or
            expected_revision not in (current, grant.get('revision'))):
        conflict()
    row, topology, instance = _locked(context, token_id, current, owner=owner)
    record = _dict(row)
    phase, state = _grant(record, grant)
    if row.kind != 'volume_detach' or phase != 'compute_volume_detach':
        conflict()
    args = state['intent']['arguments']
    _check_baseline(topology, instance, args['baseline'])
    if not isinstance(metadata_after, str):
        conflict()
    after = contract.metadata_value(jsonutils.loads(metadata_after))
    before = contract.metadata_value(jsonutils.loads(args['metadata_before']))
    binding = record['request']['binding']
    selector = args.get('frontend_metadata')
    if selector is not None:
        from nova.compute import ordinary_frontend_metadata
        ordinary_frontend_metadata.detached(before, after, selector)
    elif 'frontend' in args and not binding['tag']:
        if after != before:
            conflict()
    else:
        storage_contract.detached_metadata(before, after, binding)
    output = dict(storage_contract.identities(record),
                  binding_hash=contract.digest(binding))
    targeted = contract.target_metadata(args)
    if selector is not None:
        output.update(ordinary_frontend_metadata.output(before, after, selector))
    elif targeted:
        output.update(contract.target_metadata_output(before, after,
                                                       binding['volume_id']))
    else:
        output['metadata_after_hash'] = contract.digest(after)
    prior = state.get('local_receipts', {}).get('storage_detached')
    if prior is not None:
        _check_detach_completion(context, record, topology, instance)
        if output != prior['output']:
            conflict()
        return record
    if expected_revision != current:
        conflict()
    bdm = _storage_binding(context, instance.uuid, binding)
    extra, actual = _stored_metadata(context, instance.uuid)
    if selector is not None:
        after = ordinary_frontend_metadata.merge(actual, before, after, selector)
    elif targeted:
        after = contract.merge_target_metadata(actual, before, after,
                                                binding['volume_id'])
    elif actual != before:
        conflict()
    bdm.soft_delete(context.session)
    extra.device_metadata = contract.canonical(
        after) if after is not None else None
    context.session.flush()
    receipt = dict(checkpoint='storage_detached', token_id=token_id,
        phase=phase,
        seal_hash=state['hash'], grant=grant, owner_generation=grant[
            'owner_generation'],
        input_hash=contract.digest(output), output_hash=contract.digest(
            output),
        output=output, before_revision=current, committed_revision=current + 1)
    receipt['hash'] = contract.digest(receipt)
    state['local_receipts'] = {'storage_detached': receipt}
    return _cas(context, row, {'phases': record['phases']})


def _check_swap_completion(context, record, topology, instance):
    from nova.compute import storage_update_contract as updates
    state = record['phases']['compute_volume_swap']
    _check_baseline(topology, instance,
                    state['intent']['arguments']['baseline']['before'])
    receipt = contract.local_chain(record, state['grant'])
    if receipt is None:
        conflict()
    result = receipt['output']
    bdm = context.session.query(models.BlockDeviceMapping).filter_by(
        uuid=result['bdm_uuid'], instance_uuid=instance.uuid, deleted=0
        ).populate_existing().one()
    binding = storage_contract.bdm_binding(bdm)
    if (contract.digest(binding) != result['binding_hash'] or bdm.no_device or
            result != updates.swap_result(record, binding['connection_info'],
                binding['volume_size'], binding['volume_id'],
                binding['attachment_id'], result['verification'])):
        conflict()
    confirmed = record['phase_results'].get('compute_volume_swap')
    if confirmed is not None and confirmed.get(
        'local_receipt_hash') != receipt['hash']:
        conflict()


@db.pick_context_manager_writer
def write_volume_swap_state(
    context,
    token_id,
    *,
    expected_revision,
    owner,
    grant,
    connection_info,
    volume_size,
    save_volume_id,
    attachment_id,
     verification):
    from nova.compute import storage_update_contract as updates
    current = _dict(_row(context, token_id))['revision']
    if (type(expected_revision) is not int or not isinstance(grant, dict) or
            expected_revision not in (current, grant.get('revision'))):
        conflict()
    row, topology, instance = _locked(context, token_id, current, owner=owner)
    record = _dict(row)
    phase, state = _grant(record, grant)
    if row.kind != 'volume_swap' or phase != 'compute_volume_swap':
        conflict()
    _check_baseline(topology, instance,
                    state['intent']['arguments']['baseline']['before'])
    result = updates.swap_result(record, connection_info, volume_size,
                                  save_volume_id, attachment_id, verification)
    prior = state.get('local_receipts', {}).get('bdm_swapped')
    if prior is not None:
        _check_swap_completion(context, record, topology, instance)
        if prior['output'] != result:
            conflict()
        return record
    if current != expected_revision:
        conflict()
    bdm = _storage_binding(context, instance.uuid,
                           updates.after_attributes(record))
    if bdm.no_device:
        conflict()
    binding = updates.swapped_binding(record, connection_info, volume_size,
                                       save_volume_id, attachment_id)
    for key in ('volume_id', 'attachment_id', 'volume_size', 'snapshot_id',
                'source_type', 'destination_type'):
        setattr(bdm, key, binding[key])
    bdm.connection_info = contract.canonical(connection_info)
    bdm.no_device = False
    context.session.flush()
    receipt = dict(
    checkpoint='bdm_swapped',
    token_id=token_id,
    phase=phase,
    seal_hash=state['hash'],
    grant=grant,
    owner_generation=grant['owner_generation'],
    input_hash=contract.digest(result),
    output_hash=contract.digest(result),
    output=result,
    before_revision=current,
     committed_revision=current + 1)
    receipt['hash'] = contract.digest(receipt)
    state['local_receipts'] = {'bdm_swapped': receipt}
    return _cas(context, row, {'phases': record['phases']})


def _snapshot(record):
    # No recursively embedded action maps; timestamps remain losslessly typed
    # by the OVO when this protected snapshot crosses conductor.
    result = copy.deepcopy(record)
    result.pop('action_receipts')
    for key, value in result.items():
        if isinstance(value, datetime.datetime):
            result[key] = value.isoformat()
    return result


def _restore(snapshot, receipts):
    result = copy.deepcopy(snapshot)
    for key in ('created_at', 'updated_at', 'closed_at'):
        if result[key] is not None:
            result[key] = datetime.datetime.fromisoformat(result[key])
    result['action_receipts'] = receipts
    return result


@db.pick_context_manager_writer
def revoke_no_inflight(context, token_id, *, expected_revision,
                       expected_owner, action_key):
    if not context.is_admin:
        raise exception.AdminRequired()
    contract.uuid(action_key)
    snapshot = _dict(_row(context, token_id))
    action = dict(action='revoke_no_inflight', token_id=token_id,
                  instance_uuid=snapshot['instance_uuid'],
                  project_id=snapshot['project_id'],
                  expected_revision=expected_revision, owner=expected_owner)
    action_hash = contract.digest(action)
    previous = snapshot['action_receipts'].get(action_key)
    if previous:
        if previous['hash'] != action_hash:
            conflict()
        return _restore(previous['result'], snapshot['action_receipts'])
    if snapshot['status'] == 'waiting':
        from nova.compute import pvs_events
        instance = instance_barrier(context, snapshot['instance_uuid'],
                                     project_id=snapshot['project_id'])
        topology = _topology(context, instance.uuid)
        rows = _open(context, instance.uuid, include_waiting=True)
        row = next((r for r in rows if r.id == token_id), None)
        if (
            row is None or
            row.status != 'waiting' or
            row.revision != expected_revision or
            row.kind not in pvs_events.KINDS or
            row.owner_id is not None or
            row.phases != '{}'
        ):
            conflict()
    else:
        row, topology, instance = _locked(
            context, token_id, expected_revision, require_owner=False,
            check_state=False, allow_invalidated=True)
    record = _dict(row)
    _validate_owner(record, expected_owner, active=False)
    if (local_power_contract.selected(row.kind, row.flow_version) and
            (record['phases'] or record['phase_results'])):
        conflict()
    _no_inflight(record)
    if len(record['action_receipts']) >= contract.ACTION_LIMIT:
        conflict()
    retained = bool(record['phase_results'])
    changes = dict(owner_generation=row.owner_generation + 1,
                   owner_role=None, owner_id=None, owner_host=None,
                   handoff=None, status='revoked' if retained else 'cancelled',
                   closed_at=None if retained else timeutils.utcnow())
    if not retained:
        if local_power_contract.selected(row.kind, row.flow_version):
            _state(row, instance)
            if record['phases']:
                conflict()
            instance.task_state = record['action_receipts'][
                'local_power']['source']['task_state']
        elif row.kind == 'lifecycle_stop':
            _state(row, instance)
            instance.task_state = None
        changes['phase_results'] = {'completion': dict(
            outcome='cancelled', action_key=action_key)}
    result = _cas(context, row, changes)
    receipts = result['action_receipts']
    receipts[action_key] = dict(hash=action_hash, result=_snapshot(result))
    # Same transaction, same revision. Receipt cannot be committed separately.
    context.session.query(models.InstanceDeviceMutation).filter_by(
        id=row.id, revision=result['revision']).update(
            {'action_receipts': contract.canonical(receipts),
             'updated_at': result['updated_at']}, synchronize_session=False)
    context.session.refresh(row)
    return _dict(row)


@db.pick_context_manager_writer
def reconcile_confirmed(context, token_id, *, expected_revision,
                        expected_owner, action_key):
    """Close only a complete typed receipt chain, atomically and replayably."""
    if not context.is_admin:
        raise exception.AdminRequired()
    contract.uuid(action_key)
    if type(expected_revision) is not int or expected_revision < 0:
        conflict()
    row = _row(context, token_id)
    snapshot = _dict(row)
    action_hash = contract.digest(
        dict(
            action='reconcile_confirmed',
            token_id=token_id,
            instance_uuid=snapshot['instance_uuid'],
            project_id=snapshot['project_id'],
            expected_revision=expected_revision,
            owner=expected_owner,
        )
    )
    previous = snapshot['action_receipts'].get(action_key)
    if previous:
        if previous['hash'] != action_hash:
            conflict()
        return _restore(previous['result'], snapshot['action_receipts'])
    if (snapshot['revision'] != expected_revision or
            snapshot['kind'] in local_power_contract.KINDS or
            snapshot['kind'] not in contract.FLOWS or
            snapshot['status'] not in ('open', 'succeeded')):
        conflict()
    _validate_owner(snapshot, expected_owner, active=False)
    phases = tuple(contract.FLOWS[snapshot['kind']])
    if set(snapshot['phases']) != set(phases):
        conflict()
    for phase in phases:
        contract.output(snapshot, phase)
    if len(snapshot['action_receipts']) >= contract.ACTION_LIMIT:
        conflict()
    if snapshot['status'] == 'succeeded':
        result = _cas(context, row, {})
        completed = snapshot['phase_results'].get('completion', {})
        if completed.get('outcome') != 'succeeded' or completed.get(
            'value'
        ) != contract.output(snapshot, phases[-1]):
            conflict()
    else:
        result = finish(context, token_id, expected_revision=expected_revision,
                        owner=expected_owner, outcome='succeeded',
                        completion=contract.output(snapshot, phases[-1]))
    receipts = result['action_receipts']
    receipts[action_key] = dict(hash=action_hash, result=_snapshot(result))
    count = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=token_id, revision=result['revision']).update(
            {'action_receipts': contract.canonical(receipts)},
            synchronize_session=False)
    if count != 1:
        conflict()
    return _dict(_row(context, token_id))


@db.pick_context_manager_writer
def finish(context, token_id, *, expected_revision, owner, outcome,
           completion):
    if type(expected_revision) is not int or expected_revision < 0:
        conflict()
    snapshot = _dict(_row(context, token_id))
    if local_power_contract.selected(
            snapshot['kind'], snapshot['flow_version']):
        conflict()  # Only the future actual lifecycle completion may finish.
    receipt = dict(outcome=outcome, value=completion,
                   expected_revision=expected_revision, owner=owner)
    contract.canonical(receipt)
    if snapshot['status'] in contract.TERMINAL:
        if (contract.canonical(snapshot['phase_results'].get('completion')) !=
                contract.canonical(receipt)):
            conflict()
        return snapshot
    row, topology, instance = _locked(context, token_id, expected_revision,
                                      owner=owner)
    record = _dict(row)
    _no_inflight(record)
    if outcome not in contract.TERMINAL:
        conflict()
    if outcome == 'succeeded':
        from nova.compute import network_contract
        if row.kind == 'boot_order_replace':
            from nova.db.main import pvs_mutation
            final = contract.output(record, 'boot_order_replace')
            if completion != final:
                conflict()
            pvs_mutation.check_completion(context, record, instance, final)
        elif row.kind in pvs_contract.SHARES:
            from nova.db.main import pvs_mutation
            final = contract.output(record, 'compute_' + row.kind)
            if completion != final:
                conflict()
            pvs_mutation.check_share_completion(
                context, record, instance, final)
        elif row.kind == 'volume_extended':
            from nova.db.main import pvs_events
            final = contract.output(record, 'compute_volume_extended')
            if completion != final:
                conflict()
            pvs_events.check_extension(context, record, instance)
        elif row.kind in network_contract.KINDS:
            from nova.db.main import network_mutation
            final = contract.output(record, network_contract.phase(row.kind))
            if completion != final:
                conflict()
            network_mutation.check_completion(context, record, topology,
                                              instance, final)
            if row.kind == 'interface_attach' and topology is not None:
                preserved = jsonutils.loads(topology.preserved_devices)
                preserved.append(final['verification']['delta'])
                topology.preserved_devices = contract.canonical(preserved)
                topology.revision += 1
                context.session.flush()
            elif (
                row.kind in network_contract.DETACH_KINDS and
                topology is not None
            ):
                preserved = jsonutils.loads(topology.preserved_devices)
                identity = final['verification']['delta']['identity']
                topology.preserved_devices = contract.canonical([
                    d for d in preserved if d['identity'] != identity])
                topology.revision += 1
                context.session.flush()
        elif row.kind == 'volume_attributes':
            from nova.compute import storage_update_contract as updates
            final = contract.output(record, 'attributes')
            if completion != final:
                conflict()
            updates.validate_result(record, 'attributes', final)
            _storage_binding(context, instance.uuid,
                             updates.after_attributes(record))
        elif row.kind in ('volume_snapshot_create', 'volume_snapshot_delete'):
            from nova.compute import storage_snapshot_contract as snapshots
            final = contract.output(record, snapshots.phase(record))
            if completion != final:
                conflict()
            _check_snapshot_completion(context, record, topology, instance)
            if topology is not None:
                topology.revision += 1
                context.session.flush()
        elif row.kind == 'volume_swap':
            final = contract.output(record, 'compute_volume_swap')
            if completion != final:
                conflict()
            contract.validate_result(record, 'compute_volume_swap', final)
            _check_swap_completion(context, record, topology, instance)
            if topology is not None:
                # Source replacement preserves the complete descriptor set.
                topology.revision += 1
                context.session.flush()
        elif row.kind in storage_contract.OFFLOADED:
            phase = storage_contract.offloaded_phase(row.kind)
            final = contract.output(record, phase)
            if completion != final:
                conflict()
            storage_contract.validate_result(record, phase, final)
            intent = record['phases'][phase]['intent']
            if intent['topology_revision'] != (
                    topology.revision if topology is not None else None):
                conflict()
            binding = intent['arguments']['binding']
            bdm = _storage_binding(context, instance.uuid, binding)
            if phase == 'offloaded_detach':
                before = contract.metadata_value(jsonutils.loads(
                    intent['arguments']['metadata_before']))
                extra, actual = _stored_metadata(context, instance.uuid)
                after = storage_contract.removed_metadata(before, binding)
                if intent['arguments'].get(
                        'metadata_mode') == 'disk_target_v1':
                    if topology is not None:
                        conflict()
                    after = contract.merge_target_metadata(
                        actual, before, after, binding['volume_id'])
                elif actual != before:
                    conflict()
                extra.device_metadata = (contract.canonical(after)
                                         if after is not None else None)
                bdm.soft_delete(context.session)
                if topology is not None and binding['device_name'] is not None:
                    preserved = jsonutils.loads(topology.preserved_devices)
                    identity = 'disk:' + \
                        binding['device_name'].removeprefix('/dev/')
                    matches = [
                        d for d in preserved if d['identity'] == identity]
                    if len(matches) != 1:
                        conflict()
                    topology.preserved_devices = contract.canonical(
                        [d for d in preserved if d is not matches[0]])
                    topology.revision += 1
                context.session.flush()
        elif row.kind == 'volume_detach':
            final = contract.output(record, 'compute_volume_detach')
            if completion != final:
                conflict()
            contract.validate_result(record, 'compute_volume_detach', final)
            _check_detach_completion(context, record, topology, instance)
            if topology is not None:
                preserved = jsonutils.loads(topology.preserved_devices)
                delta = final['verification']['delta']
                matches = [d for d in preserved if d['identity'] ==
                    delta['identity']]
                if len(matches) != 1:
                    conflict()
                topology.preserved_devices = contract.canonical(
                    [d for d in preserved if d is not matches[0]])
                topology.revision += 1
                context.session.flush()
        elif row.kind in ('volume_attach', 'volume_attach_legacy'):
            if (row.kind == 'volume_attach' and row.flow_version == 1 and
                    topology is not None):
                conflict()
            phase = contract.attach_phase(record)
            final = contract.output(record, phase)
            if completion != final:
                conflict()
            bdms = context.session.query(models.BlockDeviceMapping).filter_by(
                uuid=final['bdm_uuid'], instance_uuid=row.instance_uuid,
                volume_id=final['volume_id'],
                attachment_id=final['attachment_id'], deleted=0).all()
            if len(bdms) != 1:
                conflict()
            if contract.verified_attach(record, phase):
                contract.validate_attach_result(record, final)
                _check_attach_completion(context, record, topology, instance,
                                         final)
                if topology is not None:
                    preserved = jsonutils.loads(topology.preserved_devices)
                    preserved.append(final['verification']['delta'])
                    topology.preserved_devices = contract.canonical(preserved)
                    topology.revision += 1
                    context.session.flush()
        else:
            final = contract.output(record, 'power_off')
            if completion != final:
                conflict()
            instance.vm_state = 'stopped'
            instance.task_state = None
    else:
        # No cleanup writers yet: only a provably never-effectful failure.
        if record['phase_results'] or completion != {}:
            conflict()
        if row.kind == 'lifecycle_stop':
            instance.task_state = None
    record['phase_results']['completion'] = receipt
    return _cas(context, row, dict(
        status=outcome, closed_at=timeutils.utcnow(),
                                  phase_results=record['phase_results']))


def _check_snapshot_completion(context, record, topology, instance):
    from nova.compute import storage_snapshot_contract as snapshots

    state = record['phases'][snapshots.phase(record)]
    _check_baseline(
        topology,
        instance,
        state['intent']['arguments']['baseline']['before'],
        allow_observed_scopes=True,
    )
    receipt = snapshots.local_chain(record, state['grant'])
    output = receipt['output']
    rows = (
        context.session.query(models.BlockDeviceMapping)
        .filter_by(
            uuid=output['bdm_uuid'], instance_uuid=instance.uuid, deleted=0
        )
        .populate_existing()
        .all()
    )
    if len(rows) != 1:
        conflict()
    binding = storage_contract.bdm_binding(rows[0])
    expected = dict(
        record['request']['binding'],
        connection_info=binding['connection_info'],
    )
    if binding != expected or output != snapshots.result(
        record,
        binding['connection_info'],
        output['verification'],
        output['terminal'],
        output['job'],
    ):
        conflict()
    confirmed = record['phase_results'].get(snapshots.phase(record))
    if (
        confirmed is not None and
        confirmed.get('local_receipt_hash') != receipt['hash']
    ):
        conflict()


@db.pick_context_manager_writer
def write_snapshot_connection(
    context,
    token_id,
    *,
    expected_revision,
    owner,
    grant,
    connection_info,
    verification,
    terminal,
    job
):
    from nova.compute import storage_snapshot_contract as snapshots

    current = _dict(_row(context, token_id))['revision']
    if (
        type(expected_revision) is not int or
        not isinstance(grant, dict) or
        expected_revision not in (current, grant.get('revision'))
    ):
        conflict()
    row, topology, instance = _locked(context, token_id, current, owner=owner)
    record = _dict(row)
    phase, state = _grant(record, grant)
    if row.kind not in snapshots.KINDS or phase != snapshots.phase(record):
        conflict()
    _check_baseline(
        topology,
        instance,
        state['intent']['arguments']['baseline']['before'],
        allow_observed_scopes=True,
    )
    output = snapshots.result(
        record, connection_info, verification, terminal, job
    )
    prior = state.get('local_receipts', {}).get(
        'snapshot_connection_refreshed'
    )
    if prior is not None:
        _check_snapshot_completion(context, record, topology, instance)
        if prior['output'] != output:
            conflict()
        return record
    if current != expected_revision:
        conflict()
    bdm = _storage_binding(
        context, instance.uuid, record['request']['binding']
    )
    bdm.connection_info = contract.canonical(connection_info)
    context.session.flush()
    receipt = dict(
        checkpoint='snapshot_connection_refreshed',
        token_id=token_id,
        phase=phase,
        seal_hash=state['hash'],
        grant=grant,
        owner_generation=grant['owner_generation'],
        input_hash=contract.digest(output),
        output_hash=contract.digest(output),
        output=output,
        before_revision=current,
        committed_revision=current + 1,
    )
    receipt['hash'] = contract.digest(receipt)
    state['local_receipts'] = {'snapshot_connection_refreshed': receipt}
    return _cas(context, row, {'phases': record['phases']})
