# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed token wire without caller-selected helpers or executable plans."""

from nova.compute import device_mutation_contract as contract
from nova.compute import device_mutation_repository as repository
import nova.conf
from nova import exception
from nova import objects

RPC_VERSION = '6.7'
SERVICE_VERSION = 71
CALL_STEPS = frozenset(('reserve_bdm', 'interface_attach'))
STEPS = frozenset(('reserve_bdm', 'attach', 'attach_legacy', 'detach', 'swap',
                   'snapshot_create', 'snapshot_delete', 'interface_attach',
                   'interface_detach', 'fixed_ip_add', 'fixed_ip_remove',
                   'share_allow', 'share_deny'))
SUPPORT = {'ordinary_nvme': (1,), 'volume_secret': (1,), 'storage': (1, 2, 3), 'network': (1,), 'pvs': (1, 2)}


def ordinary_nvme_reply(value, host, cell_uuid=None):
    try:
        contract.identity(host)
        contract.exact(value, ('version', 'host', 'cell_uuid'))
        contract.uuid(value['cell_uuid'])
        if cell_uuid is not None:
            contract.uuid(cell_uuid)
        if (type(value['version']) is not int or value['version'] != 1 or
                value['host'] != host or cell_uuid is not None and value['cell_uuid'] != cell_uuid):
            raise exception.DeviceMutationUnsupported()
    except Exception:
        raise exception.DeviceMutationUnsupported() from None
    return dict(value)


def validate(token_id, generation, step):
    contract.uuid(token_id)
    if type(generation) is not int or generation < 1 or step not in STEPS:
        contract.conflict()


def selected(service, attribute):
    transport = getattr(service, attribute, None)
    if transport is not None:
        return transport
    if nova.conf.CONF.compute.device_mutation_enabled:
        return Transport(service.compute_rpcapi)
    return None


class Transport:
    """Compatibility facade for accepted producers, one typed compute wire."""

    def __init__(self, rpc):
        self.rpc = rpc

    def require_storage_contract(self, context, host, version):
        repository.require_storage(context, version)
        if host is None:
            # Existing offloaded contracts have no compute/native effect.
            return version
        return self.rpc.require_device_mutation_contract(
            context, host, 'storage', version)

    def require_volume_secret_contract(self, context, host, version):
        if not host or type(version) is not int or version != 1:
            raise exception.DeviceMutationUnsupported()
        return self.rpc.require_device_mutation_contract(
            context, host, 'volume_secret', 1)

    def require_ordinary_nvme_contract(self, context, host, cell_uuid, version):
        if (type(version) is not int or version != 1 or cell_uuid is None or
                getattr(context, 'cell_uuid', None) not in (None, cell_uuid)):
            raise exception.DeviceMutationUnsupported()
        ordinary_nvme_reply(dict(version=version, host=host,
                                 cell_uuid=cell_uuid), host, cell_uuid)
        value = self.rpc.require_device_mutation_contract(
            context, host, 'ordinary_nvme', version)
        return ordinary_nvme_reply(value, host, cell_uuid)

    def require_network_contract(self, context, host, version):
        repository.require_network(context)
        return self.rpc.require_device_mutation_contract(
            context, host, 'network', version)

    def require_pvs_contract(self, context, host, version):
        repository.require_pvs(context, version)
        return self.rpc.require_device_mutation_contract(
            context, host, 'pvs', version)

    def reserve(self, context, instance, token_id, generation, step):
        if step != 'reserve_bdm':
            contract.conflict()
        return self.rpc.execute_device_mutation(
            context, instance, token_id, generation, step)

    def cast(self, context, instance, token_id, generation, step):
        if step in CALL_STEPS:
            contract.conflict()
        return self.rpc.execute_device_mutation(
            context, instance, token_id, generation, step)

    def execute_network_mutation(self, context, instance, token_id,
                                 generation, step, *, wait):
        if step not in (
            'interface_attach',
            'interface_detach',
            'fixed_ip_add',
            'fixed_ip_remove',
        ) or (type(wait) is not bool or wait != (step == 'interface_attach')):
            contract.conflict()
        return self.rpc.execute_device_mutation(
            context, instance, token_id, generation, step)

    def execute_pvs_mutation(self, context, instance, token_id, generation,
                             step):
        if step not in ('share_allow', 'share_deny'):
            contract.conflict()
        return self.rpc.execute_device_mutation(
            context, instance, token_id, generation, step)

    def wake_pvs_events(self, context, host, token_id):
        return self.rpc.wake_device_mutation_event(context, host, token_id)


