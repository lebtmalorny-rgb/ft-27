# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Protected local power before-images and purpose-specific journal writes."""
import copy
import functools

from nova.compute import boot_policy
from nova.compute import device_mutation_contract as common
from nova.compute import local_power_contract as contract
from nova.compute import ordinary_power_contract as ordinary
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import models
from nova.db.main import pvs_mutation
from nova.db.main import ordinary_md_reservations
from nova.db.main import startup
from nova.db.main import volume_secret
from nova.compute import volume_secret_contract
from nova import exception


def capture(context, instance, topology):
    """Capture authoritative before-image in the admitting writer transaction.

    instance_barrier calls this before changing its exclusion counter or task.
    The subsequent CAS covers this complete before-image; a losing transaction
    rolls it all back. Native run identity belongs to the later effect unit.
    """
    anchor, anchor_records = capture_anchor(context, instance.uuid, topology)
    bindings = [storage_contract.bdm_binding(b) for b in
                context.session.query(models.BlockDeviceMapping).filter_by(
                    instance_uuid=instance.uuid, deleted=0,
                    source_type='volume').all()]
    source = {k: getattr(instance, k) for k in (
        'host', 'node', 'vm_state', 'task_state', 'power_state', 'image_ref')}
    source['generation'] = instance.device_admission_generation
    policy_rows = pvs_mutation._boot_values(
        pvs_mutation._boot_rows(context, instance.uuid))
    policies = context.session.query(models.InstanceDeviceMutation).filter_by(
        instance_uuid=instance.uuid, kind='boot_order_replace',
        status='succeeded').order_by(
            models.InstanceDeviceMutation.admission_generation.desc()).first()
    policy = None
    if topology is not None and policies is not None:
        saved, result = _policy_record(policies, instance.uuid)
        if result['devices'] != policy_rows:
            common.conflict()
        receipt_binding = saved['phases'][
            'boot_order_replace']['intent']['arguments']['binding']
        consumed = (anchor is not None and
                    anchor['policy'] == boot_policy.reference(saved))
        current_binding = None
        if not consumed:
            current_binding = pvs_mutation._boot_inputs(
                context, instance, saved['request']['order'])['binding']
            historical = copy.deepcopy(receipt_binding)
            current = copy.deepcopy(current_binding)
            # A desired frontend survives Cinder attachment
            # replacement. All other
            # selected identities stay exact; current
            # CI/attachment authority comes
            # only from the current volume snapshot, never this
            # historical receipt.
            for bindings_to_compare in (historical, current):
                for binding in bindings_to_compare:
                    binding['identity'].pop('attachment_id', None)
            if historical != current:
                common.conflict()
        policy = dict(token_id=saved['id'],
                      generation=saved['admission_generation'],
                      request_hash=saved['request_hash'],
                      order=copy.deepcopy(saved['request']['order']),
                      binding=copy.deepcopy(receipt_binding),
                      current_binding=current_binding,
                      boot_context=copy.deepcopy(saved[
                          'phases']['boot_order_replace']['intent'][
                              'arguments'].get('boot_context')))
    if topology is not None and policies is None and policy_rows:
        common.conflict()
    boot_inputs = dict(version=1,
        instance={k: getattr(instance,
            k) for k in boot_policy.INSTANCE_FIELDS},
        system_metadata=db.instance_system_metadata_get(context,
            instance.uuid),
        bdms=[{k: getattr(b, k) for k in boot_policy.BDM_FIELDS} for b in
              context.session.query(models.BlockDeviceMapping).filter_by(
                  instance_uuid=instance.uuid, deleted=0).order_by(
                      models.BlockDeviceMapping.uuid).all()],
        nics=[{k: getattr(v, k) for k in boot_policy.NIC_FIELDS} for v in
              context.session.query(models.VirtualInterface).filter_by(
                  instance_uuid=instance.uuid, deleted=0).order_by(
                      models.VirtualInterface.uuid).all()],
        anchor=anchor, anchor_records=anchor_records)
    return dict(version=2, source=source, boot_inputs=boot_inputs,
                topology=(startup._topology(context, instance.uuid)
                          if topology is not None else None),
                bindings=bindings, policy=policy, policy_rows=policy_rows)


def _policy_record(row, instance_uuid):
    try:
        record = journal._dict(row)
        return record, boot_policy.validate_policy_record(record,
            instance_uuid)
    except (KeyError, TypeError, ValueError, AttributeError):
        common.conflict()


