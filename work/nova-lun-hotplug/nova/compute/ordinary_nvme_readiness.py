# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite same-cell live prerequisites; no native grant or old-writer fence."""
from oslo_serialization import jsonutils

from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_wire as wire
from nova.compute import ordinary_md_runtime as runtime
from nova import exception, objects

PROBE_RPC_VERSION = '6.14'


def _transport_identity(value):
    from oslo_messaging import transport
    if (type(value) is not transport.TransportURL or
            type(value.transport) is not str or
            value.virtual_host is not None and type(value.virtual_host) is not str or
            type(value.hosts) is not list or len(value.hosts) > 256 or
            type(value.query) is not dict or len(value.query) > 256 or
            any(type(key) is not str or type(item) is not str for key, item in value.query.items())):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    hosts = []
    for host in value.hosts:
        if (type(host) is not transport.TransportHost or
                any(item is not None and type(item) is not str
                    for item in (host.hostname, host.username, host.password)) or
                host.port is not None and type(host.port) is not int):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        hosts.append((host.hostname, host.port, host.username, host.password))
    # Private comparison only: these values can contain credentials. Never
    # persist, serialize, log, repr or hash this tuple. URL.__eq__ omits query.
    return value.transport, value.virtual_host, tuple(hosts), tuple(sorted(value.query.items()))


def require_transport(context, cell):
    from oslo_messaging import transport
    import nova.conf
    if (type(cell.transport_url) is not str or not cell.transport_url.strip() or
            len(cell.transport_url) > 65536 or
            type(context.mq_connection) is not transport.RPCTransport):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    expected = transport.TransportURL.parse(nova.conf.CONF, cell.transport_url)
    if _transport_identity(context.mq_connection._driver._url) != _transport_identity(expected):
        raise exception.OrdinaryNVMeConsumerIncomplete()


def route_identity(cell):
    # Short-lived private before/after evidence, never part of the public probe.
    if (type(cell.database_connection) is not str or not cell.database_connection.strip() or
            type(cell.transport_url) is not str or not cell.transport_url.strip()):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    return cell.uuid, cell.database_connection, cell.transport_url


def mapped_context(context, host):
    from nova import context as nova_context
    common.identity(host)
    cell = objects.HostMapping.get_by_host(context.elevated(), host).cell_mapping
    common.uuid(cell.uuid)
    if cell.uuid == objects.CellMapping.CELL0_UUID:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    route_identity(cell)
    targeted = nova_context.RequestContext.from_dict(context.to_dict())
    nova_context.set_target_cell(targeted, cell)
    require_transport(targeted, cell)
    return targeted, cell


def instance_request(context, host, version, instance_uuid, project_id, cell_uuid):
    try:
        common.identity(host); common.uuid(instance_uuid)
        common.identity(project_id); common.uuid(cell_uuid)
        if (type(version) is not int or version != 1 or
                not context.is_admin and context.project_id != project_id or
                getattr(context, 'cell_uuid', None) not in (None, cell_uuid)):
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def instance_reply(value, host, instance_uuid, project_id, cell_uuid):
    try:
        common.exact(value, ('version', 'host', 'cell_uuid', 'instance_uuid',
                             'project_id', 'profile', 'pending'))
        if (type(value['version']) is not int or value['version'] != 1 or
                value['host'] != host or value['cell_uuid'] != cell_uuid or
                value['instance_uuid'] != instance_uuid or value['project_id'] != project_id or
                value['profile'] not in ('libvirt', 'other') or type(value['pending']) is not bool):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        return dict(value)
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def query_instance(compute, context, version, instance_uuid, project_id, cell_uuid):
    """Read current exclusion even when this cell has no Instance row.

    This reports the responding process profile, not remote writer fencing or
    permission to execute. The caller separately validates migration routing.
    """
    from nova.virt.libvirt import driver
    try:
        instance_request(context, compute.host, version, instance_uuid, project_id, cell_uuid)
        local_pending = runtime.STATE.pending_instance(compute.host, instance_uuid)
        value = objects.InstanceDeviceMutation.ordinary_nvme_pending(
            context.elevated(), compute.host, instance_uuid, cell_uuid)
        common.exact(value, ('version', 'host', 'cell_uuid', 'instance_uuid', 'pending'))
        if (type(value['version']) is not int or value['version'] != 1 or
                value['host'] != compute.host or value['cell_uuid'] != cell_uuid or
                value['instance_uuid'] != instance_uuid or type(value['pending']) is not bool):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        return dict(version=1, host=compute.host, cell_uuid=cell_uuid,
            instance_uuid=instance_uuid, project_id=project_id,
            profile='libvirt' if type(compute.driver) is driver.LibvirtDriver else 'other',
            pending=local_pending or value['pending'])
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def potential(bdms):
    from nova.virt.libvirt import driver
    if len(bdms) > 4096:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    for bdm in bdms:
        if not bdm.is_volume:
            continue
        try:
            value = bdm.connection_info
            if not isinstance(value, str) or not value or len(value) > 1048576:
                return True
            ci = jsonutils.loads(value)
        except (AttributeError, TypeError, ValueError):
            return True
        if not isinstance(ci, dict) or ci.get('driver_volume_type') not in driver.VOLUME_DRIVERS:
            return True
        if ci['driver_volume_type'] == 'nvmeof':
            return True
    return False


