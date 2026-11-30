# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite cross-cell observations; not lifetime authority or writer fencing."""
from nova import exception, objects
from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_wire as wire
from nova.compute import ordinary_nvme_readiness as receiving
from nova.db.main import share_reservations


def _route(context, host):
    return receiving.mapped_context(context, host)


def _instance(value):
    return tuple(getattr(value, name) for name in (
        'id', 'uuid', 'project_id', 'host', 'node', 'compute_id', 'task_state'))


def _bdms(values):
    if len(values) > 4096:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # Private current comparison only. Neither raw CI nor a CI hash leaves the
    # conductor or becomes a new source-ownership claim.
    return tuple(tuple(getattr(value, name) for name in (
        'id', 'uuid', 'instance_uuid', 'source_type', 'destination_type',
        'volume_id', 'attachment_id', 'connection_info'))
        for value in sorted(values, key=lambda bdm: bdm.id))


def _mapping(context, instance, cell):
    mapping = objects.InstanceMapping.get_by_instance_uuid(context.elevated(), instance.uuid)
    if mapping.cell_mapping.uuid != cell.uuid or mapping.project_id != instance.project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()


def _begin(context, instance, selected, selection, future_target=None):
    common.uuid(instance.uuid); common.identity(instance.project_id)
    if not context.is_admin and context.project_id != instance.project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if type(selected) is not objects.Migration or type(selection) is not objects.Selection:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(selected.uuid)
    source_context, source_cell = _route(context, selected.source_compute)
    target_context, target_cell = _route(context, selection.service_host)
    if source_cell.uuid == target_cell.uuid or selection.cell_uuid != target_cell.uuid:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    _mapping(context, instance, source_cell)
    # Actual source engine, not a caller annotation or copied target integer ID.
    verified, unused_engine = share_reservations._serving_host(
        context.elevated(), selected.source_compute, source_cell.uuid)
    target_verified, unused_target_engine = share_reservations._serving_host(
        target_context.elevated(), selection.service_host, target_cell.uuid)
    if future_target is not None:
        share_reservations._serving_host(
            future_target.elevated(), selection.service_host, target_cell.uuid)
        receiving.require_transport(future_target, target_cell)
    fresh = objects.Migration.get_by_uuid(verified, selected.uuid)
    current = objects.Instance.get_by_uuid(verified, instance.uuid)
    if (receiving._cold_identity(fresh) != receiving._cold_identity(selected) or
            fresh.instance_uuid != instance.uuid or fresh.project_id not in (None, instance.project_id) or
            fresh.migration_type not in ('resize', 'migration') or fresh.status != 'pre-migrating' or
            _instance(current) != _instance(instance) or current.task_state != 'resize_prep' or
            current.host != fresh.source_compute or current.node != fresh.source_node):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    source_node = receiving._node(verified, fresh.source_compute, fresh.source_node)
    target_node = receiving._node(target_verified, selection.service_host, selection.nodename)
    if current.compute_id not in (None, source_node.id):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    try:
        objects.Instance.get_by_uuid(target_verified, instance.uuid)
    except exception.InstanceNotFound:
        pass
    else:
        raise exception.OrdinaryNVMeConsumerIncomplete()  # no target-copy adoption
    bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(verified, instance.uuid)
    nodes = tuple((node.host, node.hypervisor_hostname, node.id, node.uuid)
                  for node in (source_node, target_node))
    routes = ((source_context, source_cell, source_node.host),
              (target_context, target_cell, target_node.host))
    snapshot = (receiving._cold_identity(fresh), _instance(current), _bdms(bdms), nodes,
                receiving.route_identity(source_cell), receiving.route_identity(target_cell))
    return routes, bdms, snapshot


def _observe(rpc, instance, routes, bdm_sets):
    for context, cell, host in routes:
        result = rpc.query_ordinary_nvme_instance(context, host, 1,
            instance.uuid, instance.project_id, cell.uuid)
        if result['pending']:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        # The actual responding profile precedes any Libvirt-specific CI
        # classification. Other drivers do not advertise a Libvirt capability.
        if result['profile'] == 'libvirt' and any(receiving.potential(bdms) for bdms in bdm_sets):
            wire.Transport(rpc).require_ordinary_nvme_contract(context, host, cell.uuid, 1)


