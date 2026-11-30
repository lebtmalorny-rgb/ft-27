# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Read-only destination qualification under a fixed admitted lifecycle."""
import copy
from dataclasses import dataclass

from nova.compute import device_mutation
from nova.compute import lun_startup
from nova.compute import storage_contract

from nova import context as nova_context
from nova import exception
from nova import objects

TRAIT = 'CUSTOM_NOVA_LUN_TARGET_V1'
ACTIONS = frozenset(('cold_migrate', 'live_migrate', 'evacuate', 'unshelve'))
RPC_VERSION = '6.14'
SERVICE_VERSION = 82
SCHEDULER_RPC_VERSION = '4.6'


@dataclass(frozen=True)
class PreparedVolumes:
    """Protected destination stage, explicitly not LibvirtLiveMigrateData.

    This cannot be returned by the legacy pre_live_migration RPC as successful
    migration preparation. The later producer must consume current confirmed
    receipts and complete its independently owned native continuation first.
    """
    token_id: str
    revision: int
    target: dict
    bdms: tuple


class OffloadedUnshelveSession(lun_startup.Session):
    """Conductor source authority; native work needs target delegation."""

    def native(self, *args, **kwargs):
        raise exception.DeviceMutationConflict()


def offloaded_unshelve(context, instance_uuid, conductor_host):
    import nova.conf
    from oslo_utils import uuidutils

    mapping = objects.InstanceMapping.get_by_instance_uuid(
        context, instance_uuid)
    cell = mapping.cell_mapping
    if cell is None or cell.uuid == objects.CellMapping.CELL0_UUID:
        raise exception.DeviceMutationConflict()
    with nova_context.target_cell(context, cell) as cctxt:
        instance = objects.Instance.get_by_uuid(cctxt, instance_uuid)
        session = object.__new__(OffloadedUnshelveSession)
        session.context = cctxt
        session.record = objects.InstanceDeviceMutation.unshelve_admit(
            cctxt, uuidutils.generate_uuid(), instance_uuid,
            instance.project_id,
            conductor_host, lun_startup.EXECUTOR, cell.uuid,
            nova.conf.CONF.compute.device_mutation_enabled)
        session.owner = (device_mutation.owner(session.record)
                         if session.record else None)
        return session


def canonical_proposal(value):
    """Normalize only the fixed Flavor/ImageMeta transport envelope.

    NovaObjectSerializer reconstructs embedded primitives in both directions.
    Durable proposal equality remains over complete, versioned primitives.
    """
    if not isinstance(value, dict) or set(value) != {'flavor', 'image'}:
        raise exception.DeviceMutationConflict()
    result = {}
    for key, cls in (('flavor', objects.Flavor), ('image', objects.ImageMeta)):
        item = value[key]
        if item is None and key == 'image':
            result[key] = None
            continue
        if type(item) is cls:
            item = item.obj_to_primitive()
        if (not isinstance(item, dict) or
                set(item) - {'nova_object.name', 'nova_object.namespace',
                    'nova_object.version', 'nova_object.data',
                    'nova_object.changes'} or
                item.get('nova_object.name') != cls.obj_name() or
                item.get('nova_object.namespace') != 'nova' or
                item.get('nova_object.version') != cls.VERSION or
                not isinstance(item.get('nova_object.data'), dict) or
                set(item['nova_object.data']) - set(cls.fields)):
            raise exception.DeviceMutationConflict()
        changes = item.get('nova_object.changes')
        if changes is not None and (not isinstance(changes, list) or any(
                not isinstance(c,
                    str) or c not in cls.fields for c in changes)):
            raise exception.DeviceMutationConflict()
        result[key] = copy.deepcopy(item)
        if changes is not None:
            result[key]['nova_object.changes'] = sorted(set(changes))
    return result


def proposal(spec):
    return canonical_proposal(dict(flavor=spec.flavor,
        image=spec.image if spec.obj_attr_is_set('image') else None))


def reference(session, spec):
    if session.record['request']['action'] not in ACTIONS:
        raise exception.DeviceMutationConflict()
    if spec.instance_uuid != session.record['instance_uuid']:
        raise exception.DeviceMutationConflict()
    session.record = objects.InstanceDeviceMutation.target_request(
        session.context, session.record['id'], session.record['revision'],
        session.owner, proposal(spec))
    return dict(token_id=session.record['id'],
                revision=session.record['revision'],
                owner=copy.deepcopy(session.owner))