def _identity(migration):
    return tuple(getattr(migration, name) for name in (
        'id', 'uuid', 'instance_uuid', 'project_id', 'migration_type', 'status',
        'source_compute', 'dest_compute', 'source_node', 'dest_node', 'cross_cell_move'))


def _current(context, instance, selected, local_host, destination, role):
    common.uuid(instance.uuid); common.identity(instance.project_id)
    if not context.is_admin and context.project_id != instance.project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if type(selected) is not objects.Migration or type(selected.id) is not int or selected.id < 1:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(selected.uuid)
    elevated = context.elevated()
    fresh = objects.Migration.get_by_id_and_instance(elevated, selected.id, instance.uuid)
    current = objects.Instance.get_by_uuid(elevated, instance.uuid)
    if (_identity(fresh) != _identity(selected) or fresh.migration_type != 'live-migration' or
            fresh.status != 'preparing' or fresh.cross_cell_move or
            fresh.instance_uuid != instance.uuid or current.project_id != instance.project_id or
            fresh.project_id not in (None, current.project_id) or
            current.host != fresh.source_compute or instance.host != current.host or
            current.node != fresh.source_node or instance.node != current.node or
            current.task_state != 'migrating' or instance.task_state != current.task_state):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.identity(fresh.source_compute); common.identity(fresh.dest_compute)
    common.identity(fresh.source_node); common.identity(fresh.dest_node)
    if (fresh.source_compute == fresh.dest_compute or
            role == 'source' and (fresh.source_compute != local_host or fresh.dest_compute != destination) or
            role == 'target' and fresh.dest_compute != local_host or role not in ('source', 'target')):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    return fresh



def _prior(context, host, instance):
    common.uuid(instance.uuid); common.identity(instance.project_id)
    if not context.is_admin and context.project_id != instance.project_id:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if runtime.STATE.pending_instance(host, instance.uuid):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    captured = getattr(context, 'cell_uuid', None)
    value = objects.InstanceDeviceMutation.ordinary_nvme_pending(
        context.elevated(), host, instance.uuid, captured)
    common.exact(value, ('version', 'host', 'cell_uuid', 'instance_uuid', 'pending'))
    common.uuid(value['cell_uuid'])
    if (type(value['version']) is not int or value['version'] != 1 or
            value['host'] != host or value['instance_uuid'] != instance.uuid or
            captured not in (None, value['cell_uuid']) or
            type(value['pending']) is not bool or value['pending']):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    return value['cell_uuid']


def local(compute, context, instance, bdms=None):
    """Observe this actual receiver before its existing unscoped effects.

    The caller supplies its original request context. Current BDMs select a
    conservative compatibility check; they do not prove historical source CI.
    """
    return _local(compute, context, instance, bdms, new_connection=False)


