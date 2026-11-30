# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Read-only compute inventory; publication only through conductor receipts."""
import copy

from oslo_concurrency import lockutils
from oslo_utils import uuidutils

from nova.compute import lun_adoption_contract as adoption
from nova.compute import lun_hotplug
from nova.compute import storage_contract
import nova.conf
from nova import exception
from nova import objects
from nova.virt.libvirt import lun_hotplug as native

CONF = nova.conf.CONF


class Ineligible(exception.LunHotplugUnsupported):
    pass


def qualify(compute, context):
    if not context.is_admin:
        raise exception.AdminRequired()
    if not compute.driver.capabilities.get('supports_lun_hotplug', False):
        raise exception.LunHotplugUnsupported()
    for family, version in (('storage', 3), ('network', 1), ('pvs', 1)):
        compute.require_device_mutation_contract(context, family, version)
    service = objects.Service.get_by_host_and_binary(
        context, compute.host, 'nova-compute')
    if service.version < 81 or service.disabled or service.forced_down:
        raise exception.LunHotplugUnsupported()
    return 1


def _instance(compute, context, instance):
    current = objects.Instance.get_by_uuid(context, instance.uuid,
                                          expected_attrs=['system_metadata'])
    if (current.host != compute.host or current.host != instance.host or
            current.project_id != instance.project_id or
            current.vm_state != 'active' or current.task_state is not None):
        raise exception.LunHotplugConflict()
    return current


def inventory(compute, context, instance, record=None):
    qualify(compute, context)
    current = _instance(compute, context, instance)
    snapshot = objects.InstanceDeviceMutation.adoption_snapshot(
        context, current.uuid, current.project_id)
    if record is not None:
        owner = dict(role=record['owner_role'], id=record['owner_id'],
            generation=record['owner_generation'], host=record['owner_host'])
        objects.InstanceDeviceMutation.adoption_check(context, record['id'],
                                                      record['revision'],
                                                          owner)
        saved = record['action_receipts']['adoption']['snapshot']
        if snapshot['generation'] != record['admission_generation']:
            raise exception.DeviceMutationConflict()
        snapshot['generation'] = saved['generation']
        if snapshot != saved:
            raise exception.DeviceMutationConflict()
    bindings = [b for b in snapshot['bindings'] if b['device_type'] == 'lun']
    if not bindings or len({b['volume_id']
        for b in bindings}) != len(bindings):
        raise exception.LunHotplugConflict()
    all_volumes = [b['volume_id'] for b in snapshot['bindings']]
    connector = storage_contract.connector_evidence(
        compute.driver.get_lun_connector(current), compute.host)
    evidence = {}
    for binding in bindings:
        storage_contract.validate_binding(binding, allow_lun=True)
        volume_id = binding['volume_id']
        attachment_id = binding['attachment_id']
        if (all_volumes.count(volume_id) != 1 or not attachment_id or
                binding['delete_on_termination'] is not False or
                binding['disk_bus'] != 'scsi'):
            raise exception.LunHotplugConflict()
        api = compute.volume_api
        volume = api.get_lun_volume(context, volume_id)
        managed = (snapshot['topology'] or {}).get('allocations', {})
        if (volume_id not in managed and volume['volume_type_id'] not in
                CONF.compute.lun_hotplug_allowed_volume_type_ids):
            raise Ineligible()
        refs = api.attachment_get_all(context, volume_id=volume_id)
        raw = api.attachment_get(context, attachment_id)
        attachment = lun_hotplug.attachment_record(raw)
        if (volume['id'] != volume_id or
                volume['project_id'] != current.project_id or
                volume['status'] != 'in-use' or
                volume['encrypted'] is not False or
                volume['multiattach'] is not False or
                len(volume['attachments']) != 1 or
                volume['attachments'][0].get(
                    'attachment_id') != attachment_id or
                volume['attachments'][0].get('server_id') != current.uuid or
                len(refs) != 1 or
                lun_hotplug.attachment_record(refs[0]) != attachment or
                attachment['id'] != attachment_id or
                attachment['instance'] != current.uuid or
                attachment['volume_id'] != volume_id or
                attachment['status'] != 'attached' or
                native.connection_identity(attachment['connection_info']) !=
                native.connection_identity(binding['connection_info'])):
            raise exception.LunHotplugConflict()
        for source in (attachment['connection_info'],
                       attachment['connection_info'].get('data', {})):
            if any(source.get(k) not in (None, volume_id)
                   for k in ('serial', 'volume_id')):
                raise exception.LunHotplugConflict()
        local = storage_contract.connector_identity(binding, connector,
            compute.host)
        connectors = [source['connector'] for source in
                      (raw, attachment['connection_info'])
                          if 'connector' in source]
        if not connectors or any(storage_contract.connector_identity(binding,
                storage_contract.connector_evidence(value, compute.host),
                compute.host) != local for value in connectors):
            raise exception.LunHotplugConflict()
        evidence[volume_id] = dict(volume=copy.deepcopy(volume),
            attachment=copy.deepcopy(attachment), connector=local)
    topology = snapshot['topology']
    if topology is not None and topology['schema_version'] != 2:
        raise exception.LunHotplugUnsupported()
    if topology is None:
        topology = dict(instance_uuid=current.uuid, schema_version=2,
            machine=None, controllers=[], allocations={}, preserved_devices=[])
    else:
        topology = lun_hotplug.semantic_topology(topology)
    adapter = compute.driver.get_lun_hotplug_adapter(current)
    proposed, native_evidence = adapter.adoption_inventory(
        topology, bindings, boot_bindings=snapshot['bindings'])
    for volume_id, observed in evidence.items():
        declared = observed['attachment']['connection_info']['data'].get(
            'multipath_id')
        if declared is not None and native.identity.normalize_wwid(
                declared) != proposed['allocations'][volume_id]['wwid']:
            raise exception.LunHotplugConflict()
    after = objects.InstanceDeviceMutation.adoption_snapshot(
        context, current.uuid, current.project_id)
    expected_generation = (record['admission_generation'] if record is not None
                           else snapshot['generation'])
    if after['generation'] != expected_generation:
        raise exception.LunHotplugConflict()
    after['generation'] = snapshot['generation']
    if after != snapshot:
        raise exception.LunHotplugConflict()
    if record is not None:
        objects.InstanceDeviceMutation.adoption_check(context, record['id'],
                                                      record['revision'],
                                                          owner)
    return dict(version=1, snapshot=snapshot, topology=proposed,
                evidence=dict(storage=evidence, native=native_evidence))