def _terminal_binding(record):
    # Bounded projection: never copy an older local_power before-image and
    # thereby grow a receipt chain. Exact terminal revision plus content hashes
    # bind the two retained records validated under this transaction's barrier.
    result = {k: record[k] for k in ('id', 'instance_uuid', 'kind', 'status',
        'revision', 'owner_generation', 'admission_generation',
            'request_hash')}
    result['closed_at'] = record['closed_at'].isoformat()
    return result


def capture_anchor(context, instance_uuid, topology):
    from nova.db.main import lun_hotplug
    if topology is None:
        return None, None
    try:
        anchor = lun_hotplug._dict(topology)['boot_policy_anchor']
        boot_policy.validate_anchor(anchor)
        if anchor is None:
            return None, None
        publication = context.session.query(
            models.InstanceDeviceMutation).filter_by(
                id=anchor['publication']['token_id']).first()
        if publication is None:
            common.conflict()
        publication_record = journal._dict(publication)
        boot_policy.validate_publication(
            publication_record, anchor, instance_uuid)
        captured = dict(publication=dict(_terminal_binding(publication_record),
            boot_publication=copy.deepcopy(
                publication_record['action_receipts']['boot_publication'])),
            policy=None)
        if anchor['policy'] is not None:
            policy = context.session.query(
                models.InstanceDeviceMutation).filter_by(
                    id=anchor['policy']['token_id']).first()
            if policy is None:
                common.conflict()
            record, unused = _policy_record(policy, instance_uuid)
            if boot_policy.reference(record) != anchor['policy']:
                common.conflict()
            captured['policy'] = dict(_terminal_binding(record),
                intent_sha256=common.digest(record['phases'][
                    'boot_order_replace']['intent']),
                result_sha256=common.digest(record['phase_results'][
                    'boot_order_replace']))
        return anchor, captured
    except (KeyError, TypeError, ValueError, AttributeError,
            exception.LunHotplugConflict, exception.LunHotplugUnsupported):
        common.conflict()


def publication_barrier(context, host):
    # Match accepted Service -> instance -> journal ordering. This is a
    # publication anchor and version floor, never native readiness proof.
    count = context.session.query(models.Service).filter_by(
        host=host, binary='nova-compute', deleted=0).filter(
            models.Service.version >= contract.SERVICE_VERSION).update(
                {'report_count': models.Service.report_count,
                 'updated_at': models.Service.updated_at},
                synchronize_session=False)
    if count != 1:
        common.conflict()


@db.pick_context_manager_writer
def admit(context, token_id, instance_uuid, project_id, host, initial_owner,
          action, arguments):
    kind, request = contract.intent(action, arguments)
    record, unused = journal.begin(context, token_id,
        instance_uuid=instance_uuid, project_id=project_id, kind=kind,
        request=request, admitted_host=host,
        initial_owner=initial_owner)
    return record


def check_state(row, instance):
    record = journal._dict(row)
    snapshot = record['action_receipts'].get('local_power')
    if not snapshot or snapshot['version'] != 2:
        common.conflict()
    source = snapshot['source']
    task = contract.TASKS[row.kind]
    if (instance.project_id != row.project_id or
            instance.host != row.admitted_host or
            instance.host != source['host'] or
            instance.node != source['node'] or
            instance.task_state != task or
            instance.vm_state != source['vm_state'] or
            instance.image_ref != source['image_ref']):
        common.conflict()


def _shares(context, instance_uuid):
    from nova.compute import pvs_contract
    return [pvs_contract.mapping_value(m) for m in context.session.query(
        models.ShareMapping).filter_by(instance_uuid=instance_uuid).all()]


