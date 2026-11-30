# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# http://www.apache.org/licenses/LICENSE-2.0

import json
import unittest

from keystoneauth1 import adapter
from keystoneauth1 import session
from keystoneauth1 import token_endpoint
import requests

from nova_lun_hotplug import client


BASE = 'https://compute.example/v2.1'
SERVER = '11111111-1111-4111-8111-111111111111'
VOLUME = '22222222-2222-4222-8222-222222222222'
KEY = '33333333-3333-4333-8333-333333333333'
OP = '44444444-4444-4444-8444-444444444444'
ATTACH = BASE + '/servers/' + SERVER + '/os-volume_attachments'
LOCATION = BASE + '/servers/' + SERVER + '/os-volume_hotplug_operations/' + OP
SECRET = 'DO-NOT-PRINT-private-journal'


def operation(status='pending', **changes):
    data = {'id': OP, 'volume_id': VOLUME, 'kind': 'attach',
            'status': status, 'phase': None, 'reason_code': None,
            'revision': 1, 'created_at': '2026-11-12T00:00:00',
            'updated_at': None}
    data.update(changes)
    return {'volumeHotplugOperation': data}


def accepted(status=200, **headers):
    values = {'OpenStack-Volume-Hotplug-Operation-ID': OP,
              'Location': LOCATION, 'Idempotency-Key': KEY}
    values.update(headers)
    return status, {}, values


class HTTPDouble(requests.adapters.BaseAdapter):
    """Only the external HTTP boundary is doubled; KSA stays real."""

    def __init__(self, replies=(), maximum='2.108', minimum='2.1',
                 endpoint=BASE, version_href=BASE + '/'):
        self.replies = list(replies)
        self.calls = []
        self.maximum = maximum
        self.minimum = minimum
        self.endpoint = endpoint
        self.version_href = version_href

    def send(self, request, **kwargs):
        self.calls.append((request, kwargs))
        if request.url.rstrip('/') in (self.endpoint, BASE):
            reply = (200, {'version': {
                'id': 'v2.1', 'status': 'CURRENT',
                'version': self.maximum, 'min_version': self.minimum,
                'links': [{'rel': 'self', 'href': self.version_href}]}}, {})
        else:
            if not self.replies:
                raise AssertionError('Unexpected HTTP request: ' + request.url)
            reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body, headers = reply
        response = requests.Response()
        response.status_code = status
        response.headers.update(headers)
        response._content = (body if isinstance(body, bytes)
                             else json.dumps(body).encode())
        response.url = request.url
        response.request = request
        return response

    def close(self):
        pass

    @property
    def resources(self):
        return [(req, kw) for req, kw in self.calls
                if req.url.rstrip('/') not in (self.endpoint, BASE)]


def make_client(replies=(), **kwargs):
    endpoint = kwargs.pop('endpoint', BASE)
    transport = HTTPDouble(replies, kwargs.pop('maximum', '2.108'),
                           kwargs.pop('minimum', '2.1'), endpoint=endpoint,
                           version_href=kwargs.pop('version_href', BASE + '/'))
    http = requests.Session()
    http.trust_env = False
    http.mount('https://', transport)
    http.mount('http://', transport)
    auth = token_endpoint.Token(endpoint, 'SECRET-TOKEN')
    ks = session.Session(auth=auth, session=http, redirect=False, timeout=2)
    compute = adapter.Adapter(ks, service_type='compute',
                              default_microversion='2.108')
    api = client.Client(compute, sleep=lambda value: None, **kwargs)
    return api, transport


