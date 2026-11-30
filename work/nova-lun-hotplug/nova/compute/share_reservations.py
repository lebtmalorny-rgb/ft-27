# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Prepared Ceph creation exclusions; these DTOs never grant native authority."""
import copy
import re

from nova.compute import ceph_directory_contract as directory
from nova.compute import device_mutation_contract as common
from nova.compute import volume_secret_contract
from nova.virt.libvirt import share_mount

KINDS = ('lifecycle_start', 'lifecycle_reboot_hard', 'startup_startup', 'startup_resume',
         'ordinary_nvme_swap', 'volume_attach', 'volume_attach_legacy')


class Reader:
    """Fixed local binding to the actual serving compute/cell OVO method.

    Call under the external host mount gate, never a mount-point/manager lock.
    The verified cell is established by the first authoritative response and
    remains pinned across host connection generations, including feature OFF.
    """
    def __init__(self, context, host):
        common.identity(host)
        self.context, self.host, self.cell_uuid = context, host, None
        self.values = []

    def refresh(self):
        from nova import objects
        value = objects.InstanceDeviceMutation.startup_mount_reservations(
            self.context, self.host, self.cell_uuid)
        common.exact(value, ('version', 'host', 'cell_uuid', 'reservations'))
        common.uuid(value['cell_uuid'])
        if (type(value['version']) is not int or value['version'] != 1 or
                value['host'] != self.host or self.cell_uuid not in (None, value['cell_uuid']) or
                not isinstance(value['reservations'], list) or len(value['reservations']) > 65536):
            common.conflict()
        seen = set()
        for item in value['reservations']:
            validate(item)
            identity = (item['operation_id'], item['phase'])
            if item['host'] != self.host or identity in seen:
                common.conflict()
            seen.add(identity)
        self.cell_uuid = value['cell_uuid']
        self.values = copy.deepcopy(value['reservations'])

    def require_unreserved(self, path):
        self.require_available(path, None)

    def require_available(self, path, record):
        directory.path(path)
        if self.cell_uuid is None:
            common.conflict()
        own = pending(record) if record is not None else []
        for item in self.values:
            if not affects(item, path):
                continue
            # This only exempts the exact current producer from its reservation.
            # Dispatch ownership and the immutable child are checked separately.
            if item['state'] == 'UNKNOWN' or item not in own:
                common.conflict()


def overlap(left, right):
    directory.path(left)
    directory.path(right)
    return left == right or left.startswith(right.rstrip('/') + '/') or right.startswith(left.rstrip('/') + '/')


def affects(value, path):
    validate(value)
    directory.path(path)
    return value['version'] in (2, 3) or overlap(value['path'], path)


def intersect(left, right):
    validate(left); validate(right)
    return left['version'] in (2, 3) or right['version'] in (2, 3) or overlap(left['path'], right['path'])


