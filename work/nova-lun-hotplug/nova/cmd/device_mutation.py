# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Cell-bound saved-state management; no native or cloud repair commands."""
import contextlib
import functools

from oslo_serialization import jsonutils

from nova.cmd import common
from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as contract
from nova.compute import device_mutation_repository as repository
from nova import context
from nova import exception
from nova import objects


def _identity_arguments(function):
    for name in ('cell_uuid', 'instance_uuid', 'project_id'):
        function = common.args('--' + name.replace('_', '-'), dest=name,
                               required=True)(function)
    return function


def _mutation_arguments(function):
    for name in ('token_uuid', 'expected_revision', 'expected_owner',
                 'action_key'):
        function = common.args('--' + name.replace('_', '-'), dest=name,
                               required=True)(function)
    return _identity_arguments(function)


def _output(function):
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        try:
            value = function(*args, **kwargs)
            code = 0
        except exception.CellMappingNotFound:
            code, value = 3, {'error': 'cell_not_found'}
        except (exception.DeviceMutationNotFound, exception.InstanceNotFound):
            code, value = 4, {'error': 'not_found'}
        except (exception.AdminRequired, exception.Forbidden):
            code, value = 5, {'error': 'forbidden'}
        except (exception.DeviceMutationConflict,
                exception.DeviceMutationUnsupported, ValueError, TypeError):
            code, value = 2, {'error': 'conflict'}
        except Exception:
            # Even connection errors can contain credentials or protected
            # native payloads. Never put arbitrary exception text on stdout.
            code, value = 1, {'error': 'lookup_failed'}
        print(jsonutils.dumps(value, sort_keys=True))
        return code
    return wrapped


def _safe(record):
    result = {key: record[key] for key in (
        'id', 'instance_uuid', 'project_id', 'kind', 'status', 'revision',
        'reason_code')}
    result['owner'] = mutation.owner(record)
    result['phases'] = {name: phase['state']
                        for name, phase in record['phases'].items()}
    return result


def _revision(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is not int or value < 0:
        contract.conflict()
    return value


def _owner(value):
    owner = jsonutils.loads(value) if isinstance(value, str) else value
    contract.exact(owner, ('role', 'id', 'generation', 'host'))
    if (
        owner['role'] not in (None, 'api', 'compute') or
        type(owner['generation']) is not int or
        owner['generation'] < 0
    ):
        contract.conflict()
    for key in ('id', 'host'):
        if owner[key] is not None:
            contract.identity(owner[key])
    return owner


@contextlib.contextmanager
def _target(cell_uuid, instance_uuid, project_id):
    contract.uuid(cell_uuid)
    contract.uuid(instance_uuid)
    contract.identity(project_id)
    admin = context.get_admin_context()
    if not admin.is_admin:
        raise exception.AdminRequired()
    cell = objects.CellMapping.get_by_uuid(admin, cell_uuid)
    try:
        mapping = objects.InstanceMapping.get_by_instance_uuid(admin,
                                                               instance_uuid)
    except exception.InstanceMappingNotFound:
        mapping = None
    if mapping is not None and (mapping.cell_mapping is None or
            mapping.cell_mapping.uuid != cell_uuid or
                                mapping.project_id != project_id):
        contract.conflict()
    with context.target_cell(admin, cell) as targeted:
        try:
            instance = objects.Instance.get_by_uuid(targeted, instance_uuid)
        except exception.InstanceNotFound:
            # Retained history still has exact project binding.
            instance = None
        if instance is not None and instance.project_id != project_id:
            contract.conflict()
        yield targeted


class DeviceMutationCommands:
    @common.action_description(
        'Show one saved device mutation without repair.'
    )
    @_identity_arguments
    @common.args('--token-uuid', dest='token_uuid', required=True)
    @_output
    def show(self, cell_uuid, instance_uuid, project_id, token_uuid):
        contract.uuid(token_uuid)
        with _target(cell_uuid, instance_uuid, project_id) as targeted:
            return _safe(
                repository.get(
                    targeted,
                    token_uuid,
                    instance_uuid=instance_uuid,
                    project_id=project_id,
                )
            )

    @common.action_description('List a bounded page of saved operations.')
    @_identity_arguments
    @common.args('--limit', type=int, default=100)
    @common.args('--after-id', dest='after_id', default=None)
    @common.args(
        '--events',
        action='store_true',
        default=False,
        help='Include closed event history instead of open operations.',
    )
    @_output
    def list(self, cell_uuid, instance_uuid, project_id, limit=100,
             after_id=None, events=False):
        with _target(cell_uuid, instance_uuid, project_id) as targeted:
            rows = (objects.InstanceDeviceMutation.list_pvs_event_history(
                targeted, instance_uuid, project_id, limit=limit,
                after_id=after_id) if events else repository.list_open(
                    targeted, instance_uuid=instance_uuid,
                    project_id=project_id, limit=limit, after_id=after_id))
            return dict(operations=[_safe(row) for row in rows],
                        next_after_id=rows[-1]['id'] if rows else None)

    def _mutate(self, action, cell_uuid, instance_uuid, project_id,
                token_uuid, expected_revision, expected_owner, action_key):
        contract.uuid(token_uuid)
        contract.uuid(action_key)
        revision = _revision(expected_revision)
        owner = _owner(expected_owner)
        with _target(cell_uuid, instance_uuid, project_id) as targeted:
            repository.get(targeted, token_uuid, instance_uuid=instance_uuid,
                           project_id=project_id)
            return _safe(
                action(
                    targeted,
                    token_uuid,
                    expected_revision=revision,
                    expected_owner=owner,
                    action_key=action_key,
                )
            )

    @common.action_description('Cancel or revoke only no-inflight work.')
    @_mutation_arguments
    @_output
    def cancel(self, cell_uuid, instance_uuid, project_id, token_uuid,
               expected_revision, expected_owner, action_key):
        return self._mutate(repository.revoke_no_inflight,
                            cell_uuid, instance_uuid, project_id, token_uuid,
                            expected_revision, expected_owner, action_key)

    @common.action_description(
        'Finalize only a complete confirmed receipt chain.'
    )
    @_mutation_arguments
    @_output
    def reconcile(self, cell_uuid, instance_uuid, project_id, token_uuid,
                  expected_revision, expected_owner, action_key):
        return self._mutate(repository.reconcile_confirmed,
                            cell_uuid, instance_uuid, project_id, token_uuid,
                            expected_revision, expected_owner, action_key)