def _ordinary_inputs(context, instance):
    """Finite ordinary resources omitted from the managed guest projection."""
    # Fresh finite writer already holds Service and own Instance. Select scalar
    # columns so an ORM deferred attribute cannot supply a stale before-image.
    extra_fields = ('resources', 'pci_requests', 'device_metadata', 'trusted_certs')
    extra = context.session.query(*(getattr(models.InstanceExtra, key)
        for key in extra_fields)).filter_by(instance_uuid=instance.uuid, deleted=0).first()
    extra_values = {key: getattr(extra, key) if extra is not None else None
                    for key in extra_fields}
    from nova.db.main import ordinary_pmem
    pmem = ordinary_pmem.check(context, instance, extra_values['resources'])
    pci_fields = ('uuid', 'compute_node_id', 'address', 'vendor_id', 'product_id',
        'dev_type', 'dev_id', 'label', 'status', 'request_id', 'extra_info',
        'instance_uuid', 'numa_node', 'parent_addr')
    cache = context.session.query(models.InstanceInfoCache).filter_by(
        instance_uuid=instance.uuid).first()
    devices = context.session.query(models.PciDevice).filter_by(
        instance_uuid=instance.uuid, deleted=0).order_by(models.PciDevice.address).all()
    for device in devices:
        node = context.session.query(models.ComputeNode).filter_by(
            id=device.compute_node_id, deleted=0).first()
        if (node is None or node.host != instance.host or
                node.hypervisor_hostname != instance.node):
            common.conflict()
    return dict(version=1,
        instance={key: getattr(instance, key) for key in (
            'ephemeral_key_uuid', 'display_name', 'hostname', 'key_name')},
        extra=extra_values, pmem_ownership=pmem,
        pci_devices=[{key: getattr(device, key) for key in pci_fields}
            for device in devices],
        shares=sorted(_shares(context, instance.uuid), key=lambda m: m['uuid']),
        network_cache=cache.network_info if cache is not None else None,
        network_cache_exists=cache is not None,
        bdm_tags=[dict(uuid=b.uuid, tag=b.tag, device_name=b.device_name,
                       volume_id=b.volume_id) for b in context.session.query(
            models.BlockDeviceMapping).filter_by(instance_uuid=instance.uuid,
                deleted=0).order_by(models.BlockDeviceMapping.uuid).all()],
        nic_tags=[dict(uuid=v.uuid, tag=v.tag, address=v.address) for v in context.session.query(
            models.VirtualInterface).filter_by(instance_uuid=instance.uuid,
                deleted=0).order_by(models.VirtualInterface.uuid).all()])


def _numa(context, instance_uuid):
    from oslo_serialization import jsonutils
    extra = context.session.query(models.InstanceExtra).filter_by(
        instance_uuid=instance_uuid).first()
    return contract.numa_binding(jsonutils.loads(extra.numa_topology)) if (
        extra and extra.numa_topology) else None


def _start_writer(function):
    """Revalidate serving cell outside each finite local-start transaction."""
    from nova.db.main import firmware

    @db.pick_context_manager_writer
    def write(context, engine, initial, token_id, *args):
        if engine is not None and context.session.get_bind() is not engine:
            common.conflict()
        if ordinary.selected(initial):
            # No consistent read precedes these two current anchors. The
            # verified RequestContext is fresh, checked before writer entry.
            volume_secret.barrier(context, initial)
            anchored = context.session.query(models.Instance.uuid).filter_by(
                uuid=initial['instance_uuid'], project_id=initial['project_id'],
                host=initial['admitted_host'], deleted=0).with_for_update().first()
            if anchored is None:
                common.conflict()
        elif (initial['kind'] in ('lifecycle_start', 'lifecycle_reboot_hard') and
                function.__name__ in ('prepare_start', 'dispatch')):
            volume_secret.barrier(context, initial)
        if journal._dict(journal._row(context, token_id)) != initial:
            common.conflict()
        if ordinary.selected(initial) and function.__name__ == 'prepare_start':
            from nova.db.main import ordinary_nvme_swap
            # Current journal proof precedes _locked's current BDM capture.
            # After publication the immutable plan supplies this association;
            # never exempt our own pending phases from a history lookup.
            for volume in args[2]['volumes']:
                if 'frontend' in volume:
                    ordinary_nvme_swap.check_frontend_reference(context,
                        initial['admitted_host'], initial['project_id'],
                        volume['binding'], volume['frontend'])
        return function(context, token_id, *args)

    @functools.wraps(function)
    def checked(context, token_id, *args):
        initial = firmware.record(context, token_id)
        verified, engine = context, None
        if initial['kind'] in ('lifecycle_start', 'lifecycle_reboot_hard'):
            captured = initial['action_receipts'].get('local_power_cell')
            verified, engine = firmware.serving(context,
                initial['instance_uuid'], initial['admitted_host'], captured)
        if ordinary.selected(initial) and (verified is context or
                getattr(verified, '_enginefacade_context', None) is not None):
            common.conflict()
        return write(verified, engine, initial, token_id, *args)
    return checked


