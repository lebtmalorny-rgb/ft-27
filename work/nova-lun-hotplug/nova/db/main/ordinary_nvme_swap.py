# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed ordinary swap publication; no native work or private CI journal."""
import copy

from oslo_serialization import jsonutils
from oslo_utils import timeutils, uuidutils

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as resources
from nova.compute import ordinary_nvme_swap as contract
from nova.compute import volume_secret_contract
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import local_power, models, ordinary_md_reservations, share_reservations, volume_secret


def _instance(context, selected, host):
    rows = context.session.query(models.Instance).filter_by(
        uuid=selected['instance_uuid'], deleted=0).with_for_update().populate_existing().all()
    if len(rows) != 1 or rows[0].project_id != selected['project_id'] or rows[0].host != host:
        common.conflict()
    return rows[0]


def _bdm(context, request, before):
    selected = request['consumer']
    rows = context.session.query(models.BlockDeviceMapping).filter_by(
        uuid=selected['bdm_uuid'], instance_uuid=selected['instance_uuid'], deleted=0
    ).with_for_update().populate_existing().all()
    if len(rows) != 1:
        common.conflict()
    bdm = rows[0]
    if (bdm.volume_id != selected['old_volume_id'] or bdm.device_name != request['arguments']['mountpoint'] or
            bdm.source_type != 'volume' or bdm.destination_type != 'volume' or bdm.no_device or
            bdm.device_type not in (None, 'disk')):
        common.conflict()
    storage_contract.validate_binding(before)
    if storage_contract.bdm_binding(bdm) != before:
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
    topology = journal._topology(context, instance.uuid)
    if topology is not None and topology.active_operation_id or journal._open(context, instance.uuid, include_waiting=True):
        common.conflict()
    if context.session.query(models.InstanceDeviceMutation.id).filter_by(id=token).with_for_update().first():
        common.conflict()
    # Every peer journal read precedes the current BDM lock. Never acquire peer
    # Instance locks, or use a previously established RR view for this scan.
    peers = ordinary_md_reservations.current(context, host)
    peer_volumes, peer_hostwide = volume_secret.current(context, host, token)
    peer_mounts = share_reservations.current(context, host)
    bdm = _bdm(context, request, before)
    try:
        ci = jsonutils.loads(bdm.connection_info) if bdm.connection_info else None
    except (TypeError, ValueError):
        ci = None
    protocol = ci.get('driver_volume_type') if isinstance(ci, dict) else None
    if protocol not in contract.PROTOCOLS:
        protocol = None  # Unresolved is not positive non-NVMe evidence.
    correlation = dict(version=1, kind='swap_call', bdm_uuid=bdm.uuid,
        old_volume_id=bdm.volume_id, old_attachment_id=bdm.attachment_id, old_protocol=protocol)
    # The candidate is server-derived from a current locked original entry.
    # It becomes part of the immutable intent; no native work occurs here.
    if before['tag']:
        from nova.compute import ordinary_swap_metadata
        extra = context.session.query(models.InstanceExtra).filter_by(
            instance_uuid=instance.uuid).with_for_update().populate_existing().first()
        metadata = (jsonutils.loads(extra.device_metadata)
                    if extra is not None and extra.device_metadata is not None else None)
        candidate = ordinary_swap_metadata.candidate(before, metadata)
        if candidate is not None:
            correlation.update(version=2, metadata_refresh=candidate)
    record = dict(id=token, instance_uuid=instance.uuid, project_id=selected['project_id'],
        kind=contract.KIND, flow_version=1, request=copy.deepcopy(request), request_hash=common.digest(request),
        admitted_host=host, admission_generation=instance.device_admission_generation,
        revision=1, owner_generation=1, owner_role='compute', owner_id=executor, owner_host=host,
        status='running', handoff=None, phases={}, phase_results={},
        action_receipts=dict(ordinary_nvme_swap=correlation), reason_code=None, closed_at=None)
    intent = contract.intent(record)
    grant = dict(id=uuidutils.generate_uuid(), token_id=token, phase=contract.PHASE,
                 seal_hash=common.digest(intent), revision=1, owner_generation=1)
    record['phases'][contract.PHASE] = dict(state='DISPATCHED', intent=intent, hash=common.digest(intent), grant=grant)
    requested = contract.pending(record)
    volumes, unused = volume_secret_contract.exclusion(record)
    if peer_mounts or peer_hostwide or volumes & peer_volumes or any(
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


@db.pick_context_manager_writer
def _transition(context, engine, token, host, selected, revision, owner, grant, before, output, connection_info=None):
    if context.session.get_bind() is not engine:
        common.conflict()
    local_power.publication_barrier(context, host)
    common.exact(selected, ('instance_uuid', 'project_id', 'old_volume_id', 'new_volume_id', 'bdm_uuid'))
    common.uuid(selected['instance_uuid']); common.identity(selected['project_id'])
    instance = _instance(context, selected, host)
    row = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=token).with_for_update().populate_existing().first()
    if row is None:
        common.conflict()
    record = journal._dict(row)
    status, actual = contract.state(record)
    if (selected != record['request']['consumer'] or row.admitted_host != host or
            record['request']['source_cell_uuid'] != context.cell_uuid or
            type(revision) is not int or revision != row.revision or journal._owner(record) != owner or
            actual != grant or status != 'DISPATCHED' or row.closed_at is not None):
        common.conflict()
    phases = copy.deepcopy(record['phases'])
    if output is None:
        if connection_info is not None:
            common.conflict()
        phases[contract.PHASE]['state'] = 'UNKNOWN'
        return journal._cas(context, row, dict(phases=phases, status='needs_reconciliation', reason_code='native_uncertain'))
    if instance.device_admission_generation != record['admission_generation']:
        common.conflict()
    contract.validate_output(record, output)
    if (output['disposition'] == 'swapped') != (connection_info is not None):
        common.conflict()  # Only the fixed atomic BDM writer may close a swap.
    bdm = _bdm(context, record['request'], before)
    if bdm.attachment_id != record['action_receipts']['ordinary_nvme_swap']['old_attachment_id']:
        common.conflict()
    if connection_info is not None:
        args = record['request']['arguments']
        size = args['resize_to'] or bdm.volume_size
        common.validate_connected(connection_info, size)
        data = connection_info.get('data')
        if (connection_info.get('driver_volume_type') != output['new_protocol'] or
                not isinstance(data, dict) or any(value != output['save_volume_id'] for value in (
                    connection_info.get('serial'), connection_info.get('volume_id'), data.get('volume_id')))):
            common.conflict()
        if output['version'] in (3, 4):
            realized = dict(before, volume_id=output['save_volume_id'],
                attachment_id=args['new_attachment_id'] or before['attachment_id'])
            if not contract.matches_frontend(output['frontend'], realized):
                common.conflict()
        if output['version'] == 2 or output['version'] in (3, 4) and output['nfs'] is not None:
            from nova.compute import ordinary_nfs_swap
            realized = dict(before, connection_info=connection_info,
                volume_id=output['save_volume_id'], attachment_id=(args['new_attachment_id']
                    if args['new_attachment_id'] is not None else before['attachment_id']))
            for side, binding in (('old', before), ('new', realized)):
                slot = output['nfs'][side]
                if slot is not None and not ordinary_nfs_swap.matches_binding(slot['reference'], binding):
                    common.conflict()
        if output['version'] == 4:
            from nova.compute import ordinary_swap_metadata
            extra = context.session.query(models.InstanceExtra).filter_by(
                instance_uuid=instance.uuid).with_for_update().populate_existing().one()
            actual_metadata = (jsonutils.loads(extra.device_metadata)
                               if extra.device_metadata is not None else None)
            after_metadata, metadata_result = ordinary_swap_metadata.refresh(
                record['action_receipts']['ordinary_nvme_swap']['metadata_refresh'],
                before, actual_metadata, output['save_volume_id'])
            if metadata_result != output['metadata_refresh']:
                common.conflict()
            extra.device_metadata = common.canonical(after_metadata)
        bdm.connection_info = common.canonical(connection_info)
        bdm.volume_id, bdm.volume_size = output['save_volume_id'], size
        bdm.source_type, bdm.destination_type, bdm.snapshot_id, bdm.no_device = 'volume', 'volume', None, False
        if args['new_attachment_id'] is not None:
            bdm.attachment_id = args['new_attachment_id']
        context.session.flush()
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


