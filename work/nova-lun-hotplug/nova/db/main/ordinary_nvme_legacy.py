# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed local-consumer exclusion; no callback, private CI, or native effect."""
import copy

from oslo_serialization import jsonutils
from oslo_utils import timeutils, uuidutils

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as resources
from nova.compute import ordinary_nvme_consumer as consumer
from nova.compute import ordinary_nvme_legacy as contract
from nova.compute import volume_secret_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import local_power, models, ordinary_md_reservations, share_reservations
from nova.db.main import volume_secret


def _instance(context, instance_uuid, project_id):
    rows = context.session.query(models.Instance).filter_by(uuid=instance_uuid).with_for_update().populate_existing().all()
    if len(rows) > 1 or rows and rows[0].project_id != project_id:
        common.conflict()
    return rows[0] if rows else None


def _history_projects(context, instance_uuid, project_id):
    # Retained post-delete journals must not be reassigned to another project.
    for model in (models.InstanceDeviceMutation, models.VolumeHotplugOperation):
        marker = None
        while True:
            query = context.session.query(model.id, model.project_id).filter(model.instance_uuid == instance_uuid)
            if marker is not None: query = query.filter(model.id > marker)
            rows = query.order_by(model.id).limit(100).with_for_update().all()
            if not rows: break
            if any(row.project_id != project_id for row in rows): common.conflict()
            marker = rows[-1].id


def _correlation(context, instance, request, host):
    current = 'absent' if instance is None else 'deleted' if instance.deleted else 'current'
    result = dict(version=1, kind='legacy_call', instance_state=current,
        current_host=instance.host if instance is not None else None,
        bdm_uuid=None, attachment_id=None, mode='call_only')
    volume = request['consumer']['volume_id']
    if current != 'current' or instance.host != host or volume is None:
        return result
    rows = context.session.query(models.BlockDeviceMapping).filter_by(
        instance_uuid=instance.uuid, volume_id=volume, deleted=0).with_for_update().populate_existing().all()
    if len(rows) > 1: common.conflict()
    if not rows: return result
    bdm = rows[0]
    try:
        ci = jsonutils.loads(bdm.connection_info) if bdm.connection_info else None
    except (TypeError, ValueError):
        return result
    if not isinstance(ci, dict) or ci.get('driver_volume_type') != 'nvmeof': return result
    keys = consumer.resource_keys(ci, volume) | {('md_parent', '/dev/md')}
    if ('all_host', '*') not in keys and keys == set(map(tuple, request['footprint']['keys'])):
        result.update(mode='current_public_match', bdm_uuid=bdm.uuid, attachment_id=bdm.attachment_id)
    return result