def local_swap(compute, context, instance, bdm):
    # The actual swap caller has not obtained the new connection yet. Its old
    # BDM cannot establish that the prospective new consumer is non-NVMe.
    return _local(compute, context, instance, [bdm], new_connection=True)


def _local(compute, context, instance, bdms, *, new_connection):
    from nova.virt.libvirt import driver
    if type(compute.driver) is not driver.LibvirtDriver:
        return None
    try:
        cell = _prior(context, compute.host, instance)
        if bdms is None:
            bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
                context.elevated(), instance.uuid)
        if not new_connection and not potential(bdms):
            return None
        value = wire.qualify(compute, context, 'ordinary_nvme', 1)
        if value['cell_uuid'] != cell:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        return value
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def live(compute, context, instance, migration, bdms, *, role, destination=None):
    from nova.virt.libvirt import driver
    if type(compute.driver) is not driver.LibvirtDriver:
        return None
    try:
        # Prior uncertainty survives current protocol changes and restart.
        cell = _prior(context, compute.host, instance)
        if not potential(bdms):
            return None
        fresh = _current(context, instance, migration, compute.host, destination, role)
        elevated = context.elevated()
        local = wire.qualify(compute, context, 'ordinary_nvme', 1)
        if local['cell_uuid'] != cell:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        for host in (fresh.source_compute, fresh.dest_compute):
            mapping = objects.HostMapping.get_by_host(elevated, host)
            if mapping.cell_mapping.uuid != local['cell_uuid']:
                raise exception.OrdinaryNVMeConsumerIncomplete()
        peer = fresh.dest_compute if role == 'source' else fresh.source_compute
        wire.Transport(compute.compute_rpcapi).require_ordinary_nvme_contract(
            context, peer, local['cell_uuid'], 1)
        # Compatibility observations are not a CAS; detect observed drift but
        # never describe this read sequence as effect ownership or fencing.
        return _current(context, instance, fresh, compute.host, destination, role)
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


_COLD = {
    'prep': (('pre-migrating',), 'resize_prep', 'source', 'dest'),
    'resize': (('pre-migrating',), 'resize_prep', 'source', 'source'),
    'finish': (('post-migrating',), 'resize_migrated', 'dest', 'dest'),
    'confirm': (('finished', 'confirming'), None, 'dest', 'source'),
    'revert': (('reverting',), 'resize_reverting', 'dest', 'dest'),
    'finish_revert': (('reverting',), 'resize_reverting', 'dest', 'source'),
}


def _cold_identity(migration):
    return _identity(migration) + tuple(getattr(migration, field) for field in
        ('old_instance_type_id', 'new_instance_type_id', 'dest_compute_id'))


def _node(context, host, name):
    common.identity(host); common.identity(name)
    node = objects.ComputeNode.get_by_host_and_nodename(context, host, name)
    if (node.host != host or node.hypervisor_hostname != name or
            type(node.id) is not int or node.id < 1):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(node.uuid)
    return node


def _cold_current(context, instance, selected, local_host, phase, node):
    if phase not in _COLD or type(selected) is not objects.Migration:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if type(selected.id) is not int or selected.id < 1:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(selected.uuid)
    elevated = context.elevated()
    fresh = objects.Migration.get_by_id_and_instance(elevated, selected.id, instance.uuid)
    current = objects.Instance.get_by_uuid(elevated, instance.uuid)
    statuses, task, current_side, local_side = _COLD[phase]
    tasks = (None, 'deleting', 'soft-deleting') if phase == 'confirm' else (task,)
    if (_cold_identity(fresh) != _cold_identity(selected) or
            fresh.migration_type not in ('resize', 'migration') or fresh.cross_cell_move or
            fresh.status not in statuses or fresh.instance_uuid != instance.uuid or
            current.project_id != instance.project_id or
            fresh.project_id not in (None, current.project_id) or
            current.task_state not in tasks or instance.task_state != current.task_state or
            current.host != instance.host or current.node != instance.node):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    source = _node(elevated, fresh.source_compute, fresh.source_node)
    # Before resize_claim the selected target is the receiver+node, not a
    # destination left over in the migration by an earlier scheduling attempt.
    target = (_node(elevated, local_host, node) if phase == 'prep' else
              _node(elevated, fresh.dest_compute, fresh.dest_node))
    actual = source if current_side == 'source' else target
    local = source if local_side == 'source' else target
    if (current.host != actual.host or current.node != actual.hypervisor_hostname or
            current.compute_id not in (None, actual.id) or local.host != local_host or
            phase != 'prep' and fresh.dest_compute_id not in (None, target.id)):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    return fresh, tuple((value.host, value.hypervisor_hostname, value.id, value.uuid)
                        for value in (source, target))


