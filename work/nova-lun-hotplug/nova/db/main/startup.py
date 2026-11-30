# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed startup actions in the cell device journal; no native I/O here."""

import copy

from oslo_utils import timeutils
from oslo_utils import uuidutils

from nova.compute import device_mutation_contract as contract
from nova.compute import ordinary_nvme_consumer
from nova.compute import pvs_contract
from nova.compute import storage_contract
from nova.compute import volume_secret_contract as secrets
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import firmware
from nova.db.main import lun_hotplug
from nova.db.main import models
from nova.db.main import volume_secret
from nova import exception

ACTIONS = frozenset(
    (
        'cold_migrate',
        'live_migrate',
        'evacuate',
        'unshelve',
        'metadata',
        'startup',
        'resume',
        'delete',
        'build_error',
        'migration_reset',
        'reclaim',
        'running_deleted',
        'pending_delete',
        'migration_cleanup',
        'stop',
        'migration_event',
        'unrescue',
        'offload',
        'confirm_resize',
        'power_update',
    )
)
KINDS = frozenset('startup_' + name for name in ACTIONS)


def _share_writer(function):
    """Fixed serving-cell writer for prepared share and NVMe consumers."""
    import functools
    legacy = firmware.writer(function)

    @db.pick_context_manager_writer
    def write(context, engine, initial, token_id, *args, **kwargs):
        if context.session.get_bind() is not engine:
            contract.conflict()
        volume_secret.barrier(context, initial)
        anchored = context.session.query(models.Instance.uuid).filter_by(
            uuid=initial['instance_uuid'], project_id=initial['project_id'],
            host=initial['admitted_host'], deleted=0).with_for_update().first()
        if anchored is None or journal._dict(journal._row(context, token_id)) != initial:
            contract.conflict()
        return function(context, token_id, *args, **kwargs)

    @functools.wraps(function)
    def checked(context, token_id, *args, **kwargs):
        initial = firmware.record(context, token_id)
        receipts = initial['action_receipts']
        md_needed = ordinary_nvme_consumer.selected(initial)
        if function.__name__ not in ('prepare_shares', 'prepare_md_consumers') and 'share_plan' not in receipts and not md_needed and 'md_consumers' not in receipts:
            return legacy(context, token_id, *args, **kwargs)
        if initial['request']['action'] not in ('startup', 'resume'):
            contract.conflict()
        source = initial['request'].get('source_cell_uuid')
        share_cell, md_cell = receipts.get('share_cell'), receipts.get('md_cell')
        captured = md_cell or share_cell
        if ('share_plan' in receipts and not share_cell or
                'md_consumers' in receipts and not md_cell or
                md_cell is not None and share_cell is not None and md_cell != share_cell or
                source is not None and captured is not None and source != captured):
            contract.conflict()
        verified, engine = firmware.serving(context, initial['instance_uuid'],
            initial['admitted_host'], captured or source)
        if verified is context or getattr(verified, '_enginefacade_context', None) is not None:
            contract.conflict()
        return write(verified, engine, initial, token_id, *args, **kwargs)
    return checked


def _share_plan(context, record, instance, templates):
    from nova.virt.libvirt import share_mount
    if not isinstance(templates, list) or len(templates) > 4096:
        contract.conflict()
    for value in templates:
        share_mount.validate_template(value)
        if (value['instance_uuid'] != instance.uuid or value['host'] != instance.host or
                value['action'] != 'mount'):
            contract.conflict()
    if len({value['mapping_uuid'] for value in templates}) != len(templates):
        contract.conflict()
    rows = context.session.query(models.ShareMapping).filter_by(
        instance_uuid=instance.uuid).order_by(models.ShareMapping.uuid).limit(4097).all()
    if (len(rows) > 4096 or [pvs_contract.mapping_value(row) for row in rows] !=
            sorted([value['mapping_before'] for value in templates], key=lambda value: value['uuid'])):
        contract.conflict()


@_share_writer
def prepare_shares(context, token_id, revision, owner, templates):
    from nova.db.main import share_reservations
    row, record, instance = _locked(context, token_id, revision, owner)
    if (record['request']['action'] not in ('startup', 'resume') or
            record['owner_role'] != 'compute' or record['phases']):
        contract.conflict()
    _share_plan(context, record, instance, templates)
    if 'share_plan' in record['action_receipts']:
        if record['action_receipts']['share_plan'] != templates:
            contract.conflict()
        return record
    share_reservations.check(context, record, templates)
    contract.uuid(context.cell_uuid)
    return journal._cas(context, row, dict(action_receipts=dict(record['action_receipts'],
        share_plan=copy.deepcopy(templates), share_cell=context.cell_uuid)))


