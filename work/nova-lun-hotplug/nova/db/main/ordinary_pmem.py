# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""PMEM assignment current reads; caller locks Service then own Instance first."""
from oslo_serialization import jsonutils
from sqlalchemy import or_

from nova.compute import device_mutation_contract as common
from nova.db.main import models
from nova import exception
from nova.compute.ordinary_pmem import _object, resources

LIMIT = 65536


def _load(raw):
    if raw is None:
        return None
    if not isinstance(raw, str) or len(raw) > 4 * 1024 * 1024:
        common.conflict()
    return jsonutils.loads(raw)


def _migration(raw):
    if raw is None:
        return []
    data = _object(_load(raw), 'MigrationContext', ('1.0', '1.1', '1.2'))
    allowed = {'instance_uuid', 'migration_id', 'new_numa_topology',
        'old_numa_topology', 'new_pci_devices', 'old_pci_devices',
        'new_pci_requests', 'old_pci_requests', 'new_resources', 'old_resources',
        'created_at', 'updated_at'}
    if set(data) - allowed:
        common.conflict()
    return resources(data.get('old_resources')) + resources(data.get('new_resources'))


def _candidates(context):
    # Scalar columns, not ORM entities: WITH FOR UPDATE must expose the current
    # values even when this Session already holds a stale InstanceExtra object.
    return context.session.query(models.InstanceExtra.id,
        models.InstanceExtra.instance_uuid, models.InstanceExtra.resources,
        models.InstanceExtra.migration_context).filter(
            models.InstanceExtra.deleted == 0, or_(
                models.InstanceExtra.resources.isnot(None),
                models.InstanceExtra.migration_context.isnot(None))).order_by(
            models.InstanceExtra.id).limit(LIMIT + 1).with_for_update().all()


def check(context, instance, sealed):
    try:
        selected = resources(_load(sealed))
        pmem = [entry for entry in selected if entry.get('metadata', {}).get(
            'nova_object.name') == 'LibvirtVPMEMDevice']
        if not pmem:
            return None
        nodes = context.session.query(models.ComputeNode.uuid,
            models.ComputeNode.host, models.ComputeNode.hypervisor_hostname).filter_by(
                host=instance.host, hypervisor_hostname=instance.node,
                deleted=0).with_for_update().all()
        if len(nodes) != 1 or any(entry['provider_uuid'] != nodes[0].uuid for entry in pmem):
            common.conflict()
        keys = {(entry['provider_uuid'], entry['identifier']) for entry in pmem}
        candidates = _candidates(context)
        if len(candidates) > LIMIT:
            common.conflict()
        own = []
        for row in candidates:
            current = resources(_load(row.resources))
            migrating = _migration(row.migration_context)
            if row.instance_uuid == instance.uuid:
                own.append(row.resources)
            elif keys & {(entry['provider_uuid'], entry['identifier'])
                         for entry in current + migrating}:
                common.conflict()
        if own != [sealed]:
            common.conflict()
        return dict(node=dict(uuid=nodes[0].uuid, host=nodes[0].host,
                              node=nodes[0].hypervisor_hostname), resources=sealed)
    except Exception:
        # Never expose peer instance metadata, resource blobs or tenant fields.
        raise exception.DeviceMutationConflict() from None
