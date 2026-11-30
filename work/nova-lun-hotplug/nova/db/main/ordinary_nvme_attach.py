# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Current incoming BDM publication and same-grant staging; no native I/O."""
import copy

from oslo_utils import timeutils, uuidutils

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as resources
from nova.compute import ordinary_nvme_attach as contract
from nova.compute import ordinary_nvme_legacy
from nova.compute import storage_contract, volume_secret_contract
from nova.db.main import api as db, device_mutation as journal, local_power, models
from nova.db.main import ordinary_md_reservations, share_reservations, volume_secret


def _instance(context, selected, host):
    rows = context.session.query(models.Instance).filter_by(
        uuid=selected['instance_uuid'], deleted=0).with_for_update().populate_existing().all()
    if len(rows) != 1 or rows[0].project_id != selected['project_id'] or rows[0].host != host:
        common.conflict()
    return rows[0]


def _bdm(context, request, expected):
    storage_contract.validate_binding(expected)
    selected, args = request['consumer'], request['arguments']
    rows = context.session.query(models.BlockDeviceMapping).filter_by(
        uuid=selected['bdm_uuid'], instance_uuid=selected['instance_uuid'], deleted=0
    ).with_for_update().populate_existing().all()
    if len(rows) != 1:
        common.conflict()
    bdm = rows[0]
    if (bdm.volume_id != selected['volume_id'] or bdm.attachment_id != selected['attachment_id'] or
            bdm.device_name != args['mountpoint'] or bdm.disk_bus != args['disk_bus'] or
            bdm.device_type != args['device_type'] or bdm.tag != args['tag'] or bdm.no_device or
            storage_contract.bdm_binding(bdm) != expected):
        common.conflict()
    return bdm


@db.pick_context_manager_writer
def _publish(context, engine, token, host, executor, request, before):
    if context.session.get_bind() is not engine:
        common.conflict()
    local_power.publication_barrier(context, host)
    contract.validate_request(request)
    common.uuid(token); common.uuid(executor)
    if request['source_cell_uuid'] != context.cell_uuid:
        common.conflict()
    selected = request['consumer']
    instance = _instance(context, selected, host)
    instance = journal.instance_barrier(context, instance.uuid, project_id=selected['project_id'],
                                        predicates=dict(host=host))
    # This is incoming native use, not a source-cleanup call-only correlation.
    if journal._topology(context, instance.uuid) is not None or journal._open(context, instance.uuid, include_waiting=True):
        common.conflict()
    if context.session.query(models.InstanceDeviceMutation.id).filter_by(id=token).with_for_update().first():
        common.conflict()
    peers = ordinary_md_reservations.current(context, host)
    peer_volumes, peer_hostwide = volume_secret.current(context, host, token)
    bdm = _bdm(context, request, before)
    correlation = dict(version=1, kind='incoming_bdm', bdm_uuid=bdm.uuid,
                       volume_id=bdm.volume_id, attachment_id=bdm.attachment_id)
    record = dict(id=token, instance_uuid=instance.uuid, project_id=selected['project_id'],
        kind=contract.KIND, flow_version=1, request=copy.deepcopy(request), request_hash=common.digest(request),
        admitted_host=host, admission_generation=instance.device_admission_generation,
        revision=1, owner_generation=1, owner_role='compute', owner_id=executor, owner_host=host,
        status='running', handoff=None, phases={}, phase_results={},
        action_receipts={contract.KIND: correlation}, reason_code=None, closed_at=None)
    intent = contract.intent(record)
    grant = dict(id=uuidutils.generate_uuid(), token_id=token, phase=contract.PHASE,
                 seal_hash=common.digest(intent), revision=1, owner_generation=1)
    record['phases'][contract.PHASE] = dict(state='DISPATCHED', intent=intent, hash=common.digest(intent), grant=grant)
    requested = contract.pending(record)
    volumes, unused = volume_secret_contract.exclusion(record)
    if peer_hostwide or volumes & peer_volumes or any(
            resources.overlap(peer, value) for peer in peers for value in requested):
        common.conflict()
    values = copy.deepcopy(record)
    for key in journal.JSON_FIELDS:
        if values[key] is not None:
            values[key] = common.canonical(values[key])
    row = models.InstanceDeviceMutation(**values)
    context.session.add(row); context.session.flush()
    return journal._dict(row)


def publish(context, token, host, cell, executor, request, before):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _publish(verified, engine, token, host, executor, request, before)