def source(context, instance_uuid, authority):
    """Map through the API DB; revalidate owner/bindings in the source cell.

    Missing mapping, stale token or DB failure is not unmanaged absence.
    This grants compatibility reads only, not connection or source effects.
    """
    if not isinstance(authority, dict) or set(authority) != {
            'token_id', 'revision', 'owner'}:
        raise exception.DeviceMutationConflict()
    mapping = objects.InstanceMapping.get_by_instance_uuid(
        context, instance_uuid)
    cell = mapping.cell_mapping
    if cell is None or cell.uuid == objects.CellMapping.CELL0_UUID:
        raise exception.DeviceMutationConflict()
    with nova_context.target_cell(context, cell) as cctxt:
        record = objects.InstanceDeviceMutation.startup_check(
            cctxt, authority['token_id'], authority['revision'],
            authority['owner'])
        instance = objects.Instance.get_by_uuid(
            cctxt, instance_uuid, expected_attrs=['system_metadata'])
        if (record['instance_uuid'] != instance_uuid or
                record['project_id'] != instance.project_id or
                record['request']['action'] not in ACTIONS or
                not record['request']['topology'] or
                record['request'].get('source_cell_uuid', cell.uuid) !=
                cell.uuid):
            raise exception.DeviceMutationConflict()
    if 'target_request' in record['action_receipts']:
        record['action_receipts']['target_request'] = canonical_proposal(
            record['action_receipts']['target_request'])
    return record, instance, cell


def require_request(context, spec, authority):
    record, instance, cell = source(context, spec.instance_uuid, authority)
    if record['action_receipts'].get('target_request') != proposal(spec):
        raise exception.DeviceMutationConflict()
    spec.root_required.add(TRAIT)
    destination = (spec.requested_destination
                   if spec.obj_attr_is_set('requested_destination') else None)
    if destination is None:
        destination = objects.Destination()
        spec.requested_destination = destination
    if (destination.obj_attr_is_set('cell') and
            destination.cell is not None and
            destination.cell.uuid != cell.uuid):
        raise exception.LunHotplugConflict()
    destination.cell = cell
    return record, instance, cell


def refuse_cross_cell(context, instance_uuid):
    """Fail before the cross-cell task creates or transfers any state."""
    mapping = objects.InstanceMapping.get_by_instance_uuid(
        context, instance_uuid)
    cell = mapping.cell_mapping
    if cell is None or cell.uuid == objects.CellMapping.CELL0_UUID:
        raise exception.LunHotplugConflict()
    with nova_context.target_cell(context, cell) as cctxt:
        try:
            objects.InstanceLunTopology.get_by_instance_uuid(
                cctxt, instance_uuid)
        except exception.LunHotplugNotFound:
            return
    raise exception.LunHotplugUnsupported()


def target_identity(context, source_cell, target, report):
    if not isinstance(target, dict) or set(target) != {
            'host', 'node', 'cell_uuid', 'root_provider_uuid'}:
        raise exception.LunHotplugConflict()
    if target['cell_uuid'] != source_cell.uuid:
        raise exception.LunHotplugConflict()
    mapping = objects.HostMapping.get_by_host(context, target['host'])
    if mapping.cell_mapping.uuid != source_cell.uuid:
        raise exception.LunHotplugConflict()
    with nova_context.target_cell(context, source_cell) as cctxt:
        node = objects.ComputeNode.get_by_host_and_nodename(
            cctxt, target['host'], target['node'])
        service = objects.Service.get_by_host_and_binary(
            cctxt, target['host'], 'nova-compute')
        if (node.uuid != target['root_provider_uuid'] or
                node.host != target['host'] or
                node.hypervisor_hostname != target['node'] or
                (node.service_id is not None and
                 node.service_id != service.id)):
            raise exception.LunHotplugConflict()
        if (service.version < SERVICE_VERSION or service.disabled or
                service.forced_down):
            raise exception.LunHotplugUnsupported()
    provider = report._get_resource_provider(
        context, target['root_provider_uuid'])
    if (not provider or provider['uuid'] != node.uuid or
            provider['root_provider_uuid'] != node.uuid or
            provider['parent_provider_uuid'] is not None or
            provider['name'] != node.hypervisor_hostname):
        raise exception.LunHotplugConflict()
    if TRAIT not in report.get_provider_traits(context, node.uuid).traits:
        raise exception.LunHotplugUnsupported()


def qualify_target(context, spec, authority, target, report, rpc):
    """Selected, direct and alternate targets share this zero-write contract.

    The caller must invoke this before allocation transfer/claim/port binding.
    Selection is advisory and never authorizes replay after an unknown effect.
    """
    unused, instance, cell = require_request(context, spec, authority)
    target_identity(context, cell, target, report)
    with nova_context.target_cell(context, cell) as cctxt:
        result = rpc.check_lun_target(
            cctxt, target['host'], instance.uuid, authority, target,
            spec.image if spec.obj_attr_is_set('image') else None, spec.flavor)
    from nova.compute import guest_plan
    if (not isinstance(result, dict) or
            type(result.get('guest_plan_version')) is not int or
            result['guest_plan_version'] != guest_plan.VERSION):
        raise exception.LunHotplugUnsupported()
    return result


