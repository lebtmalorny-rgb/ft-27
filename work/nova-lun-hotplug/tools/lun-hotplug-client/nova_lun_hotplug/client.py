# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# http://www.apache.org/licenses/LICENSE-2.0

"""Small PVS2.108 client; no Nova server imports or native effects."""

import datetime
import math
import re
import time
from urllib import parse
import uuid

from keystoneauth1 import exceptions as ks_exc


VERSION = '2.108'
STATUSES = {'pending', 'running', 'succeeded', 'failed',
            'needs_reconciliation'}
PHASES = {'bdm_create', 'attachment_create', 'bdm_link', 'controller_live',
          'controller_config', 'attachment_update', 'bdm_prepare', 'connect',
          'bdm_connected', 'disk_live', 'disk_config', 'attachment_complete',
          'disconnect', 'attachment_delete', 'bdm_destroy',
          'allocation_release'}
REASONS = {'attach_rejected', 'detach_rejected', 'attach_uncertain',
           'detach_uncertain'}


class ClientError(Exception):
    """Only fixed safe messages and explicitly projected operation data."""

    def __init__(self, message, exit_code=1, operation=None):
        super().__init__(message)
        self.exit_code = exit_code
        self.operation = operation


def identifier(value, label='identifier'):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ClientError('%s must be a UUID.' % label, 2) from None


def positive(value):
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ClientError('Timeouts and intervals must be positive numbers.',
                          2) from None
    if not math.isfinite(result) or result <= 0:
        raise ClientError('Timeouts and intervals must be finite '
                          'and positive.', 2)
    return result


def _url(value):
    try:
        parsed = parse.urlsplit(value)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname or
                parsed.username is not None or parsed.password is not None or
                parsed.query or parsed.fragment):
            raise ValueError()
        origin = (parsed.scheme.lower(), parsed.hostname.lower(),
                  parsed.port or (443 if parsed.scheme == 'https' else 80))
        return parsed, origin
    except (ValueError, TypeError, AttributeError):
        raise ClientError('Invalid compute resource URL.') from None