class ClientTest(unittest.TestCase):
    def test_add_sends_lun_contract_and_reports_acceptance(self):
        api, http = make_client([accepted()])
        result = api.add(SERVER, VOLUME, KEY, device='/dev/sdaa')
        self.assertEqual('accepted', result['status'])
        self.assertEqual(OP, result['operation_id'])
        req, options = http.resources[0]
        self.assertEqual('POST', req.method)
        self.assertEqual(ATTACH, req.url)
        self.assertEqual({'volumeAttachment': {
            'volumeId': VOLUME, 'device_type': 'lun', 'disk_bus': 'scsi',
            'delete_on_termination': False, 'device': '/dev/sdaa'}},
            json.loads(req.body))
        self.assertEqual('compute 2.108', req.headers['OpenStack-API-Version'])
        self.assertEqual(KEY, req.headers['Idempotency-Key'])

    def test_unversioned_catalog_uses_discovered_compute_base(self):
        api, http = make_client([accepted()],
                                endpoint='https://compute.example')
        result = None
        try:
            result = api.add(SERVER, VOLUME, KEY)
        except client.ClientError:
            pass
        self.assertEqual(ATTACH, http.resources[0][0].url)
        self.assertEqual(LOCATION, result['location'])

    def test_discovery_cannot_switch_credential_origin(self):
        api, http = make_client([accepted()],
                                endpoint='https://compute.example',
                                version_href='https://evil.example/v2.1/')
        api.add(SERVER, VOLUME, KEY)
        self.assertEqual(ATTACH, http.resources[0][0].url)
        self.assertTrue(all('evil.example' not in req.url
                            for req, _ in http.calls))

    def test_projectless_location_needs_authenticated_project_scope(self):
        api, http = make_client([accepted()], endpoint=BASE + '/' + KEY)
        with self.assertRaises(client.ClientError) as caught:
            api.add(SERVER, VOLUME, KEY)
        self.assertEqual(6, caught.exception.exit_code)
        self.assertEqual(['POST'], [req.method for req, _ in http.resources])

    def test_retry_reuses_exact_bytes_and_key_after_lost_response(self):
        api, http = make_client([requests.ReadTimeout(SECRET), accepted()],
                                attempts=2)
        result = api.add(SERVER, VOLUME, KEY)
        self.assertEqual(OP, result['operation_id'])
        first, second = [r for r, _ in http.resources]
        self.assertEqual(first.body, second.body)
        self.assertEqual(KEY, first.headers['Idempotency-Key'])
        self.assertEqual(KEY, second.headers['Idempotency-Key'])
        self.assertEqual(2, len(http.resources))

    def test_exhausted_transport_is_unknown_without_raw_error(self):
        api, http = make_client([requests.ReadTimeout(SECRET)] * 2, attempts=2)
        with self.assertRaises(client.ClientError) as caught:
            api.add(SERVER, VOLUME, KEY)
        self.assertEqual(6, caught.exception.exit_code)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertEqual(2, len(http.resources))

    def test_unsupported_discovery_never_mutates_or_falls_back(self):
        for maximum, minimum in [('2.107', '2.1'), ('', ''),
                                  ('2.110', '2.109')]:
            with self.subTest(maximum=maximum, minimum=minimum):
                api, http = make_client(maximum=maximum, minimum=minimum)
                with self.assertRaises(client.ClientError) as caught:
                    api.add(SERVER, VOLUME, KEY)
                self.assertEqual(7, caught.exception.exit_code)
                self.assertEqual([], http.resources)

    def test_http_errors_are_not_retried_or_printed(self):
        for status in [401, 403, 404, 409, 500, 503, 406]:
            with self.subTest(status=status):
                api, http = make_client([(status, {'error': SECRET}, {})])
                with self.assertRaises(client.ClientError) as caught:
                    api.add(SERVER, VOLUME, KEY)
                self.assertEqual(1, len(http.resources))
                self.assertNotIn(SECRET, str(caught.exception))
                self.assertEqual(7 if status == 406 else 1,
                                 caught.exception.exit_code)

    def test_invalid_local_input_sends_nothing(self):
        for values in [('bad', VOLUME, KEY, None),
                       (SERVER, 'bad', KEY, None),
                       (SERVER, VOLUME, 'bad', None),
                       (SERVER, VOLUME, KEY, '/dev/vdb')]:
            with self.subTest(values=values):
                api, http = make_client()
                with self.assertRaises(client.ClientError):
                    api.add(*values[:3], device=values[3])
                self.assertEqual([], http.calls)

    def test_missing_or_wrong_response_identity_is_unknown(self):
        cases = [{}, {'Idempotency-Key': VOLUME},
                 {'OpenStack-Volume-Hotplug-Operation-ID': 'bad'}]
        for changes in cases:
            with self.subTest(changes=changes):
                reply = accepted()
                if not changes:
                    reply[2].pop('Location')
                else:
                    reply[2].update(changes)
                api, http = make_client([reply])
                with self.assertRaises(client.ClientError) as caught:
                    api.add(SERVER, VOLUME, KEY)
                self.assertEqual(6, caught.exception.exit_code)
                self.assertEqual(1, len(http.resources))

    def test_hostile_location_never_receives_authenticated_get(self):
        for url in ['https://evil.example/secret',
                    '//evil.example/secret',
                    LOCATION.replace('https:', 'http:'),
                    LOCATION.replace(OP, VOLUME),
                    LOCATION.replace(SERVER, KEY),
                    LOCATION.replace('/v2.1', '/other/v2.1'),
                    LOCATION + '?secret=' + SECRET,
                    LOCATION + '#fragment',
                    LOCATION.replace('compute.example',
                                     'user:pass@compute.example')]:
            with self.subTest(url=url):
                api, http = make_client([accepted(Location=url)])
                with self.assertRaises(client.ClientError) as caught:
                    api.add(SERVER, VOLUME, KEY)
                self.assertEqual(6, caught.exception.exit_code)
                self.assertEqual(1, len(http.resources))
                self.assertNotIn(SECRET, str(caught.exception))

    def test_relative_location_is_resolved_and_bound(self):
        location = '/v2.1/servers/' + SERVER + (
            '/os-volume_hotplug_operations/' + OP)
        api, http = make_client([accepted(Location=location)])
        self.assertEqual(LOCATION, api.add(SERVER, VOLUME, KEY)['location'])

    def test_redirect_is_never_followed_even_with_token(self):
        api, http = make_client([(307, {},
                                 {'Location': 'https://evil.example/secret'})])
        with self.assertRaises(client.ClientError):
            api.add(SERVER, VOLUME, KEY)
        self.assertEqual(1, len(http.resources))

    def test_remove_checks_lun_and_sends_empty_delete(self):
        body = {'volumeAttachment': {'volumeId': VOLUME, 'serverId': SERVER,
                                    'device_type': 'lun', 'disk_bus': 'scsi'}}
        api, http = make_client([(200, body, {}), accepted(202)])
        self.assertEqual('accepted', api.remove(SERVER, VOLUME, KEY)['status'])
        read, delete = [r for r, _ in http.resources]
        self.assertEqual('GET', read.method)
        self.assertEqual(ATTACH + '/' + VOLUME, read.url)
        self.assertEqual('DELETE', delete.method)
        self.assertIn(delete.body, (None, b''))
        self.assertEqual(KEY, delete.headers['Idempotency-Key'])

    def test_remove_refuses_disk_missing_type_and_wrong_identity(self):
        for changes in [{'device_type': 'disk'}, {'device_type': None},
                        {'serverId': KEY}, {'volumeId': KEY}]:
            with self.subTest(changes=changes):
                item = {'volumeId': VOLUME, 'serverId': SERVER,
                        'device_type': 'lun'}
                item.update(changes)
                api, http = make_client([
                    (200, {'volumeAttachment': item}, {})])
                with self.assertRaises(client.ClientError):
                    api.remove(SERVER, VOLUME, KEY, supplied_key=True)
                self.assertEqual(1, len(http.resources))

    def test_remove_404_replay_requires_explicit_key(self):
        for supplied in [False, True]:
            with self.subTest(supplied=supplied):
                api, http = make_client([(404, {}, {}), accepted(202)])
                if supplied:
                    result = api.remove(SERVER, VOLUME, KEY, supplied_key=True)
                    self.assertEqual(OP, result['operation_id'])
                    self.assertEqual(2, len(http.resources))
                else:
                    with self.assertRaises(client.ClientError):
                        api.remove(SERVER, VOLUME, KEY)
                    self.assertEqual(1, len(http.resources))

    def test_show_is_read_only_and_reprojects_safe_fields(self):
        body = operation('succeeded', native_intents={'password': SECRET},
                         connection_info=SECRET)
        api, http = make_client([(200, body, {})])
        result = api.show(SERVER, OP)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(OP, result['id'])
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertEqual(['GET'], [r.method for r, _ in http.resources])
        self.assertEqual(LOCATION, http.resources[0][0].url)

    def test_operation_validation_rejects_malformed_or_unbound_peers(self):
        for body in [{}, operation(id=KEY), operation(status='strange'),
                     operation(volume_id='bad'), operation(revision=True),
                     operation(phase=SECRET),
                     {'volumeHotplugOperation': []}]:
            with self.subTest(body=body):
                api, http = make_client([(200, body, {})])
                with self.assertRaises(client.ClientError) as caught:
                    api.show(SERVER, OP)
                self.assertNotIn(SECRET, str(caught.exception))

    def test_wait_polls_saved_operation_until_success(self):
        api, http = make_client([(200, operation(), {}),
                                (200, operation('running'), {}),
                                (200, operation('succeeded'), {})])
        result = api.wait(SERVER, OP, timeout=10, interval=0.01,
                          volume_id=VOLUME, kind='attach')
        self.assertEqual('succeeded', result['status'])
        self.assertEqual([LOCATION] * 3, [r.url for r, _ in http.resources])
        self.assertEqual(['GET'] * 3, [r.method for r, _ in http.resources])

    def test_wait_failure_reconciliation_and_identity_are_non_success(self):
        for status, code in [('failed', 3), ('needs_reconciliation', 4)]:
            with self.subTest(status=status):
                api, http = make_client([(200, operation(status), {})])
                with self.assertRaises(client.ClientError) as caught:
                    api.wait(SERVER, OP, timeout=10, interval=1)
                self.assertEqual(code, caught.exception.exit_code)
                self.assertEqual(status, caught.exception.operation['status'])
        api, http = make_client([(200, operation('succeeded'), {})])
        with self.assertRaises(client.ClientError):
            api.wait(SERVER, OP, timeout=10, interval=1,
                     volume_id=KEY, kind='detach')

    def test_wait_deadline_bounds_transport_calls_and_sleep(self):
        now = [0.0]

        def advance(seconds):
            now[0] += seconds

        api, http = make_client([(200, operation('running'), {})] * 4,
                                clock=lambda: now[0])
        api.sleep = advance
        with self.assertRaises(client.ClientError) as caught:
            api.wait(SERVER, OP, timeout=2.5, interval=1)
        self.assertEqual(5, caught.exception.exit_code)
        self.assertEqual(3, len(http.resources))
        self.assertEqual(2.5, now[0])
        self.assertLessEqual(http.resources[-1][1]['timeout'], 0.5)

    def test_wait_rejects_nonfinite_or_zero_bounds_before_network(self):
        for timeout, interval in [(0, 1), (1, 0), (float('inf'), 1),
                                  (1, float('nan'))]:
            api, http = make_client()
            with self.assertRaises(client.ClientError):
                api.wait(SERVER, OP, timeout=timeout, interval=interval)
            self.assertEqual([], http.calls)

    def test_wait_transport_at_deadline_is_timeout_not_failed_operation(self):
        now = [0.0]
        api, http = make_client([requests.ReadTimeout(SECRET)] * 3,
                                clock=lambda: now[0], attempts=3)
        original = http.send

        def send(request, **kwargs):
            if request.url.rstrip('/') != BASE:
                now[0] += min(0.8, kwargs['timeout'])
            return original(request, **kwargs)

        def advance(seconds):
            now[0] += seconds

        http.send = send
        api.sleep = advance
        with self.assertRaises(client.ClientError) as caught:
            api.wait(SERVER, OP, timeout=2.5, interval=1)
        self.assertEqual(5, caught.exception.exit_code)
        self.assertEqual(3, len(http.resources))
        self.assertEqual(2.5, now[0])


