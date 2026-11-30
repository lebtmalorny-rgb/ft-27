# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Actual SDK credential reads through fake HTTP leaves; no Manila writes."""
from types import SimpleNamespace
from unittest import mock
import traceback

from keystoneauth1 import session as ks_session
from openstack.shared_file_system.v2 import _proxy
from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
import requests

from nova import context
from nova import exception
from nova import test


class CephAccessTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.context = context.get_admin_context()
        self.mapping = SimpleNamespace(share_id=uuids.share, share_proto='CEPHFS')
        self.rule = dict(id=uuids.rule, share_id=uuids.share, access_type='cephx',
            access_to='nova', access_level='rw', state='active')
        self.rules = [dict(self.rule)]
        self.key = 'synthetic-ceph-key-canary'
        self.calls = []
        session = ks_session.Session()
        session.get_project_id = lambda: 'project'
        def request(url, method, **kwargs):
            self.calls.append((url, method, kwargs))
            self.assertEqual('GET', method)
            self.assertFalse(kwargs['log'])
            self.assertNotIn('skip_cache', kwargs)  # consumed by SDK Proxy
            self.assertFalse(kwargs['redirect'])
            value = ({'access_list': self.rules} if url.rstrip('/') == '/share-access-rules'
                     else {'access': dict(self.rule, access_key=self.key)})
            response = requests.Response()
            response.status_code = 200
            response._content = jsonutils.dumps(value).encode()
            return response
        session.request = request
        self.proxy = _proxy.Proxy(session=session, endpoint_override='http://manila.invalid',
            service_type='shared-file-system', default_microversion='2.82')
        self.proxy._connection = SimpleNamespace(cache_enabled=True,
            _cache=mock.Mock(get_or_create=mock.Mock(side_effect=AssertionError('credential cache used'))),
            _global_request_id=None, _api_cache_keys=set(), current_location=None,
            _get_current_location=lambda **kw: None)
        self.stub_out('nova.share.manila._manilaclient', lambda *a, **kw: self.proxy)

    def test_unique_rule_exact_read_and_same_rule_rotation(self):
        from nova.share import ceph_access
        public, key = ceph_access.read(self.context, self.mapping)
        self.assertEqual(self.rule, public)
        self.assertEqual(self.key, key)
        self.assertNotIn(key, jsonutils.dumps(public))
        self.key = 'rotated-ceph-key-canary'
        new, key = ceph_access.read(self.context, self.mapping, expected=public)
        self.assertEqual(public, new)
        self.assertEqual(self.key, key)
        self.assertEqual(4, len(self.calls))
        self.assertEqual('share-access-rules/' + uuids.rule, self.calls[1][0])
        self.assertFalse(hasattr(self.mapping, 'access_key'))

    def test_duplicate_matching_rule_refuses_before_key_read(self):
        from nova.share import ceph_access
        self.rules.append(dict(self.rule, id=uuids.other_rule))
        self.assertRaises(exception.DeviceMutationConflict,
            ceph_access.read, self.context, self.mapping)
        self.assertEqual(1, len(self.calls))

    def test_changed_exact_rule_refuses(self):
        from nova.share import ceph_access
        expected = dict(self.rule)
        self.rule['id'] = uuids.other_rule
        self.assertRaises(exception.DeviceMutationConflict,
            ceph_access.read, self.context, self.mapping, expected)

    def test_read_error_is_fixed_and_writes_are_forbidden(self):
        from nova.share import ceph_access
        with mock.patch.object(self.proxy.session, 'request',
                side_effect=RuntimeError(self.key)):
            try:
                ceph_access.read(self.context, self.mapping)
            except exception.DeviceMutationConflict:
                displayed = traceback.format_exc()
            else:
                self.fail('private failed response must refuse')
        self.assertNotIn(self.key, displayed)
        private = ceph_access.proxy(self.context)
        self.assertRaises(exception.DeviceMutationConflict,
            private.request, '/share-access-rules', 'POST', json={'key': self.key})
        self.assertEqual([], self.calls)

    def test_actual_sdk_read_boundary(self):
        from nova.share import ceph_access
        client = ceph_access.proxy(self.context)
        rules = list(client.access_rules(self.mapping.share_id))
        self.assertEqual(1, len(rules))
        self.assertEqual(self.rule['id'], rules[0].id)

    def test_real_keystone_logs_no_private_response_success_or_error(self):
        from keystoneauth1 import token_endpoint
        from nova.share import ceph_access
        http = requests.Session()
        status = [200]
        calls = []
        def request(method, url, **kwargs):
            calls.append((method, url))
            self.assertEqual('GET', method)
            if url.endswith('/share-access-rules'):
                value = {'access_list': self.rules}
            else:
                value = {'access': dict(self.rule, access_key=self.key)}
            if status[0] != 200:
                value = {'error': {'message': self.key}}
            response = requests.Response()
            response.status_code = status[0]
            response.url = url
            response.reason = 'private test response'
            response._content = jsonutils.dumps(value).encode()
            response.headers['Content-Type'] = 'application/json'
            return response
        http.request = request
        self.proxy.session = ks_session.Session(session=http,
            auth=token_endpoint.Token('http://manila.invalid', 'synthetic-token'))
        public, key = ceph_access.read(self.context, self.mapping)
        self.assertEqual(self.key, key)
        self.assertEqual(self.rule, public)
        self.assertEqual(2, len(calls))
        status[0] = 500
        try:
            ceph_access.read(self.context, self.mapping)
        except exception.DeviceMutationConflict:
            displayed = traceback.format_exc()
        else:
            self.fail('HTTP error must fail closed')
        self.assertNotIn(self.key, displayed)
        self.assertNotIn(self.key, self.stdlog.logger.output)
        self.assertEqual(3, len(calls), 'no HTTP retry')