def _locked(context, token_id, revision, owner, start=False):
    row, unused, instance = journal._locked(context, token_id, revision,
                                            owner=owner)
    record = journal._dict(row)
    kinds = ('lifecycle_start', 'lifecycle_reboot_hard') if start else (
        'lifecycle_stop',)
    if (row.kind not in kinds or row.flow_version != 2 or
            row.owner_role != 'compute' or row.owner_host != instance.host):
        common.conflict()
    cell = record['action_receipts'].get('local_power_cell')
    if cell is not None and cell != getattr(context, 'cell_uuid', None):
        common.conflict()
    snapshot = record['action_receipts']['local_power']
    current = capture(context, instance, journal._topology(
        context, instance.uuid))
    # The barrier counter and own task change are not a native generation.
    expected_bindings = copy.deepcopy(snapshot['bindings'])
    for binding in expected_bindings:
        connected = record['phase_results'].get('connect:' + binding['uuid'])
        if ordinary.selected(record):
            connected = record['phase_results'].get(
                'ordinary_volume:' + binding['uuid'])
        if connected is not None:
            binding['connection_info'] = connected['output']['connection_info']
    if current['bindings'] != expected_bindings:
        common.conflict()
    if any(current[k] != snapshot[k] for k in (
            'topology', 'policy', 'policy_rows',
                'boot_inputs')) or (
                instance.power_state != snapshot['source']['power_state']):
        common.conflict()
    guest_inputs = record['action_receipts'].get('guest_inputs')
    if guest_inputs is not None and guest_inputs != startup._guest_inputs(
            context, instance):
        common.conflict()
    ordinary_inputs = record['action_receipts'].get('ordinary_inputs')
    if (ordinary_inputs is not None and
            ordinary_inputs != _ordinary_inputs(context, instance)):
        common.conflict()
    inputs = record['action_receipts'].get('stop_inputs')
    if (inputs is not None and
            inputs != {'numa': _numa(context, instance.uuid)}):
        common.conflict()
    start_plan = record['action_receipts'].get('start')
    if start_plan is not None and sorted(_shares(context, instance.uuid),
            key=lambda m: m['uuid']) != sorted(
                [s['mapping_before'] for s in start_plan['shares']],
                key=lambda m: m['uuid']):
        common.conflict()
    plan = record['action_receipts'].get('stop')
    if plan is not None:
        if (_numa(context, instance.uuid) != plan['cpu']['numa'] or
                sorted(_shares(context, instance.uuid),
                       key=lambda m: m['uuid']) != sorted(
                           [s['mapping_before'] for s in plan['shares']],
                           key=lambda m: m['uuid'])):
            common.conflict()
    return row, record, instance


@_start_writer
def check(context, token_id, revision, owner):
    row = journal._row(context, token_id)
    return _locked(context, token_id, revision, owner,
                   start=row.kind in ('lifecycle_start',
                                      'lifecycle_reboot_hard'))[1]


@db.pick_context_manager_writer
def inputs_stop(context, token_id, revision, owner):
    row, record, instance = _locked(context, token_id, revision, owner)
    if record['phases'] or 'stop' in record['action_receipts']:
        common.conflict()
    if 'stop_inputs' in record['action_receipts']:
        return record
    return journal._cas(context, row, {'action_receipts': dict(
        record['action_receipts'], stop_inputs={
            'numa': _numa(context, instance.uuid)})})


@db.pick_context_manager_writer
def prepare_stop(context, token_id, revision, owner, plan):
    row, record, instance = _locked(context, token_id, revision, owner)
    contract.stop_plan(record, plan)
    if ('stop_inputs' not in record['action_receipts'] or
            record['phases'] or 'stop' in record['action_receipts'] or
            plan['cpu']['numa'] != _numa(context, instance.uuid) or
            sorted(_shares(context, instance.uuid), key=lambda m: m['uuid']) !=
            sorted([s['mapping_before'] for s in plan['shares']],
                   key=lambda m: m['uuid'])):
        common.conflict()
    return journal._cas(context, row, {'action_receipts': dict(
        record['action_receipts'], stop=plan)})


@_start_writer
def dispatch(context, token_id, revision, owner, phase, intent):
    from oslo_utils import uuidutils
    if journal._row(context, token_id).kind in (
            'lifecycle_start', 'lifecycle_reboot_hard'):
        return _dispatch_start(context, token_id, revision, owner, phase,
            intent)
    row, record, instance = _locked(context, token_id, revision, owner)
    plan = record['action_receipts'].get('stop')
    if plan is None:
        common.conflict()
    ordered = contract.stop_phases(plan)
    index = len(record['phases'])
    if (index >= len(ordered) or ordered[index] != (phase, intent) or
            phase in record['phases'] or
            any(p['state'] != 'CONFIRMED' for p in record['phases'].values())):
        common.conflict()
    envelope = dict(action='stop', phase=phase, arguments=intent,
                    binding=record['action_receipts']['local_power'])
    grant = dict(id=uuidutils.generate_uuid(), token_id=token_id, phase=phase,
                 seal_hash=common.digest(envelope), revision=revision + 1,
                 owner_generation=row.owner_generation)
    record['phases'][phase] = dict(state='DISPATCHED', intent=envelope,
                                   hash=grant['seal_hash'], grant=grant)
    return journal._cas(context, row, {'phases': record['phases']}), grant