def begin(context, instance, migration, selection, rpc, *, future_target=None):
    try:
        routes, bdms, before = _begin(context, instance, migration, selection, future_target)
        _observe(rpc, instance, routes, (bdms,))
        unused_routes, unused_bdms, after = _begin(context, instance, migration, selection, future_target)
        if before != after:
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def _shared(migration):
    return tuple(getattr(migration, field) for field in (
        'uuid', 'instance_uuid', 'project_id', 'migration_type', 'source_compute',
        'source_node', 'old_instance_type_id', 'new_instance_type_id', 'cross_cell_move'))


def _prep_dest(context, instance, selected, selection):
    common.uuid(instance.uuid); common.identity(instance.project_id)
    if not context.is_admin and context.project_id != instance.project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if type(selected) is not objects.Migration or type(selection) is not objects.Selection:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(selected.uuid)
    source_context, source_cell = _route(context, selected.source_compute)
    target_context, target_cell = _route(context, selection.service_host)
    if source_cell.uuid == target_cell.uuid or selection.cell_uuid != target_cell.uuid:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    _mapping(context, instance, source_cell)
    verified, unused_engine = share_reservations._serving_host(
        context.elevated(), selection.service_host, target_cell.uuid)
    source_verified, unused_source_engine = share_reservations._serving_host(
        source_context.elevated(), selected.source_compute, source_cell.uuid)
    receiving.require_transport(context, target_cell)
    source_migration = objects.Migration.get_by_uuid(source_verified, selected.uuid)
    target_migration = objects.Migration.get_by_uuid(verified, selected.uuid)
    source = objects.Instance.get_by_uuid(source_verified, instance.uuid)
    target = objects.Instance.get_by_uuid(verified, instance.uuid)
    if (receiving._cold_identity(target_migration) != receiving._cold_identity(selected) or
            _shared(source_migration) != _shared(target_migration) or
            source_migration.instance_uuid != instance.uuid or
            source_migration.project_id not in (None, instance.project_id) or
            source_migration.migration_type not in ('resize', 'migration') or
            not source_migration.cross_cell_move or
            source_migration.status != 'pre-migrating' or target_migration.status != 'pre-migrating' or
            source.project_id != instance.project_id or _instance(target) != _instance(instance) or
            source.task_state != 'resize_prep' or target.task_state != 'resize_prep' or
            any(row.host != source_migration.source_compute or row.node != source_migration.source_node
                for row in (source, target))):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    source_node = receiving._node(source_verified, source_migration.source_compute,
                                  source_migration.source_node)
    target_node = receiving._node(verified, selection.service_host, selection.nodename)
    if source.compute_id not in (None, source_node.id):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # target.compute_id was copied from source. Never resolve it in target DB
    # or compare it with the selected target's cell-local integer identifier.
    bdm_sets = tuple(objects.BlockDeviceMappingList.get_by_instance_uuid(ctx.elevated(), instance.uuid)
                     for ctx in (source_verified, verified))
    nodes = tuple((node.host, node.hypervisor_hostname, node.id, node.uuid)
                  for node in (source_node, target_node))
    snapshot = (receiving._cold_identity(source_migration), receiving._cold_identity(target_migration),
                _instance(source), _instance(target), tuple(_bdms(values) for values in bdm_sets),
                nodes, receiving.route_identity(source_cell), receiving.route_identity(target_cell))
    routes = ((source_context, source_cell, source_node.host),
              (target_context, target_cell, target_node.host))
    return routes, bdm_sets, snapshot


