# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

"""Cell-local write-ahead journal. No external effects occur in this module.

All writers lock instance, topology and operation in that order, then CAS
revisions. A claim has no timeout and cannot transfer to another executor.
Only dispatch grants permission to send an effect, once. Observation of an
uncertain effect uses confirm/unknown; neither can make it dispatchable again.
"""

import hashlib
import re

from oslo_db import exception as db_exc
from oslo_serialization import jsonutils
from oslo_utils import timeutils
from oslo_utils import uuidutils

from nova.db.main import api as db
from nova.db.main import models
from nova import exception

TERMINAL = frozenset(('succeeded', 'failed'))
JSON_COLUMNS = frozenset(
    (
        'request',
        'phases',
        'native_intents',
        'observations',
        'controllers',
        'allocations',
        'machine',
        'preserved_devices',
        'boot_policy_anchor',
    )
)
MUTABLE = frozenset(
    (
        'status',
        'phase',
        'phases',
        'reason_code',
        'observations',
        'bdm_uuid',
        'attachment_id',
        'recovery_of',
    )
)
RESOURCE_IDS = frozenset(('bdm_uuid', 'attachment_id', 'recovery_of'))


def _conflict():
    raise exception.LunHotplugConflict()


def _json(value):
    try:
        return jsonutils.dumps(
            value, sort_keys=True, separators=(',', ':'),
            allow_nan=False, default=None
        )
    except (TypeError, ValueError):
        raise exception.LunHotplugUnsupported()


def _dict(row):
    result = {
        column.name: getattr(row, column.name)
        for column in row.__table__.columns
    }
    for key in JSON_COLUMNS.intersection(result):
        result[key] = (
            jsonutils.loads(result[key]) if result[key] is not None else None
        )
    return result


def _operation(context, operation_id, lock=False):
    query = context.session.query(models.VolumeHotplugOperation).filter_by(
        id=operation_id
    )
    if lock:
        query = query.populate_existing().with_for_update()
    row = query.first()
    if row is None:
        raise exception.LunHotplugNotFound(resource_id=operation_id)
    return row


def _instance(context, instance_uuid):
    # Use the same real instance write before every overlapping journal writer,
    # not SQLite's ignored FOR UPDATE or an independently ordered row lock.
    from nova.db.main import device_mutation
    try:
        return device_mutation.instance_barrier(context, instance_uuid)
    except (exception.DeviceMutationConflict, exception.InstanceNotFound):
        _conflict()


def _topology(context, instance_uuid):
    return (
        context.session.query(models.InstanceLunTopology)
        .filter_by(instance_uuid=instance_uuid)
        .populate_existing()
        .with_for_update()
        .first()
    )


def _locked(context, operation_id, expected_revision):
    snapshot = _operation(context, operation_id)
    instance = _instance(context, snapshot.instance_uuid)
    topology = _topology(context, snapshot.instance_uuid)
    row = _operation(context, operation_id, lock=True)
    if (
        row.revision != expected_revision or
        row.status in TERMINAL or
        topology is None or
        topology.active_operation_id != row.id or
        instance.host != row.host or
        instance.project_id != row.project_id or
        instance.task_state != row.task_state or
        instance.vm_state != 'active'
    ):
        _conflict()
    return row, topology, instance


def _owner(row, owner):
    if (
        not row.executor_id or
        not isinstance(owner, dict) or
        owner.get('host') != row.host or
        owner.get('executor_id') != row.executor_id or
        owner.get('generation') != row.generation
    ):
        _conflict()


def _cas(context, row, changes):
    changes = dict(
        changes, revision=row.revision + 1, updated_at=timeutils.utcnow()
    )
    count = (
        context.session.query(type(row))
        .filter_by(
            **{
                row.__table__.primary_key.columns.keys()[0]: getattr(
                    row, row.__table__.primary_key.columns.keys()[0]
                ),
                'revision': row.revision,
            }
        )
        .update(changes, synchronize_session=False)
    )
    if count != 1:
        _conflict()
    context.session.expire(row)
    return _dict(row)


def _observations(row, proposed):
    if not isinstance(proposed, dict):
        raise exception.LunHotplugUnsupported()
    result = dict(proposed)
    original = jsonutils.loads(row.observations)
    for key in ('initial_placeholder', 'initial_source'):
        if key in proposed and (key not in original or
                                proposed[key] != original[key]):
            _conflict()
        if key in original:
            result[key] = original[key]
    return result


