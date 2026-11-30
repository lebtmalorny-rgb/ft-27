# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Purpose-specific local PVS writers under the device admission barrier."""
from nova.compute import device_mutation_contract as common
from nova.compute import pvs_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import models


def guard_legacy(context, instance_uuid):
    journal.instance_barrier(context, instance_uuid)
    topology = journal._topology(context, instance_uuid)
    if (topology and topology.active_operation_id) or journal._open(
            context, instance_uuid):
        common.conflict()


def _boot_rows(context, instance_uuid):
    return context.session.query(models.InstanceBootDevice).filter_by(
        instance_uuid=instance_uuid).order_by(
            models.InstanceBootDevice.boot_index).all()


def _boot_values(rows):
    return [{k: getattr(row, k) for k in (
        'uuid', 'device_type', 'device_id', 'boot_index')} for row in rows]


@db.pick_context_manager_reader
def boot_inputs(context, instance_uuid, project_id, order, version=1):
    instance = context.session.query(models.Instance).filter_by(
        uuid=instance_uuid, project_id=project_id, deleted=0).one()
    journal._scope(context, instance_uuid, project_id)
    return _boot_inputs(context, instance, order, version)


def _boot_inputs(context, instance, order, version=1):
    bdms = context.session.query(models.BlockDeviceMapping).filter_by(
        instance_uuid=instance.uuid, deleted=0).all()
    vifs = context.session.query(models.VirtualInterface).filter_by(
        instance_uuid=instance.uuid, deleted=0).all()
    result = dict(before=_boot_values(_boot_rows(context, instance.uuid)),
                binding=pvs_contract.boot_binding(instance, bdms, vifs, order),
                pending_power_cycle=instance.vm_state == 'active')
    if version == 2:
        result['boot_context'] = boot_context(context, instance.uuid)
    return result


def boot_context(context, instance_uuid):
    from nova.compute import lun_hotplug
    from nova.db.main import lun_hotplug as topology_db
    # Preview reads do not acquire a topology-first lock. seal/apply/finish
    # repeat this exact binding under their existing instance-first barrier.
    row = context.session.query(models.InstanceLunTopology).filter_by(
        instance_uuid=instance_uuid).populate_existing().first()
    topology = None
    if row is not None:
        topology = lun_hotplug.semantic_topology(topology_db._dict(row))
        topology['revision'] = row.revision
    return dict(version=1, topology=topology)


def check_boot(context, record, instance, args):
    actual = _boot_inputs(context, instance, record['request']['order'],
                          record['request']['version'])
    if actual != {k: args[k] for k in actual}:
        common.conflict()
    if record['request']['order'] and instance.kernel_id:
        common.conflict()


def replace_boot(context, record, instance, args):
    check_boot(context, record, instance, args)
    context.session.query(models.InstanceBootDevice).filter_by(
        instance_uuid=instance.uuid).delete(synchronize_session=False)
    for device in args['devices']:
        context.session.add(models.InstanceBootDevice(
            instance_uuid=instance.uuid, **device))
    context.session.flush()
    return dict(devices=_boot_values(_boot_rows(context, instance.uuid)),
                pending_power_cycle=args['pending_power_cycle'])


def check_completion(context, record, instance, result):
    args = record['phases']['boot_order_replace']['intent']['arguments']
    actual = _boot_inputs(context, instance, record['request']['order'],
                          record['request']['version'])
    if (actual['before'] != result['devices'] or
            actual['binding'] != args['binding'] or
            actual.get('boot_context') != args.get('boot_context') or
            actual['pending_power_cycle'] != result['pending_power_cycle']):
        common.conflict()


def prepare_share(context, record, instance):
    values = record['request']['mapping']
    if values['instance_uuid'] != instance.uuid:
        common.conflict()
    query = context.session.query(models.ShareMapping).filter_by(
        instance_uuid=instance.uuid, share_id=values['share_id'])
    row = query.first()
    if record['kind'] == 'share_allow':
        if row is not None or context.session.query(
            models.ShareMapping).filter(
            (models.ShareMapping.uuid == values['uuid']) | (
                (models.ShareMapping.instance_uuid == instance.uuid) & (
                models.ShareMapping.tag == values['tag']))).first():
            common.conflict()
        row = models.ShareMapping(**values)
        context.session.add(row)
    else:
        if row is None or pvs_contract.mapping_value(row) != values:
            common.conflict()
        row.status = 'detaching'
    context.session.flush()
    return pvs_contract.mapping_value(row)