def save(context, token, host, cell, selected, revision, owner, grant, before, output, connection_info):
    if not isinstance(connection_info, dict):
        common.conflict()
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _transition(verified, engine, token, host, selected, revision, owner, grant, before, output, connection_info)


_FRONTEND_PAGE = 100


def current_frontend_reference(context, host, project, binding):
    """Journal-lock stage shared by observation and effect publication."""
    from nova import exception
    if journal.ordinary_nvme_pending(context, binding['instance_uuid']):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    marker, selected = None, None
    while True:
        query = context.session.query(models.InstanceDeviceMutation).filter_by(
            instance_uuid=binding['instance_uuid'], kind=contract.KIND)
        if marker is not None:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = query.order_by(models.InstanceDeviceMutation.id).limit(
            _FRONTEND_PAGE).with_for_update().populate_existing().all()
        if not rows:
            break
        for row in rows:
            record = journal._dict(row)
            status, grant = contract.state(record)
            if status != 'CONFIRMED':
                raise exception.OrdinaryNVMeConsumerIncomplete()
            output = common.output(record, contract.PHASE)
            value = output.get('frontend')
            if value is None and output['version'] == 2:
                slot = output['nfs']['new']
                if slot is not None:
                    ref = slot['reference']
                    value = {key: ref[key] for key in ('version', 'instance_uuid',
                        'bdm_uuid', 'volume_id', 'attachment_id', 'target', 'serial')}
            if value is None or not contract.matches_frontend(value, binding):
                continue
            if (record['admitted_host'] != host or record['project_id'] != project or
                    record['request']['source_cell_uuid'] != context.cell_uuid):
                common.conflict()  # No implicit migration/attachment lineage.
            if selected is not None and selected['frontend'] != value:
                common.conflict()
            if selected is None:
                selected = dict(operation_id=record['id'], grant=copy.deepcopy(grant),
                                frontend=copy.deepcopy(value))
        marker = rows[-1].id
    return selected