def preview(compute, context, instance):
    try:
        return adoption.preview(inventory(compute, context, instance))
    except (exception.LunHotplugConflict, exception.LunHotplugUnsupported,
            exception.DeviceMutationConflict) as error:
        return dict(version=1, eligible=False, inventory_digest=None,
                    expected_revision=None, volumes=[], controllers=[],
                    reason_codes=['volume_type_ineligible'
                        if isinstance(error, Ineligible)
                                  else 'inventory_ineligible'])


def execute(compute, context, token_id, instance):
    if not context.is_admin:
        raise exception.AdminRequired()
    with lockutils.lock(instance.uuid, lock_file_prefix='nova-',
        external=True):
        record = objects.InstanceDeviceMutation.get(context, token_id,
            instance_uuid=instance.uuid, project_id=instance.project_id)
        if record.kind != 'lun_adopt' or record.status != 'open':
            return
        qualify(compute, context)
        _instance(compute, context, instance)
        claimed = objects.InstanceDeviceMutation.adoption_claim(context,
            token_id, record.revision, compute.host,
                lun_hotplug.executor_identity())
        owner = dict(role=claimed['owner_role'], id=claimed['owner_id'],
            generation=claimed['owner_generation'], host=claimed['owner_host'])
        try:
            candidate = inventory(compute, context, instance, claimed)
            adapter = compute.driver.get_lun_hotplug_adapter(instance)
            xmls, source_context = adapter.initial_source()
            claimed = objects.InstanceDeviceMutation.adoption_prepare(context,
                token_id, claimed['revision'], owner, candidate, xmls,
                source_context)
            from nova.virt.libvirt import lun_firmware
            evidence = lun_firmware.observe(claimed['action_receipts'][
                'adoption_source']['topology'], instance, owner, token_id,
                purpose='lun_adoption')
            fresh, current_context = adapter.initial_source()
            if current_context != source_context:
                raise exception.LunHotplugConflict()
            # DB commit repeats snapshot, owner, digest and revision checks.
            return objects.InstanceDeviceMutation.adoption_commit(context,
                token_id, claimed['revision'], owner, candidate, fresh,
                evidence)
        except (exception.LunHotplugConflict, exception.LunHotplugUnsupported,
                exception.DeviceMutationConflict):
            # Only this read-only worker is disposed. A lost commit response
            # must not be interpreted as refusal or retried publication.
            return objects.InstanceDeviceMutation.adoption_dispose(context,
                token_id, claimed['revision'], owner,
                    uuidutils.generate_uuid())
