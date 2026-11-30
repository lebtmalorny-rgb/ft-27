# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Admission only: authorize history before inspecting mutable resources.

No physical wait, cleanup, or native replay belongs in the API process.
"""

import oslo_messaging

from nova.compute import task_states
import nova.conf
from nova import exception
from nova import objects


def topology(context, instance):
    try:
        return objects.InstanceLunTopology.get_by_instance_uuid(
            context, instance.uuid)
    except exception.LunHotplugNotFound:
        return None


def managed(context, instance, volume_id):
    saved = topology(context, instance)
    return saved is not None and volume_id in saved.allocations


def reject_lun_swap(context, instance, volume_id):
    if managed(context, instance, volume_id):
        raise exception.LunHotplugConflict()
    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
        context, volume_id, instance.uuid)
    if bdm.device_type == 'lun':
        raise exception.LunHotplugConflict()


def _replay(context, instance, volume_id, kind, request, key):
    if not context.is_admin and context.project_id != instance.project_id:
        raise exception.Forbidden()
    return objects.VolumeHotplugOperation.get_replay(
        context, instance.uuid, instance.project_id, volume_id, kind,
        request, key)


def _admit(api, context, instance, volume_id, kind, request, key):
    if kind == 'attach' and not nova.conf.CONF.compute.device_mutation_enabled:
        raise exception.LunHotplugUnsupported()
    if instance.locked and not context.is_admin:
        raise exception.InstanceIsLocked(instance_uuid=instance.uuid)
    if (instance.vm_state != 'active' or instance.task_state is not None or
            not instance.host):
        raise exception.LunHotplugConflict()
    volume = api.volume_api.get_lun_volume(context, volume_id)
    if volume['project_id'] != instance.project_id:
        raise exception.Forbidden()
    readiness = api.compute_rpcapi.preflight_lun_hotplug(context, instance)
    if kind == 'attach':
        if (type(readiness.get('initial_source_version')) is not int or
                readiness['initial_source_version'] != 1 or
                not readiness['new_attach_enabled'] or
                volume['volume_type_id'] not in
                readiness['allowed_volume_type_ids'] or
                volume['status'] != 'available' or volume['attachments'] or
                volume['encrypted'] is not False or
                volume['multiattach'] is not False or
                api.volume_api.attachment_get_all(context,
                                                  volume_id=volume_id)):
            raise exception.LunHotplugUnsupported()
        maximum = readiness['max_disk_devices']
        if not readiness['attach_capacity']:
            raise exception.TooManyDiskDevices(maximum=maximum)
        api._check_volume_already_attached(context, instance, volume)
    operation, replay = objects.VolumeHotplugOperation.admit(
        context, instance.uuid, instance.project_id, volume_id, kind,
        request, key, instance.host, task_states.VOLUME_HOTPLUG)
    if not replay:
        try:
            api.compute_rpcapi.execute_lun_hotplug(
                context, operation.id, instance)
        except oslo_messaging.MessagingException:
            # The durable ID remains pollable. A missing transport response
            # grants neither physical replay nor cleanup authority.
            pass
    return operation


def attach(api, context, instance, volume_id, request, key):
    replay = _replay(context, instance, volume_id, 'attach', request, key)
    if replay is not None:
        return replay
    return _admit(api, context, instance, volume_id, 'attach', request, key)


def detach(api, context, instance, volume_id, key):
    request = {'version': 1}
    replay = _replay(context, instance, volume_id, 'detach', request, key)
    if replay is not None:
        return replay
    if not managed(context, instance, volume_id):
        return None
    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
        context, volume_id, instance.uuid)
    if bdm.is_root:
        raise exception.LunHotplugConflict()
    return _admit(api, context, instance, volume_id, 'detach', request, key)
