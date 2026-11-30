# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Early mapped-cell pending refusal, not delete admission or a native fence."""
from nova import context as nova_context
from nova import exception, objects
from nova.compute import device_mutation_contract as common


def mapping(context, instance_uuid, project_id):
    value = objects.InstanceMapping.get_by_instance_uuid(context, instance_uuid)
    if value.project_id != project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    return value.cell_mapping


def identity(cell):
    common.uuid(cell.uuid)
    if (type(cell.database_connection) is not str or not cell.database_connection.strip() or
            type(cell.transport_url) is not str or not cell.transport_url.strip()):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # Private comparison only. Never log, serialize or hash connection strings.
    return cell.uuid, cell.database_connection, cell.transport_url


def before_delete(context, instance):
    try:
        common.uuid(instance.uuid); common.identity(instance.project_id)
        if not context.is_admin and context.project_id != instance.project_id:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        elevated = context.elevated()
        try:
            cell = mapping(elevated, instance.uuid, instance.project_id)
        except exception.InstanceMappingNotFound:
            # Outside this incremental mapped-cell slice; no clear observation
            # or cleanup authority is returned for the legacy no-cell path.
            return
        if cell is None or cell.uuid == objects.CellMapping.CELL0_UUID:
            return
        captured = identity(cell)
        with nova_context.target_cell(elevated, cell) as targeted:
            reply = objects.InstanceDeviceMutation.ordinary_nvme_delete_pending(
                targeted, instance.uuid, instance.project_id, cell.uuid)
        common.exact(reply, ('version', 'cell_uuid', 'instance_uuid', 'project_id', 'pending'))
        if (type(reply['version']) is not int or reply['version'] != 1 or
                reply['cell_uuid'] != cell.uuid or reply['instance_uuid'] != instance.uuid or
                reply['project_id'] != instance.project_id or type(reply['pending']) is not bool or
                reply['pending'] or identity(mapping(elevated, instance.uuid, instance.project_id)) != captured):
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None
