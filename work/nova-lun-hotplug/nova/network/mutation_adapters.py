# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Invocation-owned adapters at the selected installed network boundaries."""
import copy
from importlib import metadata
import inspect

from neutronclient import client as neutron_client_module
from neutronclient.v2_0 import client as clientv20

from nova import exception


DEPENDENCIES = {'python-neutronclient': '11.4.1', 'keystoneauth1': '5.10.0'}


def qualify_neutron():
    try:
        versions = {name: metadata.version(name) for name in DEPENDENCIES}
    except metadata.PackageNotFoundError:
        raise exception.DeviceMutationUnsupported()
    if versions != DEPENDENCIES:
        raise exception.DeviceMutationUnsupported()
    for method, parameters in (
        (neutron_client_module.SessionClient.request, ('self', 'args',
            'kwargs')),
        (clientv20.Client.retry_request,
         ('self', 'method', 'action', 'body', 'headers', 'params')),
    ):
        if tuple(inspect.signature(method).parameters) != parameters:
            raise exception.DeviceMutationUnsupported()


class _NeutronSession(neutron_client_module.SessionClient):
    def request(self, *args, **kwargs):
        method = kwargs.get('method') or args[1]
        if method.upper() in ('GET', 'HEAD', 'OPTIONS'):
            return super().request(*args, **kwargs)
        kwargs.update(connect_retries=0, status_code_retries=0,
                      allow_reauth=False, redirect=False, log=False)
        with self._scope.worker():
            self._scope.check_native()
            response, body = super().request(*args, **kwargs)
            if response.status_code >= 500 or response.status_code in (408,):
                self._scope.mark_incomplete()
            if 300 <= response.status_code < 400:
                self._scope.mark_incomplete()
                raise exception.DeviceMutationConflict()
            return response, body


def neutron_client(context, scope, admin=False):
    from nova.network import neutron
    qualify_neutron()
    original = neutron.get_client(context, admin=admin)
    client = copy.copy(original.base_client)
    if type(client.httpclient) is not neutron_client_module.SessionClient:
        raise exception.DeviceMutationUnsupported()
    session = object.__new__(_NeutronSession)
    session.__dict__.update(client.httpclient.__dict__)
    session._scope = scope
    client.httpclient = session
    client.retries = 0
    return neutron.ClientWrapper(client, admin=original.admin)
