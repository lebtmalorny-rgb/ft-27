# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Explicit local stop consumer. No startup, restart or recovery authority."""
import copy
import contextlib

from oslo_concurrency import lockutils
from oslo_utils import uuidutils

from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_repository as repository
from nova.compute import instance_actions
from nova.compute import local_power_contract as contract
from nova.compute import lun_startup
import nova.conf
from nova import exception
from nova import objects

CONF = nova.conf.CONF


def selected(context, instance):
    return (CONF.compute.device_mutation_enabled or
            objects.InstanceDeviceMutation.startup_protected(
                context.elevated(), instance.uuid))


def produce_stop(api, context, instance, clean_shutdown, do_cast):
    # Probe the actual RPC floor before the first admission/task/action write.
    support = api.compute_rpcapi.require_local_stop(context, instance)
    if type(support) is not int or support != contract.STOP_READINESS_VERSION:
        raise exception.DeviceMutationUnsupported()
    record = objects.InstanceDeviceMutation.local_power_admit(
        context, uuidutils.generate_uuid(), instance.uuid, instance.project_id,
        instance.host, dict(role='api', id=uuidutils.generate_uuid(),
                            host=CONF.host, generation=0),
        'stop', {'clean_shutdown': clean_shutdown})
    api._record_action_start(context, instance, instance_actions.STOP)
    record = repository.handoff(context, record['id'],
        expected_revision=record['revision'], owner=mutation.owner(record),
        next_role='compute', next_host=instance.host,
        next_step='lifecycle_stop')
    return api.compute_rpcapi.stop_instance(context, instance,
        do_cast=do_cast, clean_shutdown=clean_shutdown, token_id=record['id'],
        generation=record['handoff']['generation'])


class LocalPowerSession(lun_startup.Session):
    def __init__(self, context, record):
        self.context = context
        self.record = record
        self.owner = mutation.owner(record)

    @property
    def snapshot(self):
        return self.record['action_receipts']['local_power']

    @property
    def topology(self):
        return self.snapshot['topology']

    @property
    def source_binding(self):
        return self.snapshot['source']

    @property
    def bindings(self):
        return self.snapshot['bindings']

    def action(self, name, *args):
        from nova.compute import ordinary_md_reservations as md_reservations
        from nova.compute import ordinary_md_runtime as md_runtime
        md_values = []
        if name == 'prepare_start':
            candidate = copy.deepcopy(self.record)
            candidate['action_receipts']['start'] = args[0]
            md_values = md_reservations.pending(candidate)
        host = self.record['admitted_host']
        with md_runtime.gate(host) if md_values else contextlib.nullcontext():
            if md_values:
                md_runtime.STATE.require_available(host, md_values)
            with (lun_startup.mount_gate(host)
                  if name == 'prepare_start' and args[0]['shares'] else
                  contextlib.nullcontext()):
                result = getattr(objects.InstanceDeviceMutation,
                                 'local_power_' + name)(
                    self.context, self.record['id'], self.record['revision'],
                    self.owner, *args)
        if name == 'dispatch':
            self.record, grant = result
            return grant
        self.record = result
        return result

    def finish(self):
        return self.action('finish_stop')


class OrdinaryCacheScope:
    """One fixed pre-plan cache write, never network mutation authority."""
    def __init__(self, session):
        self.session = session

    def save_cache(self, instance, network):
        from nova.network import model
        if (instance.uuid != self.session.record['instance_uuid'] or
                type(network) is not model.NetworkInfo):
            common.conflict()
        record = self.session.action('network_cache', network.json())
        value = record['action_receipts']['network_cache']['after']
        cache = objects.InstanceInfoCache.new(self.session.context, instance.uuid)
        cache.network_info = model.NetworkInfo.hydrate(value)
        cache.obj_reset_changes()
        instance.info_cache = cache