@_share_writer
def prepare_md_consumers(context, token_id, revision, owner):
    from nova.db.main import ordinary_md_reservations
    row, record, instance = _locked(context, token_id, revision, owner)
    if (record['owner_role'] != 'compute' or record['request']['action'] not in ('startup', 'resume') or
            record['request']['topology'] is not None or record['phases']):
        contract.conflict()
    value = ordinary_nvme_consumer.template(record)
    if not value['bindings']:
        contract.conflict()
    if ordinary_nvme_consumer.prepared(record) is not None:
        return record
    contract.uuid(context.cell_uuid)
    receipts = dict(record['action_receipts'], md_consumers=copy.deepcopy(value), md_cell=context.cell_uuid)
    candidate = dict(record, action_receipts=receipts)
    ordinary_nvme_consumer.prepared(candidate)
    ordinary_md_reservations.check(context, candidate)
    return journal._cas(context, row, dict(action_receipts=receipts))


def _topology(context, instance_uuid):
    row = journal._topology(context, instance_uuid)
    if row is None:
        return None
    value = {
        k: v
        for k, v in lun_hotplug._dict(row).items()
        if k not in ('created_at', 'updated_at', 'deleted_at')
    }
    lun_hotplug._validate_topology(value)
    if value['active_operation_id'] or not value['machine']:
        contract.conflict()
    return value


def _snapshot(instance, topology):
    return dict(
        host=instance.host,
        node=instance.node,
        task_state=instance.task_state,
        vm_state=instance.vm_state,
        topology_revision=topology['revision'] if topology else None,
    )


def _admit(
    context,
    token_id,
    instance_uuid,
    project_id,
    host,
    executor,
    action,
    enabled,
    conductor=None,
    firmware_basis=None,
):
    """Absence, ownership, reservation and first-LUN exclusion are one CAS."""
    if action not in ACTIONS or type(enabled) is not bool:
        raise exception.DeviceMutationUnsupported()
    for value in (token_id, instance_uuid):
        contract.uuid(value)
    offloaded = conductor is not None
    if not offloaded:
        contract.identity(host)
    contract.identity(executor)
    if (action in ('startup', 'resume') and
            (enabled or firmware_basis is not None and
             firmware_basis['topology_sha256'] != contract.digest(None))):
        from nova.compute import guest_plan
        # Service -> instance -> journal, before the admission generation or
        # owner can change. Old processes cannot acquire the v3 cache contract.
        count = context.session.query(models.Service).filter_by(
            host=host, binary='nova-compute', deleted=0,
            forced_down=False).filter(
                models.Service.version >= guest_plan.SERVICE_VERSION).update(
                    {'report_count': models.Service.report_count,
                     'updated_at': models.Service.updated_at},
                    synchronize_session=False)
        if count != 1:
            contract.conflict()
    instance = journal.instance_barrier(
        context,
        instance_uuid,
        project_id=project_id,
        predicates={'host': host},
    )
    if offloaded and (instance.vm_state != 'shelved_offloaded' or
                      instance.node is not None):
        contract.conflict()
    rows = journal._open(context, instance_uuid, include_waiting=True)
    topology = _topology(context, instance_uuid)
    if firmware_basis is not None and firmware_basis != firmware.basis_value(
            instance, topology):
        contract.conflict()
    if rows:
        contract.conflict()
    if topology is None and not enabled:
        return None
    # Startup cannot turn an interrupted lifecycle task into new authority.
    if instance.task_state is not None:
        contract.conflict()
    if action in ('startup', 'resume') and instance.vm_state not in (
        'active',
        'stopped',
        'paused',
    ):
        contract.conflict()
    bindings = [
        storage_contract.bdm_binding(bdm)
        for bdm in context.session.query(models.BlockDeviceMapping)
        .filter_by(
            instance_uuid=instance_uuid, deleted=0, source_type='volume'
        )
        .all()
    ]
    request = dict(
        version=1,
        action=action,
        bindings=bindings,
        binding=_snapshot(instance, topology),
        topology=topology,
    )
    if offloaded or (firmware_basis is not None and
                     firmware_basis['file_firmware']):
        contract.uuid(context.cell_uuid)
        request['source_cell_uuid'] = context.cell_uuid
    row = models.InstanceDeviceMutation(
        id=token_id,
        instance_uuid=instance_uuid,
        project_id=project_id,
        kind='startup_' + action,
        flow_version=1,
        request=contract.canonical(request),
        request_hash=contract.digest(request),
        admitted_host=host,
        admission_generation=instance.device_admission_generation,
        revision=0,
        owner_generation=1,
        owner_role='conductor' if offloaded else 'compute',
        owner_id=executor,
        owner_host=conductor if offloaded else host,
        status='open',
        phases='{}',
        phase_results='{}',
        action_receipts='{}',
    )
    context.session.add(row)
    context.session.flush()
    return journal._dict(row)


