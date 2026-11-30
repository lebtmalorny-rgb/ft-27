# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite firmware source-cell proof; API reads precede cell writer scopes."""
from sqlalchemy import exc as sa_exc
from sqlalchemy.engine import url as sa_url

from nova.compute import device_mutation_contract as contract
from nova import context as nova_context
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova import exception
from nova import objects


@db.pick_context_manager_reader
def record(context, token_id):
    return journal._dict(journal._row(context, token_id))


def serving(context, instance_uuid, host, captured_cell):
    """Preserve the actual serving manager; a cache hit cannot attest a URL."""
    db._check_db_access()
    manager = db.get_context_manager(context)
    engine = db.get_engine(context=context)
    try:
        cell = objects.InstanceMapping.get_by_instance_uuid(
            context, instance_uuid).cell_mapping
        host_cell = objects.HostMapping.get_by_host(context, host).cell_mapping
    except (exception.NotFound, exception.HostMappingNotFound):
        contract.conflict()
    if (cell is None or host_cell is None or
            cell.uuid == objects.CellMapping.CELL0_UUID or
            cell.uuid != host_cell.uuid or
            captured_cell is not None and cell.uuid != captured_cell or
            not isinstance(cell.database_connection, str) or
            not cell.database_connection.strip()):
        contract.conflict()
    try:
        current_url = sa_url.make_url(cell.database_connection)
    except (sa_exc.ArgumentError, TypeError, ValueError):
        current_url = None
    if current_url is None or engine.url != current_url:
        contract.conflict()
    verified = nova_context.RequestContext.from_dict(context.to_dict())
    nova_context.set_target_cell(verified, cell)
    expected = db.get_engine(context=verified)
    if (expected.url != current_url or engine is not expected and
            (engine.url.drivername.startswith('sqlite') or
             engine.url != expected.url)):
        contract.conflict()
    verified.db_connection = manager
    return verified, engine


@db.pick_context_manager_writer
def _inputs(context, engine, token_id, owner):
    from nova.db.main import startup
    if context.session.get_bind() is not engine:
        contract.conflict()
    return startup.firmware_inputs(context, token_id, owner)


def inputs(context, token_id, owner):
    initial = record(context, token_id)
    captured = initial['request'].get('source_cell_uuid')
    if (initial['request']['action'] not in ('startup', 'resume') or
            not captured):
        contract.conflict()
    verified, engine = serving(context, initial['instance_uuid'],
        initial['request']['binding']['host'], captured)
    return _inputs(verified, engine, token_id, owner)


def file_topology(topology):
    if not topology or topology.get('schema_version') != 2:
        return False
    boot = topology['machine']['boot']['os']
    return bool(boot['loader'] or boot['nvram'] or boot['features'])


def basis_value(instance, topology):
    return dict(host=instance.host, node=instance.node,
                topology_sha256=contract.digest(topology),
                file_firmware=file_topology(topology))


@db.pick_context_manager_reader
def admission_basis(context, instance_uuid):
    from nova.db.main import startup
    instance = db.instance_get_by_uuid(context, instance_uuid)
    # API DB mapping reads are deliberately outside this reader transaction.
    return basis_value(instance, startup._topology(context, instance_uuid))


def writer(function):
    """Only applied to the enumerated startup/resume journal methods.

    No callable, phase, target engine or grant is accepted from the wire. The
    source request and classification are checked again inside the writer.
    """
    import functools

    @db.pick_context_manager_writer
    def write(context, engine, initial, token_id, *args, **kwargs):
        if engine is not None and context.session.get_bind() is not engine:
            contract.conflict()
        current = journal._dict(journal._row(context, token_id))
        if current != initial:
            contract.conflict()
        return function(context, token_id, *args, **kwargs)

    @functools.wraps(function)
    def checked(context, token_id, *args, **kwargs):
        initial = record(context, token_id)
        verified, engine = context, None
        if (initial['request']['action'] in ('startup', 'resume') and
                file_topology(initial['request']['topology'])):
            captured = initial['request'].get('source_cell_uuid')
            if not captured:
                contract.conflict()
            verified, engine = serving(context, initial['instance_uuid'],
                initial['request']['binding']['host'], captured)
        return write(verified, engine, initial, token_id, *args, **kwargs)
    return checked