class Client:
    def __init__(self, adapter, attempts=3, sleep=time.sleep,
                 clock=time.monotonic):
        if type(attempts) is not int or not 1 <= attempts <= 10:
            raise ClientError('Transport attempts must be '
                              'between 1 and 10.', 2)
        self.adapter = adapter
        self.attempts = attempts
        self.sleep = sleep
        self.clock = clock
        self.endpoint = None
        self.projectless_endpoint = None
        # This also covers auth/discovery requests made by Keystone itself.
        self.adapter.session.redirect = False

    def _prepare(self):
        if self.endpoint is not None:
            return
        try:
            endpoint = self.adapter.get_endpoint(skip_discovery=True)
            _, origin = _url(endpoint)
            data = self.adapter.get_endpoint_data()
            if (data is None or data.min_microversion is None or
                    data.max_microversion is None or
                    tuple(data.min_microversion) > (2, 108) or
                    tuple(data.max_microversion) < (2, 108)):
                raise ClientError('Compute must advertise '
                                  'PVS2.108 support.', 7)
            discovered, discovered_origin = _url(data.url)
            if discovered_origin != origin:
                raise ClientError('Compute discovery changed endpoint origin.',
                                  7)
            endpoint = parse.urlunsplit(discovered).rstrip('/')
            project = self.adapter.session.get_project_id(self.adapter.auth)
            path = parse.urlsplit(endpoint).path
            # Nova's application_url omits the optional URL project token.
            # Permit that exact alternate only when authenticated scope proves
            # the trailing catalog component really is this project.
            if (isinstance(project, str) and
                    path.rsplit('/', 1)[-1] == project):
                self.projectless_endpoint = endpoint.rsplit('/', 1)[0]
            self.endpoint = endpoint
        except ks_exc.ClientException:
            raise ClientError('Compute authentication or discovery failed.',
                              7) from None

    def _request(self, method, url, *, key=None, body=None, deadline=None,
                 mutation=False):
        kwargs = dict(raise_exc=False, redirect=False, allow_reauth=False,
                      connect_retries=0, status_code_retries=0, log=False,
                      microversion=VERSION)
        if key is not None:
            kwargs['headers'] = {'Idempotency-Key': key}
        if body is not None:
            kwargs['json'] = body
        for attempt in range(self.attempts):
            if deadline is not None:
                remaining = deadline - self.clock()
                if remaining <= 0:
                    raise ClientError('Operation wait timed out; outcome is '
                                      'not inferred.', 5)
                configured = self.adapter.session.timeout
                kwargs['timeout'] = min(configured or remaining, remaining)
            try:
                return self.adapter.request(url, method, **kwargs)
            except ks_exc.ConnectionError:
                if deadline is not None and self.clock() >= deadline:
                    raise ClientError('Operation wait timed out; no native '
                                      'outcome is inferred.', 5) from None
                if attempt + 1 == self.attempts:
                    if mutation:
                        raise ClientError('Transport outcome is unknown; '
                                          'preserve the same key and request '
                                          'for replay or inspect the saved '
                                          'operation.', 6) from None
                    raise ClientError('Compute transport failed; no outcome '
                                      'is inferred.') from None
                delay = 0.2
                if deadline is not None:
                    delay = min(delay, max(0, deadline - self.clock()))
                self.sleep(delay)
            except ks_exc.ClientException:
                raise ClientError('Compute authentication or request failed.',
                                  6 if mutation else 1) from None

    @staticmethod
    def _expect(response, status):
        if response.status_code != status:
            if response.status_code == 406:
                raise ClientError('Compute refused required PVS2.108; '
                                  'no fallback is attempted.', 7)
            raise ClientError('Compute returned HTTP %s; no completion '
                              'is inferred.' % response.status_code)

    @staticmethod
    def _json(response):
        try:
            value = response.json()
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ValueError, TypeError):
            raise ClientError('Malformed compute response.') from None

    def _attachment_url(self, server, volume=None):
        url = self.endpoint + '/servers/' + server + '/os-volume_attachments'
        return url + '/' + volume if volume is not None else url

    def _operation_url(self, server, operation):
        return self.endpoint + '/servers/' + server + (
            '/os-volume_hotplug_operations/' + operation)

    def _accepted(self, response, server, volume, key, kind,
                  resource='os-volume_hotplug_operations',
                  header='OpenStack-Volume-Hotplug-Operation-ID'):
        try:
            op = identifier(response.headers.get(header))
            returned_key = identifier(response.headers.get('Idempotency-Key'))
            location = response.headers.get('Location')
            if returned_key != key or not location:
                raise ClientError('Invalid operation identity.')
            location = parse.urljoin(self.endpoint + '/', location)
            parsed, origin = _url(location)
            expected = (self.endpoint + '/servers/' + server + '/' +
                resource + '/' + op)
            candidates = [expected]
            if self.projectless_endpoint is not None:
                candidates.append(self.projectless_endpoint + '/servers/' +
                                  server + '/' + resource + '/' + op)
            matches = [candidate for candidate in candidates if
                       _url(candidate)[1] == origin and
                       parse.urlsplit(candidate).path == parsed.path]
            if not matches:
                raise ClientError('Invalid operation Location.')
            expected = matches[0]
        except (ClientError, ValueError):
            raise ClientError('Accepted response has invalid operation '
                              'identity/Location; outcome is unknown. '
                              'Preserve the same key and '
                              'request.', 6) from None
        return {'status': 'accepted', 'operation_id': op,
                'location': expected, 'idempotency_key': key,
                'server_id': server, 'volume_id': volume, 'kind': kind}

    def add(self, server, volume, key, device=None):
        server = identifier(server, 'server')
        volume = identifier(volume, 'volume')
        key = identifier(key, 'idempotency key')
        if device is not None and (not isinstance(device, str) or
                                   not re.fullmatch(r'/dev/sd[a-z]+', device)):
            raise ClientError('Device must match /dev/sd[a-z]+.', 2)
        item = {'volumeId': volume, 'device_type': 'lun', 'disk_bus': 'scsi',
                'delete_on_termination': False}
        if device is not None:
            item['device'] = device
        self._prepare()
        response = self._request('POST', self._attachment_url(server), key=key,
                                 body={'volumeAttachment': item},
                                 mutation=True)
        self._expect(response, 200)
        return self._accepted(response, server, volume, key, 'attach')

    def remove(self, server, volume, key, supplied_key=False):
        server = identifier(server, 'server')
        volume = identifier(volume, 'volume')
        key = identifier(key, 'idempotency key')
        self._prepare()
        url = self._attachment_url(server, volume)
        check = self._request('GET', url)
        if not (check.status_code == 404 and supplied_key):
            self._expect(check, 200)
            item = self._json(check).get('volumeAttachment')
            if (not isinstance(item, dict) or
                    item.get('device_type') != 'lun' or
                    item.get('serverId') != server or
                    item.get('volumeId') != volume):
                raise ClientError('Attachment is not the requested LUN; '
                                  'DELETE was not issued.')
        response = self._request('DELETE', url, key=key, mutation=True)
        self._expect(response, 202)
        return self._accepted(response, server, volume, key, 'detach')

    def show(self, server, operation, *, volume_id=None, kind=None,
             deadline=None):
        server = identifier(server, 'server')
        operation = identifier(operation, 'operation')
        self._prepare()
        response = self._request('GET', self._operation_url(server, operation),
                                 deadline=deadline)
        self._expect(response, 200)
        item = self._json(response).get('volumeHotplugOperation')
        fields = ('id', 'volume_id', 'kind', 'status', 'phase', 'reason_code',
                  'revision', 'created_at', 'updated_at')
        if not isinstance(item, dict) or not set(fields) <= set(item):
            raise ClientError('Malformed operation response.')
        result = {field: item[field] for field in fields}
        try:
            result['id'] = identifier(result['id'])
            result['volume_id'] = identifier(result['volume_id'])
            if (result['id'] != operation or
                    (volume_id is not None and
                     result['volume_id'] != volume_id) or
                    result['kind'] not in ('attach', 'detach') or
                    (kind is not None and result['kind'] != kind) or
                    result['status'] not in STATUSES or
                    (result['phase'] is not None and
                     result['phase'] not in PHASES) or
                    type(result['revision']) is not int or
                    result['revision'] < 0):
                raise ValueError()
            for field in ('created_at', 'updated_at'):
                if result[field] is not None:
                    datetime.datetime.fromisoformat(
                        result[field].replace('Z', '+00:00'))
            reason = result['reason_code']
            result['reason_code'] = reason if reason in REASONS else None
        except (ValueError, TypeError, AttributeError, ClientError):
            raise ClientError('Invalid operation identity '
                              'or status.') from None
        return result

    def wait(self, server, operation, *, timeout=300, interval=2,
             volume_id=None, kind=None):
        timeout, interval = positive(timeout), positive(interval)
        # Discover once before starting the polling budget, without mutations.
        server = identifier(server, 'server')
        operation = identifier(operation, 'operation')
        self._prepare()
        deadline = self.clock() + timeout
        while True:
            result = self.show(server, operation, volume_id=volume_id,
                               kind=kind, deadline=deadline)
            if result['status'] == 'succeeded':
                return result
            if result['status'] == 'failed':
                raise ClientError('Operation failed.', 3, result)
            if result['status'] == 'needs_reconciliation':
                raise ClientError('Operation needs reconciliation.', 4, result)
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise ClientError('Operation wait timed out; no native '
                                  'outcome is inferred.', 5, result)
            self.sleep(min(interval, remaining))

    def _adoption_url(self, server, suffix=''):
        return (self.endpoint + '/servers/' + server +
            '/os-volume_lun_adoptions' + suffix)

    def adoption_accept(self, server, inventory_digest, expected_revision,
        key):
        server, key = identifier(server), identifier(key, 'idempotency key')
        if (not isinstance(inventory_digest, str) or
                not re.fullmatch('sha256:[0-9a-f]{64}', inventory_digest) or
                (expected_revision is not None and
                 (type(expected_revision) is not int or
                     expected_revision < 0))):
            raise ClientError('Invalid adoption digest or revision.', 2)
        self._prepare()
        response = self._request('POST', self._adoption_url(server), key=key,
            body={'lunAdoption': dict(version=1,
                inventory_digest=inventory_digest,
                                     expected_revision=expected_revision)},
            mutation=True)
        self._expect(response, 202)
        accepted = self._accepted(response, server, None, key, 'adopt',
            resource='os-volume_lun_adoptions',
                header='OpenStack-LUN-Adoption-ID')
        return dict(status='accepted', adoption_id=accepted['operation_id'],
                    location=accepted['location'], idempotency_key=key,
                    server_id=server)

    def adoption_show(self, server, adoption_id, *, deadline=None):
        server, adoption_id = identifier(server), identifier(adoption_id)
        self._prepare()
        response = self._request('GET', self._adoption_url(server,
            '/' + adoption_id),
                                 deadline=deadline)
        self._expect(response, 200)
        item = self._json(response).get('lunAdoption')
        try:
            result = {k: item[k] for k in ('id', 'instance_uuid', 'status',
                                          'reason_code', 'topology_revision')}
            revision = result['topology_revision']
            if (identifier(result['id']) != adoption_id or
                    identifier(result['instance_uuid']) != server or
                    result['status'] not in ('open', 'succeeded',
                        'failed', 'cancelled') or
                    (revision is not None and (type(revision) is not int or
                        revision < 1))):
                raise ValueError()
            if result['reason_code'] not in ('adoption_disposed',
                'adoption_rejected'):
                result['reason_code'] = None
            return result
        except (KeyError, TypeError, ValueError, ClientError):
            raise ClientError('Invalid adoption status.') from None

    def adoption_preview(self, server):
        server = identifier(server)
        self._prepare()
        response = self._request('GET', self._adoption_url(server, '/preview'))
        self._expect(response, 200)
        item = self._json(response).get('lunAdoptionPreview')
        try:
            result = {k: item[k] for k in ('version', 'eligible',
                'inventory_digest',
                'expected_revision', 'volumes', 'controllers', 'reason_codes')}
            revision = result['expected_revision']
            if (type(result['version']) is not int or result['version'] != 1 or
                    type(result['eligible']) is not bool or
                    (revision is not None and (type(revision) is not int or
                        revision < 0))):
                raise ValueError()
            if result['eligible']:
                if not re.fullmatch('sha256:[0-9a-f]{64}',
                    result['inventory_digest']):
                    raise ValueError()
            elif result['inventory_digest'] is not None:
                raise ValueError()
            volumes = []
            for volume in result['volumes']:
                projected = dict(volume_id=identifier(volume[
                    'volume_id']), root=volume['root'])
                if type(projected['root']) is not bool:
                    raise ValueError()
                for field in ('controller', 'bus', 'target', 'unit'):
                    if type(volume[field]) is not int or volume[field] < 0:
                        raise ValueError()
                    projected[field] = volume[field]
                volumes.append(projected)
            controllers = []
            for controller in result['controllers']:
                if (controller['model'] != 'virtio-scsi' or
                        any(type(controller[k]) is not int or controller[k] < 0
                            for k in ('index', 'occupant_count'))):
                    raise ValueError()
                controllers.append({k: controller[k] for k in
                                    ('index', 'model', 'occupant_count')})
            result.update(volumes=volumes, controllers=controllers,
                reason_codes=[r for r in result['reason_codes']
                              if r in ('inventory_ineligible',
                                  'volume_type_ineligible')])
            return result
        except (KeyError, TypeError, ValueError, ClientError):
            raise ClientError('Invalid adoption preview.') from None

    def adoption_wait(self, server, adoption_id, *, timeout=300, interval=2):
        timeout, interval = positive(timeout), positive(interval)
        self._prepare()
        deadline = self.clock() + timeout
        while True:
            result = self.adoption_show(server, adoption_id, deadline=deadline)
            if result['status'] == 'succeeded':
                return result
            if result['status'] in ('failed', 'cancelled'):
                raise ClientError('Adoption was not published.', 3, result)
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise ClientError(
                    'Adoption wait timed out; outcome is unknown.', 5, result)
            self.sleep(min(interval, remaining))