def _grant(record, grant):
    common.exact(grant, ('id', 'token_id', 'phase', 'seal_hash', 'revision',
                         'owner_generation'))
    phase = grant['phase']
    state = record['phases'].get(phase)
    if (not state or state['state'] != 'DISPATCHED' or
            state['hash'] != common.digest(state['intent']) or
            state['hash'] != grant['seal_hash'] or
            common.canonical(state['grant']) != common.canonical(grant) or
            grant['token_id'] != record['id'] or
            grant['revision'] != record['revision'] or
            grant['owner_generation'] != record['owner_generation']):
        common.conflict()
    return phase, state


@_start_writer
def confirm(context, token_id, revision, owner, grant, result):
    if journal._row(context, token_id).kind in (
            'lifecycle_start', 'lifecycle_reboot_hard'):
        return _confirm_start(context, token_id, revision, owner, grant,
            result)
    row, record, instance = _locked(context, token_id, revision, owner)
    phase, state = _grant(record, grant)
    contract.stop_result(phase, state['intent']['arguments'], result)
    return journal._cas(context, row, journal._result(
        record, phase, result, grant))


@_start_writer
def unknown(context, token_id, revision, owner, grant):
    start = journal._row(context, token_id).kind in (
        'lifecycle_start', 'lifecycle_reboot_hard')
    row, record, unused = _locked(context, token_id, revision, owner,
        start=start)
    phase, state = _grant(record, grant)
    state['state'] = 'UNKNOWN'
    return journal._cas(context, row, dict(phases=record['phases'],
        status='needs_reconciliation', reason_code=(
            'start_effect_unknown' if start else 'stop_effect_unknown')))


@db.pick_context_manager_writer
def finish_stop(context, token_id, revision, owner):
    from oslo_utils import timeutils
    row, record, instance = _locked(context, token_id, revision, owner)
    plan = record['action_receipts'].get('stop')
    if plan is None:
        common.conflict()
    phases = contract.stop_phases(plan)
    if (set(record['phases']) != {p for p, intent in phases} or
            set(record['phase_results']) != {p for p, intent in phases}):
        common.conflict()
    for phase, intent in phases:
        state = record['phases'][phase]
        if state['intent']['arguments'] != intent:
            common.conflict()
        result = common.output(record, phase)
        contract.stop_result(phase, intent, result)
        if phase.startswith('mount:'):
            pvs_mutation.write_lifecycle_mount_status(
                context, instance, intent, result)
    instance.vm_state = 'stopped'
    # Nova SHUTDOWN, derived from raw SHUTOFF receipt.
    instance.power_state = 4
    instance.task_state = None
    instance.progress = 0
    return journal._cas(context, row, dict(status='succeeded',
        closed_at=timeutils.utcnow(), action_receipts=dict(
            record['action_receipts'], finish_stop=dict(
                owner=owner, revision=revision, result_hash=common.digest(
                    record['phase_results'])))))


@_start_writer
def guest_inputs(context, token_id, revision, owner):
    """Capture clone inputs for the admitted start/HARD owner only."""
    row, record, instance = _locked(context, token_id, revision, owner,
                                   start=True)
    if record['phases']:
        common.conflict()
    captured = startup._guest_inputs(context, instance)
    previous = record['action_receipts'].get('guest_inputs')
    if previous is not None:
        if captured != previous:
            common.conflict()
        return record
    receipts = dict(record['action_receipts'], guest_inputs=captured,
                    local_power_cell=context.cell_uuid)
    if ordinary.selected(record):
        receipts['ordinary_inputs'] = _ordinary_inputs(context, instance)
    return journal._cas(context, row, {'action_receipts': receipts})