if __name__ == '__main__':
    unittest.main()


class AdoptionClientTest(unittest.TestCase):
    def test_explicit_accept_preserves_key_digest_and_validates_own_location(
        self):
        location = (BASE + '/servers/' + SERVER +
            '/os-volume_lun_adoptions/' + OP)
        api, http = make_client([(202, {}, {
            'OpenStack-LUN-Adoption-ID': OP, 'Idempotency-Key': KEY,
            'Location': location})])
        method = getattr(api, 'adoption_accept', None)
        self.assertIsNotNone(method, 'missing explicit adoption client')
        result = method(SERVER, 'sha256:' + 'a' * 64, None, KEY)
        self.assertEqual(OP, result['adoption_id'])
        request, kwargs = http.resources[0]
        self.assertEqual(KEY, request.headers['Idempotency-Key'])
        self.assertEqual({'lunAdoption': dict(version=1,
            inventory_digest='sha256:' + 'a' * 64, expected_revision=None)},
            json.loads(request.body))
        self.assertEqual(location, result['location'])

    def test_adoption_status_projects_only_safe_fields(self):
        api, http = make_client([(200, {'lunAdoption': dict(id=OP,
            instance_uuid=SERVER, status='succeeded', reason_code=None,
            topology_revision=1, secret=SECRET)}, {})])
        method = getattr(api, 'adoption_show', None)
        self.assertIsNotNone(method, 'missing safe adoption status')
        result = method(SERVER, OP)
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertEqual(1, result['topology_revision'])
