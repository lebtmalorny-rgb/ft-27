# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

import contextlib
import importlib
from types import SimpleNamespace
from unittest import mock
import warnings

from keystoneauth1 import session as ks_session

from neutronclient import client as neutron_client
from neutronclient.v2_0 import client as clientv20
from requests import Response

from nova import context
from nova.network import neutron
from nova import test


def assert_sdk_deprecation(testcase, proxy):
    from openstack import warnings as sdk_warnings
    extract = proxy._extract_name

    def checked(*args, **kwargs):
        misses = extract.cache_info().misses
        with warnings.catch_warnings(record=True) as observed:
            warnings.simplefilter('always', sdk_warnings.RemovedInSDK60Warning)
            result = extract(*args, **kwargs)
        service_type = args[1] if len(args) > 1 else kwargs.get('service_type')
        expected = (extract.cache_info().misses > misses and
                    service_type is not None)
        testcase.assertEqual(int(expected), len(observed))
        if observed:
            testcase.assertIs(sdk_warnings.RemovedInSDK60Warning,
                              observed[0].category)
            testcase.assertIn("'service_type' parameter",
                              str(observed[0].message))
        return result
    proxy._extract_name = checked


class Scope:
    def __init__(self):
        self.uncertain = False
        self.calls = 0

    def check_native(self):
        if self.uncertain:
            raise RuntimeError('poison')

    def mark_incomplete(self):
        self.uncertain = True

    def native_call(self, function, *args, **kwargs):
        with self.worker():
            result = function(*args, **kwargs)
            self.check_native()
            return result

    @contextlib.contextmanager
    def worker(self):
        self.check_native()
        try:
            yield
        except BaseException:
            self.mark_incomplete()
            raise


class NetworkAdapterTest(test.NoDBTestCase):
    def test_installed_placement_put_is_single_attempt_and_conflict_can_retry(
            self):
        from openstack.placement.v1 import _proxy
        from oslo_serialization import jsonutils
        from oslo_utils.fixture import uuidsentinel as uuids
        from nova.network import placement_mutation
        from nova.scheduler.client import report
        session = ks_session.Session()
        session.request = mock.Mock()
        session.get_project_id = mock.Mock(return_value='project')
        proxy = _proxy.Proxy(session=session,
            endpoint_override='http://placement.invalid', connect_retries=7,
            service_type='placement')
        assert_sdk_deprecation(self, proxy)
        proxy._connection = SimpleNamespace(cache_enabled=False,
            _global_request_id=None, _api_cache_keys=set())
        client = report.SchedulerReportClient(adapter=proxy)
        scope = Scope()
        scope.placement_started = mock.Mock()
        scope.placement_completed = mock.Mock()
        resources = {uuids.provider: {'resources': {
            'NET_BW_EGR_KILOBIT_PER_SEC': 3}}}
        before = dict(allocations={}, consumer_generation=5,
                      project_id='project', user_id='user')

        def response(code, body):
            value = Response()
            value.status_code = code
            value._content = jsonutils.dumps(body).encode()
            return value
        session.request.side_effect = [response(200, before), response(409,
            {'errors': [{'code': 'placement.concurrent_update',
                'detail': 'race'}]}),
            response(200, before), response(204, {})]
        owned = placement_mutation.owned_report_client(client, scope)
        with mock.patch('nova.scheduler.client.report.time.sleep'):
            owned.add_resources_to_instance_allocation(
                context.get_admin_context(),
                                                       uuids.instance,
                                                           resources)
        scope.placement_completed.assert_called_once()
        puts = [call for call in session.request.call_args_list
                if call.args[1] == 'PUT']
        self.assertEqual(2, len(puts))
        for call in puts:
            self.assertEqual(0, call.kwargs['connect_retries'])
            self.assertEqual(0, call.kwargs['status_code_retries'])
            self.assertFalse(call.kwargs['allow_reauth'])
        self.assertEqual(7, client._client.connect_retries)
        self.assertIsNot(client._client, owned._client)

        session.request.reset_mock(side_effect=True)
        before['allocations'] = resources
        session.request.side_effect = [response(200, before),
            TimeoutError('lost PUT')]
        self.assertRaises(TimeoutError,
            owned.remove_resources_from_instance_allocation,
            context.get_admin_context(), uuids.instance, resources)
        self.assertEqual(2, session.request.call_count)
        self.assertTrue(scope.uncertain)

    def test_installed_neutron_tenant_and_admin_owned_single_attempt(self):
        subject = importlib.import_module('nova.network.mutation_adapters')
        session = ks_session.Session()
        session.request = mock.Mock()
        response = Response()
        response.status_code = 200
        response._content = b'{"port":{"id":"result"}}'
        session.request.return_value = response
        original = neutron.ClientWrapper(clientv20.Client(session=session,
            endpoint_override='http://neutron.invalid', connect_retries=7),
            admin=False)
        original.base_client.retries = 4
        scope = Scope()
        with mock.patch.object(neutron, 'get_client', return_value=original):
            for admin in (False, True):
                owned = subject.neutron_client(context.get_admin_context(),
                                                scope, admin=admin)
                self.assertIsNot(original, owned)
                self.assertIsNot(original.base_client, owned.base_client)
                self.assertIsNot(original.base_client.httpclient,
                                 owned.base_client.httpclient)
                self.assertEqual({'port': {'id': 'result'}},
                    owned.update_port('port', {'port': {'fixed_ips': []}}))
                args = session.request.call_args.kwargs
                for key, value in dict(connect_retries=0,
                    status_code_retries=0,
                        allow_reauth=False, redirect=False).items():
                    self.assertEqual(value, args[key])
        self.assertEqual(4, original.base_client.retries)
        self.assertEqual(7, original.base_client.httpclient.connect_retries)
        self.assertIs(type(original.base_client.httpclient),
                      neutron_client.SessionClient)
        self.assertFalse(scope.uncertain)

    def test_lost_neutron_response_poisoned_once_without_inner_retry(self):
        subject = importlib.import_module('nova.network.mutation_adapters')
        session = ks_session.Session()
        session.request = mock.Mock()
        session.request.side_effect = TimeoutError('lost HTTP')
        original = neutron.ClientWrapper(clientv20.Client(session=session,
            endpoint_override='http://neutron.invalid', connect_retries=7),
            admin=True)
        scope = Scope()
        with mock.patch.object(neutron, 'get_client', return_value=original):
            owned = subject.neutron_client(context.get_admin_context(), scope)
        self.assertRaises(TimeoutError, owned.delete_port, 'port')
        self.assertTrue(scope.uncertain)
        self.assertEqual(1, session.request.call_count)
        self.assertRaises(RuntimeError, owned.delete_port, 'port')
        self.assertEqual(1, session.request.call_count)
