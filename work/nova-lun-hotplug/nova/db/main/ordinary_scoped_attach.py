# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Current serving-cell admission for the existing scoped attach parent."""
import copy

from nova import objects
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_scoped_attach as contract
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import local_power, models, ordinary_md_reservations
from nova.db.main import ordinary_nvme_attach, share_reservations, volume_secret


@db.pick_context_manager_reader
def _initial(context, token):
    return journal._dict(journal._row(context, token))


def _route(context, initial, host, cell):
    # Private API-mapping comparison outside every cell writer. Connection
    # strings never enter the journal, a digest, output, or exception message.
    common.uuid(cell)
    mapping = objects.InstanceMapping.get_by_instance_uuid(context, initial['instance_uuid'])
    host_cell = objects.HostMapping.get_by_host(context, host).cell_mapping
    mapped_cell = mapping.cell_mapping
    if mapping.project_id != initial['project_id'] or mapped_cell is None or host_cell is None:
        common.conflict()
    def identity(value):
        if (value.uuid != cell or type(value.database_connection) is not str or
                not value.database_connection.strip() or type(value.transport_url) is not str or
                not value.transport_url.strip()):
            common.conflict()
        return value.uuid, value.database_connection, value.transport_url
    left, right = identity(mapped_cell), identity(host_cell)
    if left != right:
        common.conflict()
    return left


def _prepare(context, token, host, cell):
    verified, engine = share_reservations._serving_host(context, host, cell)
    initial = _initial(verified, token)
    route = _route(verified, initial, host, cell)
    return verified, engine, initial, route


def _returned(context, initial, host, cell, route, reply):
    if _route(context, initial, host, cell) != route:
        common.conflict()
    return reply


def _locked(context, engine, initial, host, revision, owner):
    if context.session.get_bind() is not engine:
        common.conflict()
    local_power.publication_barrier(context, host)
    ordinary_nvme_attach._instance(context, initial, host)
    locked = journal._locked(context, initial['id'], revision, owner=owner)
    row, topology, instance = locked
    record = journal._dict(row)
    if (not common.verified_attach(record, common.attach_phase(record)) or
            record['admitted_host'] != host or record['owner_role'] != 'compute' or
            record['instance_uuid'] != initial['instance_uuid'] or
            record['project_id'] != initial['project_id']):
        common.conflict()
    return locked, record


def _binding(context, record, arguments, expected):
    storage_contract.validate_binding(expected)
    marker = arguments[contract.MARKER]
    contract.marker(marker)
    if marker['source_cell_uuid'] != context.cell_uuid:
        common.conflict()
    rows = context.session.query(models.BlockDeviceMapping).filter_by(
        uuid=arguments['bdm_uuid'], instance_uuid=record['instance_uuid'], deleted=0
    ).with_for_update().populate_existing().all()
    if len(rows) != 1:
        common.conflict()
    bdm = journal._attach_bdm(context, record, arguments)
    actual = storage_contract.bdm_binding(bdm)
    before = copy.deepcopy(actual)
    before.update(arguments['bdm_before'])
    if (actual != expected or common.digest(before) != marker['binding_sha256'] or
            bdm.no_device):
        common.conflict()
    return actual


@db.pick_context_manager_writer
def _seal(context, engine, initial, host, revision, owner, intent, expected):
    locked, record = _locked(context, engine, initial, host, revision, owner)
    phase = common.attach_phase(record)
    common.validate_intent(record, phase, intent)
    contract.marker(intent[contract.MARKER])
    # Current ordered history precedes the current BDM lock; no peer Instance
    # lock or native/API read occurs in this transaction.
    peers = ordinary_md_reservations.current(context, host)
    peer_mounts = share_reservations.current(context, host)
    volumes, broad = volume_secret.current(context, host, record['id'])
    if (any(value['operation_id'] != record['id'] for value in peers) or
            any(value['operation_id'] != record['id'] for value in peer_mounts) or
            broad or intent['volume_id'] in volumes):
        common.conflict()
    _binding(context, record, intent, expected)
    return journal._seal(context, record['id'], expected_revision=revision,
        owner=owner, phase=phase, intent=intent, locked=locked)