def _reason(reason_code):
    if reason_code is not None and (
        not isinstance(reason_code, str) or
        not re.fullmatch(r'[A-Za-z0-9_.]{1,64}', reason_code)
    ):
        raise exception.LunHotplugUnsupported()


def _validate_topology(topology):
    if (
        not isinstance(topology, dict) or
        type(topology.get('schema_version')) is not int or
        topology.get('schema_version') not in (1, 2) or
        not isinstance(topology.get('controllers'), list) or
        not isinstance(topology.get('allocations'), dict)
    ):
        raise exception.LunHotplugUnsupported()
    from nova.compute import boot_policy
    from nova.virt.libvirt import lun_boot
    try:
        boot_policy.validate_anchor(topology.get('boot_policy_anchor'))
    except exception.DeviceMutationConflict:
        _conflict()
    lun_boot.validate(topology)
    indices, aliases, pci, controller_ids = set(), set(), set(), set()
    for controller in topology['controllers']:
        if not isinstance(controller, dict):
            raise exception.LunHotplugUnsupported()
        index, alias = controller.get('index'), controller.get('alias')
        address = controller.get('pci_address')
        if (
            not uuidutils.is_uuid_like(controller.get('id')) or
            controller.get('model') != 'virtio-scsi' or
            type(controller.get('managed')) is not bool
        ):
            raise exception.LunHotplugUnsupported()
        adopted = (topology['schema_version'] == 2 and
                   controller.get('identity_kind') == 'adopted')
        if adopted and (controller['managed'] or address is None or
                controller.get('type') != 'scsi' or
                controller.get('pci_multifunction') not in ('on', 'off')):
            raise exception.LunHotplugUnsupported()
        if (
            type(index) is not int or
            index < 0 or
            (not adopted and (not isinstance(alias, str) or not alias)) or
            (adopted and alias is not None and (not isinstance(alias, str) or
                                               not alias.startswith('ua-')))
        ):
            raise exception.LunHotplugUnsupported()
        if address is not None:
            if not isinstance(address, dict) or set(address) != {
                'domain',
                'bus',
                'slot',
                'function',
            }:
                raise exception.LunHotplugUnsupported()
            for key, maximum in (
                ('domain', 65535),
                ('bus', 255),
                ('slot', 31),
                ('function', 7),
            ):
                if type(address[key]) is not int or not (
                    0 <= address[key] <= maximum
                ):
                    raise exception.LunHotplugUnsupported()
            address = tuple(
                address[k] for k in ('domain', 'bus', 'slot', 'function')
            )
        if controller['id'] in controller_ids:
            _conflict()
        controller_ids.add(controller['id'])
        if (
            index in indices or
            (alias is not None and alias in aliases) or
            (address is not None and address in pci)
        ):
            _conflict()
        indices.add(index)
        if alias is not None:
            aliases.add(alias)
        if address is not None:
            pci.add(address)
    addresses = set()
    for volume_id, allocation in topology['allocations'].items():
        if not isinstance(allocation, dict):
            raise exception.LunHotplugUnsupported()
        adopted = (topology['schema_version'] == 2 and
                   allocation.get('identity_kind') == 'adopted')
        if adopted and not re.fullmatch('sd[a-z]+',
                                        allocation.get('target_dev', '')):
            raise exception.LunHotplugUnsupported()
        alias = allocation.get('alias')
        if (
            allocation.get('volume_id') != volume_id or
            not uuidutils.is_uuid_like(volume_id) or
            not uuidutils.is_uuid_like(allocation.get('bdm_uuid')) or
            (not adopted and (not isinstance(alias, str) or not alias)) or
            (adopted and alias is not None and (not isinstance(alias, str) or
                                               not alias.startswith('ua-')))
        ):
            raise exception.LunHotplugUnsupported()
        if alias is not None and alias in aliases:
            _conflict()
        if alias is not None:
            aliases.add(alias)
        address = tuple(
            allocation.get(k) for k in ('controller', 'bus', 'target', 'unit')
        )
        if (
            any(type(v) is not int or v < 0 for v in address) or
            address[0] not in indices
        ):
            raise exception.LunHotplugUnsupported()
        if address in addresses:
            _conflict()
        addresses.add(address)
    if not isinstance(topology.get('preserved_devices', []), list):
        raise exception.LunHotplugUnsupported()
    for key in ('controllers', 'allocations', 'machine', 'preserved_devices'):
        _json(topology.get(key))


