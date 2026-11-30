# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Detached conductor snapshots. No SQL, implicit retries or send inference."""
import copy

from nova import exception
from nova import objects


def _snapshot(obj):
    return copy.deepcopy(dict(obj))


def begin(context, token_id, *, instance_uuid, project_id, kind, request,
          admitted_host, initial_owner):
    obj, replay = objects.InstanceDeviceMutation.begin(
        context, token_id, instance_uuid=instance_uuid, project_id=project_id,
        kind=kind, request=request, admitted_host=admitted_host,
        initial_owner=initial_owner)
    return _snapshot(obj), replay


def write_volume_detach_state(context, token_id, *, expected_revision, owner,
                              grant, metadata_after):
    return _action(context, token_id, 'write_volume_detach_state',
        expected_revision=expected_revision, owner=owner, grant=grant,
        metadata_after=metadata_after)[0]


def get(context, token_id, *, instance_uuid, project_id):
    return _snapshot(objects.InstanceDeviceMutation.get(
        context, token_id, instance_uuid=instance_uuid, project_id=project_id))


def write_network_pci(context, token_id, *, expected_revision, owner, grant,
                      stage, pci, before, after):
    return _action(context, token_id, 'write_network_pci',
        expected_revision=expected_revision, owner=owner, grant=grant,
        stage=stage, pci=pci, before=before, after=after)[0]


def list_open(context, *, instance_uuid, project_id, limit=100, after_id=None):
    return [_snapshot(o) for o in objects.InstanceDeviceMutation.list_open(
        context, instance_uuid=instance_uuid, project_id=project_id,
        limit=limit, after_id=after_id)]


def _action(context, token_id, method, **kwargs):
    obj = objects.InstanceDeviceMutation(context, id=token_id)
    result = getattr(obj, method)(**kwargs)
    return _snapshot(obj), copy.deepcopy(result)


def handoff(context, token_id, *, expected_revision, owner, next_role,
            next_host, next_step):
    return _action(context, token_id, 'handoff_owner',
                   expected_revision=expected_revision, owner=owner,
                   next_role=next_role, next_host=next_host,
                   next_step=next_step)[0]


def claim(context, token_id, *, expected_revision, handoff_generation,
          step, receiver):
    return _action(context, token_id, 'claim',
                   expected_revision=expected_revision,
                   handoff_generation=handoff_generation, step=step,
                   receiver=receiver)[0]


def seal(context, token_id, *, expected_revision, owner, phase, intent):
    return _action(context, token_id, 'seal',
                   expected_revision=expected_revision, owner=owner,
                   phase=phase, intent=intent)[0]


def dispatch(context, token_id, *, expected_revision, owner, phase,
             intent_hash):
    return _action(context, token_id, 'dispatch',
                   expected_revision=expected_revision, owner=owner,
                   phase=phase, intent_hash=intent_hash)


def confirm(context, token_id, *, expected_revision, owner, grant, result):
    return _action(context, token_id, 'confirm',
                   expected_revision=expected_revision, owner=owner,
                   grant=grant, result=result)[0]


def mark_unknown(context, token_id, *, expected_revision, owner, grant,
                 reason_code):
    return _action(context, token_id, 'mark_unknown',
                   expected_revision=expected_revision, owner=owner,
                   grant=grant, reason_code=reason_code)[0]


def apply_local(context, token_id, *, expected_revision, owner, phase, intent):
    return _action(context, token_id, 'apply_local',
                   expected_revision=expected_revision, owner=owner,
                   phase=phase, intent=intent)[0]


def revoke_no_inflight(context, token_id, *, expected_revision,
                       expected_owner, action_key):
    return _action(context, token_id, 'revoke_no_inflight',
                   expected_revision=expected_revision,
                   expected_owner=expected_owner, action_key=action_key)[0]


def reconcile_confirmed(context, token_id, *, expected_revision,
                        expected_owner, action_key):
    return _action(
        context,
        token_id,
        'reconcile_confirmed',
        expected_revision=expected_revision,
        expected_owner=expected_owner,
        action_key=action_key,
    )[0]


def finish(context, token_id, *, expected_revision, owner, outcome,
           completion):
    return _action(context, token_id, 'finish',
                   expected_revision=expected_revision, owner=owner,
                   outcome=outcome, completion=completion)[0]


