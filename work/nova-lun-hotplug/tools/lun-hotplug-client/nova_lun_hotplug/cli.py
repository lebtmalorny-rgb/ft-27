# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# http://www.apache.org/licenses/LICENSE-2.0

"""Keystone-authenticated command entry point, with safe JSON output."""

import argparse
import json
import os
import re
import sys
import uuid

from keystoneauth1 import adapter
from keystoneauth1 import exceptions as ks_exc
from keystoneauth1 import loading

from nova_lun_hotplug import client


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # Argparse's original message may contain a supplied secret argument.
        raise client.ClientError('Invalid command arguments; use --help.', 2)


def _parser(argv):
    parser = Parser(description='PVS2.108 managed LUN hotplug. '
                    'Acceptance is not physical completion.')
    try:
        loading.register_auth_argparse_arguments(parser, argv,
                                                default='password')
    except ks_exc.ClientException:
        raise client.ClientError('Invalid authentication plugin.', 2) from None
    loading.register_session_argparse_arguments(parser)
    parser.set_defaults(timeout=30)
    parser.add_argument('--os-region-name',
                        default=os.getenv('OS_REGION_NAME'))
    parser.add_argument('--os-interface',
                        choices=('public', 'internal', 'admin'),
                        default=os.getenv('OS_INTERFACE', 'public'))
    parser.add_argument('--os-service-name',
                        default=os.getenv('OS_SERVICE_NAME'))
    parser.add_argument('--os-endpoint-override',
                        default=os.getenv('OS_ENDPOINT_OVERRIDE'))
    parser.add_argument('--os-compute-api-version', default=os.getenv(
        'OS_COMPUTE_API_VERSION', client.VERSION),
        help='Required fork version: 2.108; no fallback.')
    parser.add_argument('--attempts', type=int, default=3,
                        help='Transport attempts per request, 1..10 (3).')
    parser.add_argument('--wait-timeout', type=client.positive, default=300,
                        help='Polling budget after discovery, seconds (300).')
    parser.add_argument('--poll-interval', type=client.positive, default=2,
                        help='Polling interval in seconds (2).')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('add', 'remove'):
        command = commands.add_parser(name)
        command.add_argument('server')
        command.add_argument('volume')
        command.add_argument('--idempotency-key')
        command.add_argument('--wait', action='store_true')
        if name == 'add':
            command.add_argument('--device')
    operation = commands.add_parser('operation')
    actions = operation.add_subparsers(dest='operation_action', required=True)
    show = actions.add_parser('show')
    show.add_argument('server')
    show.add_argument('operation_id')
    show.add_argument('--wait', action='store_true')
    adoption = commands.add_parser('adoption')
    actions = adoption.add_subparsers(dest='adoption_action', required=True)
    preview = actions.add_parser('preview')
    preview.add_argument('server')
    accept = actions.add_parser('accept')
    accept.add_argument('server')
    accept.add_argument('--inventory-digest', required=True)
    accept.add_argument('--expected-revision', required=True)
    accept.add_argument('--idempotency-key')
    accept.add_argument('--wait', action='store_true')
    show = actions.add_parser('show')
    show.add_argument('server')
    show.add_argument('adoption_id')
    show.add_argument('--wait', action='store_true')
    return parser


def _connect(options):
    auth = loading.load_auth_from_argparse_arguments(options)
    if auth is None:
        raise client.ClientError('An authentication plugin is required.', 2)
    session = loading.load_session_from_argparse_arguments(
        options, auth=auth, redirect=False, connect_retries=0,
        app_name='nova-lun-hotplug', app_version='0.1.0')
    compute = adapter.Adapter(
        session, service_type='compute', service_name=options.os_service_name,
        region_name=options.os_region_name, interface=options.os_interface,
        endpoint_override=options.os_endpoint_override,
        default_microversion=client.VERSION, connect_retries=0,
        status_code_retries=0, allow_version_hack=False)
    return client.Client(compute, attempts=options.attempts)


def _emit(value):
    print(json.dumps(value, sort_keys=True), flush=True)