def cold(compute, context, instance, migration, *, phase, node=None):
    from nova.virt.libvirt import driver
    if type(compute.driver) is not driver.LibvirtDriver:
        return None
    try:
        cell = _prior(context, compute.host, instance)
        bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(context.elevated(), instance.uuid)
        if not potential(bdms):
            return None
        fresh, nodes = _cold_current(context, instance, migration, compute.host, phase, node)
        local = wire.qualify(compute, context, 'ordinary_nvme', 1)
        if local['cell_uuid'] != cell:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        for host in sorted({value[0] for value in nodes}):
            mapping = objects.HostMapping.get_by_host(context.elevated(), host)
            if mapping.cell_mapping.uuid != cell:
                raise exception.OrdinaryNVMeConsumerIncomplete()
            if host != compute.host:
                wire.Transport(compute.compute_rpcapi).require_ordinary_nvme_contract(context, host, cell, 1)
        repeated, repeated_nodes = _cold_current(context, instance, fresh, compute.host, phase, node)
        if repeated_nodes != nodes:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        return repeated
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


_CROSSCELL_RECEIVING = {
    # status, task, current instance location, actual receiving side
    'prep_dest': ('pre-migrating', 'resize_prep', 'source', 'dest'),
    'prep_source': ('pre-migrating', 'resize_migrating', 'source', 'source'),
    'finish_dest': ('pre-migrating', 'resize_migrated', 'source', 'dest'),
    'confirm_source': ('post-migrating', 'resize_migrated', 'source', 'source'),
    'revert_dest': ('reverting', 'resize_reverting', 'dest', 'dest'),
    'finish_revert_source': ('reverting', 'resize_reverting', 'source', 'source'),
}