def require_v2(context):
    if objects.InstanceDeviceMutation.require_contract(context, 2) != 2:
        raise exception.DeviceMutationUnsupported()


def require_network(context):
    if (objects.InstanceDeviceMutation.require_network_contract(
            context, 1) != 1):
        raise exception.DeviceMutationUnsupported()


def write_network_cache(context, token_id, *, expected_revision, owner, grant,
                        change, target):
    return _action(context, token_id, 'write_network_cache',
        expected_revision=expected_revision, owner=owner, grant=grant,
        change=change, target=target)[0]


def write_network_vif(context, token_id, *, expected_revision, owner, grant,
                      attachment):
    return _action(context, token_id, 'write_network_vif',
        expected_revision=expected_revision, owner=owner, grant=grant,
        attachment=attachment)[0]


def delete_network_vif(context, token_id, *, expected_revision, owner, grant,
                       attachment, verification):
    return _action(context, token_id, 'delete_network_vif',
        expected_revision=expected_revision, owner=owner, grant=grant,
        attachment=attachment, verification=verification)[0]


def write_network_metadata(context, token_id, *, expected_revision, owner,
                           grant,
                           before, after):
    return _action(context, token_id, 'write_network_metadata',
        expected_revision=expected_revision, owner=owner, grant=grant,
        before=before, after=after)[0]


def write_volume_swap_state(
    context,
    token_id,
    *,
    expected_revision,
    owner,
    grant,
    connection_info,
    volume_size,
    save_volume_id,
    attachment_id,
     verification):
    return _action(context, token_id, 'write_volume_swap_state',
        expected_revision=expected_revision, owner=owner, grant=grant,
        connection_info=connection_info, volume_size=volume_size,
        save_volume_id=save_volume_id, attachment_id=attachment_id,
        verification=verification)[0]


def require_storage(context, version=1):
    if objects.InstanceDeviceMutation.require_storage_contract(
        context, version) != version:
        raise exception.DeviceMutationUnsupported()


def write_volume_device_metadata(context, token_id, *, expected_revision,
                                 owner, grant, before, after):
    return _action(context, token_id, 'write_volume_device_metadata',
        expected_revision=expected_revision, owner=owner, grant=grant,
        before=before, after=after)[0]


def write_volume_attach_state(context, token_id, *, expected_revision, owner,
                              grant, bdm_uuid, volume_id, attachment_id,
                              connection_info, volume_size, discovery_connection_info=None,
                              realized_connection_info=None):
    # Keep the original old-peer signature for every unmarked caller.
    private = {}
    if discovery_connection_info is not None or realized_connection_info is not None:
        private = dict(discovery_connection_info=discovery_connection_info,
                       realized_connection_info=realized_connection_info)
    return _action(context, token_id, 'write_volume_attach_state',
                   expected_revision=expected_revision, owner=owner,
                   grant=grant, bdm_uuid=bdm_uuid, volume_id=volume_id,
                   attachment_id=attachment_id,
                   connection_info=connection_info, volume_size=volume_size,
                   **private)[0]


def write_snapshot_connection(context, token_id, *, expected_revision, owner,
                              grant, connection_info, verification,
                              terminal, job):
    return _action(context, token_id, 'write_snapshot_connection',
        expected_revision=expected_revision, owner=owner, grant=grant,
        connection_info=connection_info, verification=verification,
        terminal=terminal, job=job)[0]


def require_pvs(context, version=1):
    if objects.InstanceDeviceMutation.require_pvs_contract(
            context, version) != version:
        raise exception.DeviceMutationUnsupported()


def complete_pvs_share(context, token_id, *, expected_revision, owner, grant,
                       result):
    return _action(context, token_id, 'complete_pvs_share',
        expected_revision=expected_revision, owner=owner, grant=grant,
        result=result)[0]


def require_volume_secret(context):
    value = objects.InstanceDeviceMutation.require_volume_secret_contract(context, 1)
    if type(value) is not int or value != 1:
        raise exception.DeviceMutationUnsupported()


def require_ordinary_nvme(context, host):
    return objects.InstanceDeviceMutation.require_ordinary_nvme_contract(
        context, host, 1)


def require_scoped_attach(context):
    try:
        value = objects.InstanceDeviceMutation.require_scoped_attach_contract(context, 1)
    except BaseException:
        raise exception.DeviceMutationUnsupported() from None
    if type(value) is not int or value != 1:
        raise exception.DeviceMutationUnsupported()