@db.pick_context_manager_writer
def _admit_writer(context, engine, basis, token_id, instance_uuid, project_id,
                  host, executor, action, enabled):
    if engine is not None and context.session.get_bind() is not engine:
        contract.conflict()
    return _admit(context, token_id, instance_uuid, project_id, host, executor,
                  action, enabled, firmware_basis=basis)


def admit(context, token_id, instance_uuid, project_id, host, executor,
          action, enabled):
    # Classify protected current topology before mapping I/O; compare that
    # exact basis under the ordinary admission barrier before any mutation.
    verified, engine, basis = context, None, None
    if action in ('startup', 'resume'):
        basis = firmware.admission_basis(context, instance_uuid)
        if basis['file_firmware']:
            if basis['host'] != host:
                contract.conflict()
            verified, engine = firmware.serving(context, instance_uuid, host,
                                                 None)
    return _admit_writer(verified, engine, basis, token_id, instance_uuid,
                         project_id, host, executor, action, enabled)


@db.pick_context_manager_writer
def unshelve_admit(context, token_id, instance_uuid, project_id,
                   conductor_host, executor, source_cell_uuid, enabled):
    from nova.compute import lun_target

    contract.identity(conductor_host)
    contract.uuid(source_cell_uuid)
    if getattr(context, 'cell_uuid', None) != source_cell_uuid:
        contract.conflict()
    # Current Service -> instance -> journal. This is only a serialization
    # anchor for a fixed conductor owner, never native/fencing authority.
    count = context.session.query(models.Service).filter_by(
        host=conductor_host, binary='nova-conductor', deleted=0,
        disabled=False, forced_down=False).filter(
            models.Service.version >= lun_target.SERVICE_VERSION).update(
                {'report_count': models.Service.report_count,
                 'updated_at': models.Service.updated_at},
                synchronize_session=False)
    if count != 1:
        contract.conflict()
    return _admit(context, token_id, instance_uuid, project_id, None, executor,
                  'unshelve', enabled, conductor=conductor_host)


def _locked(context, token_id, revision, owner):
    row = journal._row(context, token_id)
    if row.kind not in KINDS:
        contract.conflict()
    instance = journal.instance_barrier(
        context, row.instance_uuid, project_id=row.project_id
    )
    record = journal._dict(row)
    journal._validate_owner(record, owner)
    if ('source_cell_uuid' in record['request'] and
            record['request']['source_cell_uuid'] != getattr(
                context, 'cell_uuid', None)):
        contract.conflict()
    topology = _topology(context, row.instance_uuid)
    if (
        type(revision) is not int or
        row.revision != revision or
        row.status != 'open' or
        row.closed_at is not None or
        _snapshot(instance, topology) != record['request']['binding']
    ):
        contract.conflict()
    other = journal._open(context, row.instance_uuid, include_waiting=True)
    if any(r.id != row.id and r.status != 'waiting' for r in other):
        contract.conflict()
    for original in record['request']['bindings']:
        expected = copy.deepcopy(original)
        result = record['phase_results'].get('connect:' + original['uuid'])
        if result:
            expected['connection_info'] = result['output']['connection_info']
        journal._storage_binding(context, instance.uuid, expected)
    captured = record['action_receipts'].get('guest_inputs')
    if captured is not None and captured != _guest_inputs(context, instance):
        contract.conflict()
    if 'share_plan' in record['action_receipts']:
        if record['action_receipts'].get('share_cell') != getattr(context, 'cell_uuid', None):
            contract.conflict()
        _share_plan(context, record, instance, record['action_receipts']['share_plan'])
    if 'md_consumers' in record['action_receipts']:
        ordinary_nvme_consumer.prepared(record)
        if record['action_receipts']['md_cell'] != getattr(context, 'cell_uuid', None):
            contract.conflict()
    return row, record, instance