def validate(value):
    if value.get('version') == 3:
        from nova.compute import ordinary_scoped_attach
        ordinary_scoped_attach.mount_projection(value)
        return
    if value.get('version') == 2:
        from nova.compute import ordinary_nvme_legacy, ordinary_nvme_swap
        common.exact(value, ('version', 'kind', 'operation_id', 'host', 'instance_uuid',
            'owner_generation', 'phase', 'plan_sha256', 'state', 'grant', 'potential_host_mount'))
        if (type(value['version']) is not int or value['kind'] != ordinary_nvme_swap.KIND or
                value['potential_host_mount'] is not True or value['phase'] != ordinary_nvme_swap.PHASE or
                value['state'] not in ('DISPATCHED', 'UNKNOWN') or
                type(value['owner_generation']) is not int or value['owner_generation'] != 1 or
                not isinstance(value['plan_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', value['plan_sha256'])):
            common.conflict()
        common.uuid(value['operation_id']); common.uuid(value['instance_uuid']); common.identity(value['host'])
        grant = value['grant']
        ordinary_nvme_legacy.validate_grant(dict(id=value['operation_id'], owner_generation=value['owner_generation'],
            revision=grant.get('revision', 0)), grant, value['phase'], value['plan_sha256'])
        return
    common.exact(value, ('version', 'operation_id', 'host', 'instance_uuid', 'mapping_uuid',
        'owner_generation', 'plan_sha256', 'recipe_sha256', 'phase', 'path', 'kind', 'anchor', 'state', 'grant'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    for key in ('operation_id', 'instance_uuid', 'mapping_uuid'):
        common.uuid(value[key])
    common.identity(value['host'])
    if type(value['owner_generation']) is not int or value['owner_generation'] < 0:
        common.conflict()
    for key in ('plan_sha256', 'recipe_sha256'):
        if not isinstance(value[key], str) or not re.fullmatch('[0-9a-f]{64}', value[key]):
            common.conflict()
    directory.path(value['path'])
    common.exact(value['anchor'], ('path', 'identity'))
    directory.path(value['anchor']['path'])
    directory.identity(value['anchor']['identity'])
    if (not value['path'].startswith(value['anchor']['path'].rstrip('/') + '/') and
            not (value['kind'] == 'mount' and value['path'] == value['anchor']['path'])):
        common.conflict()
    if value['kind'] == 'mount':
        if value['phase'] != 'mount:' + value['mapping_uuid']:
            common.conflict()
    elif value['kind'] == 'directory':
        if not isinstance(value['phase'], str) or not re.fullmatch(
                'share_directory:' + value['mapping_uuid'] + r':(?:0|[1-9][0-9]{0,2})', value['phase']):
            common.conflict()
    else:
        common.conflict()
    grant = value['grant']
    if value['state'] == 'NOT_SENT':
        if grant is not None:
            common.conflict()
    elif value['state'] in ('DISPATCHED', 'UNKNOWN'):
        common.exact(grant, ('id', 'token_id', 'phase', 'seal_hash', 'revision', 'owner_generation'))
        common.uuid(grant['id'])
        if (grant['token_id'] != value['operation_id'] or grant['phase'] != value['phase'] or
                grant['owner_generation'] != value['owner_generation'] or
                type(grant['revision']) is not int or grant['revision'] < 1 or
                not isinstance(grant['seal_hash'], str) or not re.fullmatch('[0-9a-f]{64}', grant['seal_hash'])):
            common.conflict()
    else:
        common.conflict()


def _state(record, phase, intent):
    state = record['phases'].get(phase)
    if state is None:
        return 'NOT_SENT', None
    if state['state'] not in ('DISPATCHED', 'UNKNOWN', 'CONFIRMED') or intent is None:
        common.conflict()
    grant = state['grant']
    if (state['intent']['arguments'] != intent or state['hash'] != common.digest(state['intent']) or
            grant['seal_hash'] != state['hash'] or grant['token_id'] != record['id'] or
            grant['phase'] != phase or grant['owner_generation'] != record['owner_generation'] or
            grant['revision'] > record['revision']):
        common.conflict()
    if state['state'] == 'CONFIRMED':
        common.output(record, phase)
        receipt = record['phase_results'][phase]
        if (receipt['grant'] != grant or receipt['dispatch_revision'] != grant['revision'] or
                receipt['owner_generation'] != grant['owner_generation']):
            common.conflict()
    return state['state'], grant


def templates(record):
    if record['kind'] not in KINDS:
        return []
    if record['kind'].startswith('lifecycle_'):
        if record['flow_version'] != 2:
            common.conflict()
        return record['action_receipts'].get('start', {}).get('shares', [])
    if record['flow_version'] != 1:
        common.conflict()
    return record['action_receipts'].get('share_plan', [])


def pending(record):
    if record['kind'] in ('volume_attach', 'volume_attach_legacy'):
        from nova.compute import ordinary_scoped_attach
        return ordinary_scoped_attach.pending_mounts(record)
    if record['kind'] == 'ordinary_nvme_swap':
        from nova.compute import ordinary_nvme_swap
        state, grant = ordinary_nvme_swap.state(record)
        if state == 'CONFIRMED':
            return []
        value = dict(version=2, kind=ordinary_nvme_swap.KIND, operation_id=record['id'],
            host=record['admitted_host'], instance_uuid=record['instance_uuid'],
            owner_generation=record['owner_generation'], phase=ordinary_nvme_swap.PHASE,
            plan_sha256=common.digest(ordinary_nvme_swap.intent(record)), state=state,
            grant=copy.deepcopy(grant), potential_host_mount=True)
        validate(value)
        return [value]
    shares = templates(record)
    if not isinstance(shares, list) or len(shares) > 4096:
        common.conflict()
    result = []
    for share in shares:
        share_mount.validate_template(share)
        if share['version'] != 2 or share['ceph']['mode'] != 'needed':
            continue
        if volume_secret_contract.no_effect_cancelled(record):
            continue
        recipe = share['ceph']['directory']
        anchor = recipe['existing'][-1]
        phases = share_mount.children(record, share)
        for index, (phase, intent) in enumerate(phases):
            is_mount = phase.startswith('mount:')
            state, grant = _state(record, phase, intent)
            if state == 'CONFIRMED':
                output = common.output(record, phase)
                if is_mount:
                    share_mount.validate_result(intent, output)
                else:
                    directory.result(recipe, index, output)
                    anchor = output['node']
                continue
            value = dict(version=1, operation_id=record['id'], host=record['admitted_host'],
                instance_uuid=record['instance_uuid'], mapping_uuid=share['mapping_uuid'],
                owner_generation=record['owner_generation'], plan_sha256=common.digest(shares),
                recipe_sha256=common.digest(recipe), phase=phase,
                path=share['mountpoint'] if is_mount else recipe['missing'][index],
                kind='mount' if is_mount else 'directory', anchor=copy.deepcopy(anchor),
                state=state, grant=copy.deepcopy(grant))
            validate(value)
            result.append(value)
            if len(result) > 65536:
                common.conflict()
    return result
