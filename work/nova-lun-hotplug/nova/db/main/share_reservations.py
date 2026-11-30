# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite Service-first current-read host directory reservations."""
import copy

from sqlalchemy import exc as sa_exc
from sqlalchemy.engine import url as sa_url

from nova.compute import device_mutation_contract as common
from nova.compute import share_reservations as contract
from nova import context as nova_context
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import local_power
from nova.db.main import models
from nova import exception
from nova import objects

MAX_RECORDS = 100  # Per ordered keyset page, never a lifetime history ceiling.
MAX_RESERVATIONS = 65536


def _serving_host(context, host, captured_cell):
    """Host-only counterpart of serving-instance proof; API reads outside SQL."""
    db._check_db_access()
    common.identity(host)
    if not context.is_admin:
        common.conflict()
    if captured_cell is not None:
        common.uuid(captured_cell)
    manager, engine = db.get_context_manager(context), db.get_engine(context=context)
    try:
        cell = objects.HostMapping.get_by_host(context, host).cell_mapping
    except exception.HostMappingNotFound:
        common.conflict()
    if (cell is None or cell.uuid == objects.CellMapping.CELL0_UUID or
            captured_cell is not None and cell.uuid != captured_cell or
            getattr(context, 'cell_uuid', None) not in (None, cell.uuid) or
            not isinstance(cell.database_connection, str) or not cell.database_connection.strip()):
        common.conflict()
    try:
        current_url = sa_url.make_url(cell.database_connection)
    except (sa_exc.ArgumentError, TypeError, ValueError):
        current_url = None
    if current_url is None or engine.url != current_url:
        common.conflict()
    verified = nova_context.RequestContext.from_dict(context.to_dict())
    nova_context.set_target_cell(verified, cell)
    expected = db.get_engine(context=verified)
    if (expected.url != current_url or engine is not expected and
            (engine.url.drivername.startswith('sqlite') or engine.url != expected.url)):
        common.conflict()
    verified.db_connection = manager
    if getattr(verified, '_enginefacade_context', None) is not None:
        common.conflict()
    return verified, engine


def current(context, host):
    """Caller already holds Service before own Instance/journal, if any.

    Locking reads see current rows under RR; populate_existing alone would not.
    Ordered bounded pages never omit history that might still contain an
    unresolved native effect. The output cap applies only to live exclusions.
    No peer Instance lock. Total scan cost grows with host journal history.
    """
    values, marker = [], None
    while True:
        query = context.session.query(models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.admitted_host == host,
            models.InstanceDeviceMutation.kind.in_(contract.KINDS))
        if marker is not None:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = query.order_by(models.InstanceDeviceMutation.id).limit(
            MAX_RECORDS).with_for_update().populate_existing().all()
        if not rows:
            break
        for row in rows:
            values.extend(contract.pending(journal._dict(row)))
            if len(values) > MAX_RESERVATIONS:
                common.conflict()
        marker = rows[-1].id
    return values


@db.pick_context_manager_writer
def _read(context, engine, host):
    if context.session.get_bind() is not engine:
        common.conflict()
    local_power.publication_barrier(context, host)
    return dict(version=1, host=host, cell_uuid=context.cell_uuid,
                reservations=current(context, host))


def read(context, host, captured_cell):
    verified, engine = _serving_host(context, host, captured_cell)
    return _read(verified, engine, host)


def check(context, record, shares):
    candidate = copy.deepcopy(record)
    if record['kind'].startswith('lifecycle_'):
        candidate['action_receipts']['start'] = dict(shares=shares)
    else:
        candidate['action_receipts']['share_plan'] = shares
    requested = contract.pending(candidate)
    if not requested:
        return
    for existing in current(context, record['admitted_host']):
        if existing['operation_id'] == record['id']:
            continue
        if any(contract.intersect(existing, value) for value in requested):
            common.conflict()