def receive_preflight(compute, context, instance_uuid, authority, target,
                      image, flavor):
    if compute.host != target.get('host'):
        raise exception.LunHotplugConflict()
    record, instance, cell = source(context, instance_uuid, authority)
    spec = objects.RequestSpec(instance_uuid=instance_uuid, image=image,
                               flavor=flavor)
    if record['action_receipts'].get('target_request') != proposal(spec):
        raise exception.DeviceMutationConflict()
    target_identity(context, cell, target, compute.reportclient)
    if compute.driver.supports_lun_target() is not True:
        raise exception.LunHotplugUnsupported()
    from nova.virt.libvirt import lun_hotplug
    adapter = lun_hotplug.NativeAdapter(compute.driver, instance)
    from nova.virt.libvirt import lun_boot
    with nova_context.target_cell(context, cell) as cctxt:
        boot_bindings = lun_boot.current_bindings(
            record['request']['topology'], cctxt, instance_uuid)
    result = adapter.target_preflight(
        record['request']['topology'], record['request']['bindings'],
        image or instance.image_meta, flavor,
        boot_bindings=boot_bindings or record['request']['bindings'])
    source(context, instance_uuid, authority)
    connector = storage_contract.connector_evidence(
        compute.driver.get_lun_connector(instance), compute.host)
    from nova.compute import guest_plan
    return dict(result, guest_plan_version=guest_plan.VERSION,
                connector=connector, target=copy.deepcopy(target),
                topology_revision=record['request']['topology']['revision'])


class TargetInvocation(lun_startup.Invocation):
    """A winning destination grant, never a reconstructed startup dispatch."""


class TargetSession(lun_startup.Session):
    invocation_class = TargetInvocation

    def __init__(self, compute, context, instance_uuid, authority, target):
        record, unused, cell = source(context, instance_uuid, authority)
        proposed = record['action_receipts']['target_request']
        image = (objects.ImageMeta.obj_from_primitive(
            proposed['image'], context)
                 if proposed['image'] else None)
        flavor = objects.Flavor.obj_from_primitive(proposed['flavor'], context)
        checked = receive_preflight(
            compute, context, instance_uuid, authority, target, image, flavor)
        with nova_context.target_cell(context, cell) as cctxt:
            self.context = cctxt
            self.record = objects.InstanceDeviceMutation.target_claim(
                cctxt, authority['token_id'], authority['revision'], target,
                lun_startup.EXECUTOR, checked['connector'])
        self.owner = self.record['action_receipts']['destination']['owner']
        self.compute = compute

    @property
    def bindings(self):
        return self.record['action_receipts']['destination']['bindings']

    def check_binding(self, instance, binding):
        import nova.conf
        from nova.virt.libvirt import lun_boot
        lun_boot.require_local_resources(
            self.topology, instance, nova.conf.CONF.host)
        destination = self.record['action_receipts']['destination']
        if (self.record['instance_uuid'] != instance.uuid or
                destination['target']['host'] != nova.conf.CONF.host or
                self.owner['host'] != nova.conf.CONF.host or
                instance.host != self.source_binding['host'] or
                instance.node != self.source_binding['node'] or
                binding not in self.bindings):
            raise exception.DeviceMutationConflict()

    def preflight(self):
        destination = self.record['action_receipts']['destination']['target']
        proposed = canonical_proposal(
            self.record['action_receipts']['target_request'])
        image = (objects.ImageMeta.obj_from_primitive(
            proposed['image'], self.context) if proposed['image'] else None)
        flavor = objects.Flavor.obj_from_primitive(
            proposed['flavor'], self.context)
        authority = dict(token_id=self.record['id'],
                         revision=self.record['revision'],
                         owner=device_mutation.owner(self.record))
        checked = receive_preflight(
            self.compute, self.context, self.record['instance_uuid'],
            authority, destination, image, flavor)
        if checked['connector'] != self.record['action_receipts'][
                'destination']['connector']:
            raise exception.DeviceMutationConflict()

    def action(self, name, *args):
        if name not in (
                'check', 'connection', 'dispatch', 'confirm', 'unknown'):
            raise exception.DeviceMutationConflict()
        if name == 'dispatch':
            self.preflight()
        result = getattr(objects.InstanceDeviceMutation, 'target_' + name)(
            self.context, self.record['id'], self.record['revision'],
            self.owner, *args)
        if name == 'dispatch':
            self.record, grant = result
            return grant
        self.record = result
        return result
