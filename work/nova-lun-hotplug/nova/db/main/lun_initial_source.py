# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""First-attach candidate, capability, and initial publication."""
import copy

from nova.compute import device_mutation_contract as common
from nova.db.main import api as db
from nova.db.main import firmware
from nova.db.main import lun_hotplug as journal
from nova.db.main import startup
from nova.virt.libvirt import lun_initial_source as source


def _locked(context, operation_id, revision, owner):
    row, topology, instance = journal._locked(context, operation_id, revision)
    journal._owner(row, owner)
    record = journal._dict(row)
    if (row.kind != 'attach' or record['native_intents'] or record['phases'] or
            row.bdm_uuid or row.attachment_id):
        journal._conflict()
    receipt = record['observations'].get('initial_source')
    if receipt is not None:
        # journal._locked made exactly one instance-barrier CAS. Account for
        # our own write while rejecting every intervening admission writer.
        if receipt['generation'] + 1 != instance.device_admission_generation:
            journal._conflict()
        receipt['generation'] = instance.device_admission_generation
        row.observations = journal._json(record['observations'])
        context.session.flush()
    return row, topology, instance, record


def _topology(topology):
    return {k: v for k, v in journal._dict(topology).items() if k not in (
        'created_at', 'updated_at', 'deleted_at')}


def _current(context, row, topology, instance, receipt):
    if (receipt['generation'] != instance.device_admission_generation or
            receipt['inputs'] != startup._guest_inputs(context, instance) or
            receipt['topology'] != _topology(topology)):
        journal._conflict()


@db.pick_context_manager_writer
def inputs(context, operation_id, revision, owner):
    row, topology, instance, record = _locked(context, operation_id,
                                            revision, owner)
    if 'initial_source' in record['observations']:
        journal._conflict()
    saved = _topology(topology)
    if saved['schema_version'] == 1 and (
            saved['machine'] or saved['controllers'] or saved['allocations'] or
            saved['preserved_devices'] or saved['boot_policy_anchor'] or
            record['observations'].get('initial_placeholder') != dict(
                operation_id=row.id, topology_revision=topology.revision)):
        journal._conflict()
    receipt = dict(inputs=startup._guest_inputs(context, instance),
                   topology=saved,
                   generation=instance.device_admission_generation)
    return journal._cas(context, row, {'observations': journal._json(dict(
        record['observations'], initial_source=receipt))})


def _candidate(context, operation_id, revision, owner, xmls, source_context):
    # Reader creates no authority; writer repeats protected comparisons.
    record = journal.get_operation(context, operation_id)
    receipt = record['observations']['initial_source']
    candidate = source.capture(receipt['topology'], receipt['inputs'],
                               xmls, source_context)
    verified, engine = firmware.serving(context, record['instance_uuid'],
                                        record['host'], None)
    return _seal(verified, engine, operation_id, revision, owner, xmls,
                 source_context, candidate)


@db.pick_context_manager_writer
def _seal(context, engine, operation_id, revision, owner, xmls,
          source_context, candidate):
    row, topology, instance, record = _locked(context, operation_id,
                                            revision, owner)
    receipt = record['observations']['initial_source']
    if set(receipt) != {'inputs', 'topology', 'generation'}:
        journal._conflict()
    _current(context, row, topology, instance, receipt)
    if source.capture(receipt['topology'], receipt['inputs'], xmls,
                      source_context) != candidate:
        journal._conflict()
    if context.session.get_bind() is not engine:
        journal._conflict()
    journal._validate_topology(candidate)
    sealed = dict(receipt, candidate=candidate,
        candidate_sha256=common.digest(candidate),
        source={s: common.digest(x) for s, x in xmls.items()},
        cell_uuid=context.cell_uuid)
    return journal._cas(context, row, {'observations': journal._json(dict(
        record['observations'], initial_source=sealed))})


candidate = _candidate


def firmware_inputs(context, operation_id, owner):
    record = journal.get_operation(context, operation_id)
    receipt = record['observations'].get('initial_source', {})
    cell = receipt.get('cell_uuid')
    if not cell:
        journal._conflict()
    verified, engine = firmware.serving(context, record['instance_uuid'],
                                        record['host'], cell)
    return _firmware_inputs(verified, engine, operation_id, owner)


@db.pick_context_manager_writer
def _firmware_inputs(context, engine, operation_id, owner):
    record = journal._dict(journal._operation(context, operation_id))
    native_owner = dict(host=owner['host'], executor_id=owner['id'],
                        generation=owner['generation'])
    row, topology, instance, record = _locked(context, operation_id,
                                            record['revision'], native_owner)
    receipt = record['observations']['initial_source']
    _current(context, row, topology, instance, receipt)
    if (owner.get('role') != 'compute' or
            context.session.get_bind() is not engine or
            'candidate' not in receipt):
        journal._conflict()
    return dict(version=1, token_id=row.id, operation_revision=row.revision,
        owner=copy.deepcopy(owner), instance_uuid=row.instance_uuid,
        host=instance.host, node=instance.node, cell_uuid=receipt['cell_uuid'],
        topology=copy.deepcopy(receipt['candidate']),
        source=copy.deepcopy(receipt['source']))


def publish(context, operation_id, revision, owner, xmls, evidence):
    record = journal.get_operation(context, operation_id)
    cell = record['observations']['initial_source']['cell_uuid']
    common.uuid(cell)
    verified, engine = firmware.serving(context, record['instance_uuid'],
                                        record['host'], cell)
    return _publish(verified, engine, operation_id, revision, owner, xmls,
                    evidence)


@db.pick_context_manager_writer
def _publish(context, engine, operation_id, revision, owner, xmls, evidence):
    from nova.virt.libvirt import lun_firmware
    row, topology, instance, record = _locked(context, operation_id,
                                            revision, owner)
    receipt = record['observations']['initial_source']
    _current(context, row, topology, instance, receipt)
    if ({s: common.digest(x) for s, x in xmls.items()} != receipt['source'] or
            common.digest(receipt['candidate']) !=
            receipt['candidate_sha256']):
        journal._conflict()
    if context.session.get_bind() is not engine:
        journal._conflict()
    candidate = receipt['candidate']
    firmware_owner = dict(role='compute', id=owner['executor_id'],
                          host=owner['host'], generation=owner['generation'])
    lun_firmware.validate(evidence, candidate, row.instance_uuid,
                          firmware_owner, row.id,
                          purpose='initial_lun_attach')
    if evidence.get('profile') != 'bios_no_files_v1' and (
            evidence['operation_revision'] != row.revision or
            evidence.get('purpose') != 'initial_lun_attach' or
            any(evidence['domain'][scope] != receipt['source'][scope]
                for scope in ('live', 'config'))):
        journal._conflict()
    if topology.schema_version == 1:
        if record['observations'].get('initial_placeholder') != dict(
                operation_id=row.id, topology_revision=topology.revision):
            journal._conflict()
        journal._cas(context, topology, dict(schema_version=2,
            machine=journal._json(candidate['machine']),
            preserved_devices=journal._json(candidate['preserved_devices'])))
    elif candidate['machine']['boot'] != journal._dict(topology)[
            'machine']['boot']:
        journal._conflict()
    receipt = dict(receipt, accepted=True, capability=copy.deepcopy(evidence))
    return journal._cas(context, row, {'observations': journal._json(dict(
        record['observations'], initial_source=receipt))})