def receive_stop(compute, context, instance, clean_shutdown, token_id,
                 generation):
    common.uuid(token_id)
    if type(generation) is not int or generation < 1:
        common.conflict()
    with lockutils.lock(instance.uuid, lock_file_prefix='nova-',
                        external=True):
        record = repository.get(context, token_id,
            instance_uuid=instance.uuid, project_id=instance.project_id)
        if (record['kind'] != 'lifecycle_stop' or
                record['flow_version'] != 2 or
                record['request']['clean_shutdown'] != clean_shutdown or
                type(clean_shutdown) is not bool or
                record['admitted_host'] != compute.host or
                record['handoff'] != dict(generation=generation,
                    to_role='compute', to_host=compute.host,
                    next_step='lifecycle_stop')):
            common.conflict()
        # Duplicate delivery/claim reply loss observes history, never resends.
        if record['owner_id'] is not None or record['status'] != 'open':
            return record
        record = repository.claim(context, token_id,
            expected_revision=record['revision'],
            handoff_generation=generation, step='lifecycle_stop',
            receiver=dict(role='compute', id=uuidutils.generate_uuid(),
                          host=compute.host))
        session = LocalPowerSession(context, record)
        owned = session.instance()
        session.action('inputs_stop')
        from nova.virt.libvirt import driver as libvirt_driver
        if type(compute.driver) is not libvirt_driver.LibvirtDriver:
            raise exception.DeviceMutationUnsupported()
        from nova.virt.libvirt import local_power
        from nova.virt.libvirt import share_mount
        shares = objects.ShareMappingList.get_by_instance_uuid(
            context, owned.uuid)
        native = local_power.Stop(compute.driver, owned, session)
        if clean_shutdown:
            configured = owned.system_metadata.get('image_os_shutdown_timeout')
            if configured is not None:
                try:
                    if int(configured) < 0:
                        common.conflict()
                except (TypeError, ValueError):
                    common.conflict()
        timeout, retry = compute._get_power_off_values(owned, clean_shutdown)
        plan = native.prepare(timeout, retry, [share_mount.prepare_lifecycle(
            compute.driver, owned, m, 'umount', context=context) for m in shares])
        session.action('prepare_stop', plan)
        for phase, intent in contract.stop_phases(plan):
            session.action('check')
            if phase == 'stop_domain':
                helper = lambda scope: compute.driver.power_off(
                    owned, timeout, retry, mutation_scope=scope,
                    stop_native=native)
            elif phase.startswith('stop_serial:'):
                helper = native.release_serial
            elif phase == 'stop_cpu':
                helper = lambda scope: native.cpu(scope)
            else:
                mapping = next(m for m in shares
                               if 'mount:' + m.uuid == phase)
                helper = lambda scope: native.child(scope, lambda:
                    compute._umount_share(context, owned, mapping,
                                          mutation_scope=scope))
            session.native(phase, intent, helper, owned)
        native.check_off()
        return session.finish()


def produce_start(api, context, instance, reboot=False):
    support = api.compute_rpcapi.require_local_start(context, instance)
    if type(support) is not int or support != contract.START_READINESS_VERSION:
        raise exception.DeviceMutationUnsupported()
    record = objects.InstanceDeviceMutation.local_power_admit(
        context, uuidutils.generate_uuid(), instance.uuid, instance.project_id,
        instance.host, dict(role='api', id=uuidutils.generate_uuid(),
                            host=CONF.host, generation=0),
        'reboot' if reboot else 'start', {'reboot_type': 'HARD'} if reboot
        else {})
    api._record_action_start(context, instance,
        instance_actions.REBOOT if reboot else instance_actions.START)
    record = repository.handoff(context, record['id'],
        expected_revision=record['revision'], owner=mutation.owner(record),
        next_role='compute', next_host=instance.host,
        next_step=record['kind'])
    args = dict(token_id=record['id'],
                generation=record['handoff']['generation'])
    if reboot:
        return api.compute_rpcapi.reboot_instance(context, instance, None,
                                                  'HARD', **args)
    return api.compute_rpcapi.start_instance(context, instance, **args)


def receive_start(compute, context, instance, token_id, generation,
                  reboot=False):
    common.uuid(token_id)
    if type(generation) is not int or generation < 1:
        common.conflict()
    kind = 'lifecycle_reboot_hard' if reboot else 'lifecycle_start'
    with lockutils.lock(instance.uuid, lock_file_prefix='nova-',
        external=True):
        record = repository.get(context, token_id, instance_uuid=instance.uuid,
                                project_id=instance.project_id)
        if (record['kind'] != kind or record['flow_version'] != 2 or
                record['admitted_host'] != compute.host or
                record['handoff'] != dict(generation=generation,
                    to_role='compute', to_host=compute.host, next_step=kind)):
            common.conflict()
        if record['owner_id'] is not None or record['status'] != 'open':
            return record
        record = repository.claim(context, token_id,
            expected_revision=record['revision'],
                handoff_generation=generation,
            step=kind, receiver=dict(role='compute',
                id=uuidutils.generate_uuid(),
                                    host=compute.host))
        session = LocalPowerSession(context, record)
        owned = session.instance()
        session.action('guest_inputs')
        from nova.virt.libvirt import driver as libvirt_driver
        from nova.virt.libvirt import local_power
        if type(compute.driver) is not libvirt_driver.LibvirtDriver:
            raise exception.DeviceMutationUnsupported()
        network_api = compute.network_api
        if session.topology is None:
            network_api = copy.copy(network_api)
            network_api._ordinary_cache_scope = OrdinaryCacheScope(session)
        network = network_api.get_instance_nw_info(context, owned)
        bdi = compute._get_instance_block_device_info(context, owned)
        shares = objects.ShareMappingList.get_by_instance_uuid(context,
                                                              owned.uuid)
        if session.topology is None:
            from nova.virt.libvirt import ordinary_power
            native = ordinary_power.Start(compute.driver, owned, session)
        else:
            native = local_power.Start(compute.driver, owned, session)
        native.prepare(network, bdi, shares)
        if reboot:
            return compute.driver.reboot(context, owned, network, 'HARD',
                block_device_info=bdi, share_info=shares,
                local_power_native=native)
        return compute.driver.power_on(context, owned, network,
            block_device_info=bdi, share_info=shares,
                local_power_native=native)