def seal(context, token, host, cell, revision, owner, intent, expected):
    verified, engine, initial, route = _prepare(context, token, host, cell)
    reply = _seal(verified, engine, initial, host, revision, owner, intent, expected)
    return _returned(verified, initial, host, cell, route, reply)


def _current_locked(context, engine, initial, host, revision, owner, grant, expected, writing=False):
    if writing:
        locked, record = _locked(context, engine, initial, host, revision, owner)
    else:
        if context.session.get_bind() is not engine:
            common.conflict()
        local_power.publication_barrier(context, host)
        instance = ordinary_nvme_attach._instance(context, initial, host)
        topology = journal._topology(context, instance.uuid)
        rows = context.session.query(models.InstanceDeviceMutation).filter_by(
            id=initial['id']).with_for_update().populate_existing().all()
        if len(rows) != 1:
            common.conflict()
        row = rows[0]; record = journal._dict(row)
        if (type(revision) is not int or revision != row.revision or row.status != 'open' or
                row.closed_at is not None or row.admitted_host != host or
                row.instance_uuid != initial['instance_uuid'] or row.project_id != initial['project_id'] or
                row.owner_role != 'compute'):
            common.conflict()
        journal._validate_owner(record, owner)
        journal._state(row, instance)
        locked = row, topology, instance
    phase, state = journal._grant(record, grant)
    contract.state(record)
    # The sealed managed revision/hash/snapshot must still match the locked
    # topology. This also rejects topology appearance or disappearance.
    journal._check_baseline(locked[1], locked[2], state['intent']['arguments']['baseline'])
    actual = _binding(context, record, state['intent']['arguments'], expected)
    connected = state.get('local_receipts', {}).get('bdm_connected')
    if connected is None:
        if any(actual[key] != state['intent']['arguments']['bdm_before'][key]
               for key in ('connection_info', 'volume_size')):
            common.conflict()
    elif connected['output'] != common.connected_output(actual['uuid'], actual['volume_id'],
            actual['attachment_id'], actual['connection_info'], actual['volume_size']):
        common.conflict()
    return locked, record, actual


@db.pick_context_manager_writer
def _current(context, engine, initial, host, revision, owner, grant, expected):
    unused, record, actual = _current_locked(context, engine, initial, host, revision, owner, grant, expected)
    return dict(record=record, binding=actual)


def current(context, token, host, cell, revision, owner, grant, expected):
    verified, engine, initial, route = _prepare(context, token, host, cell)
    reply = _current(verified, engine, initial, host, revision, owner, grant, expected)
    return _returned(verified, initial, host, cell, route, reply)


@db.pick_context_manager_writer
def _selected(context, engine, initial, host, revision, owner, grant, expected, connection_info):
    locked, record, actual = _current_locked(context, engine, initial, host, revision, owner, grant, expected, writing=True)
    output = contract.selected_output(record, connection_info)
    state = record['phases'][grant['phase']]
    receipts = state.get('local_receipts', {})
    previous = receipts.get(contract.CHECKPOINT)
    if previous is not None:
        if previous['output'] != output or set(receipts) != {contract.CHECKPOINT}:
            common.conflict()
        return record
    if receipts:
        common.conflict()
    receipt = dict(checkpoint=contract.CHECKPOINT, token_id=record['id'], phase=grant['phase'],
        seal_hash=state['hash'], grant=copy.deepcopy(grant), owner_generation=grant['owner_generation'],
        input_hash=common.digest(output), output_hash=common.digest(output), output=output,
        before_revision=revision, committed_revision=revision + 1)
    receipt['hash'] = common.digest(receipt)
    state['local_receipts'] = {contract.CHECKPOINT: receipt}
    common.local_chain(dict(record, revision=revision + 1), grant)
    return journal._cas(context, locked[0], dict(phases=record['phases']))


def selected(context, token, host, cell, revision, owner, grant, expected, connection_info):
    verified, engine, initial, route = _prepare(context, token, host, cell)
    reply = _selected(verified, engine, initial, host, revision, owner, grant, expected, connection_info)
    return _returned(verified, initial, host, cell, route, reply)