@_start_writer
def network_cache(context, token_id, revision, owner, network):
    """Fixed ordinary refresh under the current captured before-image."""
    from nova.network import model
    row, record, instance = _locked(context, token_id, revision, owner,
                                   start=True)
    receipts = record['action_receipts']
    if (not ordinary.selected(record) or 'ordinary_inputs' not in receipts or
            record['phases'] or 'start' in receipts or
            'guest_plan' in receipts or type(network) is not str):
        common.conflict()
    try:
        hydrated = model.NetworkInfo.hydrate(network)
    except (ValueError, TypeError, KeyError):
        common.conflict()
    if hydrated.json() != network:
        common.conflict()
    previous = receipts.get('network_cache')
    if previous is not None:
        if previous['after'] != network:
            common.conflict()
        return record
    inputs = receipts['ordinary_inputs']
    cache = context.session.query(models.InstanceInfoCache).filter_by(
        instance_uuid=instance.uuid).first()
    if cache is None:
        if inputs['network_cache_exists']:
            common.conflict()
        cache = models.InstanceInfoCache(instance_uuid=instance.uuid,
                                          network_info=network)
        context.session.add(cache)
    else:
        if cache.deleted or not inputs['network_cache_exists']:
            common.conflict()
        cache.network_info = network
    context.session.flush()
    receipt = dict(before=inputs['network_cache'],
                   existed=inputs['network_cache_exists'], after=network)
    captured = dict(inputs, network_cache=network, network_cache_exists=True)
    return journal._cas(context, row, {'action_receipts': dict(receipts,
        network_cache=receipt, ordinary_inputs=captured)})


@_start_writer
def prepare_source(context, token_id, revision, owner, before, xmls,
                   source_context):
    row, record, instance = _locked(context, token_id, revision, owner,
                                   start=True)
    if ('guest_inputs' not in record['action_receipts'] or record['phases'] or
            'local_power_source' in record['action_receipts']):
        common.conflict()
    source = contract.start_source(record, before, xmls, source_context)
    return journal._cas(context, row, {'action_receipts': dict(
        record['action_receipts'], local_power_source=source)})


@_start_writer
def prepare_guest(context, token_id, revision, owner, plan):
    from nova.compute import guest_plan
    row, record, instance = _locked(context, token_id, revision, owner,
                                   start=True)
    if record['phases'] or 'guest_plan' in record['action_receipts']:
        common.conflict()
    guest_plan.validate(plan, record)
    return journal._cas(context, row, {'action_receipts': dict(
        record['action_receipts'], guest_plan=plan)})


@_start_writer
def prepare_start(context, token_id, revision, owner, plan):
    from nova.db.main import share_reservations
    row, record, instance = _locked(context, token_id, revision, owner,
        start=True)
    if record['phases'] or 'start' in record['action_receipts']:
        common.conflict()
    if ordinary.selected(record):
        ordinary.validate(record, plan)
    else:
        contract.start_plan(record, plan)
    candidate = copy.deepcopy(record)
    candidate['action_receipts']['start'] = plan
    ordinary_md_reservations.check(context, candidate)
    share_reservations.check(context, record, plan['shares'])
    volume_secret.check(context, record, volume_secret.plan_resources(plan))
    if sorted(_shares(context, instance.uuid), key=lambda m: m[
        'uuid']) != sorted(
            [s['mapping_before'] for s in plan['shares']], key=lambda m: m[
                'uuid']):
        common.conflict()
    return journal._cas(context, row, {'action_receipts': dict(
        record['action_receipts'], start=plan)})


@_start_writer
def connection(context, token_id, revision, owner, bdm_uuid, provenance):
    row, record, instance = _locked(context, token_id, revision, owner,
        start=True)
    binding = next((b for b in record['action_receipts']['local_power'][
        'bindings'] if b['uuid'] == bdm_uuid), None)
    if binding is None or 'connect:' + bdm_uuid in record['phases']:
        common.conflict()
    storage_contract.validate_provenance(binding, owner, instance.host,
        provenance)
    connections = record['action_receipts'].setdefault('connections', {})
    if bdm_uuid in connections and connections[bdm_uuid] != provenance:
        common.conflict()
    connections[bdm_uuid] = provenance
    return journal._cas(context, row, {'action_receipts': record[
        'action_receipts']})


