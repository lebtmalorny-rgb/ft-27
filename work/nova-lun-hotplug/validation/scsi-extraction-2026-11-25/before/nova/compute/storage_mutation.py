# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Owned storage producers using the fixed public token transport.

The selected transport is never a request field
or an optional argument on legacy compute RPC. It transports only the token,
handoff generation and fixed step; receivers reload all protected arguments.
"""
from importlib import metadata
import copy

from oslo_concurrency import lockutils
from oslo_serialization import jsonutils
from oslo_utils import uuidutils

from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as contract
from nova.compute import device_mutation_repository as repository
from nova.compute import power_state
from nova.compute import storage_contract
from nova.compute import volume_secret_contract as secrets
import nova.conf
from nova import exception
from nova import objects
from nova.virt import block_device


DEPENDENCIES = {'os-brick': '6.11.1', 'keystoneauth1': '5.10.0',
                'oslo.concurrency': '7.1.0', 'python-cinderclient': '9.7.0'}


def selected_transport(api):
    # The rollout selector uses the typed wire without old-RPC fallback.
    from nova.compute import device_mutation_wire
    return device_mutation_wire.selected(api, '_storage_mutation_transport')


def reject_untracked(context, instance_uuid):
    """Existing managed topology requires the admitted storage consumer.

    This guard does not admit an untracked unmanaged call. Final rollout must
    select token routing before allowing first-LUN activation on a host.
    """
    try:
        clear = objects.InstanceDeviceMutation.require_legacy_unprotected(context, instance_uuid)
    except exception.OrdinaryNVMeConsumerIncomplete:
        raise
    except exception.DeviceMutationConflict:
        raise  # Preserve a readable unrelated authority hold.
    except BaseException:
        raise exception.OrdinaryNVMeConsumerIncomplete() from None
    if clear is not True:
        raise exception.OrdinaryNVMeConsumerIncomplete()
    if nova.conf.CONF.compute.device_mutation_enabled:
        contract.conflict()
    try:
        objects.InstanceLunTopology.get_by_instance_uuid(
            context, instance_uuid)
    except exception.LunHotplugNotFound:
        return
    contract.conflict()


def qualify_dependencies():
    try:
        versions = {name: metadata.version(name) for name in DEPENDENCIES}
    except metadata.PackageNotFoundError:
        raise exception.DeviceMutationUnsupported()
    if versions != DEPENDENCIES:
        raise exception.DeviceMutationUnsupported()


def preflight(context, transport, host, version=1, secret=False):
    from nova.virt.libvirt import storage_adapters
    storage_adapters.qualify_selected()
    if secret and host is not None:
        repository.require_volume_secret(context)
        method = getattr(transport, 'require_volume_secret_contract', None)
        if not callable(method):
            raise exception.DeviceMutationUnsupported()
        value = method(context, host, 1)
        if type(value) is not int or value != 1:
            raise exception.DeviceMutationUnsupported()
    repository.require_storage(context, version)
    if transport.require_storage_contract(context, host, version) != version:
        raise exception.DeviceMutationUnsupported()


def _action(context, record, name, **kwargs):
    return getattr(repository, name)(context, record['id'],
        expected_revision=record['revision'], owner=mutation.owner(record),
        **kwargs)


def _fresh_bdm(context, instance_uuid, binding):
    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
        context, binding['volume_id'], instance_uuid)
    if storage_contract.bdm_binding(bdm) != binding:
        contract.conflict()
    return bdm


def _offloaded_begin(context, instance, kind, request):
    record, replay = repository.begin(context, uuidutils.generate_uuid(),
        instance_uuid=instance.uuid, project_id=instance.project_id, kind=kind,
        request=request, admitted_host=instance.host,
        initial_owner=dict(role='api', id=uuidutils.generate_uuid(),
                           generation=0, host=nova.conf.CONF.host))
    if replay:
        contract.conflict()
    return record


class _OffloadedAttachInvocation(mutation._AttachInvocation):
    _phase = 'offloaded_attach'


class _OffloadedDetachInvocation(mutation._AttachInvocation):
    _phase = 'offloaded_detach'


class _OffloadedLegacyAttachInvocation(mutation._AttachInvocation):
    _phase = 'offloaded_legacy_attach'


def _offloaded_remote(api, context, instance, record, phase, intent, call):
    record = _action(context, record, 'seal', phase=phase, intent=intent)
    record, grant = _action(context, record, 'dispatch', phase=phase,
        intent_hash=record['phases'][phase]['hash'])
    cls = {'offloaded_attach': _OffloadedAttachInvocation,
           'offloaded_detach': _OffloadedDetachInvocation,
           'offloaded_legacy_attach': _OffloadedLegacyAttachInvocation}[phase]
    scope = cls(context, record, mutation.owner(record), grant)
    try:
        _fresh_bdm(context, instance.uuid, intent['binding'])
        scope.run_helper(lambda: call(scope))
        result = storage_contract.offloaded_result(record, phase)
        record = scope.confirm(result)
        return _action(context, record, 'finish', outcome='succeeded',
                       completion=result)
    except BaseException:
        scope.mark_incomplete()
        try:
            _action(context, record, 'mark_unknown', grant=grant,
                    reason_code='offloaded_storage_incomplete')
        except Exception:
            pass
        raise


def attach_offloaded(api, context, instance, volume, device, disk_bus,
                     device_type, delete_on_termination, transport):
    preflight(context, transport, None)
    if volume['multiattach']:
        raise exception.MultiattachToShelvedNotSupported()
    request = dict(version=1, volume_id=volume['id'], device=device,
        disk_bus=disk_bus, device_type=device_type, tag=None,
        delete_on_termination=delete_on_termination, multiattach=False,
        boot_index=None, guest_format=None)
    record = _offloaded_begin(context, instance, 'volume_attach_offloaded',
                              request)
    intent = dict(bdm_uuid=uuidutils.generate_uuid(), device_name=None)
    record = _action(context, record, 'seal',
                     phase='reserve_bdm', intent=intent)
    record = _action(context, record, 'apply_local', phase='reserve_bdm',
                     intent=intent)
    record = _create_attachment(api, context, instance, volume, record, False)
    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
        context, volume['id'], instance.uuid)
    intent = dict(binding=storage_contract.bdm_binding(bdm), no_domain=True)
    api._record_action_start(context, instance, 'attach_volume')
    _offloaded_remote(api, context, instance, record, 'offloaded_attach',
        intent,
        lambda scope: scope.native_call(
            api.volume_api.attachment_complete_once,
                                        context, bdm.attachment_id))
    return None


def detach_offloaded(api, context, instance, volume, transport):
    preflight(context, transport, None)
    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
        context, volume['id'], instance.uuid)
    binding = storage_contract.bdm_binding(bdm)
    attachment = volume.get('attachments', {}).get(instance.uuid, {}).get(
        'attachment_id')
    request = dict(version=1, volume_id=volume['id'], binding=binding,
        detach_attachment_id=attachment,
        attachment_mode='attachment' if bdm.attachment_id else 'legacy')
    record = _offloaded_begin(context, instance, 'volume_detach_offloaded',
                              request)
    instance = objects.Instance.get_by_uuid(context, instance.uuid,
        expected_attrs=['device_metadata'])
    metadata_value = (instance.device_metadata.obj_to_primitive()
                      if instance.device_metadata is not None else None)
    intent = dict(binding=binding, no_domain=True,
                   metadata_before=contract.canonical(metadata_value))
    try:
        objects.InstanceLunTopology.get_by_instance_uuid(
            context, instance.uuid)
    except exception.LunHotplugNotFound:
        intent['metadata_mode'] = 'disk_target_v1'
    api._record_action_start(context, instance, 'detach_volume')

    def remove(scope):
        if bdm.attachment_id:
            scope.native_call(api.volume_api.attachment_delete_once,
                              context, bdm.attachment_id)
        else:
            from nova.compute import utils as compute_utils
            connector = compute_utils.get_stashed_volume_connector(bdm,
                                                                   instance)
            scope.native_call(api.volume_api.begin_detaching_once,
                              context, bdm.volume_id)
            if connector:
                scope.native_call(api.volume_api.terminate_connection_once,
                                  context, bdm.volume_id, connector)
            scope.native_call(api.volume_api.detach_once, context.elevated(),
                bdm.volume_id, instance.uuid, attachment)
        if bdm.delete_on_termination:
            scope.native_call(api.volume_api.delete_once,
                              context, bdm.volume_id)
    _offloaded_remote(api, context, instance, record, 'offloaded_detach',
                       intent, remove)


def _create_attachment(api, context, instance, volume, record,
                       supports_multiattach):
    api.volume_api.check_availability_zone(context, volume, instance=instance)
    if volume['multiattach'] and not supports_multiattach:
        raise exception.MultiattachNotSupportedOldMicroversion()
    reserved = contract.output(record, 'reserve_bdm')
    args = dict(volume_id=volume['id'], bdm_uuid=reserved['bdm_uuid'])
    record = _action(context, record, 'seal', phase='attachment_create',
                     intent=args)
    record, grant = _action(context, record, 'dispatch',
        phase='attachment_create',
        intent_hash=record['phases']['attachment_create']['hash'])
    try:
        attachment = api.volume_api.attachment_create_once(
            context, volume['id'], instance.uuid)
        result = dict(args, attachment_id=attachment['id'])
        record = _action(context, record, 'confirm',
                         grant=grant, result=result)
    except BaseException:
        # The dispatched row itself retains admission even if recording the
        # uncertainty fails. Never compensate or manufacture another token.
        try:
            _action(context, record, 'mark_unknown', grant=grant,
                    reason_code='storage_attachment_create_incomplete')
        except Exception:
            pass
        raise
    record = _action(context, record, 'seal', phase='bind_attachment',
                     intent=result)
    return _action(context, record, 'apply_local', phase='bind_attachment',
                   intent=result)


def attach(api, context, instance, volume, device, disk_bus, device_type,
           tag, supports_multiattach, delete_on_termination, transport):
    preflight(context, transport, instance.host, secret=True)
    request = dict(version=2, volume_id=volume['id'], device=device,
        disk_bus=disk_bus, device_type=device_type, tag=tag,
        delete_on_termination=delete_on_termination,
        multiattach=volume['multiattach'], boot_index=None, guest_format=None)
    api_owner = dict(role='api', id=uuidutils.generate_uuid(),
                     generation=0, host=nova.conf.CONF.host)
    record, replay = repository.begin(context, uuidutils.generate_uuid(),
        instance_uuid=instance.uuid, project_id=instance.project_id,
        kind='volume_attach', request=request, admitted_host=instance.host,
        initial_owner=api_owner)
    if replay:
        contract.conflict()
    record = _action(context, record, 'handoff', next_role='compute',
        next_host=instance.host, next_step='reserve_bdm')
    # Timeout propagates without the legacy BDM destruction/finally paths.
    record = transport.reserve(context, instance, record['id'],
        record['handoff']['generation'], 'reserve_bdm')
    handoff = record['handoff'] or {}
    if (handoff.get('next_step') != 'reserve_attachment' or
            record['owner_id'] is not None):
        contract.conflict()
    record = repository.claim(context, record['id'],
        expected_revision=record['revision'],
        handoff_generation=handoff['generation'], step='reserve_attachment',
        receiver=dict(role='api', id=api_owner['id'], host=api_owner['host']))
    record = _create_attachment(api, context, instance, volume, record,
                                supports_multiattach)
    record = _action(context, record, 'handoff', next_role='compute',
        next_host=instance.host, next_step='attach')
    api._record_action_start(context, instance, 'attach_volume')
    transport.cast(context, instance, record['id'],
                   record['handoff']['generation'], 'attach')
    return contract.output(record, 'reserve_bdm')['device_name']


def attach_legacy(api, context, instance, bdm, transport):
    preflight(context, transport, instance.host,
              secret=instance.vm_state != 'shelved_offloaded')
    request = dict(version=1, volume_id=bdm.volume_id,
        binding=storage_contract.bdm_binding(bdm), attachment_mode='legacy')
    if instance.vm_state == 'shelved_offloaded':
        volume = api.volume_api.get(context, bdm.volume_id)
        if volume['multiattach']:
            raise exception.MultiattachToShelvedNotSupported()
        record = _offloaded_begin(context, instance,
                                   'volume_attach_legacy_offloaded', request)
        api.volume_api.check_availability_zone(
            context, volume, instance=instance)
        api._record_action_start(context, instance, 'attach_volume')
        intent = dict(binding=request['binding'], no_domain=True)
        _offloaded_remote(api, context, instance, record,
            'offloaded_legacy_attach', intent,
            lambda scope: scope.native_call(api.volume_api.attach_once,
                context,
                bdm.volume_id, instance.uuid, None))
        return None
    record, replay = repository.begin(context, uuidutils.generate_uuid(),
        instance_uuid=instance.uuid, project_id=instance.project_id,
        kind='volume_attach_legacy', request=request,
            admitted_host=instance.host,
        initial_owner=dict(role='api', id=uuidutils.generate_uuid(),
                           generation=0, host=nova.conf.CONF.host))
    if replay:
        contract.conflict()
    record = _action(context, record, 'handoff', next_role='compute',
        next_host=instance.host, next_step='attach_legacy')
    api._record_action_start(context, instance, 'attach_volume')
    transport.cast(context, instance, record['id'],
                   record['handoff']['generation'], 'attach_legacy')
    return bdm.device_name


class _LegacyAttachInvocation(mutation._AttachInvocation):
    _phase = 'compute_volume_attach_legacy'


def detach(api, context, instance, volume, transport):
    preflight(context, transport, instance.host, secret=True)
    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
        context, volume['id'], instance.uuid)
    attachment = volume.get('attachments', {}).get(instance.uuid, {}).get(
        'attachment_id')
    request = dict(version=1, volume_id=volume['id'],
        binding=storage_contract.bdm_binding(bdm),
        detach_attachment_id=attachment,
        attachment_mode='attachment' if bdm.attachment_id else 'legacy')
    record, replay = repository.begin(context, uuidutils.generate_uuid(),
        instance_uuid=instance.uuid, project_id=instance.project_id,
        kind='volume_detach', request=request, admitted_host=instance.host,
        initial_owner=dict(role='api', id=uuidutils.generate_uuid(),
                           generation=0, host=nova.conf.CONF.host))
    if replay:
        contract.conflict()
    record = _action(context, record, 'seal', phase='begin_detaching',
                     intent=storage_contract.identities(record))
    record, grant = _action(context, record, 'dispatch',
        phase='begin_detaching',
        intent_hash=record['phases']['begin_detaching']['hash'])
    try:
        api.volume_api.begin_detaching_once(context, volume['id'])
        record = _action(context, record, 'confirm', grant=grant,
            result=dict(storage_contract.identities(record), begun=True))
    except BaseException:
        try:
            _action(context, record, 'mark_unknown', grant=grant,
                    reason_code='storage_begin_detaching_incomplete')
        except Exception:
            pass
        raise
    record = _action(context, record, 'handoff', next_role='compute',
        next_host=instance.host, next_step='detach')
    api._record_action_start(context, instance, 'detach_volume')
    transport.cast(context, instance, record['id'],
                   record['handoff']['generation'], 'detach')


def _observations(driver, instance):
    guest = driver._host.get_guest(instance)
    state = guest.get_power_state(driver._host)
    if state not in (power_state.RUNNING, power_state.PAUSED,
                     power_state.SHUTDOWN):
        raise exception.DeviceMutationUnsupported()
    running = state in (power_state.RUNNING, power_state.PAUSED)
    observed = {'config': guest.get_xml_desc(dump_inactive=True)}
    if running:
        observed['live'] = guest.get_xml_desc()
    return running, observed


def _attachment_source(connection_info, nfs_mount=None):
    if connection_info.get('driver_volume_type') == 'nfs' and nfs_mount is not None:
        return dict(type='file', attributes={'file': nfs_mount['reference']['connection_info']['data']['device_path']}, children=[])
    if connection_info.get('driver_volume_type') not in (
            'iscsi', 'fibre_channel', 'nvmeof'):
        raise exception.DeviceMutationUnsupported()
    path = connection_info.get('data', {}).get('device_path')
    if not isinstance(path, str) or not path.startswith('/dev/'):
        contract.conflict()
    return dict(type='block', attributes={'dev': path}, children=[])


def receive(compute, context, instance, token_id, handoff_generation, step):
    """Internal typed receiver, unavailable to old RPC or saved-row replay."""
    from nova.virt.libvirt import device_mutation as descriptors
    from nova.virt.libvirt import storage_adapters
    storage_adapters.qualify_selected()
    repository.require_storage(context)
    record = repository.get(context, token_id, instance_uuid=instance.uuid,
                            project_id=instance.project_id)
    if record['kind'] == 'volume_detach':
        return _receive_detach(compute, context, instance, record,
                               handoff_generation, step)
    legacy = record['kind'] == 'volume_attach_legacy'
    phase = contract.attach_phase(record)
    if (not contract.verified_attach(record, phase) or
            record['admitted_host'] != compute.host or
            step != ('attach_legacy' if legacy else 'attach') or
            type(handoff_generation) is not int):
        contract.conflict()
    prior = record['phase_results'].get(phase)
    if prior:
        if prior['owner_generation'] != handoff_generation:
            contract.conflict()
        return record
    hand = dict(generation=handoff_generation, to_role='compute',
                to_host=compute.host, next_step=step)
    if record['handoff'] != hand:
        contract.conflict()
    if record['owner_id'] is not None:
        return record
    record = repository.claim(context, token_id,
        expected_revision=record['revision'],
        handoff_generation=handoff_generation, step=step,
        receiver=dict(role='compute', id=uuidutils.generate_uuid(),
                      host=compute.host))
    with lockutils.lock(instance.uuid, lock_file_prefix='nova-',
        external=True), secrets.gate(compute.host, {record['request']['volume_id']}):
        # No DB transaction spans lock waiting or these native/conductor calls.
        # Libvirt reads flavor during attach. Load all flavor variants before
        # dispatch so lazy loading cannot look like an unrelated local write.
        instance = objects.Instance.get_by_uuid(context, instance.uuid,
            expected_attrs=['device_metadata', 'flavor'])
        # Embedded flavors retain serialized changes and gain legacy defaults.
        # Establish the fresh read boundary before the helper changes metadata.
        instance.obj_reset_changes(recursive=True)
        if instance.host != compute.host:
            contract.conflict()
        ids = (storage_contract.identities(record) if legacy else
               contract.output(record, 'attachment_create'))
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            context, ids['volume_id'], instance.uuid)
        if bdm.uuid != ids['bdm_uuid'] or bdm.attachment_id != ids[
            'attachment_id']:
            contract.conflict()
        try:
            topology = dict(objects.InstanceLunTopology.get_by_instance_uuid(
                context, instance.uuid))
        except exception.LunHotplugNotFound:
            topology = None
        running, observations = _observations(compute.driver, instance)
        if topology is None:
            baseline = descriptors.capture_unmanaged(instance.uuid,
                observations, running=running)
        else:
            baseline = descriptors.capture(instance.uuid, observations,
                running=running, topology=topology)
        intent = dict(ids, baseline=baseline, bdm_before=dict(
            connection_info=jsonutils.loads(bdm.connection_info)
                if bdm.connection_info is not None else None,
            volume_size=bdm.volume_size))
        record = _action(context, record, 'seal', phase=phase, intent=intent)
        if legacy:
            record, grant = _action(context, record, 'dispatch', phase=phase,
                                    intent_hash=record['phases'][phase][
                                        'hash'])
            scope = mutation._mint_attach_dispatch(_LegacyAttachInvocation(
                context, record, mutation.owner(record), grant))
        else:
            scope = mutation.dispatch_attach(context, token_id,
                instance_uuid=instance.uuid, project_id=instance.project_id,
                expected_revision=record['revision'], owner=mutation.owner(
                    record),
                phase=phase, intent_hash=record['phases'][phase]['hash'])
        try:
            bdm = _fresh_bdm(context, instance.uuid,
                             storage_contract.bdm_binding(bdm))
            driver = storage_adapters.driver_for_attach(compute.driver, scope)
            volume_api = storage_adapters.CinderAPI(compute.volume_api, scope)
            device = block_device.DriverVolumeBlockDevice(bdm)
            scope.run_helper(lambda: compute._attach_volume(
                context, instance, device, device_mutation_scope=scope,
                volume_api=volume_api, virt_driver=driver))
            final_running, observations = _observations(compute.driver,
                                                        instance)
            if final_running != running:
                contract.conflict()
            from nova.virt.libvirt import ordinary_scoped_attach
            incoming = ordinary_scoped_attach.current_call(scope)
            if incoming is not None:
                incoming.verify_final(observations, final_running)
            connection_info = device['connection_info']
            binding = dict(ids, device_name=bdm.device_name,
                device_type=bdm.device_type, disk_bus=bdm.disk_bus,
                connection_info_hash=contract.digest(connection_info))
            verify = (descriptors.disk_attach_legacy if legacy else
                      descriptors.disk_attach)
            nfs_result = None
            if incoming is not None and connection_info['driver_volume_type'] == 'nfs':
                from nova.compute import ordinary_nfs_attach
                nfs_result = copy.deepcopy(incoming._nfs_mounted.final_output)
                source = ordinary_nfs_attach.source(nfs_result['reference'])
            else:
                source = _attachment_source(connection_info)
            result = dict(ids, attached=True, verification=verify(
                baseline, observations, binding,
                source,
                connection_info=connection_info))
            if nfs_result is not None:
                result['ordinary_nfs_mount'] = nfs_result
            record = scope.confirm(result)
            finished = _action(context, record, 'finish', outcome='succeeded',
                               completion=result)
            if incoming is not None:
                incoming.finish(finished)
            return finished
        except BaseException:
            scope.mark_incomplete()
            try:
                _action(context, scope.snapshot, 'mark_unknown',
                    grant=scope.grant, reason_code='storage_helper_incomplete')
            except Exception:
                pass
            raise


class _DetachInvocation(mutation._AttachInvocation):
    _phase = 'compute_volume_detach'

    @property
    def nfs_mount(self):
        self.require_removal()
        return self.snapshot['phases'][self._phase]['intent']['arguments'].get('ordinary_nfs_mount')

    def record_nfs_removal(self, value):
        from nova.compute import ordinary_power_contract
        intent = self.nfs_mount
        if intent is None or getattr(self, '_nfs_removal', None) is not None:
            contract.conflict()
        ordinary_power_contract.nfs_removal_result(intent, value)
        self._nfs_removal = copy.deepcopy(value)

    def require_storage_cleanup(self):
        self.require_removal()
        intent = self.nfs_mount
        if intent is not None:
            from nova.compute import ordinary_power_contract
            ordinary_power_contract.nfs_removal_result(intent, getattr(self, '_nfs_removal', None))
            if intent['version'] in (2, 3):
                self._nfs_swap_detach.verify()

    @property
    def plain_crypto(self):
        self.check_native()
        return self.snapshot['phases'][self._phase]['intent']['arguments'].get(
            'ordinary_plain_crypto')

    def record_plain_removal(self, result):
        self.require_removal()
        plain = self.plain_crypto
        if (plain is None or result != dict(outcome='removed', mapping=plain['mapping']) or
                getattr(self, '_plain_removal', None) is not None):
            contract.conflict()
        self._plain_removal = contract.canonical(result)

    def require_plain_removal(self):
        self.require_removal()
        plain = self.plain_crypto
        if (plain is None or getattr(self, '_plain_removal', None) !=
                contract.canonical(dict(outcome='removed', mapping=plain['mapping']))):
            contract.conflict()
        return plain

    def bind_device(self, device):
        with self._rpc():
            self.check_native()
            if (storage_contract.bdm_binding(device._bdm_obj) !=
                    self.snapshot['request']['binding'] or
                        self._device is not None):
                contract.conflict()
            self._device = device

    def record_removal(self, observations):
        from nova.virt.libvirt import device_mutation as descriptors
        self.check_native()
        baseline = self.snapshot['phases'][self._phase]['intent']['arguments'][
            'baseline']
        proof = descriptors.disk_detach(baseline, observations,
                                        baseline['snapshot']['removal'][
                                            'binding'])
        with self._lock:
            self._ready()
            self._removal = proof
        return proof

    @property
    def baseline(self):
        return self.snapshot['phases'][self._phase]['intent']['arguments'][
            'baseline']

    def check_before(self, observations):
        from nova.virt.libvirt import device_mutation as descriptors
        self.check_native()
        descriptors.check_before(self.baseline, observations)

    def check_device_configuration(self, conf):
        from nova.virt.libvirt import device_mutation as descriptors
        self.check_native()
        descriptors.check_detach_configuration(self.baseline, conf.to_xml())

    def require_removal(self):
        self.check_native()
        with self._lock:
            if not getattr(self, '_removal', None):
                contract.conflict()

    def remove_frontend_metadata(self, instance, bdm):
        from nova.compute import ordinary_frontend_metadata
        self.require_storage_cleanup()
        args = self.snapshot['phases'][self._phase]['intent']['arguments']
        if 'frontend' not in args:
            return False
        if storage_contract.bdm_binding(bdm) != args['binding']:
            contract.conflict()
        selector = args.get('frontend_metadata')
        if selector is None:
            if bdm.tag:
                contract.conflict()
            return True
        before = contract.metadata_value(jsonutils.loads(args['metadata_before']))
        actual = contract.metadata_value(instance.device_metadata.obj_to_primitive())
        if actual != before:
            contract.conflict()
        after = ordinary_frontend_metadata.remove(before, selector)
        instance.device_metadata = objects.InstanceDeviceMetadata.obj_from_primitive(after)
        return True

    def save_detached(self, instance, bdm):
        from nova.virt.libvirt.ordinary_detach_connector import current_call
        collector = current_call(self)
        if collector is not None:
            collector.require_complete()
        with self._rpc():
            self.require_storage_cleanup()
            record = self.snapshot
            if (self._device is None or self._device._bdm_obj is not bdm or
                    storage_contract.bdm_binding(bdm) != record['request'][
                        'binding']):
                contract.conflict()
            metadata = instance.device_metadata
            after = metadata.obj_to_primitive(
                ) if metadata is not None else None
            try:
                current = repository.write_volume_detach_state(
                    self._context, record['id'], expected_revision=record[
                        'revision'],
                    owner=self._owner, grant=self._grant,
                    metadata_after=contract.canonical(after))
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
                self._ready()
            instance.obj_reset_changes(['device_metadata'])


def _descriptor_binding(binding):
    return dict(bdm_uuid=binding['uuid'], volume_id=binding['volume_id'],
        attachment_id=binding['attachment_id'], device_name=binding[
            'device_name'],
        disk_bus=binding['disk_bus'], device_type=binding['device_type'],
        connection_info_hash=contract.digest(binding['connection_info']))


def _receive_detach(compute, context, instance, record, generation, step):
    from nova.virt.libvirt import device_mutation as descriptors
    from nova.virt.libvirt import ordinary_storage
    from nova.virt.libvirt import storage_adapters
    from nova.compute import lun_startup, ordinary_detach_connector, ordinary_md_runtime
    import contextlib
    phase = 'compute_volume_detach'
    if (record['flow_version'] != 1 or record[
        'admitted_host'] != compute.host or
            step != 'detach' or type(generation) is not int):
        contract.conflict()
    prior = record['phase_results'].get(phase)
    if prior:
        if prior['owner_generation'] != generation:
            contract.conflict()
        return record
    if record['handoff'] != dict(generation=generation, to_role='compute',
                                to_host=compute.host, next_step=step):
        contract.conflict()
    if record['owner_id'] is not None:
        return record
    record = repository.claim(context, record['id'],
        expected_revision=record['revision'], handoff_generation=generation,
        step=step, receiver=dict(role='compute', host=compute.host,
                                id=uuidutils.generate_uuid()))
    with lockutils.lock(instance.uuid, lock_file_prefix='nova-',
        external=True), secrets.gate(compute.host, {record['request']['volume_id']}), (
            ordinary_md_runtime.gate(compute.host) if record['request'].get('attachment_mode') == 'legacy'
            else contextlib.nullcontext()), (
            lun_startup.mount_gate(compute.host) if record['request']['binding']['connection_info'].get(
                'driver_volume_type') == 'nfs' else contextlib.nullcontext()):
        instance = objects.Instance.get_by_uuid(context, instance.uuid,
            expected_attrs=['device_metadata'])
        binding = record['request']['binding']
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
            context, binding['volume_id'], instance.uuid)
        if instance.host != compute.host or storage_contract.bdm_binding(
            bdm) != binding:
            contract.conflict()
        try:
            topology = dict(objects.InstanceLunTopology.get_by_instance_uuid(
                context, instance.uuid))
        except exception.LunHotplugNotFound:
            topology = None
        frontend, frontend_cell = (ordinary_storage.prepare_detach_frontend(
            context, record, binding) if topology is None else (None, None))
        nfs_mount = ordinary_storage.prepare_nfs_detach(compute.driver, instance, record)
        if nfs_mount is not None and phase in record['phases'] and 'ordinary_nfs_mount' not in record['phases'][phase]['intent']['arguments']:
            contract.conflict()
        private_nfs = None
        if nfs_mount is not None and nfs_mount['version'] in (2, 3):
            from nova.virt.libvirt import ordinary_nfs_detach
            private_nfs = ordinary_nfs_detach.Prepared(compute.driver, instance, record, nfs_mount)
        running, observations = _observations(compute.driver, instance)
        capture = (descriptors.capture_nfs_swap_detach if nfs_mount is not None and nfs_mount['version'] == 2
                   else descriptors.capture_disk_detach)
        if nfs_mount is not None and nfs_mount['version'] == 3:
            capture = descriptors.capture_nfs_attach_detach
        baseline = capture(instance.uuid, observations,
            _descriptor_binding(binding), _attachment_source(
                binding['connection_info'], nfs_mount),
            running=running, topology=topology,
            connection_info=binding['connection_info'], frontend=frontend)
        metadata = instance.device_metadata
        before = metadata.obj_to_primitive() if metadata is not None else None
        intent = dict(binding=binding, baseline=baseline,
                      metadata_before=contract.canonical(before))
        if frontend is not None:
            from nova.compute import ordinary_frontend_metadata
            intent['frontend'] = frontend
            selector = ordinary_frontend_metadata.capture(frontend, binding,
                observations, contract.metadata_value(before))
            if selector is not None:
                intent['frontend_metadata'] = selector
        if nfs_mount is not None:
            intent['ordinary_nfs_mount'] = nfs_mount
        plain = ordinary_storage.prepare_plain_detach(compute.driver, context,
                                                       record, baseline)
        if plain is not None:
            prior_intent = record['phases'].get(phase)
            if prior_intent and 'ordinary_plain_crypto' not in prior_intent['intent']['arguments']:
                contract.conflict()
            intent['ordinary_plain_crypto'] = plain
        if frontend is None and not (nfs_mount is not None and nfs_mount['version'] == 3):
            record = _action(context, record, 'seal', phase=phase, intent=intent)
        else:
            saved = objects.InstanceDeviceMutation.ordinary_frontend_detach_seal(
                context, record['id'], compute.host, frontend_cell,
                record['revision'], mutation.owner(record), intent)
            if (saved['id'] != record['id'] or saved['request'] != record['request'] or
                    saved['phases'][phase]['intent']['arguments'] != intent or
                    saved['phases'][phase]['state'] != 'NOT_SENT'):
                contract.conflict()
            record = saved
        retained_owner = mutation.owner(record)
        # A live scope exists only after this winning dispatch returns.
        record, grant = _action(context, record, 'dispatch', phase=phase,
                                intent_hash=record['phases'][phase]['hash'])
        scope = _DetachInvocation(context, record, retained_owner, grant)
        collector = None
        if ordinary_detach_connector.selected(record):
            ordinary_detach_connector.mint(scope)
        try:
            if nfs_mount != ordinary_storage.prepare_nfs_detach(compute.driver, instance, record):
                contract.conflict()
            if plain != ordinary_storage.prepare_plain_detach(compute.driver, context,
                                                               record, baseline):
                contract.conflict()
            bdm = _fresh_bdm(context, instance.uuid, binding)
            driver = storage_adapters.driver_for_detach(compute.driver, scope)
            volume_api = storage_adapters.CinderAPI(compute.volume_api, scope)
            if private_nfs is not None:
                private_nfs.bind(scope)
            if ordinary_detach_connector.selected(record):
                from nova.virt.libvirt.ordinary_detach_connector import DetachCall
                collector = DetachCall(compute.driver, driver, scope, instance, compute.volume_api)
            def detach_helper():
                if private_nfs is not None:
                    private_nfs.start()
                return compute._detach_volume(context, bdm,
                    instance, attachment_id=record['request']['detach_attachment_id'],
                    device_mutation_scope=scope, volume_api=volume_api, virt_driver=driver)
            scope.run_helper(detach_helper)
            final_running, observations = _observations(
                compute.driver, instance)
            if final_running != running:
                contract.conflict()
            verification = descriptors.disk_detach(baseline, observations,
                                                    _descriptor_binding(
                                                        binding))
            result = dict(storage_contract.identities(record), detached=True,
                          verification=verification)
            if nfs_mount is not None:
                result['ordinary_nfs_mount'] = scope._nfs_removal
            if private_nfs is not None:
                private_nfs.verify()
            record = scope.confirm(result)
            if nfs_mount is not None:
                from nova.virt.libvirt.volume import mount
                mount.settle(scope, record, result)
            if collector is not None:
                collector.acknowledge(record)
            return _action(context, record, 'finish', outcome='succeeded',
                            completion=result)
        except BaseException:
            scope.mark_incomplete()
            try:
                _action(context, scope.snapshot, 'mark_unknown',
                    grant=scope.grant,
                        reason_code='storage_detach_incomplete')
            except Exception:
                pass
            raise
        finally:
            if private_nfs is not None:
                private_nfs.close()
