# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""MD journal publication conflicts under the existing Service-first barrier."""
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as contract
from nova.db.main import device_mutation as journal
from nova.db.main import models
from nova.db.main import api as db

PAGE_SIZE = 100
MAX_PENDING = 65536


def current(context, host):
    # Caller owns Service before its Instance/journal. Locking reads are current
    # under RR; populate_existing only prevents stale ORM identity-map fields.
    # No peer Instance locks, native observation or external calls in this scan.
    result, marker = [], None
    while True:
        query = context.session.query(models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.admitted_host == host,
            models.InstanceDeviceMutation.kind.in_(contract.KINDS))
        if marker is not None:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = query.order_by(models.InstanceDeviceMutation.id).limit(
            PAGE_SIZE).with_for_update().populate_existing().all()
        if not rows:
            return result
        for row in rows:
            result.extend(contract.pending(journal._dict(row)))
            if len(result) > MAX_PENDING:
                common.conflict()
        marker = rows[-1].id


def check(context, record):
    requested = contract.pending(record)
    if not requested:
        return
    for existing in current(context, record['admitted_host']):
        if existing['operation_id'] == record['id']:
            continue
        if any(contract.overlap(existing, candidate) for candidate in requested):
            common.conflict()


# The host-only serving proof is shared with mount restoration, not inferred
# from an instance whose host may already have changed during migration cleanup.
@db.pick_context_manager_writer
def _read(context, engine, host):
    from nova.db.main import local_power
    if context.session.get_bind() is not engine:
        common.conflict()
    local_power.publication_barrier(context, host)
    return dict(version=1, host=host, cell_uuid=context.cell_uuid,
                reservations=current(context, host))


def read(context, host, captured_cell):
    from nova.db.main import share_reservations
    verified, engine = share_reservations._serving_host(context, host, captured_cell)
    return _read(verified, engine, host)
