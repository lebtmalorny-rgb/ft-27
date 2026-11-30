# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# http://www.apache.org/licenses/LICENSE-2.0

import contextlib
import io
import json
import os
import unittest
from unittest import mock

from nova_lun_hotplug import cli
from test_client import accepted
from test_client import ATTACH
from test_client import BASE
from test_client import HTTPDouble
from test_client import KEY
from test_client import LOCATION
from test_client import OP
from test_client import operation
from test_client import SECRET
from test_client import SERVER
from test_client import VOLUME


PROJECT = '55555555555545558555555555555555'
V3_ENV = {'OS_AUTH_TYPE': 'v3password',
          'OS_AUTH_URL': 'https://identity.example/v3',
          'OS_USERNAME': 'reader', 'OS_PASSWORD': SECRET,
          'OS_USER_DOMAIN_NAME': 'Default', 'OS_PROJECT_NAME': 'demo',
          'OS_PROJECT_DOMAIN_NAME': 'Default',
          'OS_REGION_NAME': 'RegionTwo', 'OS_INTERFACE': 'internal'}


def v3_token(endpoint=BASE):
    return {'token': {
        'methods': ['password'], 'expires_at': '2099-01-01T00:00:00Z',
        'issued_at': '2026-01-01T00:00:00Z',
        'user': {'id': 'user', 'name': 'reader',
                 'domain': {'id': 'default', 'name': 'Default'}},
        'project': {'id': PROJECT, 'name': 'demo',
                    'domain': {'id': 'default', 'name': 'Default'}},
        'catalog': [{'type': 'compute', 'name': 'nova', 'id': 'svc',
                     'endpoints': [
                         {'id': 'wrong', 'interface': 'public',
                          'region': 'Other',
                          'url': 'https://wrong.example/v2.1'},
                         {'id': 'selected', 'interface': 'internal',
                          'region': 'RegionTwo', 'url': endpoint}]}]}}


