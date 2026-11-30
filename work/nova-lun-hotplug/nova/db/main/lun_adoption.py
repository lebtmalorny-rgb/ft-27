# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Read-only adoption reservation and atomic topology/terminal publication.

All authority lives in InstanceDeviceMutation. No peer reads or native effects
occur inside these cell transactions. Disposal only revokes this read-only
kind and cannot settle any mutating helper.
"""
import copy

from oslo_utils import timeutils

from nova.compute import device_mutation_contract as contract
from nova.compute import lun_adoption_contract as adoption
from nova.compute import lun_hotplug
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import firmware
from nova.db.main import startup
from nova.db.main import lun_hotplug as topology_db
from nova.db.main import models
from nova import exception


def _snapshot(context, instance, topology):
    bindings = [storage_contract.bdm_binding(row) for row in
        context.session.query(models.BlockDeviceMapping).filter_by(
            instance_uuid=instance.uuid, deleted=0).populate_existing().all()]
    saved = None
    if topology is not None:
        saved = lun_hotplug.semantic_topology(topology_db._dict(topology))
        saved['revision'] = topology.revision
    return dict(instance_uuid=instance.uuid, project_id=instance.project_id,
        host=instance.host, node=instance.node,
        generation=instance.device_admission_generation,
        vm_state=instance.vm_state, task_state=instance.task_state,
        metadata=db.instance_system_metadata_get(context, instance.uuid),
        guest_inputs=startup._guest_inputs(context, instance),
        topology=saved, bindings=sorted(bindings, key=lambda b: b['uuid']))


@db.pick_context_manager_reader
def snapshot(context, instance_uuid, project_id):
    if not context.is_admin:
        raise exception.AdminRequired()
    instance = db.instance_get_by_uuid(context, instance_uuid)
    if instance.project_id != project_id:
        contract.conflict()
    return _snapshot(context, instance, journal._topology(context,
        instance_uuid))


def admitted(context, instance, topology, request):
    """Called inside begin after its one winning barrier increment."""
    expected = request['expected_revision']
    if ((topology is None) != (expected is None) or
            (topology is not None and topology.revision != expected)):
        contract.conflict()
    saved = _snapshot(context, instance, topology)
    saved['generation'] -= 1
    return {'adoption': {'snapshot': saved}}


def _locked(context, token_id, revision, owner=None):
    if not context.is_admin:
        raise exception.AdminRequired()
    row, topology, instance = journal._locked(context, token_id, revision,
        owner=owner, require_owner=owner is not None)
    if (row.kind != 'lun_adopt' or
            instance.device_admission_generation !=
            row.admission_generation + 1):
        contract.conflict()
    record = journal._dict(row)
    saved = record['action_receipts']['adoption']['snapshot']
    current = _snapshot(context, instance, topology)
    current['generation'] = saved['generation']
    if current != saved:
        contract.conflict()
    return row, topology, instance, record


@db.pick_context_manager_writer
def claim(context, token_id, revision, host, executor):
    row, topology, instance, record = _locked(context, token_id, revision)
    contract.identity(executor)
    if (record['owner_role'] != 'api' or host != row.admitted_host or
            row.owner_generation != 0):
        contract.conflict()
    return journal._cas(context, row, dict(owner_role='compute',
        owner_host=host, owner_id=executor, owner_generation=1,
        admission_generation=instance.device_admission_generation))


@db.pick_context_manager_reader
def check(context, token_id, revision, owner):
    if not context.is_admin:
        raise exception.AdminRequired()
    row = journal._row(context, token_id)
    instance = db.instance_get_by_uuid(context, row.instance_uuid)
    if (row.kind != 'lun_adopt' or row.status != 'open' or
            row.revision != revision or row.closed_at is not None or
            instance.device_admission_generation != row.admission_generation):
        contract.conflict()
    journal._validate_owner(journal._dict(row), owner)
    journal._state(row, instance)
    return journal._dict(row)


def prepare(context, token_id, revision, owner, candidate, xmls,
            source_context):
    record = firmware.record(context, token_id)
    verified, engine = firmware.serving(context, record['instance_uuid'],
        record['admitted_host'], None)
    return _prepare(verified, engine, token_id, revision, owner, candidate,
                    xmls, source_context)


@db.pick_context_manager_writer
def _prepare(context, engine, token_id, revision, owner, candidate, xmls,
             source_context):
    from nova.virt.libvirt import lun_initial_source
    row, topology, instance, record = _locked(context, token_id, revision,
                                            owner)
    saved = record['action_receipts']['adoption']['snapshot']
    if (owner['role'] != 'compute' or
            'adoption_source' in record['action_receipts'] or
            candidate['snapshot'] != saved or
            adoption.digest(candidate) != record['request'][
                'inventory_digest'] or saved['topology'] is not None and
            saved['topology']['schema_version'] != 2):
        contract.conflict()
    if context.session.get_bind() is not engine:
        contract.conflict()
    observed = lun_initial_source.capture(candidate['topology'],
        saved['guest_inputs'], xmls, source_context)
    if observed != candidate['topology']:
        contract.conflict()
    proposed = copy.deepcopy(candidate['topology'])
    proposed['revision'] = topology.revision if topology is not None else 0
    receipt = dict(candidate=copy.deepcopy(candidate), topology=proposed,
        source={scope: contract.digest(xml) for scope, xml in xmls.items()},
        cell_uuid=context.cell_uuid)
    return journal._cas(context, row, dict(action_receipts=dict(
        record['action_receipts'], adoption_source=receipt),
        admission_generation=instance.device_admission_generation))


def firmware_inputs(context, token_id, owner):
    record = firmware.record(context, token_id)
    cell = record['action_receipts'].get('adoption_source', {}).get(
        'cell_uuid')
    if not cell:
        contract.conflict()
    verified, engine = firmware.serving(context, record['instance_uuid'],
        record['admitted_host'], cell)
    return _firmware_inputs(verified, engine, token_id, owner)


@db.pick_context_manager_writer
def _firmware_inputs(context, engine, token_id, owner):
    record = journal._dict(journal._row(context, token_id))
    check(context, token_id, record['revision'], owner)
    instance = db.instance_get_by_uuid(context, record['instance_uuid'])
    current = _snapshot(context, instance, journal._topology(context,
        record['instance_uuid']))
    saved = record['action_receipts']['adoption']['snapshot']
    current['generation'] = saved['generation']
    if (owner['role'] != 'compute' or current != saved or
            context.session.get_bind() is not engine):
        contract.conflict()
    receipt = record['action_receipts']['adoption_source']
    return dict(version=1, token_id=token_id,
        operation_revision=record['revision'], owner=copy.deepcopy(owner),
        instance_uuid=instance.uuid, host=instance.host, node=instance.node,
        cell_uuid=receipt['cell_uuid'], topology=copy.deepcopy(
            receipt['topology']), source=copy.deepcopy(receipt['source']))


def commit(context, token_id, revision, owner, candidate, xmls=None,
           evidence=None):
    record = firmware.record(context, token_id)
    cell = record['action_receipts'].get('adoption_source', {}).get(
        'cell_uuid')
    contract.uuid(cell)
    verified, engine = firmware.serving(context, record['instance_uuid'],
        record['admitted_host'], cell)
    return _commit(verified, engine, token_id, revision, owner, candidate,
                   xmls,
                   evidence)


@db.pick_context_manager_writer
def _commit(context, engine, token_id, revision, owner, candidate, xmls,
            evidence):
    row, topology, instance, record = _locked(context, token_id, revision,
        owner)
    if owner['role'] != 'compute':
        contract.conflict()
    contract.exact(candidate, ('version', 'snapshot', 'topology', 'evidence'))
    saved = record['action_receipts']['adoption']['snapshot']
    if (candidate['version'] != 1 or candidate['snapshot'] != saved or
            adoption.digest(candidate) != record['request'][
                'inventory_digest']):
        contract.conflict()
    from nova.virt.libvirt import lun_firmware
    receipt = record['action_receipts'].get('adoption_source')
    if (receipt is None or receipt['candidate'] != candidate or
            not isinstance(xmls, dict) or set(xmls) != {'live', 'config'} or
            {scope: contract.digest(xml) for scope, xml in xmls.items()} !=
            receipt['source'] or
            context.session.get_bind() is not engine):
        contract.conflict()
    lun_firmware.validate(evidence, receipt['topology'], row.instance_uuid,
        owner, token_id, purpose='lun_adoption')
    if evidence.get('profile') != 'bios_no_files_v1' and (
            evidence['operation_revision'] != revision or
            any(evidence['domain'][scope] != receipt['source'][scope]
                for scope in ('live', 'config'))):
        contract.conflict()
    proposed = candidate['topology']
    from nova.virt.libvirt import lun_boot
    lun_boot.check_bindings(proposed, saved['bindings'])
    previous = saved['topology']
    if previous is None and lun_boot.saved(proposed)['origin'] != {
            k: saved[k] for k in ('host', 'node', 'instance_uuid')}:
        contract.conflict()
    topology_db._validate_topology(proposed)
    if (proposed['schema_version'] != 2 or
            proposed['instance_uuid'] != instance.uuid):
        contract.conflict()
    bindings = {b['volume_id']: b for b in saved['bindings']
                if b['device_type'] == 'lun'}
    if (not bindings or len(bindings) != sum(b['device_type'] == 'lun'
            for b in saved['bindings']) or
            set(proposed['allocations']) != set(bindings)):
        contract.conflict()
    for volume, allocation in proposed['allocations'].items():
        binding = bindings[volume]
        if (binding['uuid'] != allocation['bdm_uuid'] or
                not binding['attachment_id'] or
                binding['delete_on_termination'] is not False or
                not isinstance(allocation.get('wwid'), str)):
            contract.conflict()
    previous = saved['topology']
    accepted_anchor = (previous.get('boot_policy_anchor')
                       if previous is not None else None)
    if proposed.get('boot_policy_anchor') != accepted_anchor:
        contract.conflict()
    if previous is not None and (
            lun_boot.saved(previous) != lun_boot.saved(proposed)):
        # Existing schema2 observation proof must retain exact accepted boot.
        # Adoption is not consumption or reinitialization authority.
        contract.conflict()
    if previous is not None:
        if any(proposed['allocations'].get(v) != a
               for v, a in previous['allocations'].items()) or any(
                   c not in proposed['controllers']
                   for c in previous['controllers']):
            contract.conflict()
    values = {key: topology_db._json(proposed[key]) for key in
              ('controllers', 'allocations', 'machine', 'preserved_devices')}
    if topology is None:
        topology = models.InstanceLunTopology(instance_uuid=instance.uuid,
            schema_version=2, revision=1, active_operation_id=None, **values)
        context.session.add(topology)
        context.session.flush()
    else:
        topology_db._cas(context, topology, dict(schema_version=2, **values))
    receipts = copy.deepcopy(record['action_receipts'])
    receipts['adoption']['topology_revision'] = topology.revision
    receipts['adoption_source']['capability'] = copy.deepcopy(evidence)
    return journal._cas(context, row, dict(status='succeeded',
        closed_at=timeutils.utcnow(), action_receipts=receipts,
        admission_generation=instance.device_admission_generation))


@db.pick_context_manager_writer
def dispose(context, token_id, revision, owner, action_key):
    if not context.is_admin:
        raise exception.AdminRequired()
    contract.uuid(action_key)
    existing = journal._dict(journal._row(context, token_id))
    action = dict(key=action_key, revision=revision, owner=owner)
    previous = existing['action_receipts'].get('adoption', {}).get('disposal')
    if previous is not None:
        if previous != action:
            contract.conflict()
        return existing
    # A changed inventory does not prevent revoking this read-only worker.
    row, topology, instance = journal._locked(context, token_id, revision,
        owner=owner, check_state=False, allow_invalidated=True)
    record = journal._dict(row)
    if row.kind != 'lun_adopt' or record['phases']:
        contract.conflict()
    receipts = copy.deepcopy(record['action_receipts'])
    receipts['adoption']['disposal'] = action
    return journal._cas(context, row, dict(status='cancelled',
        closed_at=timeutils.utcnow(),
            owner_generation=row.owner_generation + 1,
        owner_id=None, owner_role=None, owner_host=None,
        reason_code='adoption_disposed', action_receipts=receipts))
