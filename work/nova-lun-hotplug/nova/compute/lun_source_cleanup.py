# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Source-only consumer. No fence, power, target BDI or target state writer."""

import copy
import hashlib

from oslo_concurrency import lockutils
from oslo_log import log as logging

from nova.compute import device_mutation
from nova.compute import lun_startup
from nova.compute import power_state
from nova import exception
from nova import objects
from nova.virt.libvirt import lun_hotplug as native

LOG = logging.getLogger(__name__)


def consume(compute, context, snapshot_id, identity):
    saved = objects.InstanceDeviceMutation.source_get(context, snapshot_id)
    source = saved['request']['source']
    if identity != {k: source[k] for k in ('host', 'node', 'generation')} or (
        compute.host != source['host']
    ):
        raise exception.DeviceMutationConflict()
    with lockutils.lock(
        saved['instance_uuid'], lock_file_prefix='nova-', external=True
    ):
        if saved['status'] == 'succeeded':
            return saved
        record = objects.InstanceDeviceMutation.source_claim(
            context,
            snapshot_id,
            saved['revision'],
            identity,
            lun_startup.EXECUTOR,
        )
        if record['status'] != 'running':
            LOG.warning('Source cleanup held: %s', record['reason_code'])
            raise exception.DeviceMutationConflict()
        owner = device_mutation.owner(record)
        snapshot = record['request']
        instance = objects.Instance(
            context,
            uuid=snapshot['instance_uuid'],
            project_id=snapshot['project_id'],
            id=snapshot['instance_id'],
            host=source['host'],
            node=source['node'],
        )

        def run(phase, helper):
            nonlocal record
            record, grant = objects.InstanceDeviceMutation.source_dispatch(
                context, snapshot_id, record['revision'], owner, phase
            )
            scope = lun_startup.Invocation(None, grant, {})
            try:
                scope.run(lambda: helper(scope))
                result = dict(
                    state='ABSENT',
                    snapshot_hash=record['request_hash'],
                    phase=phase,
                )
                record = objects.InstanceDeviceMutation.source_confirm(
                    context,
                    snapshot_id,
                    record['revision'],
                    owner,
                    grant,
                    result,
                )
            except BaseException:
                scope.mark_incomplete()
                try:
                    record = objects.InstanceDeviceMutation.source_unknown(
                        context, snapshot_id, record['revision'], owner, grant
                    )
                except Exception:
                    pass  # Saved DISPATCHED still excludes any replay.
                raise

        if snapshot['domain'] is not None:

            def remove_domain(scope):
                try:
                    guest = compute.driver._host.get_guest(instance)
                except exception.InstanceNotFound:
                    return
                xml = guest.get_xml_desc(dump_inactive=True)
                if (
                    guest.uuid != instance.uuid or
                    hashlib.sha256(xml.encode()).hexdigest() !=
                    snapshot['domain']['xml_sha256'] or
                    guest.get_power_state(compute.driver._host)
                    not in (power_state.SHUTDOWN, power_state.CRASHED)
                ):
                    raise exception.DeviceMutationConflict()
                # Undefine only an already excluded inactive original domain.
                # Never destroy/power-off a running or ambiguous source.
                scope.native_call(guest._domain.undefine)
                try:
                    compute.driver._host.get_guest(instance)
                except exception.InstanceNotFound:
                    return
                raise exception.DeviceMutationConflict()

            run('source_domain_remove', remove_domain)

        adapter = native.NativeAdapter(compute.driver, instance)
        for binding in snapshot['bindings']:
            allocation = snapshot['topology']['allocations'][
                binding['volume_id']
            ]
            ci = copy.deepcopy(binding['connection_info'])
            intent = adapter.connection_intent(
                'disconnect',
                binding['uuid'],
                binding['attachment_id'],
                ci,
                encrypted=False,
                multiattach=False,
            )

            def disconnect(scope):
                adapter.execute_connection(
                    intent,
                    ci,
                    bdm_uuid=binding['uuid'],
                    attachment_id=binding['attachment_id'],
                    scope=scope,
                )
                if (
                    adapter.observe_connection(intent, allocation['wwid'])[
                        'state'
                    ] !=
                    'ABSENT'
                ):
                    raise exception.DeviceMutationConflict()

            run('source_disconnect:' + binding['uuid'], disconnect)

        return objects.InstanceDeviceMutation.source_finish(
            context, snapshot_id, record['revision'], owner
        )


def boundary(compute, context, instance, migration_uuid=None):
    """True forbids legacy cleanup using current destination references."""
    try:
        saved = objects.InstanceDeviceMutation.source_find(
            context, instance.uuid, compute.host, migration_uuid
        )
    except exception.DeviceMutationConflict:
        if (
            not lun_startup.CONF.compute.device_mutation_enabled and
            not objects.InstanceDeviceMutation.startup_protected(
                context, instance.uuid
            )
        ):
            return False
        LOG.warning(
            'Source cleanup held: protected snapshot missing',
            instance=instance,
        )
        return True
    identity = getattr(compute, '_source_cleanup_identity', None)
    if identity is None:
        LOG.warning(
            'Source cleanup held: source generation unavailable',
            instance=instance,
        )
        return True
    try:
        consume(compute, context, saved['id'], identity)
    except Exception:
        LOG.warning(
            'Source cleanup held: authority or effect unresolved',
            instance=instance,
        )
    return True


def migration_uuid(migration):
    """Old migration rows may have no UUID; absence grants no cleanup."""
    return migration.uuid if migration.obj_attr_is_set('uuid') else None