@db.pick_context_manager_writer
def _frontend(context, engine, host, project, binding):
    """Current association only; no native grant, journal write or replay."""
    from nova.compute import local_power_contract
    if context.session.get_bind() is not engine:
        common.conflict()
    storage_contract.validate_binding(binding)
    common.identity(project)
    services = context.session.query(models.Service.version).filter_by(
        host=host, binary='nova-compute', deleted=0).with_for_update().all()
    if (len(services) != 1 or type(services[0].version) is not int or
            services[0].version < local_power_contract.SERVICE_VERSION):
        common.conflict()
    _instance(context, dict(instance_uuid=binding['instance_uuid'], project_id=project), host)
    selected = current_frontend_reference(context, host, project, binding)
    # Last lock class is current BDM; never query peer journals after this.
    rows = context.session.query(models.BlockDeviceMapping).filter_by(
        uuid=binding['uuid'], instance_uuid=binding['instance_uuid'], deleted=0
    ).with_for_update().populate_existing().all()
    if len(rows) != 1 or storage_contract.bdm_binding(rows[0]) != binding:
        common.conflict()
    return dict(version=1, host=host, cell_uuid=context.cell_uuid,
                instance_uuid=binding['instance_uuid'], reference=selected)


def frontend(context, host, cell, project, binding):
    verified, engine = share_reservations._serving_host(context, host, cell)
    return _frontend(verified, engine, host, project, binding)


def check_frontend_reference(context, host, project, binding, reference):
    """Publisher journal-lock stage; current BDM comparison follows separately."""
    contract.frontend_reference(reference)
    storage_contract.validate_binding(binding)
    if not contract.matches_frontend(reference['frontend'], binding):
        common.conflict()
    current = current_frontend_reference(context, host, project, binding)
    if current is None or current['frontend'] != reference['frontend']:
        common.conflict()
    row = context.session.query(models.InstanceDeviceMutation).filter_by(
        id=reference['operation_id']).with_for_update().populate_existing().first()
    if row is None:
        common.conflict()
    record = journal._dict(row)
    status, grant = contract.state(record)
    if (status != 'CONFIRMED' or grant != reference['grant'] or
            record['instance_uuid'] != binding['instance_uuid'] or record['project_id'] != project or
            record['admitted_host'] != host or record['request']['source_cell_uuid'] != context.cell_uuid):
        common.conflict()
    output = common.output(record, contract.PHASE)
    value = output.get('frontend')
    if value is None and output['version'] == 2 and output['nfs']['new'] is not None:
        ref = output['nfs']['new']['reference']
        value = {key: ref[key] for key in ('version', 'instance_uuid', 'bdm_uuid',
            'volume_id', 'attachment_id', 'target', 'serial')}
    if value != reference['frontend']:
        common.conflict()


def check_nfs_reference(context, host, project, binding, selected):
    """Journal-lock stage only; never interleave candidate BDM reads."""
    from nova.compute import ordinary_nfs_swap
    ordinary_nfs_swap.reference(selected)
    marker, found = None, False
    while True:
        query = context.session.query(models.InstanceDeviceMutation).filter_by(
            instance_uuid=binding['instance_uuid'], kind=contract.KIND)
        if marker is not None:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = query.order_by(models.InstanceDeviceMutation.id).limit(
            _FRONTEND_PAGE).with_for_update().populate_existing().all()
        if not rows:
            break
        for row in rows:
            record = journal._dict(row)
            status, unused = contract.state(record)
            if status != 'CONFIRMED':
                common.conflict()
            slot = (common.output(record, contract.PHASE).get('nfs') or {}).get('new')
            if slot is None or not ordinary_nfs_swap.matches_binding(slot['reference'], binding):
                continue
            if (found or slot['reference'] != selected or slot['outcome'] != 'mounted' or
                    record['project_id'] != project or record['admitted_host'] != host or
                    record['request']['source_cell_uuid'] != context.cell_uuid):
                common.conflict()
            found = True
        marker = rows[-1].id
    if not found:
        common.conflict()