def _dispatch_start(context, token_id, revision, owner, phase, intent):
    from oslo_utils import uuidutils
    row, record, instance = _locked(context, token_id, revision, owner,
        start=True)
    if 'start' not in record['action_receipts']:
        common.conflict()
    ordered = (ordinary.phases(record) if ordinary.selected(record)
               else contract.start_phases(record))
    index = len(record['phases'])
    if (index >= len(ordered) or phase != ordered[index][0] or
            phase in record['phases'] or
            any(p['state'] != 'CONFIRMED' for p in record['phases'].values())):
        common.conflict()
    if phase.startswith('connect:'):
        snapshot = record['action_receipts']['local_power']
        binding = next((b for b in snapshot['bindings']
                        if 'connect:' + b['uuid'] == phase), None)
        storage_contract.regeneration_intent(snapshot['topology'], binding,
                                             intent, instance.uuid)
        provenance = record['action_receipts'].get('connections', {}).get(
            binding['uuid'])
        storage_contract.validate_provenance(binding, owner, instance.host,
                                             provenance)
        if (intent['provenance'] != provenance or intent !=
                record['action_receipts']['start']['connections'][binding[
                    'uuid']]):
            common.conflict()
    elif intent != ordered[index][1]:
        common.conflict()
    ordinary_md_reservations.check(context, record)
    volume_secret.check(context, record, volume_secret_contract.resources(
        record, phase, intent))
    envelope = dict(action='local_start', phase=phase, arguments=intent,
                    binding=record['action_receipts']['local_power'])
    grant = dict(id=uuidutils.generate_uuid(), token_id=token_id, phase=phase,
        seal_hash=common.digest(envelope), revision=revision + 1,
        owner_generation=row.owner_generation)
    record['phases'][phase] = dict(state='DISPATCHED', intent=envelope,
                                    hash=grant['seal_hash'], grant=grant)
    return journal._cas(context, row, {'phases': record['phases']}), grant


def _confirm_start(context, token_id, revision, owner, grant, result):
    row, record, instance = _locked(context, token_id, revision, owner,
        start=True)
    phase, state = _grant(record, grant)
    intent = state['intent']['arguments']
    if phase.startswith('connect:'):
        snapshot = record['action_receipts']['local_power']
        binding = next(b for b in snapshot['bindings']
                       if b['uuid'] == intent['bdm_uuid'])
        ci = storage_contract.regeneration_result(snapshot['topology'],
            binding,
                                                   intent, result)
        bdm = journal._storage_binding(context, instance.uuid, binding)
        bdm.connection_info = common.canonical(ci)
    elif ordinary.selected(record):
        ordinary.result(record, phase, intent, result)
        if phase.startswith('ordinary_volume:'):
            binding = intent['binding']
            bdm = journal._storage_binding(context, instance.uuid, binding)
            bdm.connection_info = common.canonical(result['connection_info'])
    else:
        contract.start_result(record, phase, intent, result)
    updates = journal._result(record, phase, result, grant)
    if phase.startswith('ordinary_md_'):
        candidate = copy.deepcopy(record)
        candidate.update(updates)
        ordinary_md_reservations.check(context, candidate)
    if (ordinary.selected(record) and phase == 'ordinary_events_wait' and
            result['outcome'].startswith('fatal_')):
        updates.update(status='needs_reconciliation', reason_code='start_event_failed')
    return journal._cas(context, row, updates)


@_start_writer
def finish_start(context, token_id, revision, owner):
    from oslo_utils import timeutils
    from nova.compute import guest_plan
    row, record, instance = _locked(context, token_id, revision, owner,
        start=True)
    if ordinary.selected(record):
        return _finish_ordinary(context, row, record, instance)
    phases = contract.start_phases(record)
    if (set(record['phases']) != {p for p, i in phases} or
            set(record['phase_results']) != {p for p, i in phases}):
        common.conflict()
    for phase, intent in phases:
        result = common.output(record, phase)
        if not phase.startswith('connect:'):
            contract.start_result(record, phase, intent, result)
        if phase.startswith('mount:'):
            pvs_mutation.write_lifecycle_mount_status(context, instance,
                intent,
                                                       result)
    plan = record['action_receipts']['guest_plan']
    guest_plan.complete(plan, record)
    view = contract.start_guest_topology(record, plan)
    topology = journal._topology(context, instance.uuid)
    if topology is None or topology.revision != view['revision']:
        common.conflict()
    desired = plan['boot_transition']['desired']
    topology.schema_version = 2
    topology.machine = common.canonical(view['machine'])
    topology.revision += 1
    receipt = dict(version=1, policy=plan['boot_transition']['policy'],
        owner_generation=record['owner_generation'],
        topology_revision=topology.revision, boot_sha256=common.digest(
            desired),
        boot=desired)
    anchor = dict(version=1, policy=receipt['policy'], publication=dict(
        token_id=token_id, **{k: receipt[k] for k in (
            'owner_generation', 'topology_revision', 'boot_sha256')}))
    # With no authoritative intent, initialized history is preserved and an
    # uninitialized anchor stays NULL. The terminal receipt still records
    # the successful observed boot for this action.
    if receipt['policy'] is not None:
        topology.boot_policy_anchor = common.canonical(anchor)
    outputs = plan['clone_outputs']
    for field in ('default_ephemeral_device', 'default_swap_device'):
        setattr(instance, field, outputs[field])
    extra = context.session.query(models.InstanceExtra).filter_by(
        instance_uuid=instance.uuid).one()
    extra.vcpu_model = outputs['vcpu_model']
    machine_type = outputs['machine_type']
    if machine_type is not None:
        metadata = context.session.query(
            models.InstanceSystemMetadata).filter_by(
            instance_uuid=instance.uuid, key='image_hw_machine_type',
            deleted=0).first()
        if metadata is None:
            context.session.add(models.InstanceSystemMetadata(
                instance_uuid=instance.uuid, key='image_hw_machine_type',
                value=machine_type))
        else:
            metadata.value = machine_type
    instance.vm_state, instance.power_state = 'active', 1
    instance.task_state, instance.progress = None, 0
    final = journal._cas(context, row, dict(status='succeeded',
        closed_at=timeutils.utcnow(), action_receipts=dict(
            record['action_receipts'], boot_publication=receipt)))
    boot_policy.validate_publication(final, anchor, instance.uuid)
    return final