def _guest_inputs(context, instance):
    from oslo_serialization import jsonutils
    from nova.compute import boot_policy
    from nova.compute import local_power_contract

    extra = context.session.query(models.InstanceExtra).filter_by(
        instance_uuid=instance.uuid).first()
    return dict(version=1,
        source={k: getattr(instance, k) for k in ('host', 'node', 'vm_state',
            'task_state', 'power_state')},
        instance={k: getattr(instance,
            k) for k in boot_policy.INSTANCE_FIELDS},
        system_metadata=db.instance_system_metadata_get(context,
            instance.uuid),
        bdms=[{k: getattr(b, k) for k in boot_policy.BDM_FIELDS + (
            'volume_size', 'guest_format', 'encrypted')}
              for b in context.session.query(
                models.BlockDeviceMapping).filter_by(
                    instance_uuid=instance.uuid, deleted=0).order_by(
                        models.BlockDeviceMapping.uuid).all()],
        nics=[{k: getattr(v, k) for k in boot_policy.NIC_FIELDS} for v in
              context.session.query(models.VirtualInterface).filter_by(
                  instance_uuid=instance.uuid, deleted=0).order_by(
                      models.VirtualInterface.uuid).all()],
        flavor=contract.canonical(jsonutils.loads(extra.flavor))
        if extra and extra.flavor else None,
        vcpu_model=(contract.canonical(jsonutils.loads(extra.vcpu_model))
                    if extra and extra.vcpu_model else None),
        numa=(contract.canonical(local_power_contract.numa_binding(
            jsonutils.loads(
            extra.numa_topology))) if extra and extra.numa_topology else None))


@_share_writer
def guest_inputs(context, token_id, revision, owner):
    row, record, instance = _locked(context, token_id, revision, owner)
    if (record['owner_role'] != 'compute' or
            record['request']['action'] not in ('startup', 'resume')):
        contract.conflict()
    from nova.compute import guest_plan
    service = context.session.query(models.Service).filter_by(
        host=instance.host, binary='nova-compute', deleted=0,
        forced_down=False).first()
    if service is None or service.version < guest_plan.SERVICE_VERSION:
        contract.conflict()
    captured = _guest_inputs(context, instance)
    previous = record['action_receipts'].get('guest_inputs')
    if previous is not None:
        if captured != previous:
            contract.conflict()
        return record
    if record['phases']:
        contract.conflict()
    return journal._cas(context, row, {'action_receipts': dict(
        record['action_receipts'], guest_inputs=captured)})


@_share_writer
def prepare_guest(context, token_id, revision, owner, plan):
    from nova.compute import guest_plan
    row, record, instance = _locked(context, token_id, revision, owner)
    guest_plan.validate(plan, record)
    previous = record['action_receipts'].get('guest_plan')
    if previous is not None:
        if previous != plan:
            contract.conflict()
        return record
    if record['phases']:
        contract.conflict()
    return journal._cas(context, row, {'action_receipts': dict(
        record['action_receipts'], guest_plan=plan)})


@db.pick_context_manager_writer
def firmware_inputs(context, token_id, owner):
    """Read protected same-host inputs under the winning startup barrier.

    No external observer/libvirt I/O occurs while this transaction is held.
    The observer calls again after its probe; normal phase revision advances
    are returned afresh rather than confused with firmware resource identity.
    """
    row = journal._row(context, token_id)
    row, record, instance = _locked(context, token_id, row.revision, owner)
    if (record['owner_role'] != 'compute' or
            record['request']['action'] not in ('startup', 'resume') or
            'guest_inputs' not in record['action_receipts'] or
            not record['request'].get('source_cell_uuid') or
            record['request']['source_cell_uuid'] != getattr(
                context, 'cell_uuid', None)):
        contract.conflict()
    return copy.deepcopy(dict(version=1, token_id=record['id'],
        operation_revision=record['revision'], owner=owner,
        instance_uuid=instance.uuid, host=instance.host, node=instance.node,
        cell_uuid=record['request']['source_cell_uuid'],
        topology=record['request']['topology']))


@_share_writer
def check(context, token_id, revision, owner):
    row, record, unused = _locked(context, token_id, revision, owner)
    return record


@db.pick_context_manager_writer
def target_request(context, token_id, revision, owner, proposal):
    from nova.compute import lun_target

    row, record, unused = _locked(context, token_id, revision, owner)
    if record['request']['action'] not in lun_target.ACTIONS:
        contract.conflict()
    proposal = lun_target.canonical_proposal(proposal)
    previous = record['action_receipts'].get('target_request')
    if previous is not None:
        if lun_target.canonical_proposal(previous) != proposal:
            contract.conflict()
        return record
    if record['phases']:
        contract.conflict()
    receipts = dict(record['action_receipts'], target_request=proposal)
    return journal._cas(context, row, {'action_receipts': receipts})