class CLITest(unittest.TestCase):
    def invoke(self, args, transport=None, environment=None):
        out, err = io.StringIO(), io.StringIO()
        transport = transport or HTTPDouble()
        env = {'OS_AUTH_TYPE': 'admin_token', 'OS_TOKEN': 'SECRET-TOKEN',
               'OS_ENDPOINT': BASE}
        env.update(environment or {})
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch('requests.sessions.Session.send',
                            side_effect=transport.send):
                with contextlib.redirect_stdout(out):
                    with contextlib.redirect_stderr(err):
                        code = cli.main(args)
        return code, out.getvalue(), err.getvalue(), transport

    def test_key_is_generated_and_flushed_before_first_http(self):
        observed = []
        out, err = io.StringIO(), io.StringIO()
        http = HTTPDouble([accepted()])

        def send(req, **kwargs):
            observed.append(err.getvalue())
            return http.send(req, **kwargs)

        env = {'OS_AUTH_TYPE': 'admin_token', 'OS_TOKEN': 'SECRET-TOKEN',
               'OS_ENDPOINT': BASE}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch('requests.sessions.Session.send',
                            side_effect=send):
                with mock.patch('uuid.uuid4', return_value=KEY):
                    with contextlib.redirect_stdout(out):
                        with contextlib.redirect_stderr(err):
                            code = cli.main(['add', SERVER, VOLUME])
        self.assertEqual(0, code)
        self.assertTrue(observed)
        self.assertTrue(all(KEY in value for value in observed))
        self.assertEqual(KEY, json.loads(out.getvalue())['idempotency_key'])
        self.assertNotIn('SECRET-TOKEN', out.getvalue() + err.getvalue())

    def test_supplied_key_wait_prints_acceptance_then_operation(self):
        http = HTTPDouble([accepted(), (200, operation('succeeded'), {})])
        code, out, err, http = self.invoke([
            'add', SERVER, VOLUME, '--idempotency-key', KEY.upper(), '--wait'],
            http)
        self.assertEqual(0, code)
        rows = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(['accepted', 'succeeded'],
                         [r['status'] for r in rows])
        self.assertEqual(LOCATION, rows[0]['location'])
        self.assertEqual(KEY, rows[0]['idempotency_key'])
        self.assertIn(KEY, err)
        self.assertEqual(['POST', 'GET'],
                         [r.method for r, _ in http.resources])

    def test_malformed_accepted_location_is_unknown_without_polling(self):
        http = HTTPDouble([accepted(Location='https://[invalid/' + SECRET)])
        code, out, err, http = self.invoke([
            'add', SERVER, VOLUME, '--idempotency-key', KEY, '--wait'], http)
        self.assertEqual(6, code)
        self.assertEqual(['POST'], [r.method for r, _ in http.resources])
        self.assertEqual(KEY, http.resources[0][0].headers['Idempotency-Key'])
        self.assertEqual(1, err.count('Idempotency-Key: ' + KEY))
        self.assertIn('outcome is unknown', err)
        self.assertIn('Preserve the same key and request.', err)
        self.assertEqual('', out)
        self.assertNotIn(SECRET, out + err)
        self.assertNotIn('SECRET-TOKEN', out + err)
        self.assertNotIn('Invalid IPv6 URL', out + err)

    def test_show_is_read_only_with_terminal_exit_codes(self):
        for status, expected in [('pending', 0), ('succeeded', 0),
                                 ('failed', 3), ('needs_reconciliation', 4)]:
            with self.subTest(status=status):
                http = HTTPDouble([(200, operation(status), {})])
                code, out, err, http = self.invoke(
                    ['operation', 'show', SERVER, OP], http)
                self.assertEqual(expected, code)
                self.assertEqual(status, json.loads(out)['status'])
                self.assertEqual(['GET'],
                                 [r.method for r, _ in http.resources])
                self.assertNotIn('Idempotency-Key:', err)

    def test_wait_failure_projects_operation_without_extra_secrets(self):
        http = HTTPDouble([accepted(), (200, operation(
            'failed', native_intents={'secret': SECRET},
            reason_code='attach_rejected'), {})])
        code, out, err, http = self.invoke(
            ['add', SERVER, VOLUME, '--idempotency-key', KEY, '--wait'], http)
        self.assertEqual(3, code)
        rows = [json.loads(line) for line in out.splitlines()]
        self.assertEqual('failed', rows[-1]['status'])
        self.assertNotIn(SECRET, out + err)

    def test_cli_remove_preserves_explicit_404_replay(self):
        http = HTTPDouble([(404, {}, {}), accepted(202)])
        code, out, err, http = self.invoke(
            ['remove', SERVER, VOLUME, '--idempotency-key', KEY], http)
        self.assertEqual(0, code)
        self.assertEqual('detach', json.loads(out)['kind'])
        self.assertEqual(['GET', 'DELETE'],
                         [r.method for r, _ in http.resources])

    def test_invalid_arguments_auth_and_values_never_leak(self):
        cases = [['add', 'bad', VOLUME],
                 ['add', SERVER, VOLUME, '--device', SECRET],
                 ['add', SERVER, VOLUME, '--idempotency-key', SECRET],
                 ['--wait-timeout', 'nan', 'add', SERVER, VOLUME],
                 ['--attempts', '0', 'add', SERVER, VOLUME],
                 ['--os-auth-type', SECRET, 'add', SERVER, VOLUME],
                 ['--unknown', SECRET]]
        for args in cases:
            with self.subTest(args=args):
                code, out, err, http = self.invoke(args)
                self.assertEqual(2, code)
                self.assertEqual([], http.calls)
                self.assertNotIn(SECRET, out + err)

    def test_tls_connection_options_reach_real_transport(self):
        http = HTTPDouble([accepted()])
        code, out, err, http = self.invoke([
            '--os-cacert', '/ca.pem', '--os-cert', '/client.pem',
            '--os-key', '/client.key', '--timeout', '7',
            'add', SERVER, VOLUME, '--idempotency-key', KEY], http)
        self.assertEqual(0, code)
        req, opts = http.resources[0]
        self.assertEqual('/ca.pem', opts['verify'])
        self.assertEqual(('/client.pem', '/client.key'), opts['cert'])
        self.assertEqual(7, opts['timeout'])
        self.assertFalse(opts['allow_redirects'])

    def test_v3_auth_catalog_region_interface_use_real_loaders(self):
        http = HTTPDouble([(201, v3_token(),
                            {'X-Subject-Token': 'CATALOG-TOKEN'}), accepted()])
        code, out, err, http = self.invoke(
            ['add', SERVER, VOLUME, '--idempotency-key', KEY], http, V3_ENV)
        self.assertEqual(0, code, err)
        auth_request = http.calls[0][0]
        self.assertEqual('https://identity.example/v3/auth/tokens',
                         auth_request.url)
        self.assertEqual(SECRET, json.loads(auth_request.body)[
            'auth']['identity']['password']['user']['password'])
        mutation = [r for r, _ in http.calls if r.url == ATTACH][0]
        self.assertEqual('CATALOG-TOKEN', mutation.headers['X-Auth-Token'])
        self.assertNotIn(SECRET, out + err)
        self.assertTrue(all('wrong.example' not in r.url
                            for r, _ in http.calls))

    def test_project_catalog_accepts_4a_projectless_location(self):
        http = HTTPDouble([
            (201, v3_token(BASE + '/' + PROJECT),
             {'X-Subject-Token': 'CATALOG-TOKEN'}), accepted(),
            (200, operation('succeeded'), {})])
        code, out, err, http = self.invoke([
            'add', SERVER, VOLUME, '--idempotency-key', KEY, '--wait'],
            http, V3_ENV)
        self.assertEqual(0, code, err)
        rows = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(LOCATION, rows[0]['location'])
        resources = [r for r, _ in http.calls if '/servers/' in r.url]
        self.assertEqual(BASE + '/' + PROJECT + '/servers/' + SERVER +
                         '/os-volume_attachments', resources[0].url)
        self.assertEqual(BASE + '/' + PROJECT + '/servers/' + SERVER +
                         '/os-volume_hotplug_operations/' + OP,
                         resources[1].url)

    def test_help_works_without_credentials_or_requests(self):
        code, out, err, http = self.invoke(['--help'])
        self.assertEqual(0, code)
        self.assertIn('operation', out)
        self.assertEqual([], http.calls)

    def test_explicit_adoption_accept_cli_does_not_refresh_preview(self):
        location = (BASE + '/servers/' + SERVER +
            '/os-volume_lun_adoptions/' + OP)
        http = HTTPDouble([(202, {}, {'OpenStack-LUN-Adoption-ID': OP,
            'Location': location, 'Idempotency-Key': KEY})])
        code, out, err, unused = self.invoke(['adoption', 'accept', SERVER,
            '--inventory-digest', 'sha256:' + 'a' * 64,
            '--expected-revision', 'absent', '--idempotency-key', KEY], http)
        self.assertEqual(0, code, err)
        self.assertEqual(KEY, json.loads(out)['idempotency_key'])
        self.assertEqual(['POST'], [r.method for r, k in http.resources])
        self.assertIn(KEY, err)


if __name__ == '__main__':
    unittest.main()
