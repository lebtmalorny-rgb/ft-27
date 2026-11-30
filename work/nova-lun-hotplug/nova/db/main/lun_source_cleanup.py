# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Immutable original-source references and source-only cleanup receipts.

Migration/deletion producers capture under their source_capture grant BEFORE
host/BDM rewrites. They must persist actual source_retire and target_handoff
receipts; this module never manufactures exclusion or executes a transfer.
"""

import os

from oslo_serialization import jsonutils
from oslo_utils import timeutils
from oslo_utils import uuidutils
from sqlalchemy import exc as sa_exc

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_contract
import nova.conf
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import models
from nova.db.main import startup
from nova import exception

PRODUCERS = frozenset(
    (
        'startup_migration_cleanup',
        'startup_pending_delete',
        'lifecycle_delete',
        'cold_migration',
        'live_migration',
        'evacuation',
    )
)


def _row(context, token):
    try:
        row = journal._row(context, token)
    except exception.DeviceMutationNotFound:
        contract.conflict()
    if row.kind != 'source_cleanup':
        contract.conflict()
    return row


def _identity(record, identity):
    contract.exact(identity, ('host', 'node', 'generation'))
    source = record['request']['source']
    if type(identity['generation']) is not int or identity != {
        k: source[k] for k in identity
    }:
        contract.conflict()


def publication_barrier(context, host):
    """Serialize host-local publication, never native operations.

    Caller owns the cell writer transaction. Lock the current unique compute
    Service by host, not a cached service ID: deletion/replacement must also
    write this row. Missing service/host is refusal, never auto-creation. This
    is an exclusion anchor, not evidence of executor liveness or generation.

    Order: service -> instances -> journals -> BDMs. Claim writes its source
    row only after the current proof; admission scans sources in ID order. All
    locks end at transaction commit, before any native work. Current/locking
    reads below deliberately bypass an earlier InnoDB REPEATABLE READ view;
    PostgreSQL serialization errors and SQLite BUSY abort without authority.
    """
    contract.identity(host)
    try:
        count = context.session.query(models.Service).filter_by(
            host=host, binary='nova-compute', deleted=0).update(
                {'report_count': models.Service.report_count,
                 'updated_at': models.Service.updated_at},
                synchronize_session=False)
    except sa_exc.OperationalError as error:
        if getattr(error.orig, 'sqlite_errorcode', 0) & 255 in (5, 6):
            raise exception.DeviceMutationConflict() from error
        raise
    if count != 1:
        contract.conflict()


@db.pick_context_manager_writer
def capture(context, snapshot_id, parent_id, revision, owner, grant):
    contract.uuid(snapshot_id)
    receipt = dict(
        parent_id=parent_id, revision=revision, owner=owner, grant=grant
    )
    existing = (
        context.session.query(models.InstanceDeviceMutation)
        .filter_by(id=snapshot_id)
        .populate_existing()
        .first()
    )
    if existing is not None:
        journal._scope(context, existing.instance_uuid, existing.project_id)
        if (
            existing.kind != 'source_cleanup' or
            jsonutils.loads(existing.action_receipts).get('capture') !=
            receipt
        ):
            contract.conflict()
        return journal._dict(existing)
    # Read only to choose the anchor; the locked parent/instance below must
    # still name that same host. A stale host cannot publish in another scope.
    host = journal._row(context, parent_id).admitted_host
    publication_barrier(context, host)
    parent, unused, instance = journal._locked(
        context, parent_id, revision, owner=owner, check_state=False
    )
    if instance.host != host or parent.admitted_host != host:
        contract.conflict()
    record = journal._dict(parent)
    phase, state = journal._grant(record, grant)
    if phase != 'source_capture' or parent.kind not in PRODUCERS:
        contract.conflict()
    arguments = state['intent']['arguments']
    contract.exact(
        arguments, ('domain', 'directory', 'connector', 'migration_uuid')
    )
    if arguments['migration_uuid'] is not None:
        contract.uuid(arguments['migration_uuid'])
    domain = arguments['domain']
    if domain is not None:
        contract.exact(domain, ('uuid', 'xml_sha256'))
        if domain['uuid'] != instance.uuid or len(domain['xml_sha256']) != 64:
            contract.conflict()
    directory = arguments['directory']
    if directory is not None:
        contract.exact(directory, ('path', 'device'))
        expected = os.path.join(nova.conf.CONF.instances_path, instance.uuid)
        if (
            directory['path'] != expected or
            type(directory['device']) is not int
        ):
            contract.conflict()
    if not isinstance(arguments['connector'], dict) or (
        arguments['connector'].get('host') != instance.host
    ):
        contract.conflict()
    topology = startup._topology(context, instance.uuid)
    if topology is None:
        contract.conflict()
    bindings = [
        storage_contract.bdm_binding(bdm)
        for bdm in context.session.query(models.BlockDeviceMapping)
        .filter_by(
            instance_uuid=instance.uuid, deleted=0, source_type='volume'
        )
        .all()
    ]
    for binding in bindings:
        allocation = topology['allocations'].get(binding['volume_id'])
        if (
            not allocation or
            not allocation.get('wwid') or
            allocation['bdm_uuid'] != binding['uuid']
        ):
            contract.conflict()
    snapshot = dict(
        version=1,
        instance_uuid=instance.uuid,
        project_id=instance.project_id,
        instance_id=instance.id,
        producer_id=parent.id,
        migration_uuid=arguments['migration_uuid'],
        source=dict(
            host=instance.host,
            node=instance.node,
            executor_id=owner['id'],
            generation=owner['generation'],
        ),
        topology=topology,
        bindings=bindings,
        connector=arguments['connector'],
        domain=domain,
        directory=directory,
    )
    row = models.InstanceDeviceMutation(
        id=snapshot_id,
        instance_uuid=instance.uuid,
        project_id=instance.project_id,
        kind='source_cleanup',
        flow_version=1,
        request=contract.canonical(snapshot),
        request_hash=contract.digest(snapshot),
        admitted_host=instance.host,
        admission_generation=instance.device_admission_generation,
        revision=0,
        owner_generation=0,
        owner_role=None,
        owner_id=None,
        owner_host=None,
        status='captured',
        phases='{}',
        phase_results='{}',
        action_receipts=contract.canonical({'capture': receipt}),
        # Source-only work must not reserve the target instance. Its own row
        # CAS plus local-resource checks serialize source cleanup after
        # handoff.
        closed_at=timeutils.utcnow(),
    )
    context.session.add(row)
    context.session.flush()
    output = dict(
        snapshot_id=row.id,
        snapshot_hash=row.request_hash,
        source_generation=snapshot['source']['generation'],
    )
    journal._cas(
        context, parent, journal._result(record, phase, output, grant)
    )
    return journal._dict(row)


def _proof(context, record):
    snapshot = record['request']
    if contract.digest(snapshot) != record['request_hash']:
        contract.conflict()
    # Current host membership before journals/BDMs, matching ordinary
    # instance -> journal -> BDM ordering. Unknown volume identity can refer
    # to any local instance; never lock another instance later via a BDM join.
    # The retained target is needed only for handoff validation.
    instances = (context.session.query(models.Instance).filter(
        models.Instance.deleted == 0,
        (models.Instance.host == record['admitted_host']) |
        (models.Instance.uuid == record['instance_uuid']))
        .order_by(models.Instance.uuid)
        .populate_existing().with_for_update().all())
    instance = next((i for i in instances
                     if i.uuid == record['instance_uuid']), None)
    local_instances = [i.uuid for i in instances
                       if i.host == record['admitted_host']]
    parent_row = (context.session.query(models.InstanceDeviceMutation)
                  .filter_by(id=snapshot['producer_id'])
                  .populate_existing().with_for_update().first())
    if parent_row is None:
        contract.conflict()
    parent = journal._dict(parent_row)
    if (
        parent['kind'] not in PRODUCERS or
        parent['instance_uuid'] != record['instance_uuid'] or
        parent['project_id'] != record['project_id'] or
        parent['id'] != snapshot['producer_id']
    ):
        contract.conflict()
    if any(
        s['state'] in ('DISPATCHED', 'UNKNOWN')
        for s in parent['phases'].values()
    ):
        contract.conflict()
    capture = record['action_receipts'].get('capture', {})
    expected_owner = dict(
        role='compute',
        id=snapshot['source']['executor_id'],
        host=snapshot['source']['host'],
        generation=snapshot['source']['generation'],
    )
    if (
        capture.get('parent_id') != parent['id'] or
        capture.get('owner') != expected_owner or
        parent['phases'].get('source_capture', {}).get('grant') !=
        capture.get('grant')
    ):
        contract.conflict()
    expected = dict(
        snapshot_id=record['id'],
        snapshot_hash=record['request_hash'],
        source_generation=snapshot['source']['generation'],
    )
    outputs = {}
    for phase in ('source_capture', 'source_retire', 'target_handoff'):
        state = parent['phases'].get(phase)
        result = parent['phase_results'].get(phase)
        if (
            not state or
            not result or
            state['state'] != 'CONFIRMED' or
            state['grant'] != result['grant'] or
            result.get('phase') != phase or
            state['grant'].get('phase') != phase or
            state.get('hash') != contract.digest(state.get('intent')) or
            state['grant'].get('seal_hash') != state['hash'] or
            result.get('seal_hash') != state['hash'] or
            result['output_hash'] != contract.digest(result['output']) or
            any(result['output'].get(k) != v for k, v in expected.items())
        ):
            contract.conflict()
        outputs[phase] = result['output']
    target = outputs['target_handoff']
    contract.exact(outputs['source_capture'], expected)
    contract.exact(outputs['source_retire'], expected)
    contract.exact(
        target, tuple(expected) + ('host', 'node', 'topology_revision')
    )
    if (
        type(target['topology_revision']) is not int or
        target['topology_revision'] < snapshot['topology']['revision']
    ):
        contract.conflict()
    if instance is not None and (
        instance.host != target['host'] or
        instance.node != target['node'] or
        instance.host == record['admitted_host']
    ):
        contract.conflict()
    if instance is None and target['host'] is not None:
        # Retained post-delete proof must come from its deletion producer.
        contract.conflict()
    inflight = (
        context.session.query(models.VolumeHotplugOperation)
        .filter(
            models.VolumeHotplugOperation.host == record['admitted_host'],
            ~models.VolumeHotplugOperation.status.in_(
                ('succeeded', 'failed', 'cancelled')
            ),
        )
        .populate_existing().with_for_update()
        .all()
    )
    for operation in inflight:
        candidate = (
            context.session.query(models.BlockDeviceMapping)
            .filter_by(uuid=operation.bdm_uuid, deleted=0)
            .populate_existing().with_for_update()
            .first()
            if operation.bdm_uuid
            else None
        )
        bindings = (
            [storage_contract.bdm_binding(candidate)] if candidate else []
        )
        if not disjoint(snapshot, {operation.volume_id}, bindings):
            contract.conflict()
    ordinary = (
        context.session.query(models.InstanceDeviceMutation)
        .filter_by(admitted_host=record['admitted_host'], closed_at=None)
        .populate_existing().with_for_update()
        .all()
    )
    for operation in ordinary:
        request = jsonutils.loads(operation.request)
        candidates = {
            request.get('volume_id'),
            request.get('new_volume_id'),
        } - {None}
        if (
            operation.id != snapshot['producer_id'] and
            candidates and
            not disjoint(
                snapshot,
                candidates,
                [request['binding']] if 'binding' in request else [],
            )
        ):
            contract.conflict()
    # Same WWID on a different qualified host is normal migration use. On
    # this host an unknown WWID is not evidence of disjoint storage.
    local = (
        context.session.query(models.BlockDeviceMapping)
        .filter(
            models.BlockDeviceMapping.instance_uuid.in_(local_instances),
            models.BlockDeviceMapping.deleted == 0,
            models.BlockDeviceMapping.source_type == 'volume',
        )
        .populate_existing().with_for_update()
        .all()
    )
    for bdm in local:
        if not disjoint(
            snapshot, {bdm.volume_id}, [storage_contract.bdm_binding(bdm)]
        ):
            contract.conflict()


@db.pick_context_manager_reader
def get(context, token):
    return journal._dict(_row(context, token))


@db.pick_context_manager_reader
def find(context, instance_uuid, host, migration_uuid=None):
    if not context.is_admin:
        contract.conflict()
    rows = (
        context.session.query(models.InstanceDeviceMutation)
        .filter_by(
            kind='source_cleanup',
            instance_uuid=instance_uuid,
            admitted_host=host,
        )
        .order_by(models.InstanceDeviceMutation.id)
        .all()
    )
    matches = [
        journal._dict(r)
        for r in rows
        if migration_uuid is None or
        jsonutils.loads(r.request)['migration_uuid'] == migration_uuid
    ]
    if len(matches) != 1:
        contract.conflict()
    return matches[0]


@db.pick_context_manager_writer
def claim(context, token, revision, identity, executor):
    row = _row(context, token)
    publication_barrier(context, row.admitted_host)
    # The host barrier excludes admission and competing claims. Do not lock
    # the source row before _proof takes current instance/producer locks.
    # If the initial read preceded a winning claim, the final revision/owner
    # CAS rejects it; immutable snapshot data cannot confer authority itself.
    record = journal._dict(row)
    _identity(record, identity)
    contract.identity(executor)
    if (
        type(revision) is not int or
        revision != row.revision or
        row.status != 'captured'
    ):
        contract.conflict()
    _proof(context, record)
    if record['request']['directory'] is not None:
        # Filesystem/path observations are not local-only storage proof.
        # Later producers must supply a protected locality contract.
        return journal._cas(
            context, row, {'reason_code': 'source_files_locality_unproven'}
        )
    return journal._cas(
        context,
        row,
        dict(
            status='running',
            owner_role='compute',
            owner_id=executor,
            owner_host=identity['host'],
            owner_generation=1,
        ),
    )


def _locked(context, token, revision, owner, check=True):
    row = _row(context, token)
    record = journal._dict(row)
    journal._validate_owner(record, owner)
    if (
        type(revision) is not int or
        revision != row.revision or
        row.status != 'running'
    ):
        contract.conflict()
    if check:
        _proof(context, record)
    return row, record


def phases(snapshot):
    names = []
    if snapshot['domain'] is not None:
        names.append('source_domain_remove')
    names.extend(
        'source_disconnect:' + b['uuid'] for b in snapshot['bindings']
    )
    if snapshot['directory'] is not None:
        names.append('source_files')
    return names


@db.pick_context_manager_writer
def dispatch(context, token, revision, owner, phase):
    row, record = _locked(context, token, revision, owner)
    required = phases(record['request'])
    if (
        phase not in required or
        phase in record['phases'] or
        any(
            record['phases'].get(p, {}).get('state') != 'CONFIRMED'
            for p in required[: required.index(phase)]
        )
    ):
        contract.conflict()
    intent = dict(snapshot_hash=record['request_hash'], phase=phase)
    grant = dict(
        id=uuidutils.generate_uuid(),
        token_id=token,
        phase=phase,
        seal_hash=contract.digest(intent),
        revision=revision + 1,
        owner_generation=1,
    )
    record['phases'][phase] = dict(
        state='DISPATCHED', intent=intent, hash=grant['seal_hash'], grant=grant
    )
    return journal._cas(context, row, {'phases': record['phases']}), grant


@db.pick_context_manager_writer
def confirm(context, token, revision, owner, grant, result):
    row, record = _locked(context, token, revision, owner)
    phase, state = journal._grant(record, grant)
    if result != dict(
        state='ABSENT', snapshot_hash=record['request_hash'], phase=phase
    ):
        contract.conflict()
    return journal._cas(
        context, row, journal._result(record, phase, result, grant)
    )


@db.pick_context_manager_writer
def unknown(context, token, revision, owner, grant):
    row, record = _locked(context, token, revision, owner, check=False)
    phase, state = journal._grant(record, grant)
    state['state'] = 'UNKNOWN'
    return journal._cas(
        context,
        row,
        dict(
            phases=record['phases'],
            status='needs_reconciliation',
            reason_code='source_cleanup_unknown',
        ),
    )


@db.pick_context_manager_writer
def finish(context, token, revision, owner):
    row, record = _locked(context, token, revision, owner)
    if set(record['phases']) != set(phases(record['request'])) or any(
        p['state'] != 'CONFIRMED' for p in record['phases'].values()
    ):
        contract.conflict()
    return journal._cas(
        context,
        row,
        dict(
            status='succeeded',
            action_receipts=dict(
                record['action_receipts'],
                cleanup=dict(owner=owner, revision=revision),
            ),
        ),
    )


def admission_barrier(context, host, volume_ids, bindings=()):
    """Join source exclusion before publishing a new local volume intention.

    Caller already owns publication_barrier(host), before its instance lock.
    Capture cannot insert an absent row until this admission commits. Existing
    rows are current/locking reads in UUID order, even under REPEATABLE READ.
    Captured rows permit admission; cleanup then sees its committed intention.
    Running/UNKNOWN rows exclude conflicting admissions beyond commit.
    """
    volumes = set(volume_ids) - {None}
    if not volumes or host is None:
        return
    marker = None
    while True:
        query = (
            context.session.query(models.InstanceDeviceMutation)
            .filter_by(kind='source_cleanup', admitted_host=host)
            .filter(models.InstanceDeviceMutation.status != 'succeeded')
        )
        if marker:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = (
            query.order_by(models.InstanceDeviceMutation.id).limit(100).
            populate_existing().with_for_update().all()
        )
        if not rows:
            return
        for row in rows:
            snapshot = jsonutils.loads(row.request)
            if disjoint(snapshot, volumes, bindings):
                continue
            context.session.query(models.InstanceDeviceMutation).filter_by(
                id=row.id
            ).update(
                {'revision': models.InstanceDeviceMutation.revision},
                synchronize_session=False,
            )
            context.session.refresh(row)
            if row.status != 'captured':
                contract.conflict()
        marker = rows[-1].id


def disjoint(snapshot, volume_ids, bindings):
    """Require saved nonempty identity for EVERY candidate before exclusion."""
    from nova.virt.libvirt import lun_hotplug as native

    source_volumes = {b['volume_id'] for b in snapshot['bindings']}
    if source_volumes.intersection(volume_ids):
        return False
    saved = {
        native.identity.normalize_wwid(a['wwid'])
        for a in snapshot['topology']['allocations'].values()
    }
    candidates = {b['volume_id']: b for b in bindings if b is not None}
    source_paths = {
        b['connection_info']['data'].get('device_path')
        for b in snapshot['bindings']
    }
    for volume in volume_ids:
        binding = candidates.get(volume)
        data = (
            (binding.get('connection_info') or {}).get('data', {})
            if binding
            else {}
        )
        wwid = data.get('multipath_id')
        if not wwid or data.get('device_path') in source_paths:
            return False
        try:
            if native.identity.normalize_wwid(wwid) in saved:
                return False
        except exception.LunHotplugConflict:
            return False
    return True