@_share_writer
def connection(context, token_id, revision, owner, bdm_uuid, provenance):
    row, record, instance = _locked(context, token_id, revision, owner)
    binding = next((b for b in record['request']['bindings']
                    if b['uuid'] == bdm_uuid), None)
    if (binding is None or record['owner_role'] != 'compute' or
            record['request']['action'] not in ('startup', 'resume') or
            'connect:' + bdm_uuid in record['phases']):
        contract.conflict()
    storage_contract.validate_provenance(
        binding, owner, instance.host, provenance)
    receipts = record['action_receipts']
    connections = receipts.setdefault('connections', {})
    previous = connections.get(bdm_uuid)
    if previous is not None:
        if previous != provenance:
            contract.conflict()
        return record
    connections[bdm_uuid] = provenance
    return journal._cas(context, row, {'action_receipts': receipts})


@_share_writer
def dispatch(context, token_id, revision, owner, phase, intent):
    initial = journal._dict(journal._row(context, token_id))
    resources = secrets.dispatch_resources(initial, phase, intent)
    if resources and 'share_plan' not in initial['action_receipts'] and not ordinary_nvme_consumer.selected(initial):
        volume_secret.barrier(context, initial)
    row, record, instance = _locked(context, token_id, revision, owner)
    action = record['request']['action']
    if ordinary_nvme_consumer.selected(record):
        from nova.db.main import ordinary_md_reservations
        if phase == 'resume' and ordinary_nvme_consumer.prepared(record) is None:
            contract.conflict()
        ordinary_md_reservations.check(context, record)
    if record['owner_role'] != 'compute':
        contract.conflict()
    if phase in record['phases']:
        contract.conflict()  # A reply loss never grants a second invocation.
    from nova.virt.libvirt import share_mount
    shares = record['action_receipts'].get('share_plan')
    if shares is not None:
        from nova.db.main import share_reservations
        share_reservations.check(context, record, shares)
        ordered = [child for template in shares for child in share_mount.children(record, template)]
        remaining = [(name, value) for name, value in ordered if name not in record['phases']]
        if phase.startswith(('mount:', 'share_directory:')):
            if not remaining or remaining[0] != (phase, intent) or intent is None:
                contract.conflict()
        elif phase != 'plug_vifs':
            share_mount.complete(record, shares)
    elif phase.startswith(('mount:', 'share_directory:')) or (phase != 'plug_vifs' and context.session.query(
            models.ShareMapping.uuid).filter_by(instance_uuid=instance.uuid).first() is not None):
        # Do not upgrade an old unprepared share child after another effect.
        contract.conflict()
    from nova.compute import guest_plan
    plan = record['action_receipts'].get('guest_plan')
    if plan is not None:
        guest_plan.validate(plan, record)
        if phase == 'resume':
            guest_plan.complete(plan, record)
        if phase.startswith(('guest_disk:', 'guest_serial:', 'connect:',
                             'guest_cache_')):
            remaining = [p for p in guest_plan.phases(plan)
                         if p not in record['phases']]
            if not remaining or phase != remaining[0]:
                contract.conflict()
    if phase.startswith(('guest_disk:', 'guest_serial:', 'guest_cache_')):
        if plan is None or intent != guest_plan.intent(plan, phase, record):
            contract.conflict()
    elif phase.startswith('connect:'):
        binding = next((b for b in record['request']['bindings']
                        if 'connect:' + b['uuid'] == phase), None)
        if action not in ('startup', 'resume'):
            contract.conflict()
        storage_contract.regeneration_intent(
            record['request']['topology'], binding, intent, instance.uuid)
        provenance = record['action_receipts'].get('connections', {}).get(
            binding['uuid'])
        storage_contract.validate_provenance(
            binding, owner, instance.host, provenance)
        if intent['provenance'] != provenance:
            contract.conflict()
    elif phase.startswith('share_directory:'):
        if action not in ('startup', 'resume') or shares is None:
            contract.conflict()
        # Exact creation and parent references were derived above, before grant.
    elif phase.startswith('mount:'):
        from nova.virt.libvirt import share_mount

        share_mount.validate(intent)
        if (
            action not in ('startup', 'resume') or
            intent['action'] != 'mount' or
            phase != 'mount:' + intent['mapping_uuid'] or
            intent['instance_uuid'] != instance.uuid or
            intent['host'] != instance.host
        ):
            contract.conflict()
        mapping = (
            context.session.query(models.ShareMapping)
            .filter_by(
                uuid=intent['mapping_uuid'], instance_uuid=instance.uuid
            )
            .first()
        )
        if (
            mapping is None or
            pvs_contract.mapping_value(mapping) != intent['mapping_before']
        ):
            contract.conflict()
    elif (
        phase
        not in {
            'startup': ('plug_vifs', 'resume'),
            'resume': ('plug_vifs', 'resume'),
        }.get(action, ()) or
        intent != {}
    ):
        contract.conflict()
    if any(p['state'] != 'CONFIRMED' for p in record['phases'].values()):
        contract.conflict()
    if secrets.dispatch_resources(record, phase, intent) != resources:
        contract.conflict()
    volume_secret.check(context, record, resources)
    envelope = dict(
        action=action,
        phase=phase,
        arguments=intent,
        binding=record['request']['binding'],
    )
    grant = dict(
        id=uuidutils.generate_uuid(),
        token_id=token_id,
        phase=phase,
        seal_hash=contract.digest(envelope),
        revision=revision + 1,
        owner_generation=row.owner_generation,
    )
    record['phases'][phase] = dict(
        state='DISPATCHED',
        intent=envelope,
        hash=grant['seal_hash'],
        grant=grant,
    )
    return journal._cas(context, row, {'phases': record['phases']}), grant