def _locked(context, engine, token, host, selected, revision, owner, grant):
    if context.session.get_bind() is not engine:
        common.conflict()
    local_power.publication_barrier(context, host)
    common.exact(selected, ('instance_uuid', 'project_id', 'bdm_uuid', 'volume_id', 'attachment_id'))
    common.uuid(selected['instance_uuid']); common.identity(selected['project_id'])
    instance = _instance(context, selected, host)
    row = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=token).with_for_update().populate_existing().first()
    if row is None:
        common.conflict()
    record = journal._dict(row)
    state, actual = contract.state(record)
    if (selected != record['request']['consumer'] or row.admitted_host != host or
            record['request']['source_cell_uuid'] != context.cell_uuid or
            type(revision) is not int or revision != row.revision or journal._owner(record) != owner or
            actual != grant or state != 'DISPATCHED' or row.closed_at is not None):
        common.conflict()
    return instance, row, record


@db.pick_context_manager_writer
def _current(context, engine, token, host, selected, revision, owner, grant, expected):
    # Locking current observations in the publication order. The Service anchor
    # may issue a no-op write; no logical journal/BDM state or grant advances.
    instance, row, record = _locked(context, engine, token, host, selected, revision, owner, grant)
    if instance.device_admission_generation != record['admission_generation']:
        common.conflict()
    bdm = _bdm(context, record['request'], expected)
    return dict(record=record, binding=storage_contract.bdm_binding(bdm))


def current(context, token, host, cell, selected, revision, owner, grant, expected):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _current(verified, engine, token, host, selected, revision, owner, grant, expected)


@db.pick_context_manager_writer
def _stage(context, engine, token, host, selected, revision, owner, grant, before, connection_info, volume_size):
    instance, row, record = _locked(context, engine, token, host, selected, revision, owner, grant)
    if instance.device_admission_generation != record['admission_generation'] or contract.staged(record) is not None:
        common.conflict()
    common.validate_connected(connection_info, volume_size)
    if (connection_info.get('driver_volume_type') != 'nvmeof' or
            ordinary_nvme_legacy.volume_id(connection_info) != selected['volume_id']):
        common.conflict()
    bdm = _bdm(context, record['request'], before)
    receipts = copy.deepcopy(record['action_receipts'])
    receipts[contract.STAGED] = dict(version=1, grant=copy.deepcopy(grant),
        bdm_uuid=bdm.uuid, volume_id=bdm.volume_id, attachment_id=bdm.attachment_id,
        mountpoint=bdm.device_name, volume_size=volume_size, revision=row.revision + 1)
    contract.state(dict(record, action_receipts=receipts, revision=row.revision + 1))
    bdm.connection_info = common.canonical(connection_info)
    bdm.volume_size = volume_size
    context.session.flush()
    saved = journal._cas(context, row, dict(action_receipts=receipts))
    return dict(record=saved, binding=storage_contract.bdm_binding(bdm))


def stage(context, token, host, cell, selected, revision, owner, grant, before, connection_info, volume_size):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _stage(verified, engine, token, host, selected, revision, owner, grant, before, connection_info, volume_size)


@db.pick_context_manager_writer
def _transition(context, engine, token, host, selected, revision, owner, grant, before, output):
    instance, row, record = _locked(context, engine, token, host, selected, revision, owner, grant)
    phases = copy.deepcopy(record['phases'])
    if output is None:
        # A changed/deleted BDM cannot erase a previously dispatched effect.
        phases[contract.PHASE]['state'] = 'UNKNOWN'
        return journal._cas(context, row, dict(phases=phases, status='needs_reconciliation', reason_code='native_uncertain'))
    if instance.device_admission_generation != record['admission_generation']:
        common.conflict()
    contract.validate_output(record, output)
    bdm = _bdm(context, record['request'], before)
    staged = contract.staged(record)
    if staged is not None and (bdm.volume_size != staged['volume_size'] or
            not isinstance(before['connection_info'], dict) or
            before['connection_info'].get('driver_volume_type') != 'nvmeof' or
            ordinary_nvme_legacy.volume_id(before['connection_info']) != selected['volume_id']):
        common.conflict()
    phases[contract.PHASE]['state'] = 'CONFIRMED'
    results = {contract.PHASE: dict(output=copy.deepcopy(output), output_hash=common.digest(output),
        seal_hash=grant['seal_hash'], grant=copy.deepcopy(grant), dispatch_revision=grant['revision'],
        owner_generation=grant['owner_generation'])}
    contract.state(dict(record, phases=phases, phase_results=results))
    return journal._cas(context, row, dict(phases=phases, phase_results=results,
        status='succeeded', closed_at=timeutils.utcnow(), reason_code=None))


def transition(context, token, host, cell, selected, revision, owner, grant, before, output):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _transition(verified, engine, token, host, selected, revision, owner, grant, before, output)
