# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Destination connection receipts; never writes the source BDM."""

import functools

from oslo_utils import uuidutils
from sqlalchemy import exc as sa_exc
from sqlalchemy.engine import url as sa_url

from nova.compute import device_mutation as owners
from nova.compute import device_mutation_contract as contract
from nova.compute import lun_target
from nova.compute import storage_contract
from nova import context as nova_context
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import startup
from nova import exception
from nova import objects


@db.pick_context_manager_reader
def _cell_record(context, token_id):
    return journal._dict(journal._row(context, token_id))


def _serving_cell(context, token_id, target):
    """Bind API identity to the actual serving DB, never a caller cell flag.

    API reads finish before the writer transaction. URLs stay internal.
    Distinct SQLite engines cannot prove identity through their common URL.
    """
    db._check_db_access()
    manager = db.get_context_manager(context)
    engine = db.get_engine(context=context)
    record = _cell_record(context, token_id)
    if record['request'].get('action') not in lun_target.ACTIONS:
        contract.conflict()
    if target is None:
        target = record['action_receipts'].get('destination', {}).get('target')
    contract.exact(target, ('host', 'node', 'cell_uuid', 'root_provider_uuid'))
    try:
        cell = objects.InstanceMapping.get_by_instance_uuid(
            context, record['instance_uuid']).cell_mapping
        target_cell = objects.HostMapping.get_by_host(
            context, target['host']).cell_mapping
        source_host = record['request']['binding']['host']
        source_cell = (objects.HostMapping.get_by_host(
            context, source_host).cell_mapping if source_host else cell)
    except (exception.NotFound, exception.HostMappingNotFound):
        contract.conflict()
    if (cell is None or target_cell is None or source_cell is None or
            not isinstance(cell.database_connection, str) or
            not cell.database_connection.strip() or
            cell.uuid == objects.CellMapping.CELL0_UUID or
            cell.uuid != target_cell.uuid or cell.uuid != source_cell.uuid or
            cell.uuid != target['cell_uuid'] or
            record['request'].get('source_cell_uuid', cell.uuid) != cell.uuid):
        contract.conflict()
    # CELL_CACHE is keyed only by UUID. A matching cached engine is not proof
    # that its URL agrees with the freshly resolved authoritative mapping.
    try:
        current_url = sa_url.make_url(cell.database_connection)
    except (sa_exc.ArgumentError, TypeError, ValueError):
        current_url = None
    # Raise outside the parser exception scope: its text may contain secrets.
    if current_url is None or engine.url != current_url:
        contract.conflict()
    verified = nova_context.RequestContext.from_dict(context.to_dict())
    nova_context.set_target_cell(verified, cell)
    expected = db.get_engine(context=verified)
    if expected.url != current_url:
        contract.conflict()
    if engine is not expected and (
            engine.url.drivername.startswith('sqlite') or
            engine.url != expected.url):
        contract.conflict()
    # Preserve the serving manager rather than redirecting to the mapping DB.
    verified.db_connection = manager
    return verified, engine


def _cell_writer(target_arg=None):
    def decorate(function):
        @db.pick_context_manager_writer
        def write(context, engine, *args, **kwargs):
            if context.session.get_bind() is not engine:
                contract.conflict()
            return function(context, *args, **kwargs)

        @functools.wraps(function)
        def checked(context, token_id, revision, *args, **kwargs):
            target = (kwargs.get('target', args[target_arg]
                       if len(args) > target_arg else None)
                      if target_arg is not None else None)
            verified, engine = _serving_cell(context, token_id, target)
            return write(verified, engine, token_id, revision, *args, **kwargs)
        return checked
    return decorate


@_cell_writer(target_arg=1)
def delegate(context, token_id, revision, owner, target, bindings, connector):
    row, record, instance = startup._locked(context, token_id, revision, owner)
    if (record['request']['action'] not in lun_target.ACTIONS or
            'target_request' not in record['action_receipts'] or
            'destination' in record['action_receipts'] or record['phases']):
        contract.conflict()
    contract.exact(target, ('host', 'node', 'cell_uuid', 'root_provider_uuid'))
    for key in ('host', 'node'):
        contract.identity(target[key])
    for key in ('cell_uuid', 'root_provider_uuid'):
        contract.uuid(target[key])
    if target['host'] == instance.host or not isinstance(bindings, list):
        contract.conflict()
    storage_contract.validate_connector_evidence(connector, target['host'])
    originals = {b['uuid']: b for b in record['request']['bindings']}
    if len(bindings) != len(originals) or {b['uuid'] for b in bindings} != set(
            originals):
        contract.conflict()
    for binding in bindings:
        storage_contract.validate_binding(binding, allow_lun=True)
        storage_contract.connector_identity(binding, connector, target['host'])
        original = originals[binding['uuid']]
        if any(binding[key] != original[key] for key in original
               if key not in ('attachment_id', 'connection_info')):
            contract.conflict()
        # Same-VM migration overlap is intentional; another VM never qualifies.
        if binding['instance_uuid'] != instance.uuid:
            contract.conflict()
    destination = dict(target=target, bindings=bindings, owner=None,
                       connector=connector, connections={})
    receipts = dict(record['action_receipts'], destination=destination)
    return journal._cas(context, row, {'action_receipts': receipts})