@_share_writer
def confirm(context, token_id, revision, owner, grant, result):
    row, record, instance = _locked(context, token_id, revision, owner)
    phase, state = journal._grant(record, grant)
    if phase.startswith(('guest_disk:', 'guest_serial:', 'guest_cache_')):
        from nova.compute import guest_plan
        plan = record['action_receipts'].get('guest_plan')
        if plan is None:
            contract.conflict()
        guest_plan.result(plan, phase, result, record)
    elif phase.startswith('connect:'):
        intent = state['intent']['arguments']
        binding = next(b for b in record['request']['bindings']
                       if b['uuid'] == intent['bdm_uuid'])
        ci = storage_contract.regeneration_result(
            record['request']['topology'], binding, intent, result)
        bdm = journal._storage_binding(context, instance.uuid, binding)
        bdm.connection_info = contract.canonical(ci)
    elif phase.startswith('share_directory:'):
        from nova.virt.libvirt import share_mount
        share_mount.directory_result(state['intent']['arguments'], result)
    elif phase.startswith('mount:'):
        from nova.virt.libvirt import share_mount

        share_mount.validate_result(state['intent']['arguments'], result)
    elif result != {'completed': True}:
        contract.conflict()
    return journal._cas(
        context, row, journal._result(record, phase, result, grant)
    )


@_share_writer
def unknown(context, token_id, revision, owner, grant):
    row, record, unused = _locked(context, token_id, revision, owner)
    phase, state = journal._grant(record, grant)
    state['state'] = 'UNKNOWN'
    return journal._cas(
        context,
        row,
        dict(
            phases=record['phases'],
            status='needs_reconciliation',
            reason_code='startup_effect_unknown',
        ),
    )


@_share_writer
def finish(context, token_id, revision, owner, metadata):
    row, record, instance = _locked(context, token_id, revision, owner)
    from nova.compute import lun_target
    if record['request']['action'] in lun_target.ACTIONS:
        contract.conflict()  # Actual transfer/closure belongs to its producer.

    if any(p['state'] != 'CONFIRMED' for p in record['phases'].values()):
        contract.conflict()
    if ordinary_nvme_consumer.selected(record) and (
            'md_consumers' in record['action_receipts'] or 'resume' in record['phases']):
        # Running/ineligible startup routes can finish without ever preparing
        # or dispatching storage. A published plan or reached resume cannot.
        if ordinary_nvme_consumer.prepared(record) is None or ordinary_nvme_consumer.resume_state(record)[0] != 'CONFIRMED':
            contract.conflict()
    if record['action_receipts'].get('share_plan'):
        from nova.virt.libvirt import share_mount
        share_mount.complete(record, record['action_receipts']['share_plan'])
    if any(p.startswith('mount:') for p in record['phases']) and (
        record['phases'].get('resume', {}).get('state') != 'CONFIRMED'
    ):
        contract.conflict()
    if record['action_receipts'].get('guest_plan') is not None:
        from nova.compute import guest_plan
        guest_plan.complete(record['action_receipts']['guest_plan'], record)
        if record['phases'].get('resume', {}).get('state') != 'CONFIRMED':
            contract.conflict()
    if record['request']['action'] == 'metadata':
        if not isinstance(metadata, dict) or any(
            not isinstance(k, str) or
            not k.startswith('image_') or
            not isinstance(v, str)
            for k, v in metadata.items()
        ):
            contract.conflict()
        current = db.instance_system_metadata_get(context, instance.uuid)
        topology = record['request']['topology']
        if topology:
            allowed = {'image_hw_machine_type': topology['machine']['type']}
            if any(
                k in current or allowed.get(k) != v
                for k, v in metadata.items()
            ):
                contract.conflict()
        else:
            if any(
                k in current and current[k] != v for k, v in metadata.items()
            ):
                contract.conflict()
        for key, value in metadata.items():
            if key not in current:
                context.session.add(
                    models.InstanceSystemMetadata(
                        instance_uuid=instance.uuid, key=key, value=value
                    )
                )
    elif metadata is not None:
        contract.conflict()
    # Mapping status describes parent lifecycle completion, not merely a mount.
    from nova.db.main import pvs_mutation

    for phase, state in record['phases'].items():
        if phase.startswith('mount:'):
            pvs_mutation.write_lifecycle_mount_status(
                context,
                instance,
                state['intent']['arguments'],
                record['phase_results'][phase]['output'],
            )
    return journal._cas(
        context,
        row,
        dict(
            status='succeeded',
            closed_at=timeutils.utcnow(),
            action_receipts=dict(record['action_receipts'] if any(key in record['action_receipts'] for key in ('share_plan', 'md_consumers')) else {}, finish={
                    'owner': owner,
                    'revision': revision,
                    'metadata': metadata,
                }),
        ),
    )