@db.pick_context_manager_writer
def _publish(context, engine, token, host, executor, request, expected_binding=None):
    if context.session.get_bind() is not engine: common.conflict()
    local_power.publication_barrier(context, host)  # First cell query, before own row/current peers.
    contract.validate_request(request)
    if request['source_cell_uuid'] != context.cell_uuid: common.conflict()
    common.uuid(token); common.uuid(executor)
    selected = request['consumer']
    instance = _instance(context, selected['instance_uuid'], selected['project_id'])
    if instance is not None and not instance.deleted:
        instance = journal.instance_barrier(context, instance.uuid, project_id=selected['project_id'])
    topology = journal._topology(context, selected['instance_uuid'])
    initial = request['arguments'].get('initialization')
    if initial is not None:
        if (instance is None or instance.deleted or instance.host != host or
                instance.project_id != selected['project_id'] or topology is not None):
            common.conflict()
        if initial['origin'] == 'initial_build' and (
                instance.vm_state != 'building' or instance.task_state != 'spawning' or
                instance.launched_at is not None):
            common.conflict()
    if (topology is not None and topology.active_operation_id or
            journal._open(context, selected['instance_uuid'], include_waiting=True)):
        common.conflict()
    _history_projects(context, selected['instance_uuid'], selected['project_id'])
    if context.session.query(models.InstanceDeviceMutation.id).filter_by(id=token).with_for_update().first():
        common.conflict()  # No publication replay returns an executable grant.
    peers = ordinary_md_reservations.current(context, host)
    secret_peers = volume_secret.current(context, host, token)
    frontend = request['arguments'].get('frontend')
    if frontend is not None:
        from nova.db.main import ordinary_nvme_swap
        ordinary_nvme_swap.check_frontend_reference(context, host, selected['project_id'], expected_binding, frontend)
        expected_keys = consumer.resource_keys(expected_binding['connection_info'], selected['volume_id']) | {('md_parent', '/dev/md')}
        if request['footprint']['keys'] != [list(key) for key in sorted(expected_keys)]:
            common.conflict()
    elif expected_binding is not None:
        common.conflict()
    correlation = _correlation(context, instance, request, host)
    if frontend is not None:
        from nova.compute import storage_contract
        rows = context.session.query(models.BlockDeviceMapping).filter_by(
            uuid=expected_binding['uuid'], instance_uuid=selected['instance_uuid'], deleted=0
        ).with_for_update().populate_existing().all()
        if (instance is None or instance.deleted or instance.host != host or
                len(rows) != 1 or storage_contract.bdm_binding(rows[0]) != expected_binding):
            common.conflict()
    record = dict(id=token, instance_uuid=selected['instance_uuid'], project_id=selected['project_id'],
        kind=contract.KIND, flow_version=1, request=copy.deepcopy(request), request_hash=common.digest(request),
        admitted_host=host, admission_generation=instance.device_admission_generation if correlation['instance_state'] == 'current' else 0,
        revision=1, owner_generation=1, owner_role='compute', owner_id=executor, owner_host=host,
        status='running', handoff=None, phases={}, phase_results={},
        action_receipts=dict(legacy_nvme=correlation), reason_code=None, closed_at=None)
    intent = contract.intent(record)
    phase = 'legacy_nvme_' + request['action']
    grant = dict(id=uuidutils.generate_uuid(), token_id=token, phase=phase, seal_hash=common.digest(intent),
                 revision=1, owner_generation=1)
    record['phases'][phase] = dict(state='DISPATCHED', intent=intent, hash=common.digest(intent), grant=grant)
    requested = contract.pending(record)
    volumes, hostwide = volume_secret_contract.exclusion(record)
    peer_volumes, peer_hostwide = secret_peers
    if (hostwide and (peer_hostwide or peer_volumes) or
            peer_hostwide and (hostwide or volumes) or volumes & peer_volumes):
        common.conflict()
    if any(resources.overlap(peer, value) for peer in peers for value in requested):
        common.conflict()
    values = copy.deepcopy(record)
    for key in journal.JSON_FIELDS:
        if values[key] is not None: values[key] = common.canonical(values[key])
    row = models.InstanceDeviceMutation(**values)
    context.session.add(row); context.session.flush()
    return journal._dict(row)


def publish(context, token, host, cell, executor, request, expected_binding=None):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _publish(verified, engine, token, host, executor, request, expected_binding)


@db.pick_context_manager_writer
def _transition(context, engine, token, host, selected, revision, owner, grant, output):
    if context.session.get_bind() is not engine: common.conflict()
    local_power.publication_barrier(context, host)
    common.exact(selected, ('instance_uuid', 'project_id', 'volume_id'))
    common.uuid(selected['instance_uuid']); common.identity(selected['project_id'])
    if selected['volume_id'] is not None: common.uuid(selected['volume_id'])
    _instance(context, selected['instance_uuid'], selected['project_id'])
    row = context.session.query(models.InstanceDeviceMutation).filter_by(id=token).with_for_update().populate_existing().first()
    if row is None: common.conflict()
    record = journal._dict(row)
    if selected != record['request']['consumer']: common.conflict()
    status, actual = contract.state(record)
    if (row.admitted_host != host or record['request']['source_cell_uuid'] != context.cell_uuid or
            type(revision) is not int or row.revision != revision or journal._owner(record) != owner or
            actual != grant or status != 'DISPATCHED' or row.closed_at is not None):
        common.conflict()
    phases = copy.deepcopy(record['phases'])
    if output is None:
        phases[grant['phase']]['state'] = 'UNKNOWN'
        return journal._cas(context, row, dict(phases=phases, status='needs_reconciliation', reason_code='native_uncertain'))
    common.exact(output, ('version', 'completed', 'action'))
    if type(output['version']) is not int or output != dict(version=1, completed=True, action=record['request']['action']) or output['completed'] is not True:
        common.conflict()
    phases[grant['phase']]['state'] = 'CONFIRMED'
    results = {grant['phase']: dict(output=copy.deepcopy(output), output_hash=common.digest(output),
        seal_hash=grant['seal_hash'], grant=copy.deepcopy(grant), dispatch_revision=grant['revision'],
        owner_generation=grant['owner_generation'])}
    candidate = dict(record, phases=phases, phase_results=results)
    contract.state(candidate)
    return journal._cas(context, row, dict(phases=phases, phase_results=results,
        status='succeeded', closed_at=timeutils.utcnow(), reason_code=None))


def confirm(context, token, host, cell, selected, revision, owner, grant, output):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _transition(verified, engine, token, host, selected, revision, owner, grant, output)


def unknown(context, token, host, cell, selected, revision, owner, grant):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _transition(verified, engine, token, host, selected, revision, owner, grant, None)
