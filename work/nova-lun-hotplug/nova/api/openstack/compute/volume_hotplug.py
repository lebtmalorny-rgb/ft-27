# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

from oslo_db import exception as db_exc
import oslo_messaging
from oslo_utils import uuidutils
from webob import exc

from nova.api.openstack import common
from nova.api.openstack.compute.schemas import volume_hotplug as schema
from nova.api.openstack.compute.views import lun_hotplug as view
from nova.api.openstack import wsgi
from nova.api import validation
from nova.compute import api as compute
from nova.compute import vm_states
from nova import context as nova_context
from nova import exception
from nova import objects
from nova.policies import volume_hotplug as policies


def has_live_instance(instance):
    return (instance is not None and not instance.deleted and
            instance.vm_state not in (vm_states.SOFT_DELETED,
                                      vm_states.DELETED))


def authorize_history(context, instance, fatal=True):
    if has_live_instance(instance):
        return context.can(policies.SHOW,
                           target={'project_id': instance.project_id},
                           fatal=fatal)
    return context.can(policies.SHOW_DELETED, target={}, fatal=fatal)


def _read_cell(method, *args):
    try:
        return method(*args)
    except exception.NovaException as error:
        if error.code != 500:
            raise
    except (db_exc.DBConnectionError, oslo_messaging.MessagingException):
        pass
    raise exc.HTTPServiceUnavailable(
        explanation='LUN history cell is unavailable.')


def _cell_operation(context, server_id, operation_id):
    try:
        operation = objects.VolumeHotplugOperation.get_by_id(
            context, operation_id)
    except exception.LunHotplugNotFound:
        return None
    return operation if operation.instance_uuid == server_id else None


class VolumeHotplugController(wsgi.Controller):
    def __init__(self):
        super().__init__()
        self.compute_api = compute.API()

    @wsgi.Controller.api_version('2.108')
    @wsgi.expected_errors((400, 403, 404, 503))
    @validation.query_schema(schema.show_query, '2.108')
    def show(self, req, server_id, operation_id):
        context = req.environ['nova.context']
        if not (uuidutils.is_uuid_like(server_id) and
                uuidutils.is_uuid_like(operation_id)):
            raise exc.HTTPNotFound()
        try:
            instance = _read_cell(common.get_instance,
                                  self.compute_api, context, server_id)
        except exc.HTTPNotFound:
            instance = None
        authorize_history(context, instance)
        if not has_live_instance(instance):
            # Policy precedes scatter; no deleted/missing mapping grants a
            # tenant access to retained history. Never assume a mapping lives
            # as long as a journal row.
            results = nova_context.scatter_gather_skip_cell0(
                context, _cell_operation, server_id, operation_id)
            if any(nova_context.is_cell_failure_sentinel(value)
                   for value in results.values()):
                raise exc.HTTPServiceUnavailable(
                    explanation='LUN history cell is unavailable.')
            matches = [value for value in results.values()
                       if value is not None]
            if len(matches) > 1:
                raise exc.HTTPServiceUnavailable(
                    explanation='LUN history cell ownership is ambiguous.')
            operation = matches[0] if matches else None
        else:
            operation = _read_cell(_cell_operation, context,
                                   server_id, operation_id)
            if operation and operation.project_id != instance.project_id:
                operation = None
        if operation is None or operation.instance_uuid != server_id:
            raise exc.HTTPNotFound()
        return {'volumeHotplugOperation': view.operation(operation)}