def prep_dest(context, instance, migration, selection, rpc):
    try:
        routes, bdm_sets, before = _prep_dest(context, instance, migration, selection)
        _observe(rpc, instance, routes, bdm_sets)
        unused_routes, unused_bdms, after = _prep_dest(context, instance, migration, selection)
        if before != after:
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def _claimed(context, instance, selected, phase, source_instance=None):
    if phase not in ('prep_source', 'finish_dest', 'confirm', 'revert'):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(instance.uuid); common.identity(instance.project_id)
    if not context.is_admin and context.project_id != instance.project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if type(selected) is not objects.Migration:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(selected.uuid)
    source_context, source_cell = _route(context, selected.source_compute)
    target_context, target_cell = _route(context, selected.dest_compute)
    if source_cell.uuid == target_cell.uuid:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    moved = phase in ('confirm', 'revert')
    _mapping(context, instance, target_cell if moved else source_cell)
    source_context, unused_source_engine = share_reservations._serving_host(
        (context if phase == 'prep_source' else source_context).elevated(),
        selected.source_compute, source_cell.uuid)
    target_context, unused_target_engine = share_reservations._serving_host(
        (context if phase != 'prep_source' else target_context).elevated(),
        selected.dest_compute, target_cell.uuid)
    receiving.require_transport(context, source_cell if phase == 'prep_source' else target_cell)
    source_migration = objects.Migration.get_by_uuid(source_context, selected.uuid)
    target_migration = objects.Migration.get_by_uuid(target_context, selected.uuid)
    source = objects.Instance.get_by_uuid(source_context, instance.uuid)
    target = objects.Instance.get_by_uuid(target_context, instance.uuid)
    if phase == 'finish_dest':
        # The source RPC advances DB task_state on a serialized copy; parent
        # retains its previously saved resize_migrating object. Compare stable
        # identity only here; the fresh source row's phase is checked below.
        identity_fields = ('id', 'uuid', 'project_id', 'host', 'node', 'compute_id')
        if (type(source_instance) is not objects.Instance or
                tuple(getattr(source_instance, name) for name in identity_fields) !=
                tuple(getattr(source, name) for name in identity_fields)):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        # This object is used later for EventReporter and source hide/save.
        # Qualifying an independently reconstructed reader cannot bind it.
        share_reservations._serving_host(
            source_instance._context.elevated(), selected.source_compute, source_cell.uuid)
        receiving.require_transport(source_instance._context, source_cell)
    current_migration = source_migration if phase == 'prep_source' else target_migration
    current_instance = source if phase == 'prep_source' else target
    source_status = 'pre-migrating' if phase == 'prep_source' else 'post-migrating'
    source_task = 'resize_prep' if phase == 'prep_source' else 'resize_migrated'
    target_status = {'prep_source': ('pre-migrating',), 'finish_dest': ('pre-migrating',),
                     'confirm': ('finished', 'confirming'), 'revert': ('reverting',)}[phase]
    target_tasks = {'prep_source': ('resize_prep',), 'finish_dest': ('resize_prep',),
                    'confirm': (None, 'deleting', 'soft-deleting'), 'revert': ('resize_reverting',)}[phase]
    target_host = target_migration.dest_compute if moved else source_migration.source_compute
    target_name = target_migration.dest_node if moved else source_migration.source_node
    if (receiving._cold_identity(current_migration) != receiving._cold_identity(selected) or
            _shared(source_migration) != _shared(target_migration) or
            source_migration.instance_uuid != instance.uuid or
            source_migration.project_id not in (None, instance.project_id) or
            not source_migration.cross_cell_move or
            source_migration.migration_type not in ('resize', 'migration') or
            source_migration.status != source_status or target_migration.status not in target_status or
            source_migration.dest_compute != target_migration.dest_compute or
            source_migration.dest_node != target_migration.dest_node or
            _instance(current_instance) != _instance(instance) or
            source.project_id != instance.project_id or target.project_id != instance.project_id or
            source.task_state != source_task or target.task_state not in target_tasks or
            source.host != source_migration.source_compute or source.node != source_migration.source_node or
            target.host != target_host or target.node != target_name):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    source_node = receiving._node(source_context, source_migration.source_compute, source_migration.source_node)
    target_node = receiving._node(target_context, target_migration.dest_compute, target_migration.dest_node)
    if (source.compute_id not in (None, source_node.id) or target_migration.dest_compute_id != target_node.id or
            moved and target.compute_id != target_node.id):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # Source migration does not receive the target cell's dest_compute_id.
    # The target instance also still carries the foreign copied source ID.
    bdm_sets = tuple(objects.BlockDeviceMappingList.get_by_instance_uuid(ctx, instance.uuid)
                     for ctx in (source_context, target_context))
    nodes = tuple((node.host, node.hypervisor_hostname, node.id, node.uuid)
                  for node in (source_node, target_node))
    snapshot = (receiving._cold_identity(source_migration), receiving._cold_identity(target_migration),
                _instance(source), _instance(target), tuple(_bdms(values) for values in bdm_sets),
                nodes, receiving.route_identity(source_cell), receiving.route_identity(target_cell))
    routes = ((source_context, source_cell, source_node.host),
              (target_context, target_cell, target_node.host))
    return routes, bdm_sets, snapshot