@db.pick_context_manager_reader
def get_operation(context, operation_id):
    return _dict(_operation(context, operation_id))


@db.pick_context_manager_reader
def get_topology(context, instance_uuid):
    row = (
        context.session.query(models.InstanceLunTopology)
        .filter_by(instance_uuid=instance_uuid)
        .first()
    )
    if row is None:
        raise exception.LunHotplugNotFound(resource_id=instance_uuid)
    return _dict(row)


def _replay(
    context,
    project_id,
    instance_uuid,
    key,
    kind,
    volume_id,
    normalized,
    lock=False,
):
    query = context.session.query(models.VolumeHotplugOperation).filter_by(
        project_id=project_id, instance_uuid=instance_uuid, idempotency_key=key
    )
    if lock:
        query = query.populate_existing().with_for_update()
    existing = query.first()
    if existing is not None:
        if (
            existing.request != normalized or
            existing.kind != kind or
            existing.volume_id != volume_id
        ):
            _conflict()
        return _dict(existing)
    return None


@db.pick_context_manager_reader
def get_replay(context, instance_uuid, project_id, volume_id, kind, request,
               idempotency_key):
    """Authorized callers may look up history before mutable admission."""
    return _replay(context, project_id, instance_uuid, idempotency_key,
                   kind, volume_id, _json(request))


@db.pick_context_manager_reader
def get_latest_by_instance(context, instance_uuid, project_id, volume_ids):
    """One scoped query; history remains available after BDM removal."""
    if not volume_ids:
        return []
    rows = (context.session.query(models.VolumeHotplugOperation)
            .filter_by(instance_uuid=instance_uuid, project_id=project_id)
            .filter(models.VolumeHotplugOperation.volume_id.in_(volume_ids))
            .order_by(models.VolumeHotplugOperation.created_at.desc(),
                      models.VolumeHotplugOperation.id.desc()).all())
    latest = {}
    for row in rows:
        if row.volume_id not in latest:
            latest[row.volume_id] = _dict(row)
    return list(latest.values())


