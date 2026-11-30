# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Closed current cell-journal classification; no delete or native authority."""
from sqlalchemy.engine import url as sa_url

from nova import context as nova_context
from nova import exception, objects
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_delete as contract
from nova.db.main import api as db, device_mutation as journal


@db.pick_context_manager_writer
def _read(context, engine, instance_uuid, project_id):
    if context.session.get_bind() is not engine:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # Current locking journal pages only. No later Service/Instance/BDM locks,
    # writes, native work or remote API calls in this transaction.
    pending = journal.ordinary_nvme_pending(context, instance_uuid, project_id=project_id)
    return dict(version=1, cell_uuid=context.cell_uuid, instance_uuid=instance_uuid,
                project_id=project_id, pending=pending)


def pending(context, instance_uuid, project_id, captured_cell):
    try:
        db._check_db_access()
        common.uuid(instance_uuid); common.identity(project_id); common.uuid(captured_cell)
        if not context.is_admin and context.project_id != project_id:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        if getattr(context, 'cell_uuid', None) not in (None, captured_cell):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        elevated = context.elevated()
        cell = contract.mapping(elevated, instance_uuid, project_id)
        captured = contract.identity(cell)
        if cell.uuid != captured_cell or cell.uuid == objects.CellMapping.CELL0_UUID:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        manager, engine = db.get_context_manager(context), db.get_engine(context=context)
        current_url = sa_url.make_url(cell.database_connection)
        if engine.url != current_url:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        verified = nova_context.RequestContext.from_dict(context.to_dict())
        nova_context.set_target_cell(verified, cell)
        expected = db.get_engine(context=verified)
        if expected.url != current_url or engine is not expected and (
                engine.url.drivername.startswith('sqlite') or engine.url != expected.url):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        verified.db_connection = manager
        if getattr(verified, '_enginefacade_context', None) is not None:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        reply = _read(verified, engine, instance_uuid, project_id)
        if contract.identity(contract.mapping(elevated, instance_uuid, project_id)) != captured:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        return reply
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None