def _crosscell_current(compute, context, instance, selected, nodename, cell, phase):
    if phase not in _CROSSCELL_RECEIVING:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    status, task, instance_side, receiver_side = _CROSSCELL_RECEIVING[phase]
    if type(selected) is not objects.Migration or type(selected.id) is not int or selected.id < 1:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    common.uuid(selected.uuid)
    elevated = context.elevated()
    fresh = objects.Migration.get_by_id_and_instance(elevated, selected.id, instance.uuid)
    current = objects.Instance.get_by_uuid(elevated, instance.uuid)
    fields = ('id', 'uuid', 'project_id', 'host', 'node', 'compute_id', 'task_state')
    received = tuple(getattr(instance, field) for field in fields)
    observed = tuple(getattr(current, field) for field in fields)
    if (_cold_identity(fresh) != _cold_identity(selected) or not fresh.cross_cell_move or
            fresh.migration_type not in ('resize', 'migration') or fresh.status != status or
            fresh.instance_uuid != instance.uuid or fresh.project_id not in (None, instance.project_id) or
            observed != received or current.project_id != instance.project_id or current.task_state != task or
            current.host != getattr(fresh, instance_side + '_compute') or
            current.node != getattr(fresh, instance_side + '_node')):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if phase == 'prep_dest':
        # Selection precedes the target claim. No source-origin integer ID in
        # this copy identifies the selected local node.
        if compute.host == fresh.source_compute:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        node_name = nodename
    else:
        if compute.host != getattr(fresh, receiver_side + '_compute'):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        node_name = getattr(fresh, receiver_side + '_node')
    node = _node(elevated, compute.host, node_name)
    if (receiver_side == instance_side and current.compute_id not in (None, node.id) or
            phase in ('finish_dest', 'revert_dest') and fresh.dest_compute_id != node.id):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    peer_host = fresh.dest_compute if receiver_side == 'source' else fresh.source_compute
    common.identity(peer_host)
    if receiver_side == 'source':
        common.identity(fresh.dest_node)
    local_context, local_cell = mapped_context(context, compute.host)
    peer_context, peer_cell = mapped_context(context, peer_host)
    if local_cell.uuid != cell or peer_cell.uuid == cell:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(elevated, instance.uuid)
    if len(bdms) > 4096:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    # Private before/after comparison; raw CI and route addresses never leave
    # this owner thread or become new proof of historical source ownership.
    bindings = tuple(tuple(getattr(bdm, field) for field in (
        'id', 'uuid', 'instance_uuid', 'source_type', 'destination_type',
        'volume_id', 'attachment_id', 'connection_info'))
        for bdm in sorted(bdms, key=lambda value: value.id))
    snapshot = (_cold_identity(fresh), observed, bindings,
                (node.host, node.hypervisor_hostname, node.id, node.uuid),
                route_identity(local_cell), route_identity(peer_cell))
    return peer_host, bdms, peer_context, peer_cell, snapshot


def _crosscell_receive(compute, context, instance, migration, nodename, phase):
    from nova.virt.libvirt import driver
    try:
        # Unlike the local-only helper, cross-cell receivers preserve matching
        # uncertainty even when the responding driver profile has changed.
        cell = _prior(context, compute.host, instance)
        peer_host, bdms, peer_context, peer_cell, before = _crosscell_current(
            compute, context, instance, migration, nodename, cell, phase)
        reply = compute.compute_rpcapi.query_ordinary_nvme_instance(
            peer_context, peer_host, 1, instance.uuid, instance.project_id, peer_cell.uuid)
        reply = instance_reply(reply, peer_host, instance.uuid, instance.project_id, peer_cell.uuid)
        if reply['pending']:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        local_libvirt = type(compute.driver) is driver.LibvirtDriver
        if (local_libvirt or reply['profile'] == 'libvirt') and potential(bdms):
            if local_libvirt:
                value = wire.qualify(compute, context.elevated(), 'ordinary_nvme', 1)
                if value['cell_uuid'] != cell:
                    raise exception.OrdinaryNVMeConsumerIncomplete()
            if reply['profile'] == 'libvirt':
                wire.Transport(compute.compute_rpcapi).require_ordinary_nvme_contract(
                    peer_context, peer_host, peer_cell.uuid, 1)
        if _prior(context, compute.host, instance) != cell:
            raise exception.OrdinaryNVMeConsumerIncomplete()
        after = _crosscell_current(compute, context, instance, migration, nodename, cell, phase)[-1]
        if before != after:
            raise exception.OrdinaryNVMeConsumerIncomplete()
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None


def crosscell_prep_dest(compute, context, instance, migration, nodename):
    return _crosscell_receive(compute, context, instance, migration, nodename, 'prep_dest')


def crosscell_prep_source(compute, context, instance, migration):
    return _crosscell_receive(compute, context, instance, migration, None, 'prep_source')


def crosscell_finish_dest(compute, context, instance, migration):
    return _crosscell_receive(compute, context, instance, migration, None, 'finish_dest')


def crosscell_confirm_source(compute, context, instance, migration):
    return _crosscell_receive(compute, context, instance, migration, None, 'confirm_source')


def crosscell_revert_dest(compute, context, instance, migration):
    return _crosscell_receive(compute, context, instance, migration, None, 'revert_dest')


def crosscell_finish_revert_source(compute, context, instance, migration):
    return _crosscell_receive(compute, context, instance, migration, None, 'finish_revert_source')