@db.pick_context_manager_writer
def admit(
    context,
    instance_uuid,
    project_id,
    volume_id,
    kind,
    request,
    idempotency_key,
    host,
    task_state,
):
    """Persist intent and atomically acquire this VM's task/topology guard."""
    normalized = _json(request)
    existing = _replay(
        context,
        project_id,
        instance_uuid,
        idempotency_key,
        kind,
        volume_id,
        normalized,
    )
    if existing is not None:
        return existing, True
    if (
        kind not in ('attach', 'detach') or
        not isinstance(request, dict) or
        not isinstance(task_state, str) or
        not task_state or
        not isinstance(host, str) or
        not host or
        not isinstance(idempotency_key, str) or
        not idempotency_key
    ):
        raise exception.LunHotplugUnsupported()
    from nova.db.main import device_mutation
    from nova.db.main import lun_source_cleanup
    try:
        lun_source_cleanup.publication_barrier(context, host)
        instance = device_mutation.instance_barrier(
            context, instance_uuid, project_id=project_id,
            predicates={'host': host, 'task_state': None,
                        'vm_state': 'active'})
    except (exception.DeviceMutationConflict, exception.InstanceNotFound):
        _conflict()
    topology = _topology(context, instance_uuid)
    device_mutation.check_lun_admission(context, instance_uuid)
    try:
        lun_source_cleanup.admission_barrier(context, host, (volume_id,))
    except exception.DeviceMutationConflict:
        _conflict()
    existing = _replay(
        context,
        project_id,
        instance_uuid,
        idempotency_key,
        kind,
        volume_id,
        normalized,
        lock=True,
    )
    if existing is not None:
        return existing, True
    if (
        instance.host != host or
        instance.task_state is not None or
        instance.vm_state != 'active' or
        instance.project_id != project_id or
        (topology and topology.active_operation_id is not None)
    ):
        _conflict()
    if kind == 'detach':
        # Repeat public managed-volume admission under the instance barrier.
        # A new detach cannot create topology or own a different LUN. Replay
        # stays above this check because completed detach removes allocation.
        if (topology is None or
                volume_id not in jsonutils.loads(topology.allocations)):
            _conflict()
        bdms = context.session.query(models.BlockDeviceMapping).filter_by(
            instance_uuid=instance_uuid, volume_id=volume_id, deleted=0).all()
        if any(b.boot_index == 0 or
               (instance.root_device_name is not None and
                b.device_name == instance.root_device_name) for b in bdms):
            _conflict()
    # Conditional UPDATE is required even with SELECT FOR UPDATE: SQLite
    # ignores row locks and not all production instance writers take this lock.
    count = (
        context.session.query(models.Instance)
        .filter_by(
            uuid=instance_uuid,
            deleted=0,
            host=host,
            task_state=None,
            vm_state='active',
            project_id=project_id,
        )
        .update({'task_state': task_state}, synchronize_session=False)
    )
    if count != 1:
        existing = _replay(
            context,
            project_id,
            instance_uuid,
            idempotency_key,
            kind,
            volume_id,
            normalized,
            lock=True,
        )
        if existing is not None:
            return existing, True
        _conflict()
    operation_id = uuidutils.generate_uuid()
    initial_placeholder = topology is None
    if topology is None:
        topology = models.InstanceLunTopology(
            instance_uuid=instance_uuid,
            schema_version=1,
            revision=0,
            controllers='[]',
            allocations='{}',
            preserved_devices='[]',
        )
        context.session.add(topology)
        context.session.flush()
    _cas(context, topology, {'active_operation_id': operation_id})
    row = models.VolumeHotplugOperation(
        id=operation_id,
        instance_uuid=instance_uuid,
        project_id=project_id,
        volume_id=volume_id,
        kind=kind,
        request=normalized,
        request_hash=hashlib.sha256(normalized.encode('utf-8')).hexdigest(),
        idempotency_key=idempotency_key,
        revision=0,
        host=host,
        task_state=task_state,
        generation=0,
        status='pending',
        phases='{}',
        native_intents='{}',
        observations=_json({'initial_placeholder': {
            'operation_id': operation_id,
            'topology_revision': topology.revision
        }} if initial_placeholder else {}),
    )
    context.session.add(row)
    try:
        context.session.flush()
    except db_exc.DBDuplicateEntry:
        # Roll back the whole admission, including the instance guard.
        _conflict()
    return _dict(row), False


@db.pick_context_manager_writer
def claim(context, operation_id, expected_revision, host, executor_id):
    row, topology, instance = _locked(context, operation_id, expected_revision)
    if row.host != host or row.executor_id or not executor_id:
        _conflict()
    return _cas(
        context,
        row,
        {'executor_id': executor_id, 'generation': 1, 'status': 'running'},
    )


@db.pick_context_manager_writer
def update(
    context,
    operation_id,
    expected_revision,
    changes,
    topology=None,
    owner=None,
):
    row, reserved, instance = _locked(context, operation_id, expected_revision)
    _owner(row, owner)
    if not isinstance(changes, dict) or set(changes) - MUTABLE:
        _conflict()
    values = dict(changes)
    if 'status' in values and values['status'] not in (
        'pending',
        'running',
        'needs_reconciliation',
    ):
        _conflict()
    _reason(values.get('reason_code'))
    for key in RESOURCE_IDS.intersection(values):
        if (
            not isinstance(values[key], str) or
            not values[key] or
            (
                getattr(row, key) is not None and
                getattr(row, key) != values[key]
            )
        ):
            _conflict()
    if 'observations' in values and not isinstance(
        values['observations'], dict
    ):
        raise exception.LunHotplugUnsupported()
    if 'observations' in values:
        values['observations'] = _observations(row, values['observations'])
    if 'phases' in values:
        phases = values['phases']
        original = jsonutils.loads(row.phases)
        if (
            not isinstance(phases, dict) or
            any(phases.get(k) != v for k, v in original.items()) or
            any(
                not isinstance(k, str) or
                not k or
                len(k) > 64 or
                v != 'NOT_SENT'
                for k, v in phases.items()
                if k not in original
            )
        ):
            _conflict()
    if 'phase' in values and values['phase'] not in values.get(
        'phases', jsonutils.loads(row.phases)
    ):
        _conflict()
    for key in JSON_COLUMNS.intersection(values):
        values[key] = _json(values[key])
    if topology is not None:
        _validate_topology(topology)
        if (
            topology.get('schema_version') != reserved.schema_version or
            (topology.get('machine') or {}).get('boot') !=
            (_dict(reserved).get('machine') or {}).get('boot') or
            topology.get('boot_policy_anchor') !=
            _dict(reserved)['boot_policy_anchor'] or
            topology.get('revision') != reserved.revision or
            topology.get('instance_uuid') != row.instance_uuid or
            topology.get('active_operation_id') != row.id
        ):
            _conflict()
        _cas(
            context,
            reserved,
            {
                'controllers': _json(topology['controllers']),
                'allocations': _json(topology['allocations']),
                'machine': _json(topology.get('machine')),
                'preserved_devices': _json(
                    topology.get('preserved_devices', [])
                ),
            },
        )
    return _cas(context, row, values)