def _source_locked(context, token_id, revision):
    initial = journal._dict(journal._row(context, token_id))
    row, record, instance = startup._locked(
        context, token_id, revision, owners.owner(initial))
    destination = record['action_receipts'].get('destination')
    if (record['request']['action'] not in lun_target.ACTIONS or
            destination is None):
        contract.conflict()
    return row, record, instance, destination


@_cell_writer(target_arg=0)
def claim(context, token_id, revision, target, executor, connector):
    row, record, unused, destination = _source_locked(
        context, token_id, revision)
    contract.identity(executor)
    storage_contract.validate_connector_evidence(connector, target['host'])
    if (destination['target'] != target or destination['owner'] is not None or
            destination['connector'] != connector):
        contract.conflict()
    destination['owner'] = dict(executor=executor, host=target['host'],
                                node=target['node'], generation=1)
    return journal._cas(
        context, row, {'action_receipts': record['action_receipts']})


def _locked(context, token_id, revision, owner):
    row, record, instance, destination = _source_locked(
        context, token_id, revision)
    if owner is None or destination['owner'] != owner:
        contract.conflict()
    return row, record, instance, destination


@_cell_writer()
def check(context, token_id, revision, owner):
    unused, record, unused_instance, unused_target = _locked(
        context, token_id, revision, owner)
    return record


@_cell_writer()
def connection(context, token_id, revision, owner, bdm_uuid, provenance):
    row, record, unused, destination = _locked(
        context, token_id, revision, owner)
    binding = next((b for b in destination['bindings']
                    if b['uuid'] == bdm_uuid), None)
    if binding is None or 'target_connect:' + bdm_uuid in record['phases']:
        contract.conflict()
    host = destination['target']['host']
    storage_contract.validate_provenance(binding, owner, host, provenance)
    if provenance['connector'] != storage_contract.connector_identity(
            binding, destination['connector'], host):
        contract.conflict()
    previous = destination['connections'].get(bdm_uuid)
    if previous is not None:
        if previous != provenance:
            contract.conflict()
        return record
    destination['connections'][bdm_uuid] = provenance
    return journal._cas(
        context, row, {'action_receipts': record['action_receipts']})


@_cell_writer()
def dispatch(context, token_id, revision, owner, phase, intent):
    row, record, instance, destination = _locked(
        context, token_id, revision, owner)
    binding = next((b for b in destination['bindings']
                    if phase == 'connect:' + b['uuid']), None)
    phase = 'target_' + phase
    if (binding is None or phase in record['phases'] or
            any(p['state'] != 'CONFIRMED' for p in record['phases'].values())):
        contract.conflict()
    storage_contract.regeneration_intent(
        record['request']['topology'], binding, intent, instance.uuid)
    provenance = destination['connections'].get(binding['uuid'])
    storage_contract.validate_provenance(
        binding, owner, destination['target']['host'], provenance)
    if intent['provenance'] != provenance:
        contract.conflict()
    envelope = dict(
    arguments=intent,
    target=destination['target'],
     owner=owner)
    grant = dict(id=uuidutils.generate_uuid(), token_id=token_id, phase=phase,
                 seal_hash=contract.digest(envelope), revision=revision + 1,
                 owner_generation=record['owner_generation'])
    record['phases'][phase] = dict(state='DISPATCHED', intent=envelope,
                                  hash=grant['seal_hash'], grant=grant)
    return journal._cas(context, row, {'phases': record['phases']}), grant


@_cell_writer()
def confirm(context, token_id, revision, owner, grant, result):
    row, record, unused, destination = _locked(
        context, token_id, revision, owner)
    phase, state = journal._grant(record, grant)
    if not phase.startswith('target_connect:'):
        contract.conflict()
    binding = next(b for b in destination['bindings']
                   if phase == 'target_connect:' + b['uuid'])
    storage_contract.regeneration_result(
        record['request']['topology'], binding,
        state['intent']['arguments'], result)
    # The only write is this protected destination receipt. Source BDM/CI and
    # instance ownership remain untouched until the actual lifecycle transfer.
    return journal._cas(context, row, journal._result(
        record, phase, result, grant))


@_cell_writer()
def unknown(context, token_id, revision, owner, grant):
    row, record, unused, unused_destination = _locked(
        context, token_id, revision, owner)
    phase, state = journal._grant(record, grant)
    if not phase.startswith('target_connect:'):
        contract.conflict()
    state['state'] = 'UNKNOWN'
    return journal._cas(context, row, dict(
        phases=record['phases'], status='needs_reconciliation',
        reason_code='target_connection_unknown'))