@_start_writer
def firmware_inputs(context, token_id, owner):
    row = journal._row(context, token_id)
    row, record, instance = _locked(context, token_id, row.revision, owner,
                                   start=True)
    source = record['action_receipts'].get('local_power_source')
    if source is None:
        common.conflict()
    stage, definition = 'original', None
    stopped = record['phases'].get('start_stop')
    if stopped is not None:
        if stopped['state'] == 'CONFIRMED':
            common.output(record, 'start_stop')
            stage = 'off'
        elif stopped['state'] != 'DISPATCHED':
            common.conflict()
    defined = record['phases'].get('start_define')
    if defined is not None and defined['state'] == 'CONFIRMED':
        stage = 'defined'
        result = common.output(record, 'start_define')
        definition = dict(config_sha256=result['config_sha256'],
            boot=record['action_receipts']['guest_plan'][
                'boot_transition']['desired'])
    return copy.deepcopy(dict(version=1, token_id=record['id'],
        operation_revision=record['revision'], owner=owner,
        instance_uuid=instance.uuid, host=instance.host, node=instance.node,
        cell_uuid=record['action_receipts']['local_power_cell'],
        topology=source['view'], local_power=dict(stage=stage, source=source,
                                                  definition=definition)))


def _finish_ordinary(context, row, record, instance):
    from oslo_utils import timeutils
    phases = ordinary.phases(record)
    names = {name for name, intent in phases}
    if set(record['phases']) != names or set(record['phase_results']) != names:
        common.conflict()
    for phase, intent in phases:
        result = common.output(record, phase)
        ordinary.result(record, phase, intent, result)
        if phase.startswith('mount:'):
            pvs_mutation.write_lifecycle_mount_status(context, instance, intent, result)
    outputs = record['action_receipts']['start']['outputs']
    metadata = common.output(record, 'ordinary_metadata')['device_metadata']
    for field in ('default_ephemeral_device', 'default_swap_device'):
        setattr(instance, field, outputs[field])
    extra = context.session.query(models.InstanceExtra).filter_by(
        instance_uuid=instance.uuid).one()
    extra.vcpu_model = outputs['vcpu_model']
    extra.device_metadata = metadata
    if outputs['machine_type'] is not None:
        metadata = context.session.query(models.InstanceSystemMetadata).filter_by(
            instance_uuid=instance.uuid, key='image_hw_machine_type',
            deleted=0).first()
        if metadata is None:
            context.session.add(models.InstanceSystemMetadata(
                instance_uuid=instance.uuid, key='image_hw_machine_type',
                value=outputs['machine_type']))
        else:
            metadata.value = outputs['machine_type']
    instance.vm_state, instance.power_state = 'active', 1
    instance.task_state, instance.progress = None, 0
    return journal._cas(context, row, dict(status='succeeded',
        closed_at=timeutils.utcnow(), action_receipts=dict(
            record['action_receipts'], ordinary_completion=dict(
                version=1, phases_sha256=common.digest(record['phase_results'])))))