@db.pick_context_manager_writer
def seal_native_intent(
    context, operation_id, expected_revision, phase, payload, owner
):
    """Seal trusted internal effect arguments before dispatch, never rebind.

    The hash covers canonical JSON of payload alone. This data is cell-local
    and may contain sensitive connection details; never expose it as topology
    or as a tenant response. Callers must use the persisted payload to send the
    effect, rather than recomputing arguments after acquiring dispatch.
    """
    row, topology, instance = _locked(context, operation_id, expected_revision)
    _owner(row, owner)
    if jsonutils.loads(row.phases).get(phase) != 'NOT_SENT':
        _conflict()
    if not isinstance(payload, dict):
        raise exception.LunHotplugUnsupported()
    normalized = _json(payload)
    intent = {'payload': jsonutils.loads(normalized),
              'sha256': hashlib.sha256(normalized.encode('utf-8')).hexdigest()}
    intents = jsonutils.loads(row.native_intents)
    if phase in intents:
        if intents[phase] != intent:
            _conflict()
        return _dict(row)
    intents[phase] = intent
    return _cas(context, row, {'native_intents': _json(intents)})


def _transition(
    context,
    operation_id,
    expected_revision,
    phase,
    owner,
    target,
    observations=None,
):
    row, topology, instance = _locked(context, operation_id, expected_revision)
    _owner(row, owner)
    phases = jsonutils.loads(row.phases)
    allowed = {
        'DISPATCHED': ('NOT_SENT',),
        'CONFIRMED': ('DISPATCHED', 'UNKNOWN'),
        'UNKNOWN': ('DISPATCHED',),
    }
    if phases.get(phase) not in allowed[target]:
        _conflict()
    if target == 'DISPATCHED' and phase not in jsonutils.loads(
        row.native_intents
    ):
        _conflict()
    # One unresolved effect at a time; do not dispatch beyond uncertainty.
    if target == 'DISPATCHED' and any(
        value in ('DISPATCHED', 'UNKNOWN') for value in phases.values()
    ):
        _conflict()
    phases[phase] = target
    values = {'phases': _json(phases), 'phase': phase}
    if target in ('DISPATCHED', 'UNKNOWN'):
        current_observations = jsonutils.loads(row.observations)
        current_observations.pop('invariant_verified', None)
        values['observations'] = _json(current_observations)
    if target == 'UNKNOWN':
        values['status'] = 'needs_reconciliation'
    if observations is not None:
        if not isinstance(observations, dict):
            raise exception.LunHotplugUnsupported()
        observations = _observations(row, observations)
        if target in ('DISPATCHED', 'UNKNOWN'):
            observations.pop('invariant_verified', None)
        values['observations'] = _json(observations)
    return _cas(context, row, values)


@db.pick_context_manager_writer
def dispatch(context, operation_id, expected_revision, phase, owner):
    return _transition(
        context, operation_id, expected_revision, phase, owner, 'DISPATCHED'
    )


@db.pick_context_manager_writer
def confirm(
    context, operation_id, expected_revision, phase, owner, observations=None
):
    return _transition(
        context,
        operation_id,
        expected_revision,
        phase,
        owner,
        'CONFIRMED',
        observations,
    )