def _adoption(options):
    if options.adoption_action == 'accept':
        key = client.identifier(options.idempotency_key or str(uuid.uuid4()),
                                'idempotency key')
        try:
            revision = (None if options.expected_revision == 'absent' else
                        int(options.expected_revision))
            if revision is not None and revision < 0:
                raise ValueError()
        except ValueError:
            raise client.ClientError(
        'Expected revision must be absent or a nonnegative integer.', 2)
        if not re.fullmatch('sha256:[0-9a-f]{64}', options.inventory_digest):
            raise client.ClientError('Invalid adoption digest.', 2)
        print('Idempotency-Key: ' + key, file=sys.stderr, flush=True)
    elif options.adoption_action == 'show':
        options.adoption_id = client.identifier(options.adoption_id,
            'adoption')
    api = _connect(options)
    if options.adoption_action == 'preview':
        _emit(api.adoption_preview(options.server))
        return 0
    if options.adoption_action == 'accept':
        result = api.adoption_accept(options.server, options.inventory_digest,
                                    revision, key)
        _emit(result)
        if not options.wait:
            return 0
        options.adoption_id = result['adoption_id']
    if options.wait:
        result = api.adoption_wait(options.server, options.adoption_id,
            timeout=options.wait_timeout, interval=options.poll_interval)
    else:
        result = api.adoption_show(options.server, options.adoption_id)
    _emit(result)
    return 3 if result['status'] in ('failed', 'cancelled') else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        options = _parser(argv).parse_args(argv)
        options.server = client.identifier(options.server, 'server')
        if options.os_compute_api_version != client.VERSION:
            raise client.ClientError('PVS2.108 is required; '
                                      'no version fallback.', 7)
        client.positive(options.timeout)
        client.positive(options.wait_timeout)
        client.positive(options.poll_interval)
        if not 1 <= options.attempts <= 10:
            raise client.ClientError('Transport attempts must be 1..10.', 2)
        if options.command == 'adoption':
            return _adoption(options)
        if options.command != 'operation':
            options.volume = client.identifier(options.volume, 'volume')
            supplied = options.idempotency_key is not None
            key = client.identifier(options.idempotency_key if supplied else
                                    str(uuid.uuid4()), 'idempotency key')
            if (options.command == 'add' and options.device is not None and
                    not re.fullmatch(r'/dev/sd[a-z]+', options.device)):
                raise client.ClientError('Device must match /dev/sd[a-z]+.', 2)
            # Before auth/discovery/precheck/mutation: survives a lost reply.
            print('Idempotency-Key: ' + key, file=sys.stderr, flush=True)
        else:
            options.operation_id = client.identifier(options.operation_id,
                                                     'operation')
        api = _connect(options)
        if options.command == 'operation':
            if options.wait:
                result = api.wait(options.server, options.operation_id,
                                  timeout=options.wait_timeout,
                                  interval=options.poll_interval)
            else:
                result = api.show(options.server, options.operation_id)
        else:
            if options.command == 'add':
                result = api.add(options.server, options.volume, key,
                                 device=options.device)
            else:
                result = api.remove(options.server, options.volume, key,
                                    supplied_key=supplied)
            _emit(result)
            if not options.wait:
                return 0
            result = api.wait(options.server, result['operation_id'],
                              timeout=options.wait_timeout,
                              interval=options.poll_interval,
                              volume_id=options.volume, kind=result['kind'])
        _emit(result)
        exits = {'failed': 3, 'needs_reconciliation': 4}
        return exits.get(result['status'], 0)
    except client.ClientError as error:
        if error.operation is not None:
            _emit(error.operation)
        print(str(error), file=sys.stderr)
        return error.exit_code
    except SystemExit as error:
        return error.code
    except KeyboardInterrupt:
        print('Interrupted; no completion is inferred. Preserve the key and '
              'inspect any saved operation.', file=sys.stderr)
        return 130
    except (ks_exc.ClientException, OSError, ValueError, TypeError):
        print('Authentication, configuration or request failed; '
              'no completion is inferred.', file=sys.stderr)
        return 1