@db.pick_context_manager_reader
def mount_references(context, host):
    """Bounded pages; current per-mapping results plus ALL unsettled children.

    The caller holds the host shared mount gate until the singleton is exposed.
    Later lifecycle consumers use this same child schema and gate.
    """
    if not context.is_admin:
        contract.conflict()
    contract.identity(host)
    current, pending, nfs_swaps, nfs_attaches = {}, [], {}, {}
    from nova.compute import ordinary_nfs_attach, ordinary_nfs_swap, ordinary_nvme_swap, ordinary_scoped_attach
    marker = None
    from nova.virt.libvirt.volume import mount

    while True:
        query = context.session.query(models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.kind.in_(
                KINDS | {'lifecycle_stop', 'lifecycle_start',
                         'lifecycle_reboot_hard', 'volume_detach', ordinary_nvme_swap.KIND,
                         'volume_attach', 'volume_attach_legacy'}),
            models.InstanceDeviceMutation.admitted_host == host,
        )
        if marker is not None:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = (
            query.order_by(models.InstanceDeviceMutation.id).limit(100).all()
        )
        if not rows:
            break
        for row in rows:
            record = journal._dict(row)
            if record['kind'] in ('volume_attach', 'volume_attach_legacy'):
                if ordinary_scoped_attach.marked(record):
                    state = ordinary_scoped_attach.state(record)
                    if record['status'] == 'succeeded' and state['state'] == 'CONFIRMED':
                        if ordinary_scoped_attach.pending(record):
                            contract.conflict()
                        output = contract.output(record, contract.attach_phase(record))
                        slot = output.get('ordinary_nfs_mount')
                        if slot is not None:
                            ordinary_nfs_attach.output(record, output)
                            ref = slot['reference']
                            bdm = context.session.query(models.BlockDeviceMapping).filter_by(
                                uuid=ref['bdm_uuid'], instance_uuid=ref['instance_uuid'], deleted=0).first()
                            instance = context.session.query(models.Instance).filter_by(
                                uuid=ref['instance_uuid'], host=host, deleted=0).first()
                            if (bdm is not None and instance is not None and
                                    ordinary_nfs_attach.matches_binding(ref, storage_contract.bdm_binding(bdm))):
                                key = ref['instance_uuid'], ref['bdm_uuid']
                                if key in nfs_attaches:
                                    contract.conflict()
                                nfs_attaches[key] = copy.deepcopy(slot)
                # Unsettled incoming mount exclusion has its fixed host reader.
                continue
            if record['kind'] == ordinary_nvme_swap.KIND:
                status, unused = ordinary_nvme_swap.state(record)
                if status == 'CONFIRMED':
                    output = contract.output(record, ordinary_nvme_swap.PHASE)
                    slot = (output.get('nfs') or {}).get('new')
                    if slot is not None:
                        ref = slot['reference']
                        bdm = context.session.query(models.BlockDeviceMapping).filter_by(
                            uuid=ref['bdm_uuid'], instance_uuid=ref['instance_uuid'], deleted=0).first()
                        if bdm is not None and ordinary_nfs_swap.matches_binding(ref, storage_contract.bdm_binding(bdm)):
                            key = (ref['instance_uuid'], ref['bdm_uuid'])
                            if key in nfs_swaps:
                                contract.conflict()
                            nfs_swaps[key] = copy.deepcopy(slot)
                # Pending swap exclusion uses the independent full host reader.
                # A historical old slot never restores the replacement BDM.
                continue
            for phase, state in record['phases'].items():
                if record['kind'] == 'volume_detach':
                    if phase != 'compute_volume_detach':
                        continue
                    arguments = state['intent']['arguments']
                    wrapped = arguments.get('ordinary_nfs_mount')
                    if wrapped is None:
                        if (state['state'] in ('DISPATCHED', 'UNKNOWN') and
                                record['request']['binding']['connection_info'].get('driver_volume_type') == 'nfs'):
                            # An unqualified historical native phase is not
                            # positive evidence that no mount effect occurred.
                            contract.conflict()
                        continue
                    storage_contract.validate_intent(record, phase, arguments)
                    intent = wrapped['reference']
                    if intent['host'] != host:
                        contract.conflict()
                    if state['state'] in ('DISPATCHED', 'UNKNOWN'):
                        pending.append(mount.pending_record(record, state['grant']))
                    elif state['state'] == 'CONFIRMED':
                        result = record['phase_results'][phase]['output']
                        storage_contract.validate_result(record, phase, result)
                        key = (intent['instance_uuid'], 'ordinary_bdm', intent['binding']['uuid'])
                        order = (record['admission_generation'], state['grant']['revision'])
                        if key not in current or order > current[key][0]:
                            current[key] = (order, intent, result['ordinary_nfs_mount'])
                    continue
                if not phase.startswith(('mount:', 'ordinary_mount:')):
                    continue
                intent = state['intent']['arguments']
                mount.validate_reference(intent)
                ordinary = phase.startswith('ordinary_mount:')
                if (ordinary != (intent.get('resource_kind') ==
                        'ordinary_nfs_bdm') or intent['host'] != host or
                        ordinary and (intent['action'] != 'mount' or intent['operation_id'] != record['id'] or
                        intent['binding'] not in record['action_receipts'][
                            'local_power']['bindings'])):
                    contract.conflict()
                if state['state'] in ('DISPATCHED', 'UNKNOWN'):
                    pending.append(mount.pending_record(record, state['grant']))
                elif state['state'] == 'CONFIRMED':
                    result = record['phase_results'][phase]['output']
                    mount.validate_reference_result(intent, result)
                    key = (intent['instance_uuid'],
                        'ordinary_bdm' if ordinary else 'share',
                        intent['binding']['uuid'] if ordinary else
                        intent['mapping_uuid'])
                    order = (
                        record['admission_generation'],
                        state['grant']['revision'],
                    )
                    if key not in current or order > current[key][0]:
                        current[key] = (order, intent, result)
        marker = rows[-1].id
    result = dict(
        current=[
            (intent, result)
            for order, intent, result in current.values()
            if intent['action'] == 'mount' and (
                intent.get('resource_kind') != 'ordinary_nfs_bdm' or
                _ordinary_mount_current(context, intent))
        ],
        pending=pending,
    )
    if nfs_swaps:
        result['nfs_swaps'] = list(nfs_swaps.values())
    if nfs_attaches:
        if set(nfs_attaches) & set(nfs_swaps):
            contract.conflict()
        result['nfs_attaches'] = list(nfs_attaches.values())
    return result


def _ordinary_mount_current(context, intent):
    binding = intent['binding']
    bdm = context.session.query(models.BlockDeviceMapping).filter_by(
        uuid=binding['uuid'], instance_uuid=binding['instance_uuid'],
        deleted=0).first()
    if bdm is None:
        return False
    current = storage_contract.bdm_binding(bdm)
    realized = dict(binding, connection_info=intent['connection_info'])
    # The mount may settle before the subsequent finite CI write. Both exact
    # captured and realized bindings identify this user; later replacement or
    # deletion does not resurrect a historical reference. Unsettled children
    # are never filtered by current BDM state.
    return current in (binding, realized)


@db.pick_context_manager_reader
def protected(context, instance_uuid):
    if not context.is_admin:
        contract.conflict()
    retained_source = context.session.query(
        models.InstanceDeviceMutation.id).filter(
        models.InstanceDeviceMutation.instance_uuid == instance_uuid,
        models.InstanceDeviceMutation.kind == 'source_cleanup',
        models.InstanceDeviceMutation.status != 'succeeded').first()
    return (retained_source is not None or
            journal._topology(context, instance_uuid) is not None or bool(
                journal._open(context, instance_uuid, include_waiting=True)))