@db.pick_context_manager_writer
def unknown(
    context, operation_id, expected_revision, phase, owner, observations=None
):
    return _transition(
        context,
        operation_id,
        expected_revision,
        phase,
        owner,
        'UNKNOWN',
        observations,
    )


@db.pick_context_manager_writer
def finish(
    context,
    operation_id,
    expected_revision,
    status,
    owner=None,
    reason_code=None,
):
    """Release only this operation's guard after coordinator reconciliation.

    The coordinator must establish the complete domain/BDM/Cinder invariant and
    persist observations.invariant_verified=True before reporting success or
    failure after a confirmed effect (including verified compensation). This
    assertion is internal coordinator output, never tenant request data. The
    repository enforces this contract; it cannot verify external state itself.
    A pre-effect failure requires no claim. Unresolved effects retain the guard
    even if the caller requests failure.
    """
    row, topology, instance = _locked(context, operation_id, expected_revision)
    if row.executor_id:
        _owner(row, owner)
    phases = jsonutils.loads(row.phases)
    if status not in TERMINAL or any(
        value in ('DISPATCHED', 'UNKNOWN') for value in phases.values()
    ):
        _conflict()
    proof_required = status == 'succeeded' or any(
        value == 'CONFIRMED' for value in phases.values()
    )
    if proof_required and (
        not row.executor_id or
        jsonutils.loads(row.observations).get('invariant_verified') is not True
    ):
        _conflict()
    _reason(reason_code)
    count = (
        context.session.query(models.Instance)
        .filter_by(
            uuid=row.instance_uuid,
            deleted=0,
            host=row.host,
            project_id=row.project_id,
            task_state=row.task_state,
            vm_state='active',
        )
        .update({'task_state': None}, synchronize_session=False)
    )
    if count != 1:
        _conflict()
    marker = jsonutils.loads(row.observations).get('initial_placeholder')
    if (status == 'failed' and marker == dict(operation_id=row.id,
            topology_revision=topology.revision) and
            row.kind == 'attach' and not phases and
            not jsonutils.loads(row.native_intents) and
            row.bdm_uuid is None and row.attachment_id is None and
            topology.schema_version == 1 and
            not jsonutils.loads(topology.controllers) and
            not jsonutils.loads(topology.allocations) and
            not jsonutils.loads(topology.preserved_devices) and
            topology.machine in (None, 'null') and
            topology.boot_policy_anchor in (None, 'null')):
        context.session.delete(topology)
        context.session.flush()
    else:
        _cas(context, topology, {'active_operation_id': None})
    return _cas(context, row, {'status': status, 'reason_code': reason_code})


@db.pick_context_manager_writer
def write_bdm(context, operation_id, expected_revision, phase, owner):
    """Apply only sealed local BDM writes under the journal/instance guard.

    No external calls occur here. Dispatch and confirmation are separate
    commits so interruption retains the same once-only evidence as remote I/O.
    Consume the operation revision in this transaction: duplicate object-action
    delivery must conflict, including BDM updates with identical values.
    """
    row, topology, instance = _locked(context, operation_id, expected_revision)
    _owner(row, owner)
    if jsonutils.loads(row.phases).get(phase) != 'DISPATCHED':
        _conflict()
    seal = jsonutils.loads(row.native_intents)[phase]
    payload = seal['payload']
    actual_hash = hashlib.sha256(_json(payload).encode()).hexdigest()
    if (actual_hash != seal['sha256'] or
            payload.get('version') != 1 or payload.get('kind') != 'attach' or
            payload.get('phase') != phase):
        _conflict()
    values = payload['arguments']['values']
    existing = context.session.query(models.BlockDeviceMapping).filter_by(
        instance_uuid=row.instance_uuid, volume_id=row.volume_id,
        deleted=0).all()
    if phase == 'bdm_create':
        if (existing or values.get('uuid') != row.bdm_uuid or
                values.get('instance_uuid') != row.instance_uuid or
                values.get('volume_id') != row.volume_id):
            _conflict()
        db.block_device_mapping_create(context, values, legacy=False)
    elif phase in ('bdm_link', 'bdm_prepare', 'bdm_connected'):
        allowed = {'attachment_id'} if phase == 'bdm_link' else {
            'connection_info'}
        if (set(values) != allowed or len(existing) != 1 or
                existing[0].uuid != row.bdm_uuid or
                (phase == 'bdm_link' and
                 (values['attachment_id'] != row.attachment_id or
                  existing[0].attachment_id not in (
                      None, row.attachment_id)))):
            _conflict()
        if phase == 'bdm_connected':
            # Derived CI and its first physically proved WWID become durable
            # together. There is no confirmed-CI/missing-WWID discovery window.
            identity = payload['arguments']['identity']
            ci = jsonutils.loads(values['connection_info'])
            reference = {'bdm_uuid': row.bdm_uuid, 'volume_id': row.volume_id,
                         'connection_sha256': hashlib.sha256(
                             _json(ci).encode()).hexdigest()}
            allocations = jsonutils.loads(topology.allocations)
            allocation = allocations[row.volume_id]
            wwid = identity['wwid']
            if (not isinstance(wwid, str) or not wwid or
                    identity['connection_ref'] != reference or
                    allocation['bdm_uuid'] != row.bdm_uuid or
                    allocation.get('wwid', wwid) != wwid):
                _conflict()
            allocation['wwid'] = wwid
            _cas(context, topology, {'allocations': _json(allocations)})
        db.block_device_mapping_update(context, existing[0].id, values,
                                       legacy=False)
    else:
        _conflict()

    return _cas(context, row, {})