def qualify(compute, context, family, version):
    if (family not in SUPPORT or type(version) is not int or
            version not in SUPPORT[family]):
        raise exception.DeviceMutationUnsupported()
    if family != 'ordinary_nvme' and not nova.conf.CONF.compute.device_mutation_enabled:
        raise exception.DeviceMutationUnsupported()
    from nova.virt.libvirt import driver
    if type(compute.driver) is not driver.LibvirtDriver:
        raise exception.DeviceMutationUnsupported()
    if family == 'ordinary_nvme':
        # Public handler capability only. The instance/migration callers must
        # separately validate their project and actual routing correlation.
        return ordinary_nvme_reply(repository.require_ordinary_nvme(
            context.elevated(), compute.host), compute.host,
            getattr(context, 'cell_uuid', None))
    elif family == 'volume_secret':
        repository.require_volume_secret(context)
        from nova.compute import local_power_contract
        service = objects.Service.get_by_compute_host(context, compute.host)
        if (type(service.version) is not int or
                service.version < local_power_contract.SERVICE_VERSION):
            raise exception.DeviceMutationUnsupported()
        from nova.virt.libvirt import storage_adapters
        storage_adapters.qualify_selected()
    elif family == 'storage':
        repository.require_storage(context, version)
        from nova.virt.libvirt import storage_adapters
        storage_adapters.qualify_selected()
    elif family == 'network':
        repository.require_network(context)
        from nova.network import mutation_adapters
        from nova.virt.libvirt import network_adapters
        mutation_adapters.qualify_neutron()
        network_adapters.qualify_vif()
    else:
        repository.require_pvs(context)
        from nova.share import mutation
        from nova.virt.libvirt import storage_adapters
        mutation.qualify()
        storage_adapters.qualify_extension()
    return version


def receive(compute, context, instance, token_id, generation, step):
    validate(token_id, generation, step)
    record = repository.get(context, token_id, instance_uuid=instance.uuid,
                            project_id=instance.project_id)
    current = objects.Instance.get_by_uuid(context, instance.uuid)
    if (current.host != compute.host or instance.host != compute.host or
            current.project_id != instance.project_id or
            record['admitted_host'] != compute.host):
        contract.conflict()
    kind = record['kind']
    from nova.compute import device_mutation
    from nova.compute import network_mutation
    from nova.compute import pvs_mutation
    from nova.compute import storage_mutation
    from nova.compute import storage_snapshot
    from nova.compute import storage_update
    if (kind, step) == ('volume_attach', 'reserve_bdm'):
        receiver = device_mutation.reserve
    elif (kind, step) in (('volume_attach', 'attach'),
                          ('volume_attach_legacy', 'attach_legacy'),
                          ('volume_detach', 'detach')):
        receiver = storage_mutation.receive
    elif (kind, step) == ('volume_swap', 'swap'):
        receiver = storage_update.receive
    elif (kind, step) in (('volume_snapshot_create', 'snapshot_create'),
                          ('volume_snapshot_delete', 'snapshot_delete')):
        receiver = storage_snapshot.receive
    elif kind == step and kind in ('interface_attach', 'interface_detach',
                                   'fixed_ip_add', 'fixed_ip_remove'):
        receiver = network_mutation.receive
    elif kind == step and kind in ('share_allow', 'share_deny'):
        receiver = pvs_mutation.receive
    else:
        contract.conflict()
    return receiver(compute, context, instance, token_id, generation, step)
