# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Current serving endpoint observation, never admission or writer fencing."""
from nova.compute import local_power_contract
from nova.db.main import api as db, models, share_reservations
from nova import exception


@db.pick_context_manager_writer
def _read(context, engine, host):
    if context.session.get_bind() is not engine:
        raise exception.DeviceMutationUnsupported()
    # Current locking read, not a potentially stale RR consistent snapshot.
    # No later Instance/journal locks, publication or native work in this txn.
    rows = context.session.query(models.Service.version).filter_by(
        host=host, binary='nova-compute', deleted=0).with_for_update().all()
    if (len(rows) != 1 or type(rows[0].version) is not int or
            rows[0].version < local_power_contract.SERVICE_VERSION):
        raise exception.DeviceMutationUnsupported()
    return dict(version=1, host=host, cell_uuid=context.cell_uuid)


def require(context, host, version):
    if type(version) is not int or version != 1:
        raise exception.DeviceMutationUnsupported()
    try:
        verified, engine = share_reservations._serving_host(context, host, None)
        return _read(verified, engine, host)
    except Exception:
        raise exception.DeviceMutationUnsupported() from None


@db.pick_context_manager_writer
def _pending(context, engine, host, instance_uuid):
    from nova.db.main import device_mutation as journal
    if context.session.get_bind() is not engine:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # No Service floor/UPDATE or later lock acquisition: this short current read
    # classifies prior uncertainty even when current volume protocol changed.
    # The serving host binds the observation, not prior producer ownership.
    # Same-instance source-host rows in this verified cell remain authoritative.
    value = journal.ordinary_nvme_pending(context, instance_uuid)
    return dict(version=1, host=host, cell_uuid=context.cell_uuid,
                instance_uuid=instance_uuid, pending=value)


def pending(context, host, instance_uuid, captured_cell):
    verified, engine = share_reservations._serving_host(context, host, captured_cell)
    return _pending(verified, engine, host, instance_uuid)