@db.pick_context_manager_writer
def write_detach(context, operation_id, expected_revision, phase, owner):
    """Destroy the exact protected binding or release its reserved address.

    Both local effects retain the claimed operation and task guard. A crash
    before confirmation/finish cannot free the instance for another operation.
    No native reads or writes happen inside this transaction.
    """
    row, topology, instance = _locked(context, operation_id, expected_revision)
    _owner(row, owner)
    phases = jsonutils.loads(row.phases)
    if phases.get(phase) != 'DISPATCHED':
        _conflict()
    seal = jsonutils.loads(row.native_intents)[phase]
    payload = seal['payload']
    actual_hash = hashlib.sha256(_json(payload).encode()).hexdigest()
    if (actual_hash != seal['sha256'] or
            type(payload.get('version')) is not int or
            payload['version'] != 1 or payload.get('kind') != 'detach' or
            row.kind != 'detach' or payload.get('phase') != phase):
        _conflict()
    args = payload['arguments']
    existing = context.session.query(models.BlockDeviceMapping).filter_by(
        instance_uuid=row.instance_uuid, deleted=0).all()
    existing = [b for b in existing if
                b.uuid == row.bdm_uuid or b.volume_id == row.volume_id]
    if phase == 'bdm_destroy':
        binding = args['bdm']
        if (len(existing) != 1 or binding['uuid'] != row.bdm_uuid or
                binding['instance_uuid'] != row.instance_uuid or
                binding['volume_id'] != row.volume_id or
                binding['attachment_id'] != row.attachment_id or
                set(binding) != {
                    'uuid', 'instance_uuid', 'volume_id', 'attachment_id',
                    'device_name', 'device_type', 'disk_bus', 'source_type',
                    'destination_type', 'delete_on_termination', 'boot_index',
                    'connection_info'} or any(
                        getattr(existing[0], k) != v
                        for k, v in binding.items())):
            _conflict()
        db.block_device_mapping_destroy(context, existing[0].id)
    elif phase == 'allocation_release':
        before, after = args['before'], args['after']
        current = _dict(topology)
        if (existing or phases.get('bdm_destroy') != 'CONFIRMED' or any(
                current[k] != v for k, v in before.items())):
            _conflict()
        _validate_topology(after)
        # The sealed transition can only remove this allocation/descriptor;
        # every controller, other device and address remains byte-for-byte.
        allocation = before['allocations'][row.volume_id]
        from nova.virt.libvirt import lun_topology
        expected = lun_topology.release_allocation(before, row.volume_id)
        if (allocation['bdm_uuid'] != row.bdm_uuid or after != expected):
            _conflict()
        _cas(context, topology, {key: _json(expected[key]) for key in
                                ('allocations', 'preserved_devices',
                                    'machine')})
    else:
        _conflict()

    # Allocation/descriptor or exact BDM deletion and the revision receipt
    # commit together. An uncertain RPC reply never authorizes a second write.
    return _cas(context, row, {})
