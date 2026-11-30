# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Owned Placement consumer for the ordinary network helper grant."""
import copy
from importlib import metadata
import inspect

from openstack.placement.v1 import _proxy
from openstack import proxy

from nova.compute import device_mutation_contract as common
from nova.compute import network_contract
from nova import exception
from nova.scheduler.client import report


def qualify():
    if (metadata.version('openstacksdk') != '4.4.1' or
            metadata.version('keystoneauth1') != '5.10.0' or
            tuple(inspect.signature(proxy.Proxy.request).parameters) != (
                'self', 'url', 'method', 'error_message', 'raise_exc',
                'connect_retries', 'global_request_id', 'args', 'kwargs')):
        raise exception.DeviceMutationUnsupported()


class _ReportClient(report.SchedulerReportClient):
    def _start(self, consumer, resources, adding):
        self._scope.check_native()
        self._scope.placement_started(consumer, resources, adding)
        self._target = (consumer, copy.deepcopy(resources), adding)
        self._before = None

    def add_resources_to_instance_allocation(self, context, consumer_uuid,
                                             resources):
        self._start(consumer_uuid, resources, True)
        return super().add_resources_to_instance_allocation(
            context, consumer_uuid, resources)

    def remove_resources_from_instance_allocation(self, context, consumer_uuid,
                                                  resources):
        self._start(consumer_uuid, resources, False)
        return super().remove_resources_from_instance_allocation(
            context, consumer_uuid, resources)

    def get_allocs_for_consumer(self, context, consumer):
        self._scope.check_native()
        if consumer != self._target[0]:
            common.conflict()
        result = super().get_allocs_for_consumer(context, consumer)
        self._before = copy.deepcopy(result)
        return result

    def put(self, url, data, version=None, global_request_id=None):
        self._scope.check_native()
        consumer, resources, adding = self._target
        if (url != '/allocations/' + consumer or self._before is None or
                data != network_contract.allocation_delta(
                    self._before, resources, adding)):
            common.conflict()
        with self._scope.worker():
            response = self._client.put(url, json=data, microversion=version,
                global_request_id=global_request_id, connect_retries=0,
                status_code_retries=0, allow_reauth=False, redirect=False,
                raise_exc=False)
            if response.status_code == 204:
                self._scope.placement_completed(consumer, self._before, data,
                                                 resources, adding)
            elif not (response.status_code == 409 and
                    response.json().get('errors', [{}])[0].get('code') ==
                    'placement.concurrent_update'):
                self._scope.mark_incomplete()
                common.conflict()
            return response


def owned_report_client(client, scope):
    qualify()
    if (type(client) is not report.SchedulerReportClient or
            type(client._client) is not _proxy.Proxy):
        raise exception.DeviceMutationUnsupported()
    owned = object.__new__(_ReportClient)
    owned.__dict__.update(client.__dict__)
    owned._client = copy.copy(client._client)
    owned._scope = scope
    return owned