@db.pick_context_manager_writer
def complete_share(context, token_id, *, expected_revision, owner, grant,
                   result):
    row, topology, instance = journal._locked(context, token_id,
        expected_revision, owner=owner)
    record = journal._dict(row)
    phase, state = journal._grant(record, grant)
    if record['kind'] not in pvs_contract.SHARES:
        common.conflict()
    pvs_contract.validate_result(record, phase, result)
    expected = common.output(record, 'share_mapping_prepare')
    mapping = context.session.query(models.ShareMapping).filter_by(
        uuid=expected['uuid'], instance_uuid=instance.uuid).first()
    if mapping is None or pvs_contract.mapping_value(mapping) != expected:
        common.conflict()
    if record['kind'] == 'share_allow':
        mapping.status = 'inactive'
    else:
        _check_share_references(context, record, instance)
        context.session.delete(mapping)
    context.session.flush()
    return journal._cas(context, row, journal._result(
        record, phase, result, grant))


def check_share_completion(context, record, instance, result):
    phase = 'compute_' + record['kind']
    pvs_contract.validate_result(record, phase, result)
    expected = dict(common.output(record, 'share_mapping_prepare'),
                    status='inactive')
    row = context.session.query(models.ShareMapping).filter_by(
        uuid=expected['uuid'], instance_uuid=instance.uuid).first()
    if record['kind'] == 'share_deny':
        if row is not None:
            common.conflict()
        _check_share_references(context, record, instance)
    elif row is None or pvs_contract.mapping_value(row) != expected:
        common.conflict()


@db.pick_context_manager_reader
def share_references(context, share_id, token_id, mapping_uuid):
    from oslo_serialization import jsonutils
    mappings = context.session.query(
        models.ShareMapping).filter_by(
        share_id=share_id).filter(
            models.ShareMapping.uuid != mapping_uuid).all()
    # Any pending/error/DETACHING mapping is a possible user, not free
    # capacity.
    unsettled = [m.uuid for m in mappings if m.status not in (
        'active', 'inactive')]
    token = journal._row(context, token_id)
    request = jsonutils.loads(token.request)
    if (token.kind == 'share_deny' and
            request['mapping']['share_proto'] == 'NFS'):
        for mapping in mappings:
            instance = context.session.query(models.Instance).filter_by(
                uuid=mapping.instance_uuid, deleted=0).first()
            if instance is None or instance.host != token.admitted_host:
                # Last-rule denial cannot infer principal exclusivity from
                # current host placement. Positive allow/reuse does not remove
                # an existing grant and can coexist with settled other users.
                unsettled.append(mapping.uuid)
    # Historical pending effects remain relevant even after a VM moves.
    # Without a fixed different-principal proof they can address this rule;
    # do not filter their immutable intent using current placement.
    for row in context.session.query(models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.closed_at.is_(None),
            models.InstanceDeviceMutation.id != token_id,
            models.InstanceDeviceMutation.kind.in_(pvs_contract.SHARES)).all():
        request = jsonutils.loads(row.request)
        if request['mapping']['share_id'] != share_id:
            continue
        phases = jsonutils.loads(row.phases)
        if any(p['state'] in ('DISPATCHED', 'UNKNOWN')
               for p in phases.values()):
            unsettled.append(row.id)
    return dict(
        mappings=sorted(
            (pvs_contract.mapping_value(m) for m in mappings),
            key=lambda m: m['uuid']),
        unsettled=sorted(
            set(unsettled)))


def _check_share_references(context, record, instance):
    args = record['phases']['compute_share_deny']['intent']['arguments']
    expected = args['references']
    current = share_references(
        context,
        args['mapping']['share_id'],
        record['id'],
        args['mapping']['uuid'])
    if current != expected or current['unsettled']:
        common.conflict()
    qualification = args['qualification']
    if not current['mappings'] and (qualification is None or
            qualification['host'] != instance.host or
            qualification['node'] != instance.node or
            qualification['compute_id'] != instance.compute_id):
        common.conflict()


def write_lifecycle_mount_status(context, instance, intent, result):
    """Locked typed subwriter for the later durable lifecycle parent.

    No RPC/public entrypoint or standalone grant. The lifecycle writer must
    already hold its exact grant and instance barrier, and persist its child
    receipt in this SAME transaction. Call only after full parent completion
    proves the intended active/inactive share lifecycle state, not on mount
    availability alone. Task5b/5e own that durable construction/dispatch.
    """
    from nova.virt.libvirt import share_mount
    share_mount.validate_result(intent, result)
    if (instance.uuid != intent['instance_uuid'] or instance.host !=
            intent['host'] or not context.session.in_transaction()):
        common.conflict()
    row = context.session.query(
        models.ShareMapping).filter_by(
        uuid=intent['mapping_uuid'],
        instance_uuid=instance.uuid).populate_existing().first()
    if row is None or pvs_contract.mapping_value(
            row) != intent['mapping_before']:
        common.conflict()
    row.status = 'active' if intent['action'] == 'mount' else 'inactive'
    context.session.flush()
    return pvs_contract.mapping_value(row)