def _claimed_check(context, instance, migration, rpc, phase, source_instance=None):
    try:
        routes, bdm_sets, before = _claimed(context, instance, migration, phase, source_instance)
        _observe(rpc, instance, routes, bdm_sets)
        unused_routes, unused_bdms, after = _claimed(context, instance, migration, phase, source_instance)
        if before != after:
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def prep_source(context, instance, migration, rpc):
    return _claimed_check(context, instance, migration, rpc, 'prep_source')


def finish_dest(context, instance, migration, rpc, source_instance):
    return _claimed_check(context, instance, migration, rpc, 'finish_dest', source_instance)


def confirm(context, instance, migration, rpc):
    return _claimed_check(context, instance, migration, rpc, 'confirm')


def revert(context, instance, migration, rpc):
    return _claimed_check(context, instance, migration, rpc, 'revert')


def _finish_revert(context, instance, selected, target_context):
    common.uuid(instance.uuid); common.identity(instance.project_id)
    if not context.is_admin and context.project_id != instance.project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if type(selected) is not objects.Migration:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(selected.uuid)
    source_route, source_cell = _route(context, selected.source_compute)
    target_route, target_cell = _route(context, selected.dest_compute)
    if source_cell.uuid == target_cell.uuid:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    _mapping(context, instance, source_cell)
    source_verified, unused_source_engine = share_reservations._serving_host(
        context.elevated(), selected.source_compute, source_cell.uuid)
    target_verified, unused_target_engine = share_reservations._serving_host(
        target_context.elevated(), selected.dest_compute, target_cell.uuid)
    receiving.require_transport(context, source_cell)
    receiving.require_transport(target_context, target_cell)
    current = objects.Instance.get_by_uuid(source_verified, instance.uuid)
    fresh = objects.Migration.get_by_uuid(source_verified, selected.uuid)
    if (receiving._cold_identity(fresh) != receiving._cold_identity(selected) or
            _instance(current) != _instance(instance) or current.project_id != instance.project_id or
            fresh.instance_uuid != instance.uuid or fresh.project_id not in (None, instance.project_id) or
            not fresh.cross_cell_move or fresh.migration_type not in ('resize', 'migration') or
            fresh.status != 'reverting' or current.task_state != 'resize_reverting' or
            current.host != fresh.source_compute or current.node != fresh.source_node):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    source_node = receiving._node(source_verified, fresh.source_compute, fresh.source_node)
    target_node = receiving._node(target_verified, fresh.dest_compute, fresh.dest_node)
    if current.compute_id not in (None, source_node.id):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # Target hard-delete removed Instance, BDM and Migration, not independent
    # pending journals/local quarantine. Both probes below remain mandatory.
    try:
        objects.Instance.get_by_uuid(target_verified, instance.uuid)
    except exception.InstanceNotFound:
        pass
    else:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(source_verified, instance.uuid)
    snapshot = (receiving._cold_identity(fresh), _instance(current), _bdms(bdms),
                tuple((node.host, node.hypervisor_hostname, node.id, node.uuid)
                      for node in (source_node, target_node)),
                receiving.route_identity(source_cell), receiving.route_identity(target_cell))
    routes = ((source_route, source_cell, source_node.host), (target_route, target_cell, target_node.host))
    return routes, (bdms,), snapshot


def finish_revert(context, instance, migration, target_context, rpc):
    try:
        routes, bdms, before = _finish_revert(context, instance, migration, target_context)
        _observe(rpc, instance, routes, bdms)
        unused_routes, unused_bdms, after = _finish_revert(context, instance, migration, target_context)
        if before != after:
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None
