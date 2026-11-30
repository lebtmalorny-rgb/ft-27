# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

import uuid

import oslo_messaging
from webob import exc

from nova.api.openstack import common
from nova.api.openstack import wsgi
from nova.api import validation
from nova.compute import api as compute
from nova.compute import device_mutation_contract as contract
from nova.compute import lun_adoption_contract as adoption
from nova.compute import lun_hotplug
import nova.conf
from nova import exception
from nova import objects
from nova.policies import volume_hotplug as policies

QUERY = {'type': 'object', 'properties': {}, 'additionalProperties': False}
SCHEMA = {'type': 'object', 'required': ['lunAdoption'],
    'additionalProperties': False, 'properties': {'lunAdoption': {
        'type': 'object', 'required': ['version', 'inventory_digest',
                                     'expected_revision'],
        'additionalProperties': False, 'properties': {
            'version': {'type': 'integer', 'enum': [1]},
            'inventory_digest': {'type': 'string',
                                 'pattern': '^sha256:[0-9a-f]{64}$'},
            'expected_revision': {'type': ['integer', 'null'],
                'minimum': 0}}}}}


class LunAdoptionController(wsgi.Controller):
    def __init__(self):
        super().__init__()
        self.compute_api = compute.API()

    def _instance(self, req, server_id, policy):
        context = req.environ['nova.context']
        context.can(policy, target={})
        instance = common.get_instance(self.compute_api, context, server_id)
        context.can(policy, target={'project_id': instance.project_id})
        return context, instance

    @wsgi.Controller.api_version('2.108')
    @wsgi.expected_errors((400, 403, 404, 409, 503))
    @validation.query_schema(QUERY, '2.108')
    def preview(self, req, server_id):
        context, instance = self._instance(req, server_id,
            policies.ADOPT_PREVIEW)
        try:
            result = self.compute_api.compute_rpcapi.preview_lun_adoption(
                context, instance)
            result = adoption.public_preview(result)
        except (exception.LunHotplugUnsupported,
                exception.DeviceMutationUnsupported):
            raise exc.HTTPConflict('LUN adoption is unsupported.') from None
        except (exception.LunHotplugConflict,
            exception.DeviceMutationConflict):
            raise exc.HTTPConflict('LUN inventory changed.') from None
        except Exception:
            raise exc.HTTPServiceUnavailable(
                'LUN inventory unavailable.') from None
        return {'lunAdoptionPreview': result}

    @wsgi.Controller.api_version('2.108')
    @wsgi.response(202)
    @wsgi.expected_errors((400, 403, 404, 409, 503))
    @validation.schema(SCHEMA, '2.108')
    @validation.query_schema(QUERY, '2.108')
    def create(self, req, server_id, body):
        context, instance = self._instance(req, server_id,
            policies.ADOPT_ACCEPT)
        try:
            key = str(uuid.UUID(req.headers.get('Idempotency-Key')))
            request = body['lunAdoption']
            contract.request('lun_adopt', request)
        except (ValueError, TypeError, AttributeError,
                exception.DeviceMutationConflict):
            raise exc.HTTPBadRequest(
                'Invalid adoption request or key.') from None
        try:
            try:
                record = objects.InstanceDeviceMutation.get(context, key,
                    instance_uuid=instance.uuid,
                        project_id=instance.project_id)
            except exception.DeviceMutationNotFound:
                record = None
            if record is not None:
                if record.kind != 'lun_adopt' or record.request != request:
                    raise exception.DeviceMutationConflict()
            else:
                self.compute_api.compute_rpcapi.require_lun_adoption(
                    context, instance)
                record, replay = objects.InstanceDeviceMutation.begin(context,
                    key, instance_uuid=instance.uuid,
                    project_id=instance.project_id, kind='lun_adopt',
                    request=request, admitted_host=instance.host,
                    initial_owner=dict(role='api',
                        id=lun_hotplug.executor_identity(),
                        host=nova.conf.CONF.host, generation=0))
                if not replay:
                    try:
                        self.compute_api.compute_rpcapi.execute_lun_adoption(
                            context, record.id, instance)
                    except oslo_messaging.MessagingException:
                        pass  # Durable pending identity, never redispatch.
        except (exception.DeviceMutationConflict,
            exception.LunHotplugConflict):
            raise exc.HTTPConflict(
                'Adoption conflicts with durable state.') from None
        except (exception.DeviceMutationUnsupported,
                exception.LunHotplugUnsupported):
            raise exc.HTTPConflict('LUN adoption is unsupported.') from None
        except Exception:
            raise exc.HTTPServiceUnavailable(
                'LUN adoption unavailable.') from None
        location = (req.application_url + '/servers/' + instance.uuid +
                    '/os-volume_lun_adoptions/' + record.id)
        return wsgi.ResponseObject(
            {'lunAdoption': adoption.status(dict(record))}, headers={
                'Location': location, 'Idempotency-Key': key,
                'OpenStack-LUN-Adoption-ID': record.id})

    @wsgi.Controller.api_version('2.108')
    @wsgi.expected_errors((400, 403, 404, 409, 503))
    @validation.query_schema(QUERY, '2.108')
    def show(self, req, server_id, adoption_id):
        context, instance = self._instance(req, server_id, policies.ADOPT_SHOW)
        try:
            adoption_id = str(uuid.UUID(adoption_id))
            record = objects.InstanceDeviceMutation.get(context, adoption_id,
                instance_uuid=instance.uuid, project_id=instance.project_id)
            if record.kind != 'lun_adopt':
                raise exception.DeviceMutationNotFound(resource_id=adoption_id)
        except (ValueError, exception.DeviceMutationNotFound,
                exception.DeviceMutationConflict):
            raise exc.HTTPNotFound() from None
        except Exception:
            raise exc.HTTPServiceUnavailable(
                'LUN adoption status unavailable.') from None
        return {'lunAdoption': adoption.status(dict(record))}
